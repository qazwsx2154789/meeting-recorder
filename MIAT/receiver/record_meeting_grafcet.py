#!/usr/bin/env python3
"""會議錄音接收程式（GRAFCET 高階合成版，樹莓派用）

控制器由 GRAFCET 模型 G2（A22 接收與檢查封包、A23 補靜音與存檔）合成，
步 n → 旗標 X[n]，轉移 → grafcet() 裡的 if，動作 → action() 裡的 if。
資料路徑（Datapath）直接沿用原版 record_meeting.py 的 Parser（切封包、驗檢查碼）
與 Meeting（寫 .part、補靜音、改名），用法與原版相同：

  python3 record_meeting_grafcet.py                      存到 ~/meetings，按 Ctrl+C 離開
  python3 record_meeting_grafcet.py --out 資料夾 --once   錄完一場就結束
  python3 record_meeting_grafcet.py --seconds 10          不用按鍵，直接錄 10 秒（測試用）
"""
import argparse
import os
import sys
import time

import serial

try:
    from record_meeting import BAUD, Meeting, Parser, find_port
except ImportError:   # 在 repo 裡執行時，原版程式在 A_esp32/receiver
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "A_esp32", "receiver"))
    from record_meeting import BAUD, Meeting, Parser, find_port

STEPS = (20, 21, 22, 23, 24, 25, 26, 27)


class ReceiverG2:
    """G2：步 20–27
    20 等待封包（初始步）  21 取出一包       22 判斷（選擇分支）
    23 開新的一場          24 補靜音並寫入   25 存檔改名
    26 ESP32 重開機：先存檔  27 結束（--once、--seconds）
    """

    def __init__(self, ser, args):
        self.ser, self.args = ser, args
        self.X = {n: 0 for n in STEPS}
        self.X[20] = 1                      # 初始步：等待封包
        self.parser, self.meeting = Parser(), None
        self.queue, self.pkt = [], None
        self.last = time.monotonic()
        # 轉移條件用到的變數
        self.restart = self.rec = False

    # ---------------- 轉移（Controller） ----------------
    def grafcet(self):
        X, m = self.X, self.meeting
        end = self.args.once or self.args.seconds
        if X[20] and self.queue:                                   # 有完整封包
            X[20], X[21] = 0, 1
        elif X[21]:
            X[21], X[22] = 0, 1
        elif X[22] and self.restart:                               # 流水號變小：ESP32 重開機
            X[22], X[26] = 0, 1
        elif X[22] and self.rec and m is None:                     # 開始錄音
            X[22], X[23] = 0, 1
        elif X[22] and self.rec and m is not None:                 # 錄音中
            X[22], X[24] = 0, 1
        elif X[22] and not self.rec and m is not None:             # 結束錄音
            X[22], X[25] = 0, 1
        elif X[22] and not self.rec and m is None:                 # 沒在錄音
            X[22], X[20] = 0, 1
        elif X[23]:
            X[23], X[24] = 0, 1
        elif X[24]:
            X[24], X[20] = 0, 1
        elif X[25] and end:
            X[25], X[27] = 0, 1
        elif X[25] and not end:
            X[25], X[20] = 0, 1
        elif X[26] and end:
            X[26], X[27] = 0, 1
        elif X[26] and not end:                                    # 用同一包重新判斷（這時已沒有檔案）
            X[26], X[22] = 0, 1

    # ---------------- 動作（呼叫 Datapath） ----------------
    def action(self):
        X = self.X
        if X[20] and not self.queue:                               # 讀序列埠、切出封包
            data = self.ser.read(self.ser.in_waiting or 1)
            self.queue.extend(self.parser.feed(data))
            if self.queue:
                self.last = time.monotonic()
            elif time.monotonic() - self.last > 5:
                print("5 秒沒收到資料，請檢查 USB 線和板子上的程式", flush=True)
                self.last = time.monotonic()
        if X[21]:                                                  # 取出一包、算轉移條件
            self.pkt = seq, angle, voice, rec, audio = self.queue.pop(0)
            if self.args.seconds:
                rec = self.meeting is None or self.meeting.blocks < self.args.seconds * 10
            self.rec = rec
            self.restart = self.meeting is not None and seq < self.meeting.next_seq
        if X[23]:                                                  # 開新的一場（.part）
            self.meeting = Meeting(self.args.out, self.pkt[0])
            print("開始錄音", flush=True)
        if X[24]:                                                  # 補漏掉的靜音、寫入這一包
            seq, angle, voice, _, audio = self.pkt
            self.meeting.add(seq, angle, voice, audio)
        if X[25]:                                                  # 存檔、改成正式檔名
            self.meeting.close()
            self.meeting = None
        if X[26]:
            print("ESP32 重新開機了，先把目前的錄音存起來")
            self.meeting.close()
            self.meeting = None
            self.restart = False

    def scan(self):
        self.grafcet()
        self.action()


def run(args):
    port = args.port or find_port()
    if not port:
        sys.exit("找不到 ESP32，請檢查 USB 線有沒有插好（插板子的 UART 孔）")
    g2 = None
    try:
        with serial.Serial(port, BAUD, timeout=0.2) as ser:
            ser.reset_input_buffer()
            print(f"已連上 {port}" + ("" if args.seconds else "，按一下按鍵開始錄音"), flush=True)
            g2 = ReceiverG2(ser, args)
            while not g2.X[27]:                                    # 步 27：結束
                g2.scan()
    except KeyboardInterrupt:
        print("\n結束")
    except serial.SerialException as e:
        print(f"USB 連線中斷：{e}")
    finally:
        if g2 and g2.meeting:
            g2.meeting.close()
        if g2 and g2.parser.bad:
            print(f"有 {g2.parser.bad} 包資料損壞")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="會議錄音接收程式（GRAFCET 版）")
    ap.add_argument("--port", help="序列埠，例如 /dev/ttyUSB0；不填會自動找")
    ap.add_argument("--out", default=os.path.expanduser("~/meetings"), help="存檔資料夾")
    ap.add_argument("--once", action="store_true", help="錄完一場就結束")
    ap.add_argument("--seconds", type=int, default=0, help="不用按鍵，直接錄幾秒（測試用）")
    run(ap.parse_args())
