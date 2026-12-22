"""產生 MIAT 方法論報告 PDF（版面仿照 hw1：微軟正黑體、藍色標題、框起來的圖、深色程式截圖）。
用法：uv run --no-project --with pymupdf python -I build.py
需要環境變數 EDGE_PROFILE（Edge headless 用的暫存設定資料夾）。
"""
import html
import os
import re
import subprocess
import sys

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT_PDF = os.path.join(HERE, "會議發言者記錄器_MIAT方法論報告.pdf")
R1_PDF = os.path.join(os.path.expanduser("~"), "meeting-recorder-report", "會議發言者記錄器_期末專題報告.pdf")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PROFILE = os.environ["EDGE_PROFILE"]

GRAFCET_H = os.path.join(ROOT, "firmware", "meeting_recorder_grafcet", "grafcet.h")
INO = os.path.join(ROOT, "firmware", "meeting_recorder_grafcet", "meeting_recorder_grafcet.ino")
G2_PY = os.path.join(ROOT, "receiver", "record_meeting_grafcet.py")

CSS = """
@page { size: A4; margin: 17mm 17mm 16mm 17mm; }
body { font-family: 'Microsoft JhengHei', '微軟正黑體', sans-serif; font-size: 10.5pt; line-height: 1.8;
       color: #1b1b1b; margin: 0; }
.kicker { font-size: 14pt; font-weight: bold; color: #1f4e79; line-height: 1.35; }
h1.title { font-size: 19pt; color: #1f4e79; margin: 0 0 14px; line-height: 1.35; }
.meta { margin: 0 0 14px; }
.meta b { font-weight: bold; }
.abstract { background: #eef2f6; border-left: 5px solid #1f4e79; padding: 10px 16px; margin: 0 0 18px;
            text-align: justify; }
h2 { font-size: 14pt; color: #1f4e79; border-bottom: 2px solid #1f4e79; padding-bottom: 6px;
     margin: 26px 0 12px; break-after: avoid; }
h2.pb { break-before: page; }
h3 { font-size: 11.5pt; margin: 18px 0 8px; break-after: avoid; }
p { margin: 0 0 8px; text-align: justify; }
p.note { margin-bottom: 14px; }
ol { margin: 0 0 10px; padding-left: 24px; }
li { margin-bottom: 4px; text-align: justify; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #f0f2f4; padding: 1px 4px; border-radius: 3px; }
table { width: 100%; border-collapse: collapse; margin: 0 0 14px; font-size: 9.5pt; line-height: 1.55;
        break-inside: auto; }
tr { break-inside: avoid; }
th { background: #edf1f5; font-weight: bold; text-align: left; }
th, td { border: 1px solid #c9cfd6; padding: 5px 8px; vertical-align: top; }
table.small { font-size: 9pt; }
table.small th, table.small td { padding: 4px 6px; }
.tcap { text-align: center; font-size: 9.5pt; color: #333; margin: 10px 0 5px; break-after: avoid; }
figure { border: 1px solid #d6dbe0; margin: 8px 0 10px; padding: 12px 14px 8px; break-inside: avoid; }
figure svg { display: block; margin: 0 auto; }
figcaption { text-align: center; font-size: 9.5pt; color: #444; margin-top: 8px; }
.ref { white-space: nowrap; margin: 0 0.25em; }
a { color: #1f4e79; text-decoration: none; }
.win { background: #1e1e1e; border-radius: 6px; overflow: hidden; }
.win .bar { background: #2d2d2d; color: #c8c8c8; font-size: 8.5pt; padding: 5px 10px; font-family: 'Microsoft JhengHei', sans-serif; }
.win .bar i { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 5px; vertical-align: -1px; }
.win pre { margin: 0; padding: 8px 10px; color: #d4d4d4; font-family: Consolas, 'Microsoft JhengHei', monospace;
           font-size: 7.6pt; line-height: 1.5; white-space: pre-wrap; word-break: break-all; }
.win .ln { color: #6e7681; display: inline-block; width: 2.6em; text-align: right; margin-right: 1em; user-select: none; }
.win .cm { color: #6a9955; }
.win .kw { color: #569cd6; }
figure.code { padding: 10px 10px 6px; }
"""

