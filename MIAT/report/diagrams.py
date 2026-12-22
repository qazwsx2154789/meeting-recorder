"""產生報告裡的 IDEF0 與 GRAFCET 圖（SVG）。符號依課程範本：
IDEF0：平行四邊形方塊（動詞命名、左下角編號），左進 Input、上進 Control、右出 Output、下進 Mechanism。
GRAFCET：方形為步、雙框為初始步、短粗橫線為轉移（旁註條件）、右側矩形為動作、
兩側有直條的矩形為巨集步（Sub-GRAFCET）、雙橫線為並行分支／匯合、單橫線為選擇分支。
"""
import os

FONT = "'Microsoft JhengHei','微軟正黑體',sans-serif"
INK = "#222"
BLUE = "#2e5c8a"
GRAY = "#555"


def tw(s, fs):
    """估算文字寬度"""
    return sum(fs if ord(c) > 0x2E80 else fs * 0.56 for c in s)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class SVG:
    def __init__(self, w, h):
        self.W, self.H, self.e = w, h, []

    def add(self, s):
        self.e.append(s)

    def line(self, x1, y1, x2, y2, w=1.2, color=INK, dash=None, arrow=False):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = ' marker-end="url(#ah)"' if arrow else ""
        self.add(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{w}"{d}{m}/>')

    def path(self, pts, w=1.2, color=INK, arrow=False, dash=None):
        p = " ".join(f"{x},{y}" for x, y in pts)
        m = ' marker-end="url(#ah)"' if arrow else ""
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="{w}"{m}{d}/>')

    def rect(self, x, y, w, h, fill="#fff", stroke=INK, sw=1.2):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def poly(self, pts, fill="#fff", stroke=INK, sw=1.2, dash=None):
        p = " ".join(f"{x},{y}" for x, y in pts)
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<polygon points="{p}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def text(self, x, y, t, fs=11, anchor="middle", color=INK, bold=False, vc=True, lh=1.32):
        """多行文字；vc=True 時 y 是整段的垂直中心"""
        lines = t.split("\n")
        y0 = y - (len(lines) - 1) * fs * lh / 2 if vc else y
        wgt = ' font-weight="bold"' if bold else ""
        for i, s in enumerate(lines):
            self.add(f'<text x="{x}" y="{y0 + i * fs * lh + fs * 0.36:.1f}" font-size="{fs}" text-anchor="{anchor}" '
                     f'fill="{color}"{wgt}>{esc(s)}</text>')

    def up(self, x, y):
        """垂直線上的向上箭頭"""
        self.poly([(x, y - 5), (x - 4, y + 4), (x + 4, y + 4)], fill=INK, sw=0.5)

    def svg(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.W} {self.H}" '
                f'font-family="{FONT}" style="width:100%;height:auto">'
                '<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
                'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#222"/></marker></defs>'
                + "".join(self.e) + "</svg>")


# ======================= GRAFCET =======================
S = 30          # 步的邊長


class Grafcet(SVG):
    def step(self, x, y, n, init=False):
        h = S / 2
        if init:
            self.rect(x - h - 3, y - h - 3, S + 6, S + 6)
        self.rect(x - h, y - h, S, S)
        self.text(x, y, str(n), fs=12)

    def act(self, x, y, t, macro=False, w=None, gap=16):
        lines = t.split("\n")
        bw = w or max(tw(s, 10.5) for s in lines) + 22
        bh = len(lines) * 14 + 12
        bx = x + S / 2 + gap
        self.line(x + S / 2, y, bx, y)
        self.rect(bx, y - bh / 2, bw, bh)
        if macro:
            self.line(bx + 5, y - bh / 2, bx + 5, y + bh / 2)
            self.line(bx + bw - 5, y - bh / 2, bx + bw - 5, y + bh / 2)
        self.text(bx + bw / 2, y, t, fs=10.5)
        return bx + bw

    def tr(self, x, y, label, left=False):
        self.line(x - 11, y, x + 11, y, w=3.2)
        if left:
            self.text(x - 16, y, label, fs=10.5, anchor="end", color=BLUE)
        else:
            self.text(x + 16, y, label, fs=10.5, anchor="start", color=BLUE)

    def v(self, x, y1, y2):
        self.line(x, y1, x, y2)

    def h(self, x1, x2, y):
        self.line(x1, y, x2, y)

    def or_line(self, y, x1, x2):
        self.line(x1, y, x2, y, w=1.2)

    def and_line(self, y, x1, x2):
        self.line(x1, y, x2, y, w=1.2)
        self.line(x1, y + 4, x2, y + 4, w=1.2)


