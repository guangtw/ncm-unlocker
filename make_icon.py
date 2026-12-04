# -*- coding: utf-8 -*-
"""生成 NCM Unlocker 应用图标 app.ico（红色渐变圆角方块 + 白色音符）"""
from PIL import Image, ImageDraw, ImageFont
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def make_icon(size):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGBA", (size, size))
    px = grad.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * size)
            px[x, y] = (0xFF, int(0x47 + (0x7A - 0x47) * t),
                        int(0x57 + (0x59 - 0x57) * t), 255)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, size - 1, size - 1], radius=int(size * 0.22), fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    font = None
    for fp in [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf",
               r"C:\Windows\Fonts\msyh.ttc"]:
        if os.path.exists(fp):
            try:
                font = ImageFont.truetype(fp, int(size * 0.62))
                break
            except Exception:
                continue
    if font:
        bbox = d.textbbox((0, 0), "\u266A", font=font)
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        d.text(((size - w) / 2 - bbox[0], (size - h) / 2 - bbox[1]),
               "\u266A", font=font, fill=(255, 255, 255, 255))
    else:  # 无字体兜底：手绘八分音符
        s = size
        d.ellipse([s*0.22, s*0.60, s*0.50, s*0.82], fill=(255, 255, 255, 255))
        d.rectangle([s*0.46, s*0.22, s*0.54, s*0.72], fill=(255, 255, 255, 255))
        d.polygon([(s*0.54, s*0.22), (s*0.78, s*0.32),
                   (s*0.78, s*0.46), (s*0.54, s*0.36)],
                  fill=(255, 255, 255, 255))
    return img


if __name__ == "__main__":
    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = [make_icon(s) for s in sizes]
    imgs[-1].save(os.path.join(HERE, "app.ico"), format="ICO",
                  sizes=[(s, s) for s in sizes], append_images=imgs[:-1])
    # CI runner 控制台可能非 UTF-8，保持 ASCII 输出
    print("app.ico generated")