C_KW = r"\b(void|if|else|for|return|int|float|bool|uint8_t|uint32_t|const|static|volatile|struct|while|def|elif|and|or|not|self|True|False|None|import|from|class|pass)\b"


def highlight(line, comment):
    s = html.escape(line)
    cpos = s.find(comment)
    if cpos >= 0:
        head, tail = s[:cpos], s[cpos:]
    else:
        head, tail = s, ""
    head = re.sub(C_KW, r'<span class="kw">\1</span>', head)
    return head + (f'<span class="cm">{tail}</span>' if tail else "")


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().split("\n")


def excerpt(path, start_marker, closes=1, py=False):
    """從含 start_marker 的那一行開始，C：數到第 closes 個欄首的 }；Python：到下一個同層的 def 前"""
    lines = read_lines(path)
    s = next(i for i, l in enumerate(lines) if start_marker in l)
    if py:
        indent = len(lines[s]) - len(lines[s].lstrip())
        e = s + 1
        while e < len(lines) and not (lines[e].strip() and len(lines[e]) - len(lines[e].lstrip()) <= indent):
            e += 1
        while not lines[e - 1].strip():
            e -= 1
    else:
        e, n = s, 0
        while True:
            if lines[e].startswith("}"):
                n += 1
                if n == closes:
                    break
            e += 1
        e += 1
    return s + 1, e, lines[s:e]


def code_panel(path, first, last, lines, caption):
    comment = "#" if path.endswith(".py") else "//"
    body = "\n".join(f'<span class="ln">{first + i}</span>{highlight(l, comment)}' for i, l in enumerate(lines))
    name = os.path.basename(path)
    rng = f"第 {first}–{last} 行" if (first, last) != (1, None) else "完整程式碼"
    bar = ('<div class="bar"><i style="background:#ff5f56"></i><i style="background:#ffbd2e"></i>'
           f'<i style="background:#27c93f"></i>&nbsp; {name} — {rng}</div>')
    return f'<figure class="code"><div class="win">{bar}<pre>{body}</pre></div><figcaption>{caption}</figcaption></figure>'


def term_panel(path, title, caption):
    with open(path, encoding="utf-8-sig") as f:
        text = f.read().rstrip()
    bar = ('<div class="bar"><i style="background:#ff5f56"></i><i style="background:#ffbd2e"></i>'
           f'<i style="background:#27c93f"></i>&nbsp; 終端機 — {html.escape(title)}</div>')
    return f'<figure class="code"><div class="win">{bar}<pre>{html.escape(text)}</pre></div><figcaption>{caption}</figcaption></figure>'


def build_html(values):
    with open(os.path.join(HERE, "content.html"), encoding="utf-8") as f:
        body = f.read()
    # 圖（SVG）
    for name in re.findall(r"#svg:(\w+)#", body):
        with open(os.path.join(HERE, "img", name + ".svg"), encoding="utf-8") as f:
            body = body.replace(f"#svg:{name}#", f.read())
    # 程式截圖
    codes = {
        "g1_trans": (GRAFCET_H, "void grafcet_g1(void)", 1, False, "圖 #f_c1#　高階合成截圖（一）：G1 的轉移（圖 #f_g1# 的合成結果）"),
        "g1_action": (GRAFCET_H, "void action_g1(void)", 1, False, "圖 #f_c2#　高階合成截圖（二）：G1 的動作"),
        "g13": (GRAFCET_H, "void grafcet_g13(void)", 2, False, "圖 #f_c3#　高階合成截圖（三）：G13 的轉移與動作（圖 #f_g13# 的合成結果）"),
        "hw": (INO, "bool hw_read_block(void)", 3, False, "圖 #f_c4#　高階合成截圖（四）：控制器與 Driver 之間的介面函式，以及系統程式 loop()"),
        "g2": (G2_PY, "    def grafcet(self):", 0, True, "圖 #f_c5#　高階合成截圖（五）：G2 的轉移（圖 #f_g2# 的合成結果）"),
    }
    for key, (path, marker, closes, py, cap) in codes.items():
        first, last, lines = excerpt(path, marker, closes, py)
        body = body.replace(f"#code:{key}#", code_panel(path, first, last, lines, cap))
    lines = read_lines(GRAFCET_H)
    while lines and not lines[-1].strip():
        lines.pop()
    body = body.replace("#codefull:grafcet_h#",
                        code_panel(GRAFCET_H, 1, None, lines, "圖 #f_full#　grafcet.h 完整程式碼（G1、G13、G14 的控制器）"))
    sim = os.path.join(ROOT, "sim")
    body = body.replace("#term:esp32#", term_panel(os.path.join(sim, "result_esp32.txt"), "gcc test_esp32_equiv.c && ./test_esp32_equiv",
                                                   "圖 #f_t1#　模擬結果（一）：ESP32 控制器等價性、Token 追蹤與按鍵"))
    body = body.replace("#term:receiver#", term_panel(os.path.join(sim, "result_receiver.txt"), "python test_receiver_equiv.py",
                                                      "圖 #f_t2#　模擬結果（二）：接收端逐位元組比對"))
    # 編號：依出現順序替換 #f_xxx#（圖）與 #t_xxx#（表）
    nums = {}
    for kind, pat in (("f", r"<figcaption>圖 #(f_\w+)#"), ("t", r'<div class="tcap">表 #(t_\w+)#')):
        for i, k in enumerate(re.findall(pat, body), 1):
            nums[k] = i
    unknown = set(re.findall(r"#([ft]_\w+)#", body)) - set(nums)
    if unknown:
        sys.exit(f"沒有定義的圖表編號：{unknown}")
    body = re.sub(r"#([ft]_\w+)#", lambda m: str(nums[m.group(1)]), body)
    for k, v in values.items():
        body = body.replace("{" + k + "}", str(v))
    left = re.findall(r"#\w+:\w+#|\{R\d_\w+\}", body)
    if left:
        print("尚未替換：", left)
    return ('<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><title>會議發言者記錄器_MIAT方法論報告</title>'
            f"<style>{CSS}</style></head><body>{body}</body></html>"), nums