def g0():
    g = Grafcet(720, 400)
    cx = 360
    g.step(cx, 40, 0, init=True)
    g.act(cx, 40, "待機：系統未上電／程式未啟動")
    g.v(cx, 55, 78)
    g.tr(cx, 78, "上電、執行 start_demo.sh（tmux 開啟各程式）")
    g.v(cx, 78, 100)
    g.and_line(100, 60, 660)
    xs = [95, 265, 435, 605]
    names = [("1", "A1＋A21 ESP32 收音控制\n（G1、G13、G14）"),
             ("2", "A22＋A23 接收與存檔\n（G2）"),
             ("3", "A3＋A4 辨識與會議紀錄\n（G3、G4）"),
             ("4", "A5 顯示與網頁\n（G5）")]
    for x, (n, t) in zip(xs, names):
        g.v(x, 104, 135)
        g.step(x, 150, n)
        bh = 40
        g.v(x, 165, 200)
        g.rect(x - 72, 200, 144, bh)
        g.line(x - 67, 200, x - 67, 200 + bh)
        g.line(x + 67, 200, x + 67, 200 + bh)
        g.text(x, 220, t, fs=10.5)
        g.v(x, 240, 280)
    # 巨集步的說明：步 1–4 本身就是巨集步，下方方框是展開的子圖
    g.and_line(280, 60, 660)
    g.v(cx, 284, 310)
    g.tr(cx, 310, "關機（tmux kill-session 或斷電）")
    g.v(cx, 310, 335)
    g.path([(cx, 335), (cx, 345), (30, 345), (30, 20), (cx, 20), (cx, 22)])
    g.up(30, 180)
    g.text(cx, 375, "四個巨集步同時啟動、各自演化；彼此只透過事件（UART 封包、資料夾裡新出現的檔案）溝通", fs=10.5, color=GRAY)
    return g.svg()


def g1():
    g = Grafcet(760, 760)
    cx = 380
    g.step(cx, 40, 10, init=True)
    g.act(cx, 40, "初始化：UART 921600 baud、燈環 RMT\n建立按鍵工作（G14）、I2S0 主／I2S1 從")
    g.v(cx, 58, 78); g.tr(cx, 78, "init_ok"); g.v(cx, 78, 125)
    g.h(20, cx, 108)                                   # 回到步 11 的匯合線
    g.step(cx, 140, 11)
    g.act(cx, 140, "A11 讀取區塊：I2S0、I2S1\n各讀 1600 筆（0.1 秒）")
    g.v(cx, 155, 178); g.tr(cx, 178, "read_done"); g.v(cx, 178, 200)
    g.step(cx, 215, 12)
    g.act(cx, 215, "A12 算三支麥克風的音量 lv[m]\n轉成 16 位元聲音、blocks ← blocks + 1")
    g.v(cx, 230, 250)
    g.or_line(250, 80, cx)
    # 分支 a：剛上電，丟掉
    g.v(80, 250, 272); g.tr(80, 272, "blocks ≤ 5")
    g.path([(80, 272), (80, 292), (55, 292), (55, 108)])
    g.up(55, 200)
    # 分支 b：量背景音
    g.v(170, 250, 272); g.tr(170, 272, "5 < blocks ≤ 15"); g.v(170, 272, 300)
    g.step(170, 315, 13)
    g.act(170, 315, "累加背景音\nquiet ← quiet + lv / 10", gap=12)
    g.v(170, 330, 352); g.tr(170, 352, "=1")
    g.path([(170, 352), (170, 372), (38, 372), (38, 108)])
    g.up(38, 300)
    # 分支 c：正式判斷
    g.v(cx, 250, 400); g.tr(cx, 400, "blocks > 15")
    g.v(cx, 400, 420)
    g.step(cx, 435, 14)
    g.act(cx, 435, "A12 更新背景音 quiet、找最大聲 loud\nvoice ← lv[loud] > 3.0 × quiet[loud]")
    g.v(cx, 450, 470); g.tr(cx, 470, "=1"); g.v(cx, 470, 490)
    g.step(cx, 505, 15)
    g.act(cx, 505, "A13 發言者判斷\n（展開為 G13：步 130–134）", macro=True)
    g.v(cx, 520, 540)
    g.or_line(540, 250, cx)
    g.v(cx, 540, 560); g.tr(cx, 560, "X134 · blocks > 16"); g.v(cx, 560, 580)
    g.step(cx, 595, 16)
    g.act(cx, 595, "A21 送出上一塊的封包\n（座位 who、有人說話 lastVoice）")
    g.v(cx, 610, 630); g.tr(cx, 630, "=1"); g.v(cx, 630, 655)
    g.v(250, 540, 560); g.tr(250, 560, "X134 · blocks = 16", left=True)
    g.path([(250, 560), (250, 645), (cx, 645)])
    g.step(cx, 670, 17)
    g.act(cx, 670, "A14 更新燈環（who、voice）\nlastVoice ← voice")
    g.v(cx, 685, 705); g.tr(cx, 705, "=1")
    g.path([(cx, 705), (cx, 728), (20, 728), (20, 108)])
    g.up(20, 600)
    return g.svg()


