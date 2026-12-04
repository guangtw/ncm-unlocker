# -*- coding: utf-8 -*-
"""NCM 解密核心模块 —— 纯离线算法（2026-12-04 逆向验证，5/5 样本逐字节一致）。

算法链:
  1) block2 = file[0xE : 0xE+size] XOR 0x64        (size = LE32 @ file[0xA])
  2) dec    = AES-128-ECB-decrypt(block2, b"hzHRAmso5kInbaxW")
  3) dec    = "neteasecloudmusic"(17B) || prefix || R || PKCS#7 padding
  4) payload = dec[17:]（去 padding）
  5) T = expand_T(payload)   # RC4 风格置换洗牌, 0xceb6a0 纯函数复现
  6) 音频: 扫描 "ID3\\x03\\x00\\x00" ^ ks[0..6) 定位起点 F,
     keystream[p]: r9=(p+1)&0xff; A=T[r9]; B=T[(r9+A)&0xff]; ks=T[(A+B)&0xff]
"""
import os
import struct
from Crypto.Cipher import AES

AES_KEY = b"hzHRAmso5kInbaxW"
STR17 = b"neteasecloudmusic"
MAGIC = b"CTENFDAM"


class NcmError(Exception):
    """解密失败（带用户可读中文信息）"""


# ---------------------------------------------------------------- 解密核心

def expand_T(payload: bytes) -> bytes:
    """0xceb6a0 表扩展纯函数复现（已用 6 张捕获 T 表逐字节验证）"""
    table = list(range(256))
    n = len(payload)
    i = 0
    prev_j = 0
    for step in range(256):
        byte = table[step]
        j = (payload[i] + prev_j + byte) & 0xFF
        table[step], table[j] = table[j], table[step]
        i += 1
        if i == n:
            i = 0
        prev_j = j
    return bytes(table)


def keystream(T: bytes, n: int) -> bytes:
    out = bytearray(n)
    for p in range(n):
        r9 = (p + 1) & 0xFF
        A = T[r9]
        B = T[(r9 + A) & 0xFF]
        out[p] = T[(A + B) & 0xFF]
    return bytes(out)


def _parse_block2(ct: bytes) -> bytes:
    if len(ct) < 0x10 or ct[:8] != MAGIC:
        raise NcmError("不是有效的 .ncm 文件（缺少 CTENFDAM 魔数）")
    size = struct.unpack("<I", ct[0xA:0xE])[0]
    if not (1 <= size <= 0x3E8) or 0xE + size > len(ct):
        raise NcmError(f"文件结构异常（block2 size={size}）")
    return bytes(b ^ 0x64 for b in ct[0xE:0xE + size])


def _derive_payload(block2: bytes) -> bytes:
    dec = AES.new(AES_KEY, AES.MODE_ECB).decrypt(block2)
    if not dec.startswith(STR17):
        ver = None
        raise NcmError("内层解密校验失败（可能是受支持版本之外的新格式）")
    pad = dec[-1]
    if 1 <= pad <= 16 and dec[-pad:] == bytes([pad]) * pad:
        dec = dec[:-pad]
    payload = dec[len(STR17):]
    if len(payload) < 81:
        raise NcmError(f"payload 过短（{len(payload)}B）")
    return payload


def _find_audio_offset(ct: bytes, T: bytes):
    """全文件扫描音频起点：target = ID3 头 ^ 前 6 字节 keystream，
    二次校验 size 字段 + MPEG 帧同步。兼容无封面文件。"""
    ks6 = keystream(T, 6)
    ks10 = keystream(T, 10)
    best = None
    for ver in (0x03, 0x02):
        target = bytes(a ^ b for a, b in zip(b"ID3" + bytes([ver, 0, 0]), ks6))
        pos = ct.find(target, 0x8E)
        while pos >= 0:
            head = bytes(ct[pos + i] ^ ks10[i] for i in range(10))
            size = ((head[6] & 0x7F) << 21) | ((head[7] & 0x7F) << 14) | \
                   ((head[8] & 0x7F) << 7) | (head[9] & 0x7F)
            p = 10 + size
            if size < 0x1000000 and pos + p + 2 <= len(ct):
                ks = keystream(T, p + 2)
                b0 = ct[pos + p] ^ ks[p]
                b1 = ct[pos + p + 1] ^ ks[p + 1]
                if b0 == 0xFF and (b1 & 0xE0) == 0xE0:
                    if best is None or pos < best:
                        best = pos
            pos = ct.find(target, pos + 1)
    return best


def decrypt_bytes(ct: bytes) -> tuple[bytes, int]:
    """解密 .ncm 字节流 → (音频字节, 偏移)。失败抛 NcmError。"""
    try:
        block2 = _parse_block2(ct)
        payload = _derive_payload(block2)
        T = expand_T(payload)
    except NcmError:
        raise
    except Exception as e:
        raise NcmError(f"解密过程异常: {e}") from e
    F = _find_audio_offset(ct, T)
    if F is None:
        raise NcmError("未找到音频数据（ID3 头校验失败）")
    ks = keystream(T, len(ct) - F)
    plain = bytes(a ^ b for a, b in zip(ct[F:], ks))
    if len(plain) < 1024:
        raise NcmError("解密结果过短，文件可能损坏")
    return plain, F


# ---------------------------------------------------------------- 输出目录

