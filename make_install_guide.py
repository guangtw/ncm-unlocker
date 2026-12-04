# -*- coding: utf-8 -*-
"""生成 SmartScreen 通过指引示意图 docs/install-guide.png
面板1: 用户真实下载截图 + 圈注「仍然保留」
面板2: 运行拦截 mock 对话框 + 圈注「更多信息 → 仍要运行」
"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = r"C:\AI\ComfyUI-Qwen21\studio\state\agent-attachments\230a5325-458c-4659-9ba4-6d3b13c010e0\f5af828d90484796819229a9398341a7.png"
OUT = os.path.join(HERE, "docs", "install-guide.png")

FONT = r"C:\Windows\Fonts\msyh.ttc"
FONT_B = r"C:\Windows\Fonts\msyhbd.ttc"


def F(size, bold=False):
    return ImageFont.truetype(FONT_B if bold and os.path.exists(FONT_B) else FONT, size)


def label(draw, xy, text, size=22, bg=(255, 71, 87), fg=(255, 255, 255)):
    f = F(size, bold=True)
    bb = draw.textbbox((0, 0), text, font=f)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    x, y = xy
    draw.rounded_rectangle([x - 8, y - 6, x + w + 8, y + h + 6], radius=8, fill=bg)
    draw.text((x, y), text, font=f, fill=fg)
    return (x, y, x + w + 8, y + h + 6)


def arrow(draw, p0, p1, color=(255, 71, 87), width=4):
    import math
    draw.line([p0, p1], fill=color, width=width)
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    for da in (math.pi - 0.4, math.pi + 0.4):
        draw.line([p1, (p1[0] + 14 * math.cos(ang + da), p1[1] + 14 * math.sin(ang + da))],
                  fill=color, width=width)


def circle(draw, box, color=(255, 71, 87), width=4):
    draw.ellipse(box, outline=color, width=width)


# ---------------- 画布 ----------------
shot = Image.open(SRC).convert("RGB")
W = shot.width                      # 506
HDR, GAP, CAP1, PANEL2_H, FOOT = 64, 26, 46, 424, 130
H = HDR + shot.height + GAP + CAP1 + PANEL2_H + GAP + FOOT
canvas = Image.new("RGB", (W, H), (13, 15, 20))
d = ImageDraw.Draw(canvas)

# 标题栏
d.text((18, 18), "安装指引：通过 SmartScreen 提示", font=F(24, bold=True),
       fill=(233, 235, 241))
d.line([(0, HDR - 6), (W, HDR - 6)], fill=(255, 71, 87), width=3)

# ---------------- 面板1: 真实截图 + 圈注 ----------------
canvas.paste(shot, (0, HDR))
off = HDR
# 「仍然保留」弹项（截图右下白色弹窗条目）
keep = (348, off + 652, 486, off + 700)
circle(d, keep, width=4)
lb = label(d, (30, off + 660), "① 点「仍然保留」")
arrow(d, (lb[2] + 6, lb[1] + lb[3] - lb[1] // 2), (keep[0] - 6, (keep[1] + keep[3]) // 2))
# 「删除」旁下拉箭头小注
circle(d, (448, off + 606, 484, off + 648), color=(255, 165, 2), width=3)

y1 = HDR + shot.height + 8
d.text((18, y1), "① 下载时：点「删除」旁箭头 → 「仍然保留」",
       font=F(18, bold=True), fill=(255, 200, 120))

# ---------------- 面板2: 运行拦截 mock ----------------
y2 = y1 + CAP1
px, pw = (W - 440) // 2, 440
d.rounded_rectangle([px, y2, px + pw, y2 + 330], radius=10, fill=(243, 243, 243),
                    outline=(200, 200, 200), width=1)
# 盾牌图标
d.polygon([(px + 28, y2 + 30), (px + 52, y2 + 22), (px + 76, y2 + 30), (px + 76, y2 + 52),
           (px + 52, y2 + 70), (px + 28, y2 + 52)], fill=(0, 120, 215))
d.text((px + 92, y2 + 26), "Windows 已保护你的电脑", font=F(24, bold=True), fill=(32, 32, 32))
d.text((px + 28, y2 + 88), "Microsoft Defender SmartScreen 阻止了\n无法识别的应用启动。",
       font=F(17), fill=(64, 64, 64))
d.text((px + 28, y2 + 140), "应用: NCM Unlocker.exe    发布者: 未知",
       font=F(15), fill=(96, 96, 96))
d.text((px + 28, y2 + 176), "更多信息", font=F(17), fill=(0, 120, 215))
d.line([(px + 28, y2 + 198), (px + 84, y2 + 198)], fill=(0, 120, 215), width=1)
# 按钮
d.rounded_rectangle([px + 28, y2 + 262, px + 148, y2 + 302], radius=4, fill=(0, 120, 215))
d.text((px + 52, y2 + 270), "仍要运行", font=F(17, bold=True), fill=(255, 255, 255))
d.rounded_rectangle([px + 168, y2 + 262, px + 248, y2 + 302], radius=4,
                    fill=(252, 252, 252), outline=(180, 180, 180))
d.text((px + 196, y2 + 270), "取消", font=F(17), fill=(64, 64, 64))
circle(d, (px + 20, y2 + 254, px + 156, y2 + 310), width=4)
d.text((px, y2 + 336), "② 运行时：点「更多信息」→「仍要运行」",
       font=F(18, bold=True), fill=(255, 200, 120))

# ---------------- 页脚说明 ----------------
yf = y2 + 372
foot = ("为什么会提示？exe 未购代码签名证书（年费数百美元），\n"
        "SmartScreen 对所有不常见未签名文件都会问一次。\n"
        "源码开放：github.com/guangtw/ncm-unlocker 可核对重建。\n"
        "选「保留/仍要运行」即表示信任；文件全程本地不联网。")
d.multiline_text((18, yf), foot, font=F(13), fill=(139, 146, 166))

os.makedirs(os.path.dirname(OUT), exist_ok=True)
canvas.save(OUT)
print("saved", OUT, canvas.size)