def g13():
    g = Grafcet(720, 470)
    cx = 250
    g.step(cx, 40, 130, init=False)
    g.act(cx, 40, "sw ← voice ∧ loud ≠ who ∧ lv[loud] > 1.3 × lv[who]\n（有人說話、不是目前的人、而且夠大聲）")
    g.v(cx, 55, 80)
    g.or_line(80, 110, cx)
    g.v(110, 80, 100); g.tr(110, 100, "¬sw", left=True); g.v(110, 100, 120)
    g.step(110, 135, 131)
    g.act(110, 135, "count ← 0", gap=12)
    g.v(110, 150, 170); g.tr(110, 170, "=1", left=True)
    g.v(110, 170, 380)
    g.v(cx, 80, 100); g.tr(cx, 100, "sw"); g.v(cx, 100, 200)
    g.step(cx, 215, 132)
    g.act(cx, 215, "count ← (loud = candidate) ? count + 1 : 1\ncandidate ← loud")
    g.v(cx, 230, 250)
    g.or_line(250, cx, 390)
    g.v(cx, 250, 270); g.tr(cx, 270, "count ≥ 2", left=True); g.v(cx, 270, 290)
    g.step(cx, 305, 133)
    g.act(cx, 305, "換人：who ← loud、count ← 0")
    g.v(cx, 320, 345); g.tr(cx, 345, "=1", left=True); g.v(cx, 345, 380)
    g.v(390, 250, 270); g.tr(390, 270, "count < 2"); g.v(390, 270, 380)
    g.or_line(380, 110, 390)
    g.v(cx, 380, 405)
    g.step(cx, 420, 134)
    g.act(cx, 420, "判斷完成（主圖的 X134 成立）")
    return g.svg()


def g14():
    g = Grafcet(620, 290)
    cx = 230
    g.step(cx, 45, 140, init=True)
    g.act(cx, 45, "放開：每 10 ms 讀按鍵 v\nsame ← (v = last) ? same + 1 : 0")
    g.v(cx, 63, 90); g.tr(cx, 90, "same ≥ 3 · v = 0（穩定按下）"); g.v(cx, 90, 115)
    g.step(cx, 130, 141)
    g.act(cx, 130, "切換錄音：recording ← ¬recording")
    g.v(cx, 145, 165); g.tr(cx, 165, "=1"); g.v(cx, 165, 190)
    g.step(cx, 205, 142)
    g.act(cx, 205, "按住：每 10 ms 讀按鍵 v\nsame ← (v = last) ? same + 1 : 0")
    g.v(cx, 220, 245); g.tr(cx, 245, "same ≥ 3 · v = 1（穩定放開）", left=True)
    g.path([(cx, 245), (cx, 268), (120, 268), (120, 12), (cx, 12), (cx, 24)])
    g.up(120, 150)
    return g.svg()


def jump(g, x, y, n, label=None):
    """跳到步 n：往下的箭頭加上目標步號"""
    g.line(x, y, x, y + 22, arrow=True)
    g.text(x, y + 34, label or f"步 {n}", fs=10.5, color=BLUE)


