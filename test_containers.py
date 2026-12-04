# -*- coding: utf-8 -*-
"""合成多容器 .ncm 通吃测试。

用已逆向的加密方案把任意音频（mp3/flac/wav/ogg/m4a）加密成 .ncm，
再走完整解密链验证能逐字节还原 —— 证明加密层与容器无关、
偏移扫描器认得所有主流容器（含沉浸环绕声等无损音档的 FLAC）。
"""
import os
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core
from Crypto.Cipher import AES


def make_ncm(audio_bytes: bytes, payload_len: int = 99) -> bytes:
    """按逆向方案把音频字节封装成 .ncm"""
    prefix = b"1234567890123456789"[:payload_len - 80]
    R = b"TEST_R_" + b"x" * (80 - 7)
    payload = prefix + R
    assert len(payload) == payload_len
    T = core.expand_T(payload)
    body = core.STR17 + payload
    pad = 16 - (len(body) % 16)
    body += bytes([pad]) * pad
    block2 = AES.new(core.AES_KEY, AES.MODE_ECB).encrypt(body)
    ks = core.keystream(T, len(audio_bytes))
    enc = bytes(a ^ b for a, b in zip(audio_bytes, ks))
    hdr = core.MAGIC + bytes([1, 0x70]) + struct.pack("<I", len(block2))
    return hdr + bytes(b ^ 0x64 for b in block2) + enc


def main():
    ffmpeg = core.find_ffmpeg()
    if not ffmpeg:
        print("需要 ffmpeg 生成测试容器"); return 1
    tmp = tempfile.mkdtemp(prefix="ncm_cont_")
    # 源音频: 解密一个真实样本得到 mp3
    sample = open(r"C:\AI\dirtyworker\cloudmusic\samples\刘大拿 - 失语者.ncm", "rb").read()
    mp3 = open(os.path.join(tmp, "src.mp3"), "wb")
    plain, _, _ = core.process_file(sample, "original", ffmpeg)
    mp3.write(plain); mp3.close()

    containers = [
        ("mp3",  ["-c:a", "libmp3lame", "-b:a", "320k"], "mp3"),
        ("flac", ["-c:a", "flac"], "flac"),
        ("wav",  ["-c:a", "pcm_s16le"], "wav"),
        ("ogg",  ["-c:a", "libvorbis", "-q:a", "6"], "ogg"),
        ("m4a",  ["-c:a", "aac", "-b:a", "320k"], "m4a"),
    ]
    ok_n = fail_n = 0
    for name, args, ext in containers:
        src = os.path.join(tmp, f"a.{ext}")
        r = subprocess.run([ffmpeg, "-v", "error", "-y", "-i",
                            os.path.join(tmp, "src.mp3")] + args + [src])
        if r.returncode != 0:
            print(f"  ✗ {name}: 生成失败"); fail_n += 1; continue
        audio = open(src, "rb").read()
        ncm = make_ncm(audio)
        try:
            out, src_fmt, ext2 = core.process_file(ncm, "original", ffmpeg)
            ok = (out == audio)
        except Exception as e:
            ok, src_fmt, ext2 = False, f"EXC:{e}", "?"
        if ok:
            ok_n += 1
        else:
            fail_n += 1
        print(f"  {'✓' if ok else '✗'} {name:5s} 源格式={src_fmt:6s} 输出扩展={ext2:4s} 字节一致={ok}")
    # 清理
    for f in os.listdir(tmp):
        os.unlink(os.path.join(tmp, f))
    os.rmdir(tmp)
    print(f"\n通吃测试: {ok_n} 通过 / {fail_n} 失败")
    return 0 if fail_n == 0 else 1


if __name__ == "__main__":
    sys.exit(main())