def default_output_dir() -> str:
    """默认输出目录 = 桌面（符合用户习惯）。
    用 Windows Known Folder API 取桌面，兼容 OneDrive 重定向；
    失败时回退 ~/Desktop 或用户主目录。"""
    try:
        import ctypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort),
                        ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8)]

        s = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}".strip("{}").split("-")  # FOLDERID_Desktop
        g = GUID()
        g.Data1, g.Data2, g.Data3 = int(s[0], 16), int(s[1], 16), int(s[2], 16)
        g.Data4 = (ctypes.c_ubyte * 8)(*bytes.fromhex(s[3] + s[4]))
        p = ctypes.c_wchar_p()
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(g, 0, None, ctypes.byref(p))
        if hr == 0 and p.value:
            return p.value
    except Exception:
        pass
    d = os.path.join(os.path.expanduser("~"), "Desktop")
    return d if os.path.isdir(d) else os.path.expanduser("~")


def pick_folder_dialog() -> str | None:
    """原生文件夹选择对话框（不受浏览器沙箱限制）；取消返回 None"""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askdirectory(title="选择输出文件夹", parent=root)
        root.destroy()
        return path or None
    except Exception:
        return None


def safe_output_name(name: str) -> str:
    """清洗输出文件名：去路径分隔符/非法字符，防路径穿越"""
    base = os.path.basename(name.replace("\\", "/").strip())
    for ch in '\\/:*?"<>|':
        base = base.replace(ch, "_")
    return base or "audio"


# ---------------------------------------------------------------- 格式识别/转码

def detect_audio_format(data: bytes) -> str:
    """按魔数识别音频格式"""
    if len(data) < 16:
        return "unknown"
    if data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return "mp3"
    if data[:4] == b"fLaC":
        return "flac"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[:4] == b"OggS":
        return "ogg"
    if data[4:8] == b"ftypM4A" or data[4:8] == b"ftypMP4" or data[4:12] == bytes.fromhex("0000000000000000"):
        return "m4a"
    return "unknown"


# 目标格式 → (ffmpeg 参数, 扩展名, 是否有损)
FORMATS = {
    "mp3":  (["-c:a", "libmp3lame", "-b:a", "320k"], "mp3", True),
    "flac": (["-c:a", "flac"], "flac", False),
    "wav":  (["-c:a", "pcm_s16le"], "wav", False),
    "m4a":  (["-c:a", "aac", "-b:a", "320k"], "m4a", True),
    "ogg":  (["-c:a", "libvorbis", "-q:a", "6"], "ogg", True),
}


def find_ffmpeg() -> str | None:
    """定位 ffmpeg：exe 同目录 → exe 内置 → PATH → 常见安装位置
    （内置优先保证「拿到就能用」，不依赖系统环境）"""
    import shutil, os, sys
    cands = []
    if getattr(sys, "frozen", False):
        cands.append(os.path.join(os.path.dirname(sys.executable), "ffmpeg.exe"))
        cands.append(os.path.join(getattr(sys, "_MEIPASS", ""), "ffmpeg.exe"))
        cands.append(os.path.join(getattr(sys, "_MEIPASS", ""), "ffmpeg", "bin", "ffmpeg.exe"))
    else:
        here = os.path.dirname(os.path.abspath(__file__))
        cands.append(os.path.join(here, "ffmpeg.exe"))
        cands.append(os.path.join(here, "ffmpeg", "bin", "ffmpeg.exe"))
    p = shutil.which("ffmpeg")
    if p:
        cands.append(p)
    cands += [
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\ffmpeg.exe"),
    ]
    for c in cands:
        if c and os.path.exists(c):
            return c
    return None


def ffmpeg_version(ffmpeg: str) -> str:
    import subprocess
    try:
        r = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, timeout=10)
        return r.stdout.splitlines()[0] if r.stdout else "unknown"
    except Exception:
        return "unknown"


def transcode(data: bytes, src_fmt: str, dst_fmt: str, ffmpeg: str) -> bytes:
    """ffmpeg 管道转码（输入输出都走内存/临时文件）"""
    import subprocess, tempfile, os
    if src_fmt not in FORMATS and src_fmt != "mp3":
        # 未知输入格式: 让 ffmpeg 自动探测
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", "pipe:0"]
    else:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", src_fmt, "-i", "pipe:0"]
    args, ext, lossy = FORMATS[dst_fmt]
    # 输出到临时文件（ffmpeg 无法可靠写管道为 mp3/flac 等）
    with tempfile.NamedTemporaryFile(suffix="." + ext, delete=False) as f:
        out_path = f.name
    try:
        cmd += args + ["-y", out_path]
        r = subprocess.run(cmd, input=data, capture_output=True, timeout=600)
        if r.returncode != 0:
            err = r.stderr.decode("utf-8", "replace")[-300:]
            raise NcmError(f"转码失败: {err}")
        with open(out_path, "rb") as f:
            return f.read()
    finally:
        try:
            os.unlink(out_path)
        except OSError:
            pass


def process_file(data: bytes, target: str, ffmpeg: str | None) -> tuple[bytes, str, str]:
    """完整处理: 解密 → (可选)转码 → (音频字节, 源格式, 输出扩展名)
    target: "original" | "mp3" | "flac" | "wav" | "m4a" | "ogg"
    """
    plain, off = decrypt_bytes(data)
    src_fmt = detect_audio_format(plain)
    if target == "original":
        if src_fmt == "unknown":
            # 无法识别: 按 mp3 扩展（大多数 .ncm 是 mp3）
            return plain, src_fmt, "mp3"
        return plain, src_fmt, FORMATS.get(src_fmt, (None, src_fmt, False))[1]
    if target not in FORMATS:
        raise NcmError(f"不支持的目标格式: {target}")
    dst_ext = FORMATS[target][1]
    if src_fmt == target:
        return plain, src_fmt, dst_ext          # 同格式直通, 零损耗
    if ffmpeg is None:
        raise NcmError("系统未找到 ffmpeg，无法转换格式（可选『原格式』直通）")
    out = transcode(plain, src_fmt, target, ffmpeg)
    return out, src_fmt, dst_ext