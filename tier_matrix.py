# -*- coding: utf-8 -*-
"""音档覆盖矩阵：批量体检一个目录里所有 .ncm，输出
   解密状态 / 容器格式 / 声道数 / ffmpeg 可解码性 的全表。
用法: python tier_matrix.py [目录]   (默认 C:\\CloudMusic\\VipSongsDownload)
"""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core


def probe(data: bytes, ffmpeg: str):
    """返回 (声道数, 可解码?, 流描述)；解密数据写入临时文件探测"""
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(data[: 8 * 1024 * 1024])   # 前 8MB 足够探测
        tmp = f.name
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", tmp],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=60)
        err = r.stderr or ""
        m = re.search(r"Stream #\d+:\d+.*?: Audio: (.+?), (\d+) Hz", err)
        desc = m.group(1).strip() if m else "?"
        mch = re.search(r"Hz,\s*([^,]+)", err)   # 声道布局: stereo/mono/12 channels/5.1(side)…
        ch = mch.group(1).strip() if mch else "?"
        d = subprocess.run([ffmpeg, "-v", "error", "-i", tmp, "-f", "null", "-"],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=300)
        decodable = d.returncode == 0
        return ch, decodable, desc
    except Exception:
        return "?", None, "?"
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def main():
    d = sys.argv[1] if len(sys.argv) > 1 else r"C:\CloudMusic\VipSongsDownload"
    ffmpeg = core.find_ffmpeg()
    files = sorted(f for f in os.listdir(d) if f.lower().endswith(".ncm"))
    print(f"{'文件':<44} {'解密':<4} {'容器':<6} {'声道':<4} {'可解码':<5} 流描述")
    print("-" * 110)
    for f in files:
        ct = open(os.path.join(d, f), "rb").read()
        try:
            plain, _, _ = core.process_file(ct, "original", ffmpeg)
            fmt = core.detect_audio_format(plain)
            ch, dec, desc = probe(plain, ffmpeg)
            dec_s = "✓" if dec else ("✗ 无解码器" if dec is False else "?")
            print(f"{f[:42]:<44} {'✓':<4} {fmt:<6} {ch:<4} {dec_s:<8} {desc[:40]}")
        except Exception as e:
            print(f"{f[:42]:<44} {'✗':<4} -      -    -     {str(e)[:50]}")


if __name__ == "__main__":
    main()