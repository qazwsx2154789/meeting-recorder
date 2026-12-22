"""驗證 G2（record_meeting_grafcet.py）與原版 record_meeting.py 的輸出完全相同。

用假的序列埠送出事先排好的位元組流（含漏包、損壞的封包、雜訊、ESP32 重開機、
任意切斷的讀取長度），分別跑原版 run() 與 GRAFCET 版 run()，
比對兩邊產生的 .wav、.csv 檔名與每一個位元組。
用法：python test_receiver_equiv.py <原版 receiver 資料夾> <GRAFCET 版 receiver 資料夾>
"""
import contextlib
import filecmp
import io
import os
import random
import struct
import sys
import tempfile
import types
from datetime import datetime, timedelta

sys.path[:0] = [sys.argv[1], sys.argv[2]]
import serial  # noqa: E402
import record_meeting as orig  # noqa: E402
import record_meeting_grafcet as graf  # noqa: E402

HEADER = struct.Struct("<4sIHBB")


def packet(seq, angle, voice, rec, rng):
    audio = bytes(rng.getrandbits(8) for _ in range(3200))
    body = HEADER.pack(b"\xa5\x5aMR", seq, angle, voice | (2 if rec else 0), 1) + audio
    return body + orig.checksum(body).to_bytes(2, "little")


class FakeSerial:
    chunks = []

    def __init__(self, *a, **k):
        self.chunks = list(FakeSerial.chunks)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def reset_input_buffer(self):
        pass

    @property
    def in_waiting(self):
        if not self.chunks:
            raise KeyboardInterrupt        # 資料送完 = 使用者按 Ctrl+C
        return len(self.chunks[0])

    def read(self, n):
        return self.chunks.pop(0)


class FakeClock:
    """固定的「現在時間」，讓兩邊產生的檔名一樣"""
    t = datetime(2026, 12, 21, 18, 0, 0)

    @classmethod
    def now(cls):
        cls.t += timedelta(minutes=1)
        return cls.t


def make_stream(rng, kind):
    """回傳 (位元組流切成的片段, 描述)"""
    seq, out, info = 0, [], {"lost": 0, "bad": 0, "meetings": 0, "reboot": 0}
    plan = []                                      # (錄音中, 包數)
    for _ in range(rng.randint(1, 3)):
        plan += [(False, rng.randint(0, 30)), (True, rng.randint(20, 200))]
        info["meetings"] += 1
    plan.append((False, rng.randint(1, 20)))
    for rec, n in plan:
        for _ in range(n):
            if rec and kind >= 1 and rng.random() < 0.03:     # 漏包
                seq += 1; info["lost"] += 1; continue
            p = bytearray(packet(seq, rng.choice((30, 150, 270)), rng.random() < 0.6, rec, rng))
            if kind >= 1 and rng.random() < 0.02:            # 傳輸錯誤：改一個位元組
                p[rng.randrange(10, len(p))] ^= 0xFF; info["bad"] += 1
            if kind >= 2 and rng.random() < 0.02:            # 雜訊
                out.append(bytes(rng.getrandbits(8) for _ in range(rng.randint(1, 50))))
            out.append(bytes(p))
            seq += 1
            if rec and kind >= 3 and rng.random() < 0.005:   # ESP32 重開機
                seq = 0; info["reboot"] += 1
    blob = b"".join(out)
    chunks, i = [], 0
    while i < len(blob):                                     # 任意長度的讀取
        n = rng.choice((1, 7, 512, 3214, 4096, rng.randint(1, 9000)))
        chunks.append(blob[i:i + n]); i += n
    return chunks, info


def run_one(module, chunks, folder, args):
    FakeSerial.chunks = chunks
    FakeClock.t = datetime(2026, 12, 21, 18, 0, 0)
    ns = types.SimpleNamespace(port="FAKE", out=folder, **args)
    with contextlib.redirect_stdout(io.StringIO()):
        module.run(ns)
    return sorted(os.listdir(folder))


def main():
    serial.Serial = FakeSerial
    orig.datetime = FakeClock
    rng = random.Random(1229)
    names = ["正常錄音", "漏包＋損壞", "＋雜訊", "＋ESP32 重開機"]
    modes = [{"once": False, "seconds": 0}, {"once": True, "seconds": 0}, {"once": False, "seconds": 8}]
    total = same = files = 0
    per = {k: [0, 0] for k in range(4)}
    stat = {"lost": 0, "bad": 0, "reboot": 0}
    for case in range(120):
        kind = case % 4
        chunks, info = make_stream(rng, kind)
        for k in stat:
            stat[k] += info[k]
        mode = modes[case // 4 % 3]
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            fa = run_one(orig, chunks, a, mode)
            fb = run_one(graf, chunks, b, mode)
            ok = fa == fb and all(filecmp.cmp(os.path.join(a, f), os.path.join(b, f), shallow=False) for f in fa)
            total += 1; same += ok; files += len(fa)
            per[kind][0] += ok; per[kind][1] += 1
    print("【G2 接收與存檔】原版 run() 與 GRAFCET 版逐位元組比對")
    for k in range(4):
        print(f"  {names[k]}：{per[k][0]}/{per[k][1]} 個情境完全相同")
    print(f"  合計 {same}/{total} 個情境、產生 {files} 個檔案（.wav／.csv），內容完全相同")
    print(f"  測試中共漏包 {stat['lost']} 包、損壞 {stat['bad']} 包、ESP32 重開機 {stat['reboot']} 次")
    print("  三種模式（一直錄、--once、--seconds 8）各 40 個情境")
    sys.exit(0 if same == total else 1)


if __name__ == "__main__":
    main()
