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


# 音频容器魔数 → (流内偏移, 魔数, 校验类型)
_CONTAINERS = [
    (0, b"ID3\x03", "id3"),
    (0, b"ID3\x02", "id3"),
    (0, b"ID3\x04", "id3"),
    (0, b"fLaC", "flac"),
    (0, b"RIFF", "riff"),
    (0, b"OggS", "ogg"),
    (4, b"ftyp", "ftyp"),
    (0, b"FORM", "aiff"),                      # AIFF
    (0, bytes.fromhex("1a45dfa3"), "mkv"),    # Matroska/WebM
    (0, b"wvpk", "wv"),                        # WavPack
]


def _cover_end_candidates(ct: bytes):
    """封面/元数据段结束位置 → 音频起点候选（供 ffmpeg 探测兑底）"""
    cands = []
    i = ct.find(b"\xff\xd8\xff", 0x8E)          # JPEG SOI
    while i >= 0 and len(cands) < 8:
        e = ct.find(b"\xff\xd9", i + 2)
        if e > 0:
            cands.append(e + 2)
        i = ct.find(b"\xff\xd8\xff", i + 1)
    i = ct.find(b"\x89PNG", 0x8E)               # PNG IEND
    while i >= 0 and len(cands) < 12:
        e = ct.find(b"IEND", i)
        if e > 0:
            cands.append(e + 8)
        i = ct.find(b"\x89PNG", i + 1)
    ln = int.from_bytes(ct[0x8E:0x92], "little")  # RUPC 段结束
    if 0 < ln < 0x100000:
        cands.append(0x92 + ln)
    return sorted({c for c in cands if 0 < c < len(ct) - 64})


def _probe_fallback(ct: bytes, T: bytes):
    """兑底：魔数全失配时，在封面/元数据结束候选处用 ffmpeg 探测解密流。
    覆盖未来可能出现的未知容器。返回偏移或 None。"""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return None
    import tempfile, subprocess, os
    ks = keystream(T, 8192)
    for pos in _cover_end_candidates(ct):
        head = bytes(ct[pos + i] ^ ks[i] for i in range(8192))
        if len(set(head[:256])) < 4:            # 全零/重复垃圾跳过
            continue
        try:
            with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
                f.write(head)
                tmp = f.name
        except OSError:
            continue
        try:
            r = subprocess.run([ffmpeg, "-v", "error", "-i", tmp,
                                "-f", "null", "-"],
                               capture_output=True, timeout=30)
            if r.returncode == 0:
                return pos
        except Exception:
            pass
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return None


def _find_audio_offset(ct: bytes, T: bytes):
    """全文件扫描音频起点：解密后匹配常见音频容器魔数。
    覆盖 ID3v2.2/3/4(MP3)、fLaC(FLAC，含沉浸环绕声等无损音档)、
    RIFF/WAVE、OggS、ftyp(M4A)；均无命中时回退裸 MPEG 帧同步。
    keystream 从音频起点 p=0 起、与绝对偏移无关，故可用固定模式扫描。"""
    _ks = bytearray()

    def ks_at(n):
        """按需扩展 keystream 缓存（逐字节纯函数，周期 256）"""
        while len(_ks) < n:
            p = len(_ks)
            r9 = (p + 1) & 0xFF
            A = T[r9]
            B = T[(r9 + A) & 0xFF]
            _ks.append(T[(A + B) & 0xFF])
        return _ks

    def dec(pos, i):
        return ct[pos + i] ^ ks_at(i + 1)[i]

    def valid_id3(pos):
        head = bytes(dec(pos, i) for i in range(10))
        if head[4] != 0 or head[5] != 0:
            return False
        size = ((head[6] & 0x7F) << 21) | ((head[7] & 0x7F) << 14) | \
               ((head[8] & 0x7F) << 7) | (head[9] & 0x7F)
        return size < 0x1000000

    def valid_flac(pos):
        # fLaC + 首个元数据块: type=0(STREAMINFO), length < 1MB
        t = dec(pos, 4)
        ln = (dec(pos, 5) << 16) | (dec(pos, 6) << 8) | dec(pos, 7)
        return (t & 0x7F) == 0 and ln < 0x1000000

    def valid_riff(pos):
        return bytes(dec(pos, i) for i in range(8, 12)) == b"WAVE"

    def valid_ftyp(pos):
        brand = bytes(dec(pos, i) for i in range(8, 12))
        return brand in (b"M4A ", b"MP41", b"MP42", b"isom", b"iso2",
                         b"iso4", b"iso6", b"mp41", b"mp42", b"avc1", b"dash")

    def valid_aiff(pos):
        return bytes(dec(pos, i) for i in range(8, 12)) == b"AIFF"

    validators = {"id3": valid_id3, "flac": valid_flac, "riff": valid_riff,
                  "ogg": lambda p: True, "ftyp": valid_ftyp,
                  "aiff": valid_aiff, "mkv": lambda p: True, "wv": lambda p: True}

    best = None
    for off, magic, kind in _CONTAINERS:
        n = off + len(magic)
        ks = ks_at(n)
        target = bytes(a ^ b for a, b in zip(magic, ks[off:n]))
        pos = ct.find(target, 0x8E)
        while pos >= 0:
            # 魔数在流内 off 处 → 音频起点 = 命中位置 - off
            start = pos - off
            if start >= 0x8E and validators[kind](start) and (best is None or start < best):
                best = start
            pos = ct.find(target, pos + 1)
    if best is not None:
        return best

    # 回退：裸 MPEG 帧同步（无 ID3 头的 MP3 裸流），校验帧头合法性
    for s in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa"):
        pos = ct.find(s, 0x8E)
        cnt = 0
        while pos >= 0 and cnt < 64:
            b1 = dec(pos, 1)
            if (b1 >> 3) & 3 and (b1 >> 1) & 3 and \
               (b1 >> 4) & 0x0F not in (0, 0x0F) and (b1 >> 6) & 3 != 3:
                return pos
            cnt += 1
            pos = ct.find(s, pos + 1)

    # 终极兑底：ffmpeg 探测封面/元数据结束后的解密流
    return _probe_fallback(ct, T)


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
        raise NcmError("未找到音频数据（容器魔数校验失败）")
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
    if data[4:8] == b"ftyp":          # MP4 族 (m4a/mp4): size(4) + ftyp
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
            err = r.stderr.decode("utf-8", "replace")
            if "no decoder found" in err or "Decoder (codec" in err:
                raise NcmError(
                    "该音档为专有沉浸式音频编码（如 Audio Vivid / av3a 全景声），"
                    "ffmpeg 无对应解码器，无法转码为其他格式。"
                    "请选「原格式」输出：文件已完整还原，"
                    "可用支持该编码的播放器（如网易云音乐）播放。"
                )
            raise NcmError(f"转码失败: {err[-300:]}")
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