def g2():
    g = Grafcet(940, 640)
    cx = 440
    g.step(cx, 40, 20, init=True)
    g.act(cx, 40, "讀序列埠、切出封包（找 A5 5A 'M' 'R'）\n檢查碼不對就丟掉；5 秒沒資料就提醒")
    g.v(cx, 58, 78); g.tr(cx, 78, "有完整的封包"); g.v(cx, 78, 100)
    g.step(cx, 115, 21)
    g.act(cx, 115, "取出一包（seq、座位、flags、聲音）\nrec ← 錄音中；restart ← 有檔案 ∧ seq < next_seq")
    g.v(cx, 130, 150); g.tr(cx, 150, "=1"); g.v(cx, 150, 175)
    g.h(20, cx, 165)                                   # 步 26 回來的線
    g.step(cx, 190, 22)
    g.act(cx, 190, "判斷（選擇分支，沒有動作）")
    g.v(cx, 205, 230)
    g.or_line(230, 80, 860)
    # restart
    g.v(80, 230, 252); g.tr(80, 252, "restart"); g.v(80, 252, 290)
    g.step(80, 305, 26)
    g.act(80, 305, "ESP32 重開機：\n先關檔、改正式檔名", gap=10)
    g.v(80, 320, 345)
    g.or_line(345, 50, 110)
    g.v(110, 345, 365); g.tr(110, 365, "end"); g.v(110, 365, 560)
    g.v(50, 345, 365); g.tr(50, 365, "¬end", left=True)
    g.path([(50, 365), (50, 385), (20, 385), (20, 165)])
    g.up(20, 280)
    # 開新檔
    g.v(260, 230, 252); g.tr(260, 252, "¬restart · rec\n· 沒有檔案"); g.v(260, 252, 290)
    g.step(260, 305, 23)
    g.act(260, 305, "開新的一場：\n.wav.part、.csv.part", gap=10)
    g.v(260, 320, 345); g.tr(260, 345, "=1")
    g.path([(260, 345), (260, 380), (cx, 380)])
    # 寫入
    g.v(cx, 230, 252); g.tr(cx, 252, "¬restart · rec\n· 有檔案"); g.v(cx, 252, 425)
    g.step(cx, 440, 24)
    g.act(cx, 440, "補漏掉的靜音（seq 跳號）\n寫入聲音、寫一行 time_sec,angle_deg")
    g.v(cx, 455, 478); g.tr(cx, 478, "=1")
    jump(g, cx, 478, 20)
    # 存檔
    g.v(650, 230, 252); g.tr(650, 252, "¬restart · ¬rec\n· 有檔案"); g.v(650, 252, 290)
    g.step(650, 305, 25)
    g.act(650, 305, "關檔、.part → 正式檔名\n（os.replace）", gap=10)
    g.v(650, 320, 345)
    g.or_line(345, 650, 740)
    g.v(650, 345, 365); g.tr(650, 365, "¬end", left=True)
    jump(g, 650, 365, 20)
    g.v(740, 345, 365); g.tr(740, 365, "end"); g.v(740, 365, 560)
    # 沒在錄音
    g.v(860, 230, 252); g.tr(860, 252, "¬restart · ¬rec\n· 沒有檔案", left=True)
    jump(g, 860, 252, 20)
    # 結束
    g.or_line(560, 110, 740)
    g.v(cx, 560, 580)
    g.step(cx, 595, 27)
    g.act(cx, 595, "結束")
    g.text(470, 628, "end ＝ 執行時帶 --once 或 --seconds（錄完一場就結束）", fs=10, color=GRAY, anchor="start")
    return g.svg()


def g3():
    g = Grafcet(760, 560)
    cx = 300
    g.step(cx, 40, 30, init=True)
    g.act(cx, 40, "每 5 秒找新的錄音（pending）")
    g.v(cx, 58, 80); g.tr(cx, 80, "有新的 .wav＋.csv（還沒有 .json、_error.txt）"); g.v(cx, 80, 125)
    g.h(30, cx, 110)
    g.step(cx, 140, 31)
    g.act(cx, 140, "A31 音訊送進 silero VAD\n（靜音 0.3 秒切段、最長 8 秒）")
    g.v(cx, 155, 180)
    g.or_line(180, cx, 700)
    g.v(cx, 180, 200); g.tr(cx, 200, "取得一段語音", left=True); g.v(cx, 200, 220)
    g.step(cx, 235, 32)
    g.act(cx, 235, "A32 依 .csv 每 0.5 秒多數決標註說話者\n短於 0.6 秒的片段併回前一段")
    g.v(cx, 250, 270); g.tr(cx, 270, "=1"); g.v(cx, 270, 290)
    g.step(cx, 305, 33)
    g.act(cx, 305, "A33 每個片段：SenseVoice 辨識\nOpenCC 轉繁體，記一行逐字稿")
    g.v(cx, 320, 340); g.tr(cx, 340, "=1", left=True)
    g.path([(cx, 340), (cx, 358), (60, 358), (60, 125), (cx, 125)])
    g.up(60, 250)
    g.v(700, 180, 200); g.tr(700, 200, "音檔已全部處理", left=True); g.v(700, 200, 390); g.path([(700, 390), (cx, 390), (cx, 400)])
    g.step(cx, 415, 34)
    g.act(cx, 415, "修正常錯字（剪脂 → 剪枝…）\n寫 _labeled.txt（.part → 改名）")
    g.v(cx, 430, 450); g.tr(cx, 450, "=1"); g.v(cx, 450, 470)
    g.step(cx, 485, 35)
    g.act(cx, 485, "A4 產生會議紀錄\n（展開為 G4：步 40–44）", macro=True)
    g.v(cx, 500, 520); g.tr(cx, 520, "X43 ∨ X44", left=True)
    g.path([(cx, 520), (cx, 540), (30, 540), (30, 110)])
    g.up(30, 330)
    return g.svg()


