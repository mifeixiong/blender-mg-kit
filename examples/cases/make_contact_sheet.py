#!/usr/bin/env python3
"""Compose the showcase contact sheet from the five case hero renders (needs Pillow)."""
import os
from PIL import Image, ImageDraw, ImageFont

CASES_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(CASES_DIR, "..", ".."))

HEROES = [
    ("launch_stage", "render_0088.png", "发布会舞台 / Launch Stage", "particle_field · camera_move · camera_shake · dof"),
    ("data_core", "render_0096.png", "数据核心 / Data Core", "plexus · camera_move · camera_shake · dof"),
    ("gallery_carousel", "render_0001.png", "旋转画廊 / Gallery Carousel", "carousel · particle_field · camera_shake · dof"),
    ("award_night", "render_0055.png", "荣耀之夜 / Award Night", "line_growth · light_trails · particle_field · camera · dof"),
    ("liquid_lounge", "render_0055.png", "液态光廊 / Liquid Lounge", "liquid_flow · particle_field · camera_move · camera_shake · dof"),
]

CELL_W, CELL_H = 640, 360
CAP_H = 62
GAP = 20
MARGIN = 28
HEADER = 104
COLS, ROWS = 3, 2


def font(name, size):
    for cand in (rf"C:\Windows\Fonts\{name}", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(cand):
            return ImageFont.truetype(cand, size)
    return ImageFont.load_default()


def main():
    W = MARGIN * 2 + COLS * CELL_W + (COLS - 1) * GAP
    H = HEADER + ROWS * (CELL_H + CAP_H) + (ROWS - 1) * GAP + MARGIN
    canvas = Image.new("RGB", (W, H), (8, 10, 16))
    d = ImageDraw.Draw(canvas)
    d.text((MARGIN, 24), "blender-mg-kit  ·  案例展示 / Showcase Cases", font=font("msyhbd.ttc", 36), fill=(238, 242, 250))
    d.text((MARGIN, 72), "blender-modeling 建模 + mgkit 动效算子  ·  5 cases · 15 stills  ·  Blender 5.3.1 EEVEE  ·  1280×720",
           font=font("msyh.ttc", 19), fill=(140, 152, 172))

    f_title = font("msyhbd.ttc", 24)
    f_sub = font("msyh.ttc", 15)
    for i, (slug, img_name, title, ops) in enumerate(HEROES):
        r, c = divmod(i, COLS)
        x = MARGIN + c * (CELL_W + GAP)
        y = HEADER + r * (CELL_H + CAP_H + GAP)
        img = Image.open(os.path.join(CASES_DIR, slug, img_name)).convert("RGB").resize((CELL_W, CELL_H), Image.LANCZOS)
        canvas.paste(img, (x, y))
        d.rectangle([x, y + CELL_H, x + CELL_W, y + CELL_H + CAP_H], fill=(15, 19, 29))
        d.text((x + 14, y + CELL_H + 8), title, font=f_title, fill=(236, 240, 248))
        d.text((x + 14, y + CELL_H + 39), ops, font=f_sub, fill=(110, 200, 235))

    # sixth tile: info block
    r, c = divmod(5, COLS)
    x = MARGIN + c * (CELL_W + GAP)
    y = HEADER + r * (CELL_H + CAP_H + GAP)
    d.rectangle([x, y, x + CELL_W, y + CELL_H + CAP_H], fill=(13, 17, 27), outline=(38, 48, 70), width=2)
    d.text((x + 28, y + 30), "5 个案例，18 个算子中的 9 个直接出镜", font=font("msyhbd.ttc", 26), fill=(236, 240, 248))
    lines = [
        "每个案例 = blender-modeling 建模（geo / sweep / material / audit_mesh）",
        "+ mgkit 动效算子 + 3 张 1280×720 成图 + case.blend + case.json 清单。",
        "",
        "建模对象数：112 / 43 / 42 / 18 / 18（数据核心 / 柱廊 / 光廊 / 舞台 / 奖杯）",
        "全部案例 audit_mesh verdict = pass，渲染与 blend 的 md5 写入清单。",
        "",
        "复现：blender_run(kind=headless) 跑 <slug>/build_case.py",
        "文档：examples/cases/README.md",
        "仓库：github.com/mifeixiong/blender-mg-kit",
    ]
    yy = y + 84
    for line in lines:
        d.text((x + 28, yy), line, font=font("msyh.ttc", 18), fill=(168, 180, 200))
        yy += 30
    out = os.path.join(CASES_DIR, "contact_sheet.png")
    canvas.save(out, optimize=True)
    print("saved", out, canvas.size)


if __name__ == "__main__":
    main()