def render(doc):
    path = os.path.join(HERE, "report_full.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    if os.path.exists(OUT_PDF):
        os.remove(OUT_PDF)
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", f"--user-data-dir={PROFILE}", "--no-pdf-header-footer",
                    f"--print-to-pdf={OUT_PDF}", "file:///" + path.replace("\\", "/")], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


FUNCS = ["installPort", "drain", "level", "toPcm", "setLed", "showRing", "buttonTask", "sendBlock", "setup", "loop",
         "checksum", "Parser", "Meeting", "find_port", "load_directions", "who_between", "split_by_speaker", "pending",
         "wait_server", "write_atomic", "process", "process_safe", "BFolderWatcher", "check_once", "deidentify",
         "find_leftover_names", "PseudonymStore", "SubtitleScreen", "to_internal", "add_segment"]


def pdf_text(path):
    return "".join(p.get_text() for p in pymupdf.open(path))


def fn_hits(text):
    # Meeting 只算類別的用法（後面接 . 或 (），避免算到英文標題 Meeting Speaker Recorder
    tail = {"Meeting": r"(?=[.(])"}
    return [f for f in FUNCS if re.search(rf"(?<![A-Za-z0-9_]){f}(?![A-Za-z0-9_]){tail.get(f, '')}", text)]


def main():
    r1 = fn_hits(pdf_text(R1_PDF))
    values = {"R1_FN": len(r1), "R2_FN": "?", "R2_PAGES": "?", "R2_FIGS": "?", "R2_CODES": "?", "R2_TABLES": "?"}
    for rnd in range(3):
        doc, nums = build_html(values)
        render(doc)
        d = pymupdf.open(OUT_PDF)
        text = "".join(p.get_text() for p in d)
        main_text = text.split("附錄 B")[0]
        new = dict(values)
        new["R2_FN"] = len(fn_hits(main_text))
        new["R2_PAGES"] = len(d)
        new["R2_FIGS"] = sum(1 for k in nums if k.startswith("f_") and k != "f_full")
        new["R2_CODES"] = sum(1 for k in nums if k.startswith("f_c"))
        new["R2_TABLES"] = sum(1 for k in nums if k.startswith("t_"))
        d.close()
        print(f"第 {rnd + 1} 次：{new}")
        if new == values:
            break
        values = new
    print("報告 1 點名的函式：", r1)
    print("報告 2 沒點名的函式：", sorted(set(FUNCS) - set(fn_hits(main_text))))
    print("輸出：", OUT_PDF)


if __name__ == "__main__":
    main()