def g4():
    g = Grafcet(900, 440)
    cx = 260
    g.step(cx, 40, 40)
    g.act(cx, 40, "每 2 秒問 llama-server 的 /health")
    g.v(cx, 55, 80)
    g.or_line(80, cx, 820)
    g.v(cx, 80, 100); g.tr(cx, 100, "status = ok", left=True); g.v(cx, 100, 120)
    g.v(820, 80, 100); g.tr(820, 100, "等了 360 秒還沒好", left=True); g.v(820, 100, 300)
    g.step(cx, 135, 41)
    g.act(cx, 135, "A4 組 prompt（系統提示＋與會者名單＋逐字稿）\n送 Qwen2.5-7B：JSON Schema、temperature 0、max_tokens 400")
    g.v(cx, 150, 160)
    g.or_line(160, cx, 700)
    g.v(cx, 160, 175); g.tr(cx, 175, "收到回覆", left=True); g.v(cx, 175, 195)
    g.v(700, 160, 175); g.tr(700, 175, "900 秒沒回覆", left=True); g.v(700, 175, 300)
    g.step(cx, 210, 42)
    g.act(cx, 210, "解析回覆的 JSON")
    g.v(cx, 225, 250)
    g.or_line(250, cx, 470)
    g.v(cx, 250, 270); g.tr(cx, 270, "JSON 正確", left=True); g.v(cx, 270, 330)
    g.step(cx, 345, 43)
    g.act(cx, 345, "寫 meeting_xxx.json\n（.part → 改名）", gap=12)
    g.v(470, 250, 270); g.tr(470, 270, "JSON 不完整"); g.v(470, 270, 300)
    g.or_line(300, 470, 820)
    g.v(560, 300, 330)
    g.step(560, 345, 44)
    g.act(560, 345, "寫 meeting_xxx_error.txt\n（之後不再重試這場）", gap=12)
    g.text(20, 410, "步 43、44 是結束步：上層 G3 的轉移條件 X43 ∨ X44 成立後回到步 30 等下一場", fs=10, color=GRAY, anchor="start")
    return g.svg()


def g5():
    g = Grafcet(820, 470)
    cx = 300
    g.step(cx, 40, 50, init=True)
    g.act(cx, 40, "每 2 秒掃描 B 的資料夾\n（略過 .part 與 state.db 記錄過的檔）")
    g.v(cx, 58, 85)
    g.or_line(85, 110, cx)
    g.v(110, 85, 105); g.tr(110, 105, "新的 _labeled.txt", left=False); g.v(110, 105, 135)
    g.step(110, 150, 51)
    g.act(110, 150, "A51 轉內部格式\nLCD 顯示新句子\n（真名、每人一色）", gap=10)
    g.v(110, 168, 190); g.tr(110, 190, "=1", left=True)
    jump(g, 110, 190, 50)
    g.v(cx, 85, 105); g.tr(cx, 105, "新的 .json（整場完成）"); g.v(cx, 105, 135)
    g.step(cx, 150, 52)
    g.act(cx, 150, "讀 .json＋_labeled.txt、轉內部格式\n補顯示還沒顯示過的句子")
    g.v(cx, 165, 185); g.tr(cx, 185, "=1"); g.v(cx, 185, 205)
    g.step(cx, 220, 53)
    g.act(cx, 220, "A52 去識別化：名字換成 P1、P2…（內文也換）\n對照表只存在 pseudonyms.db")
    g.v(cx, 235, 260)
    g.or_line(260, 170, 470)
    g.v(170, 260, 280); g.tr(170, 280, "還有名字沒換掉", left=True); g.v(170, 280, 320)
    g.step(170, 335, 54)
    g.act(170, 335, "印警告\n這場不存", gap=10)
    g.v(170, 350, 372); g.tr(170, 372, "=1", left=True)
    jump(g, 170, 372, 50)
    g.v(470, 260, 280); g.tr(470, 280, "沒有殘留"); g.v(470, 280, 320)
    g.step(470, 335, 55)
    g.act(470, 335, "A52 存到 meetings/*.json（.tmp → 改名）\nA53 網頁重新整理就看得到")
    g.v(470, 350, 372); g.tr(470, 372, "=1")
    jump(g, 470, 372, 50)
    g.text(20, 452, "A53 網頁伺服器（ThreadingHTTPServer）在另一個執行緒與 G5 並行，只讀 meetings/*.json，不改變 G5 的狀態", fs=10, color=GRAY, anchor="start")
    return g.svg()


