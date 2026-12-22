"""在拿到 A 的真實資料前，產生模擬的方位資料來測試。
依照 turns（誰在第幾秒到第幾秒講話），每 0.1 秒產生一筆角度，加上隨機誤差。
"""
import csv, json, random
random.seed(0)
seats = {"小明": 30, "小華": 150, "阿傑": 270}
# meeting.wav 大概的講話時段（依辨識結果和腳本推估，只用來測試）
turns = [(1.2, 8.5, "小明"), (8.5, 21.4, "小華"), (21.8, 26.8, "阿傑"),
         (28.0, 31.0, "小明"), (31.0, 45.0, "阿傑"), (45.1, 49.5, "小華"),
         (49.5, 59.5, "阿傑"), (59.5, 74.5, "小明"), (74.5, 75.5, "小華"),
         (75.5, 77.0, "阿傑"), (77.0, 78.3, "小明")]
with open("directions_fake.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["time_sec", "angle_deg"])
    for s, e, name in turns:
        t = s
        while t < e:
            w.writerow([f"{t:.1f}", f"{(seats[name] + random.gauss(0, 10)) % 360:.1f}"])
            t += 0.1
json.dump(seats, open("seats.json", "w", encoding="utf-8"), ensure_ascii=False)
print("已產生 directions_fake.csv 和 seats.json")
