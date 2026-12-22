"""第 1 週「螢幕點亮」用：確認 TJCTM24028-SPI 的方向、顏色、中文字型都正確。

sudo raspi-config → Interface Options → SPI → Enable，重開機後：
  python3 test_screen.py

畫面應該是：左上角「左上」、上方紅綠藍三條色塊、中間中文字。
- 字是轉 90° 或顛倒 → 改 subtitle.py 的 ROTATE
- 第一條不是紅色而是藍色 → SWAP_RB = True
- 畫面花掉 → 降低 SPI_HZ
- 全白 → 通常是 DC／RESET 接錯，或 SPI 沒開
"""
import time

from PIL import Image, ImageDraw, ImageFont

import subtitle as S

dev = S.open_device()
font = ImageFont.truetype(S.FONT_PATH, 16, index=S.FONT_INDEX)
img = Image.new("RGB", (S.W, S.H), (0, 0, 0))
d = ImageDraw.Draw(img)
for i, (c, t) in enumerate([((255, 0, 0), "紅"), ((0, 255, 0), "綠"), ((0, 0, 255), "藍")]):
    d.rectangle([60 + i * 85, 30, 135 + i * 85, 80], fill=c)
    d.text((88 + i * 85, 85), t, font=font, fill=(255, 255, 255))
d.text((4, 4), "左上", font=font, fill=(255, 255, 0))
d.text((20, 130), "會議發言者定位記錄器", font=font, fill=(255, 255, 255))
d.text((20, 155), "TJCTM24028 顯示測試 OK", font=font, fill=(25, 169, 121))
d.text((20, 180), "Gary：30% baseline 測試。", font=font, fill=(232, 116, 59))

if dev is None:
    img.save("test_screen.png")
    print("沒有螢幕，已存成 test_screen.png")
else:
    if S.SWAP_RB:
        r, g, b = img.split(); img = Image.merge("RGB", (b, g, r))
    t = time.time(); dev.display(img)
    print(f"已送出畫面，整張更新花 {(time.time() - t) * 1000:.0f} ms")
    time.sleep(10)