# ======================= IDEF0 =======================
SK = 12   # 平行四邊形的傾斜量


class Idef0(SVG):
    def box(self, x, y, w, h, title, code, fill="#fff", fs=12):
        self.poly([(x + SK, y), (x + w, y), (x + w - SK, y + h), (x, y + h)], fill=fill, sw=1.3)
        self.text(x + w / 2, y + h / 2 - 3, title, fs=fs, bold=True)
        self.text(x + 8, y + h - 8, code, fs=10, color=BLUE, anchor="start", bold=True)

    def arrow(self, pts):
        self.path(pts, arrow=True)


def a0_context():
    g = Idef0(860, 500)
    x, y, w, h = 290, 175, 300, 120
    g.box(x, y, w, h, "會議發言者記錄器\n記錄會議發言者", "A0", fill="#fdf1e3", fs=14)
    g.text(430, 18, "控制（CONTROL）", fs=10.5, color=GRAY)
    ctrl = ["取樣率 16 kHz\n區塊 0.1 秒", "判斷門檻\n3.0／1.3／連續 2 次", "封包格式\n921600 baud", "JSON Schema\ntemperature 0", "去識別化規則\n（P1、P2…）"]
    for i, t in enumerate(ctrl):
        cx = x + 30 + i * 60
        g.text(cx + (i - 2) * 28, 58, t, fs=10)
        g.arrow([(cx + (i - 2) * 28, 82), (cx + (i - 2) * 28, 125), (cx, 125), (cx, y)])
    g.text(80, 150, "輸入（INPUT）", fs=10.5, color=GRAY, anchor="start")
    ins = ["與會者的聲音", "按鍵（開始／結束）", "與會者名單與座位"]
    for i, t in enumerate(ins):
        yy = y + 25 + i * 35
        g.text(20, yy - 9, t, fs=10.5, anchor="start")
        g.arrow([(15, yy), (x + SK * (1 - (yy - y) / h) + 2, yy)])
    g.text(845, 150, "輸出（OUTPUT）", fs=10.5, color=GRAY, anchor="end")
    outs = ["錄音 .wav＋座位紀錄 .csv", "帶說話者的逐字稿", "會議紀錄（摘要、決議、待辦）", "LCD 字幕、內部網頁", "燈環：誰在說話"]
    for i, t in enumerate(outs):
        yy = y + 15 + i * 23
        x0 = x + w - SK * (yy - y) / h
        g.text(x0 + 12, yy - 8, t, fs=10.5, anchor="start")
        g.arrow([(x0, yy), (845, yy)])
    mech = ["ESP32-S3\nINMP441 × 3", "WS2812 燈環\n按鍵模組", "Raspberry Pi 4\nTJCTM24028 LCD", "SenseVoice\nQwen2.5-7B"]
    for i, t in enumerate(mech):
        cx = x + 45 + i * 70
        bx = cx + (i - 1.5) * 45
        g.text(bx, 410, t, fs=10)
        g.arrow([(bx, 390), (bx, 350), (cx, 350), (cx, y + h)])
    g.text(430, 470, "機制（MECHANISM）", fs=10.5, color=GRAY)
    return g.svg()


