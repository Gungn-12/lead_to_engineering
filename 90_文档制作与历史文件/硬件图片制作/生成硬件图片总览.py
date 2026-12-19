from pathlib import Path
import json
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "03_硬件资料与开发指南/硬件部件高清图片"
items = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
font_path = "/System/Library/Fonts/Hiragino Sans GB.ttc"
font_title = ImageFont.truetype(font_path, 44)
font_note = ImageFont.truetype(font_path, 23)
font_caption = ImageFont.truetype(font_path, 24)
font_small = ImageFont.truetype(font_path, 20)

cols = 3
rows = (len(items) + cols - 1) // cols
tile_w, tile_h = 500, 390
header_h = 150
canvas = Image.new("RGB", (cols * tile_w, header_h + rows * tile_h + 55), "#f4f6f8")
draw = ImageDraw.Draw(canvas)
draw.text((35, 24), "SmartMuscle 硬件部件图片总览", font=font_title, fill="#152534")
draw.text((35, 88), "原厂／产品平台图片为主；通用部件已标为同类示意，具体型号以实物和采购清单为准。", font=font_note, fill="#52616b")

short_names = {
    "00": "项目采集板整板实物",
    "01": "WS63 星闪模组｜官方产品图",
    "02": "WS63 星闪模组｜官方手册近照",
    "03": "ADS1294IPAGR｜TI 官方封装图",
    "04": "ICM-20948 九轴 IMU",
    "05": "PCA9306DCUR｜TI 官方封装图",
    "06": "CH340K USB 转串口",
    "07": "AP5056 充电管理",
    "08": "ME6217C33M5G｜3.3 V LDO",
    "09": "ME6212C18M5G｜1.8 V LDO",
    "10": "表面 EMG 电极片｜同类示意",
    "11": "柔性拉伸传感器｜同类示意",
    "12": "锂聚合物电池｜同类示意",
    "13": "USB-C 16 Pin 母座",
    "14": "MX1.25-10P 连接器",
    "15": "2.4 GHz IPEX 天线｜同类示意",
    "16": "ESD05V14T-LC 静电保护",
    "17": "120 Ω 贴片磁珠｜0603 示例",
}

def fit_text(draw, text, font, max_width):
    if draw.textbbox((0, 0), text, font=font)[2] <= max_width:
        return text, font
    return text, font_small

for index, item in enumerate(items):
    row, col = divmod(index, cols)
    x0, y0 = col * tile_w, header_h + row * tile_h
    draw.rounded_rectangle((x0 + 14, y0 + 10, x0 + tile_w - 14, y0 + tile_h - 14), radius=16, fill="white", outline="#d9e0e6", width=2)
    path = OUT / item["file"]
    with Image.open(path) as source:
        source = source.convert("RGBA")
        thumb = ImageOps.contain(source, (440, 260), Image.Resampling.LANCZOS)
        tile_image = Image.new("RGBA", (440, 260), "white")
        tile_image.alpha_composite(thumb, ((440 - thumb.width) // 2, (260 - thumb.height) // 2))
        canvas.paste(tile_image.convert("RGB"), (x0 + 30, y0 + 28))
    key = item["file"][:2]
    caption = short_names[key]
    caption_font = font_caption
    caption, caption_font = fit_text(draw, caption, caption_font, 440)
    bbox = draw.textbbox((0, 0), caption, font=caption_font)
    draw.text((x0 + (tile_w - (bbox[2] - bbox[0])) / 2, y0 + 305), caption, font=caption_font, fill="#172b3a")
    meta = f"{item['width']} × {item['height']}｜{item['kind']}"
    bbox = draw.textbbox((0, 0), meta, font=font_small)
    draw.text((x0 + (tile_w - (bbox[2] - bbox[0])) / 2, y0 + 344), meta, font=font_small, fill="#6a7b86")

draw.text((35, header_h + rows * tile_h + 12), "原图与逐张来源链接见随附《图片清单与来源.md》。", font=font_note, fill="#52616b")
target = OUT / "硬件部件图片总览.jpg"
canvas.save(target, quality=88, optimize=True)
print(target)
print(target.stat().st_size)
