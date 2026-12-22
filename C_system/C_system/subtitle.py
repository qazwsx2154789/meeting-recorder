"""TJCTM24028（ILI9341，320×240）即時字幕與待辦畫面。

- 樹莓派上：用 luma.lcd 直接推到螢幕（pip install luma.lcd）。
- 開發機上：沒有螢幕時自動改存 PNG，方便預覽。
- 只在「有新句子」或狀態列改變時才重畫，避免跟語音轉文字、LLM 搶 CPU。
"""
import re

from PIL import Image, ImageDraw, ImageFont

TOKEN = re.compile(r"[A-Za-z0-9.%°]+|.", re.S)   # 英數字串當成一個單位
NO_LINE_START = set("，。、；：？！）」』〕】,.;:?!)%")

W, H = 320, 240
FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"  # apt install fonts-noto-cjk
FONT_INDEX = 3            # 3 = Noto Sans CJK TC（繁體字形）
FONT_SIZE = 16
LINE_H = 18
BAR_H = 18                # 上方狀態列
PAD = 4

BG = (0, 0, 0)
FG = (235, 235, 235)
DIM = (130, 130, 130)
OVERLAP = (255, 196, 0)
BAR_BG = (40, 40, 40)
LOW_CONF = 0.6            # 低於這個信心值，名字後面加「?」


# TJCTM24028-SPI 第一次點亮常見問題的開關：
ROTATE = 0          # 畫面轉 90° 或上下顛倒 → 改 0／1／2／3
SWAP_RB = False     # 紅藍顛倒（人名顏色不對）→ 改 True
SPI_HZ = 32_000_000 # 畫面花掉、雜訊 → 降到 16_000_000 或 8_000_000（杜邦線長時常見）


def open_device(rotate=None):
    """TJCTM24028-SPI（ILI9341）。接線同說明文件：
    CS=GPIO8(CE0)、DC=GPIO24、RESET=GPIO25、MOSI=GPIO10、SCK=GPIO11、背光接 3.3V。
    觸控 XPT2046 的 T_CS 接 GPIO7(CE1)，跟螢幕共用 SPI0，不會互相干擾。
    失敗就回傳 None（改存 PNG）。"""
    try:
        from luma.core.interface.serial import spi
        from luma.lcd.device import ili9341

        serial = spi(port=0, device=0, gpio_DC=24, gpio_RST=25, bus_speed_hz=SPI_HZ)
        return ili9341(serial, width=W, height=H, rotate=ROTATE if rotate is None else rotate)
    except Exception as e:
        print(f"[subtitle] 找不到螢幕，改存 PNG：{e}")
        return None


class SubtitleScreen:
    def __init__(self, participants, device=None, png_path="screen.png"):
        self.font = ImageFont.truetype(FONT_PATH, FONT_SIZE, index=FONT_INDEX)
        self.small = ImageFont.truetype(FONT_PATH, 12, index=FONT_INDEX)
        self.people = {p["person_id"]: p for p in participants}
        self.device = device
        self.png_path = png_path
        self.lines = []          # [(段落 [(文字, 顏色), ...])]，每個元素是一行
        self.status = {"clock": "00:00", "pending": 0, "cpu_temp": None}
        self.max_lines = (H - BAR_H - PAD) // LINE_H

    # ---------- 排版 ----------
    def _name_and_color(self, pid):
        p = self.people.get(pid)
        if p is None:
            return pid or "？", DIM
        name = p.get("name") or p["person_id"]  # 去識別化後沒有 name，就顯示代號
        color = tuple(int(p["color"][i:i + 2], 16) for i in (1, 3, 5))
        return name, color

    def _wrap(self, runs):
        """把 [(文字, 顏色)] 依像素寬度斷行，回傳多行。

        - 中文逐字斷行；英文單字與數字（如 baseline、30%）不拆開。
        - 句號、逗號等標點不放在行首，允許稍微超出右邊界（避頭點）。
        """
        max_w = W - 2 * PAD
        lines, cur, cur_w = [], [], 0
        for text, color in runs:
            buf = ""
            for ch in TOKEN.findall(text):
                w = self.font.getlength(ch)
                if cur_w + w > max_w and not (ch in NO_LINE_START and cur_w + w <= W):
                    if buf:
                        cur.append((buf, color))
                    lines.append(cur)
                    cur, cur_w, buf = [], 0, ""
                buf += ch
                cur_w += w
            if buf:
                cur.append((buf, color))
        if cur:
            lines.append(cur)
        return lines

    def add_segment(self, seg):
        if seg.get("overlap"):
            names = "／".join(self._name_and_color(p)[0] for p in seg.get("overlap_speakers", []))
            runs = [("〔重疊發言〕", OVERLAP), (f"{names}：", OVERLAP), (seg["text"], FG)]
        else:
            name, color = self._name_and_color(seg["speaker_id"])
            conf = seg.get("speaker_confidence")
            if conf is not None and conf < LOW_CONF:
                name += "?"
            runs = [(f"{name}：", color), (seg["text"], FG)]
        self.lines.extend(self._wrap(runs))
        self.lines = self.lines[-self.max_lines:]  # 舊的往上捲出畫面
        self.draw()

    def set_status(self, **kw):
        if any(self.status.get(k) != v for k, v in kw.items()):
            self.status.update(kw)
            self.draw()

    # ---------- 繪圖 ----------
    def _status_bar(self, d):
        d.rectangle([0, 0, W, BAR_H - 1], fill=BAR_BG)
        s = self.status
        left = f"● 錄音中 {s['clock']}"
        right = []
        if s["pending"]:
            right.append(f"待上傳 {s['pending']}")
        if s["cpu_temp"] is not None:
            right.append(f"{s['cpu_temp']:.0f}°C")
        d.text((PAD, 2), left, font=self.small, fill=(255, 90, 90))
        r = "  ".join(right)
        d.text((W - PAD - self.small.getlength(r), 2), r, font=self.small, fill=DIM)

    def draw(self):
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        self._status_bar(d)
        # 由下往上排：最新的一行貼齊底部
        y = H - PAD - LINE_H * len(self.lines)
        for line in self.lines:
            x = PAD
            for text, color in line:
                d.text((x, y), text, font=self.font, fill=color)
                x += self.font.getlength(text)
            y += LINE_H
        self._show(img)
        return img

    def draw_todos(self, todos, title="上次會議未完成的待辦"):
        """開場畫面：列出上次未完成的待辦。"""
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, W, BAR_H + 6], fill=BAR_BG)
        d.text((PAD, 3), title, font=self.font, fill=FG)
        y = BAR_H + 12
        if not todos:
            d.text((PAD, y), "（沒有未完成的待辦）", font=self.font, fill=DIM)
        for t in todos:
            name, color = self._name_and_color(t.get("owner_id"))
            due = f"（{t['due'][5:]}）" if t.get("due") else ""
            for i, line in enumerate(self._wrap([(f"{name}：", color), (t["task"] + due, FG)])):
                x = PAD
                for text, c in line:
                    d.text((x, y), text, font=self.font, fill=c)
                    x += self.font.getlength(text)
                y += LINE_H
            y += 4
        self._show(img)
        return img

    def _show(self, img):
        if self.device is not None:
            if SWAP_RB:
                r, g, b = img.split()
                img = Image.merge("RGB", (b, g, r))
            self.device.display(img)
        else:
            img.save(self.png_path)