def hierarchy():
    g = Idef0(900, 400)
    def b(x, y, t, c, w=128, h=46, fill="#fff"):
        g.box(x, y, w, h, t, c, fill=fill, fs=10.5)
    b(386, 15, "記錄會議發言者", "A0", fill="#fdf1e3")
    xs = [20, 200, 380, 560, 740]
    tl = [("收音與判斷\n發言者", "A1"), ("傳輸與存檔", "A2"), ("辨識語音與\n標註說話者", "A3"), ("產生會議紀錄", "A4"), ("顯示與發布", "A5")]
    fills = ["#e8f1e4", "#e5eef8", "#f3e9f5", "#fff6d9", "#eef0f2"]
    for x, (t, c), f in zip(xs, tl, fills):
        g.line(450, 61, x + 64, 120, dash="4 3", color="#777")
        b(x, 120, t, c, fill=f)
    g.text(890, 38, "第 0 層", fs=10, color=GRAY, anchor="end")
    g.text(890, 110, "第 1 層", fs=10, color=GRAY, anchor="end")
    g.text(890, 205, "第 2 層", fs=10, color=GRAY, anchor="end")
    kids = {0: [("同步收音", "A11"), ("計算音量", "A12"), ("判斷發言者", "A13"), ("按鍵與燈環", "A14")],
            1: [("封裝送出", "A21"), ("接收與檢查", "A22"), ("補靜音與存檔", "A23")],
            2: [("切語音段", "A31"), ("標註說話者", "A32"), ("辨識文字", "A33")],
            4: [("顯示字幕", "A51"), ("去識別化\n與儲存", "A52"), ("內部網頁", "A53")]}
    for k, items in kids.items():
        px = xs[k] + 64
        for i, (t, c) in enumerate(items):
            bx, by = xs[k] + 6 + (i % 2) * 0, 215 + i * 44
            bx = xs[k] + 10
            g.line(px - 50, 166, px - 50, by + 18, color="#777", dash="4 3")
            g.line(px - 50, by + 18, bx + 6, by + 18, color="#777", dash="4 3")
            g.box(bx + 6, by, 112, 36, t, c, fill=fills[k], fs=10)
    g.text(624, 250, "A4 只有一個 LLM 呼叫，\n不再分解（原子模組）", fs=10, color=GRAY)
    return g.svg()


def staircase(g, boxes, links, ctrls, mechs, extra_in=(), extra_out=()):
    """boxes: [(x, y, w, h, 標題, 編號, 底色)]；links: [(i, j, 文字)] 由 i 的輸出接到 j 的輸入"""
    for x, y, w, h, t, c, f in boxes:
        g.box(x, y, w, h, t, c, fill=f, fs=11.5)
    for i, j, t in links:
        x1, y1, w1, h1 = boxes[i][:4]
        x2, y2, w2, h2 = boxes[j][:4]
        sy = y1 + h1 / 2
        sx = x1 + w1 - SK / 2
        tx = x2 + SK / 2 - 2
        ty = y2 + h2 / 2
        mx = sx + 18 if j == i + 1 else sx + 30
        g.arrow([(sx, sy), (mx, sy), (mx, ty), (tx, ty)])
        g.text(mx + 4, sy + 14, t, fs=9.5, color=BLUE, anchor="start")
    for i, t in ctrls:
        x, y, w, h = boxes[i][:4]
        cx = x + w / 2 + 10
        n = t.count("\n") + 1
        g.text(cx, y - 18 - n * 6.5, t, fs=9.5)
        g.arrow([(cx, y - 14), (cx, y)])
    for i, t in mechs:
        x, y, w, h = boxes[i][:4]
        cx = x + w / 2 - 10
        g.arrow([(cx, y + h + 16), (cx, y + h)])
        n = t.count("\n") + 1
        g.text(cx, y + h + 22 + n * 6.5, t, fs=9.5)


def lx(b, yy):
    """平行四邊形在高度 yy 的左邊界"""
    x, y, w, h = b[:4]
    return x + SK * (1 - (yy - y) / h)


def rx(b, yy):
    x, y, w, h = b[:4]
    return x + w - SK * (yy - y) / h


