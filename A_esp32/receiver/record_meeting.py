#!/usr/bin/env python3
"""會議錄音接收程式（樹莓派用）

接收 ESP32（step6_final）從 USB 送來的資料。按一下板子上的按鍵開始錄，
再按一下結束，每場會議存成兩個檔，兩個檔的第 0 秒是同一刻：

  meeting_日期_時間.wav   16 kHz、單聲道、16 位元
  meeting_日期_時間.csv   time_sec,angle_deg，每 0.1 秒一行

用法：
  python3 record_meeting.py                      存到 ~/meetings，按 Ctrl+C 離開
  python3 record_meeting.py --out 資料夾 --once   錄完一場就結束
  python3 record_meeting.py --seconds 10          不用按鍵，直接錄 10 秒（測試用）
"""
import argparse
import os
import struct
import sys
import time
import wave
from datetime import datetime

import serial
from serial.tools import list_ports

BAUD = 921600
RATE = 16000
SAMPLES = 1600  # 每包 0.1 秒
MAGIC = b"\xa5\x5aMR"
HEADER = struct.Struct("<4sIHBB")  # 開頭、流水號、角度、旗標、麥克風
PACKET = HEADER.size + SAMPLES * 2 + 2
NAMES = {30: "小明", 150: "小華", 270: "阿傑"}


def checksum(data):
    s = 0
    for b in data:
        s = (((s << 1) | (s >> 15)) & 0xFFFF) ^ b
    return s


class Parser:
    """把收到的位元組切成封包：(流水號, 角度, 有人說話, 錄音中, 聲音)"""

    def __init__(self):
        self.buf = bytearray()
        self.bad = 0

    def feed(self, data):
        self.buf += data
        while True:
            i = self.buf.find(MAGIC)
            if i < 0:
                del self.buf[:-3]  # 開頭可能剛好被切成兩半
                return
            del self.buf[:i]
            if len(self.buf) < PACKET:
                return
            pkt = bytes(self.buf[:PACKET])
            if checksum(pkt[:-2]) != int.from_bytes(pkt[-2:], "little"):
                self.bad += 1
                del self.buf[:1]
                continue
            del self.buf[:PACKET]
            _, seq, angle, flags, _mic = HEADER.unpack_from(pkt)
            yield seq, angle, bool(flags & 1), bool(flags & 2), pkt[HEADER.size:-2]


class Meeting:
    """一場會議。錄音中檔名帶 .part，完整存好才改成正式檔名"""

    def __init__(self, folder, seq):
        os.makedirs(folder, exist_ok=True)
        self.base = os.path.join(folder, datetime.now().strftime("meeting_%Y%m%d_%H%M%S"))
        self.wav = wave.open(self.base + ".wav.part", "wb")
        self.wav.setnchannels(1)
        self.wav.setsampwidth(2)
        self.wav.setframerate(RATE)
        self.csv = open(self.base + ".csv.part", "w", encoding="utf-8", newline="\n")
        self.csv.write("time_sec,angle_deg\n")
        self.next_seq = seq
        self.blocks = 0
        self.lost = 0
        self.speaker = None

    def _write(self, angle, audio):
        self.wav.writeframes(audio)
        self.csv.write(f"{self.blocks / 10:.1f},{angle}\n")
        self.blocks += 1

    def add(self, seq, angle, voice, audio):
        while self.next_seq < seq:  # 漏掉的補靜音，時間才不會跑掉
            self._write(angle, bytes(SAMPLES * 2))
            self.next_seq += 1
            self.lost += 1
        self._write(angle, audio)
        self.next_seq += 1
        if voice and angle != self.speaker:
            self.speaker = angle
            print(f"  {(self.blocks - 1) / 10:6.1f}s  {NAMES.get(angle, angle)}", flush=True)

    def close(self):
        self.wav.close()
        self.csv.close()
        os.replace(self.base + ".wav.part", self.base + ".wav")
        os.replace(self.base + ".csv.part", self.base + ".csv")
        print(f"存好了：{self.blocks / 10:.1f} 秒，漏掉 {self.lost} 包")
        print(f"  {self.base}.wav\n  {self.base}.csv", flush=True)


def find_port():
    for p in list_ports.comports():
        if p.vid == 0x10C4:  # 板子上的 CP210x
            return p.device
    return None


def run(args):
    port = args.port or find_port()
    if not port:
        sys.exit("找不到 ESP32，請檢查 USB 線有沒有插好（插板子的 UART 孔）")
    parser, meeting = Parser(), None
    try:
        with serial.Serial(port, BAUD, timeout=0.2) as ser:
            ser.reset_input_buffer()
            print(f"已連上 {port}" + ("" if args.seconds else "，按一下按鍵開始錄音"), flush=True)
            last = time.monotonic()
            while True:
                for seq, angle, voice, recording, audio in parser.feed(ser.read(ser.in_waiting or 1)):
                    last = time.monotonic()
                    if args.seconds:
                        recording = meeting is None or meeting.blocks < args.seconds * 10
                    if meeting and seq < meeting.next_seq:
                        print("ESP32 重新開機了，先把目前的錄音存起來")
                        meeting.close()
                        meeting = None
                        if args.once or args.seconds:
                            return
                    if recording:
                        if meeting is None:
                            meeting = Meeting(args.out, seq)
                            print("開始錄音", flush=True)
                        meeting.add(seq, angle, voice, audio)
                    elif meeting:
                        meeting.close()
                        meeting = None
                        if args.once or args.seconds:
                            return
                if time.monotonic() - last > 5:
                    print("5 秒沒收到資料，請檢查 USB 線和板子上的程式", flush=True)
                    last = time.monotonic()
    except KeyboardInterrupt:
        print("\n結束")
    except serial.SerialException as e:
        print(f"USB 連線中斷：{e}")
    finally:
        if meeting:
            meeting.close()
        if parser.bad:
            print(f"有 {parser.bad} 包資料損壞")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="會議錄音接收程式")
    ap.add_argument("--port", help="序列埠，例如 /dev/ttyUSB0；不填會自動找")
    ap.add_argument("--out", default=os.path.expanduser("~/meetings"), help="存檔資料夾")
    ap.add_argument("--once", action="store_true", help="錄完一場就結束")
    ap.add_argument("--seconds", type=int, default=0, help="不用按鍵，直接錄幾秒（測試用）")
    run(ap.parse_args())
