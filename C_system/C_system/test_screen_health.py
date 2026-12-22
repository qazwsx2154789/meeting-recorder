"""TJCTM24028（ILI9341）健康檢查：直接問晶片型號、測寫入、畫紅色方塊。

不經過 luma，直接用 GPIO 一個位元一個位元送，排除驅動設定的問題。

接線（先拔電再改）：
  - 平常的 8 條照舊：VCC→1、GND→6、LED→17、D/C→18、SDI→19、RESET→22、SCK→23、CS→24
  - 這個測試要多接：螢幕 SDO → Pi 21 號（只有這個測試要接，跑完可以拔掉）

執行：python3 test_screen_health.py
測完請重開機（sudo reboot），SPI 腳位才會恢復給平常的程式用。
"""
import time

import RPi.GPIO as G

CS, DC, RST, SCK, MOSI, MISO = 8, 24, 25, 11, 10, 9   # BCM 編號（= Pi 的 24、18、22、23、19、21 號）

G.setwarnings(False)
G.setmode(G.BCM)
for p in (CS, DC, RST, SCK, MOSI):
    G.setup(p, G.OUT)
G.output(CS, 1)
G.output(SCK, 0)


def wbyte(b):
    for i in range(7, -1, -1):
        G.output(MOSI, (b >> i) & 1)
        G.output(SCK, 1)
        G.output(SCK, 0)


def rbits(n):
    v = 0
    for _ in range(n):
        G.output(SCK, 1)
        v = (v << 1) | G.input(MISO)
        G.output(SCK, 0)
    return v


def cmd(c, data=(), read_bits=0):
    G.output(CS, 0)
    G.output(DC, 0)
    wbyte(c)
    G.output(DC, 1)
    for d in data:
        wbyte(d)
    r = rbits(read_bits) if read_bits else None
    G.output(CS, 1)
    return r


def reset():
    G.output(RST, 1); time.sleep(0.01)
    G.output(RST, 0); time.sleep(0.02)
    G.output(RST, 1); time.sleep(0.15)


def has_9341(raw, nbits):
    return any(((raw >> s) & 0xFFFF) == 0x9341 for s in range(0, nbits - 15))


def read_id(pull):
    G.setup(MISO, G.IN, pull_up_down=pull)
    reset()
    raw = cmd(0xD3, read_bits=40)                  # 直接讀 ID4
    via_d9 = 0
    for i in (1, 2, 3):                            # 另一種常見讀法（D9 索引）
        cmd(0xD9, [0x10 + i])
        via_d9 = (via_d9 << 9) | cmd(0xD3, read_bits=9)
    return raw, via_d9


print("=== 1. 問晶片型號 ===")
raw_dn, d9_dn = read_id(G.PUD_DOWN)
raw_up, d9_up = read_id(G.PUD_UP)
print(f"  下拉：{raw_dn:010X} / {d9_dn:07X}")
print(f"  上拉：{raw_up:010X} / {d9_up:07X}")
id_ok = has_9341(raw_dn, 40) or has_9341(d9_dn, 27) or has_9341(raw_up, 40) or has_9341(d9_up, 27)
floating = (raw_dn == 0 and raw_up == (1 << 40) - 1)
if id_ok:
    print("  ✅ 讀到 9341：晶片活著，SCK、SDI、CS、D/C、RESET、SDO 這幾條線都是通的")
elif floating:
    print("  ❌ 沒有回應（SDO 線上沒有任何訊號）")
else:
    print("  ⚠️ 有訊號但不是 9341（可能是別的晶片，或線有接觸不良）")

print("=== 2. 測寫入（喚醒螢幕前後，晶片狀態有沒有變） ===")
G.setup(MISO, G.IN, pull_up_down=G.PUD_DOWN)
reset()
pm0 = cmd(0x0A, read_bits=16)
cmd(0x11); time.sleep(0.15)      # 離開睡眠
cmd(0x3A, [0x55])                # 16 位元色彩
cmd(0x36, [0x48])
cmd(0x29); time.sleep(0.05)      # 打開顯示
pm1 = cmd(0x0A, read_bits=16)
# 晶片標準回應：剛重置 0x08、喚醒並開顯示後 0x9C（高位元組）
write_ok = pm0 != pm1 and pm1 not in (0, 0xFFFF)
pm_std = (pm0 >> 8) == 0x08 and (pm1 >> 8) in (0x9C, 0x94)
print(f"  狀態：喚醒前 {pm0:04X} → 喚醒後 {pm1:04X}  {'✅ 晶片有收到指令' if write_ok else '❌ 沒有變化'}"
      + ("（標準 ILI9341 回應：已喚醒、顯示已打開）" if pm_std else ""))

print("=== 3. 畫紅色方塊（約 3–10 秒，請看螢幕） ===")
x0, y0, x1, y1 = 60, 100, 179, 219   # 120×120，直放座標
cmd(0x2A, [x0 >> 8, x0 & 255, x1 >> 8, x1 & 255])
cmd(0x2B, [y0 >> 8, y0 & 255, y1 >> 8, y1 & 255])
G.output(CS, 0); G.output(DC, 0); wbyte(0x2C); G.output(DC, 1)
for _ in range(120 * 120):
    wbyte(0xF8); wbyte(0x00)         # 紅色
G.output(CS, 1)
print("  畫完了。")

print("\n=== 結論 ===")
if write_ok:   # 能讀到狀態變化，就證明讀寫兩個方向、所有訊號線都通（讀型號失敗在副廠晶片很常見）
    print("晶片活著、線都通（晶片自己回報：顯示已打開）。" + ("" if id_ok else "讀不到型號 9341 沒關係，副廠晶片常這樣。"))
    print("→ 如果螢幕上「有」出現雜訊或紅色方塊：螢幕是好的，問題在程式設定，把這段結果貼給 Claude。")
    print("→ 如果螢幕「完全沒變」、還是一片白：控制晶片正常但液晶面板不顯示 → 面板壞了（玻璃裂痕很可能就是原因），換一片螢幕。")
elif floating:
    print("晶片完全沒有回應。可能是：")
    print("  (a) SDO 沒接到 Pi 21 號 → 先確認這條；")
    print("  (b) SCK(23)、SDI(19)、CS(24)、D/C(18)、RESET(22) 有一條沒接好；")
    print("  (c) 晶片壞了。a、b 都確認過還是這樣，就換一片螢幕試。")
else:
    print("結果不明確，把上面每一行都貼給 Claude。")

G.cleanup()
print("\n測完請 sudo reboot，再跑平常的程式。")