def a0_decomp():
    g = Idef0(900, 650)
    f = ["#e8f1e4", "#e5eef8", "#f3e9f5", "#fff6d9", "#eef0f2"]
    bx = [(50, 70, 145, 56, "收音與判斷\n發言者", "A1", f[0]),
          (215, 185, 145, 56, "傳輸與存檔", "A2", f[1]),
          (380, 300, 145, 56, "辨識語音與\n標註說話者", "A3", f[2]),
          (545, 415, 145, 56, "產生會議紀錄", "A4", f[3]),
          (715, 540, 145, 56, "顯示與發布", "A5", f[4])]
    staircase(g, bx,
              [(0, 1, "聲音區塊＋座位\n（UART 封包）"), (1, 2, ".wav＋.csv")],
              [(0, "16 kHz、0.1 秒\n門檻 3.0／1.3／2"), (1, "3214 bytes 封包\n921600 baud"),
               (2, "VAD 0.3／8 秒\n投票 0.5、合併 0.6 秒"), (3, "JSON Schema（owner 限名單）\ntemperature 0"),
               (4, "去識別化\nP1、P2…")],
              [(0, "ESP32-S3、INMP441×3\n燈環、按鍵"), (1, "UART（CP210x）\nrecord_meeting.py"),
               (2, "sherpa-onnx\nSenseVoice、OpenCC"), (3, "llama-server\nQwen2.5-7B Q4_0"),
               (4, "Pi 4、LCD\nhttp.server")])
    A1, A2, A3, A4, A5 = bx
    # 逐字稿：A3 → A4，同時分岔給 A5
    y3 = 328
    g.arrow([(rx(A3, y3), y3), (535, y3), (535, 443), (lx(A4, 443) + 2, 443)])
    g.path([(535, 443), (535, 580), (lx(A5, 580) + 2, 580)], arrow=True)
    g.text(539, y3 + 14, "逐字稿 _labeled.txt", fs=9.5, color=BLUE, anchor="start")
    # 會議紀錄：A4 → A5
    g.arrow([(rx(A4, 443), 443), (700, 443), (700, 556), (lx(A5, 556) + 2, 556)])
    g.text(704, 470, "會議紀錄\n.json", fs=9.5, color=BLUE, anchor="start")
    # 外部輸入輸出
    g.arrow([(8, 88), (lx(A1, 88) + 2, 88)]); g.text(8, 79, "聲音", fs=10, anchor="start")
    g.arrow([(8, 110), (lx(A1, 110) + 2, 110)]); g.text(8, 102, "按鍵", fs=10, anchor="start")
    g.arrow([(rx(A1, 80), 80), (892, 80)]); g.text(890, 72, "燈環：誰在說話", fs=10, anchor="end")
    g.arrow([(300, 342), (lx(A3, 342) + 2, 342)]); g.text(298, 334, "座位表 seats.json", fs=10, anchor="end")
    g.arrow([(rx(A5, 568), 568), (892, 568)]); g.text(890, 584, "LCD 字幕、網頁", fs=10, anchor="end")
    return g.svg()


def a1_decomp():
    g = Idef0(900, 560)
    f = "#e8f1e4"
    bx = [(60, 70, 150, 56, "同步收音", "A11", f),
          (250, 185, 150, 56, "計算音量", "A12", f),
          (440, 300, 150, 56, "判斷發言者", "A13", f),
          (630, 415, 150, 56, "按鍵與燈環", "A14", f)]
    staircase(g, bx,
              [(0, 1, "三路原始樣本\n（32 位元）"), (1, 2, "音量 lv、背景 quiet"), (2, 3, "發言者 who\n有人說話 voice")],
              [(0, "16 kHz、1600 筆\nI2S1 共用 I2S0 時脈"), (1, "高通約 186 Hz\n背景更新 0.7／0.3"),
               (2, "VOICE 3.0、SWITCH 1.3\nSWITCH_COUNT 2"), (3, "10 ms 取樣\n連續 3 次去彈跳")],
              [(0, "INMP441 × 3\nI2S0 主、I2S1 從"), (1, "ESP32-S3 CPU"), (2, "ESP32-S3 CPU"), (3, "GPIO12 按鍵\nRMT GPIO17 WS2812")])
    A11, A12, A13, A14 = bx
    g.arrow([(10, 98), (lx(A11, 98) + 2, 98)]); g.text(10, 88, "聲音", fs=10, anchor="start")
    g.arrow([(560, 455), (lx(A14, 455) + 2, 455)]); g.text(558, 447, "按鍵", fs=10, anchor="end")
    g.arrow([(rx(A12, 200), 200), (892, 200)]); g.text(890, 192, "16 位元聲音（給 A21 封裝）", fs=10, anchor="end")
    g.arrow([(rx(A13, 312), 312), (892, 312)]); g.text(890, 304, "who、voice（給 A21）", fs=10, anchor="end")
    g.arrow([(rx(A14, 428), 428), (892, 428)]); g.text(890, 420, "燈環", fs=10, anchor="end")
    g.arrow([(rx(A14, 455), 455), (892, 455)]); g.text(890, 469, "recording（給 A21）", fs=10, anchor="end")
    return g.svg()

def placeholder():
    return ""


FIGS = {}


def save(name, svg):
    FIGS[name] = svg


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "img")
    os.makedirs(out, exist_ok=True)
    for name, fn in [("g0", g0), ("g1", g1), ("g13", g13), ("g14", g14), ("g2", g2), ("g3", g3), ("g4", g4), ("g5", g5), ("a0_context", a0_context), ("hierarchy", hierarchy), ("a0_decomp", a0_decomp), ("a1_decomp", a1_decomp)]:
        with open(os.path.join(out, name + ".svg"), "w", encoding="utf-8") as f:
            f.write(fn())
    print("ok")
