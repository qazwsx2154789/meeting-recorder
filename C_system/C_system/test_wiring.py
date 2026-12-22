"""白屏診斷：自動試幾種常見的接錯情況，每種顯示 5 秒。

  python3 test_wiring.py

看螢幕：哪一號出現「彩色畫面＋大數字」，就把那個號碼告訴 Claude。
全部都白屏 → 問題在 SDI(19)、SCK(23) 或螢幕本身。
"""
import time

from luma.core.interface.serial import spi
from luma.lcd.device import ili9341
from PIL import Image, ImageDraw, ImageFont

FONT = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 60, index=3)
COLORS = [(230, 38, 31), (0, 160, 90), (10, 92, 255), (255, 180, 0), (190, 60, 160), (0, 170, 200)]

# (說明, SPI 速度, DC 腳, RESET 腳, CS 用 CE0 還是 CE1)
TRIES = [
    ("照原本接線，速度降到 8 MHz",           8_000_000, 24, 25, 0),
    ("照原本接線，速度降到 4 MHz",           4_000_000, 24, 25, 0),
    ("D/C 和 RESET 插反了",                  8_000_000, 25, 24, 0),
    ("CS 和 T_CS 插反了（CS 在 26 號）",     8_000_000, 24, 25, 1),
    ("D/C、RESET 反了＋CS 在 26 號",         8_000_000, 25, 24, 1),
]

for i, (desc, hz, dc, rst, ce) in enumerate(TRIES, 1):
    print(f"[{i}] {desc}（DC=GPIO{dc}、RESET=GPIO{rst}、CS=CE{ce}、{hz // 1_000_000} MHz）…", end=" ", flush=True)
    try:
        dev = ili9341(spi(port=0, device=ce, gpio_DC=dc, gpio_RST=rst, bus_speed_hz=hz), width=320, height=240)
        img = Image.new("RGB", (320, 240), COLORS[i % len(COLORS)])
        d = ImageDraw.Draw(img)
        d.text((160, 110), f"第 {i} 號", font=FONT, fill="white", anchor="mm")
        dev.display(img)
        time.sleep(5)
        dev.cleanup()
        print("送出了，請看螢幕")
    except Exception as e:
        print(f"錯誤：{e}")
print("全部試完。哪一號有出現彩色畫面？")
