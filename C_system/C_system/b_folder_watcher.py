"""直接讀 B 在 Pi 上的輸出資料夾（預設 /home/admin/meetings/），不搬、不刪 B 的檔案。

B 的約定：
  meeting_日期_時間_labeled.txt  逐字稿，每句前面有說話者 → 先出現
  meeting_日期_時間.json         會議紀錄（summary／decisions／todos／open_issues）→ 幾分鐘後出現，
                                 出現就代表這場全部處理完了
  *.part                          還沒寫完，不拿

這支程式：
  看到 _labeled.txt → 顯示字幕（同一個檔只顯示一次）
  看到 .json        → 讀 .json＋同名的 _labeled.txt → 轉成內部格式 → 存到 C 的資料夾（網頁讀這裡）
  處理過哪些檔，記在 C 自己的 SQLite（state.db），重開機也不會重複處理。
"""
import json
import os
import re
import sqlite3

TXT_SUFFIX = "_labeled.txt"


class BFolderWatcher:
    def __init__(self, b_dir, state_db, on_transcript, on_meeting, poll_s=2.0):
        """
        on_transcript(stem, transcript_text)  逐字稿到了（字幕用）
        on_meeting(stem, b_doc)               整場完成（b_doc = B 的 JSON ＋ transcript_text）
        """
        self.b_dir, self.poll_s = b_dir, poll_s
        self.on_transcript, self.on_meeting = on_transcript, on_meeting
        self.db = sqlite3.connect(state_db)
        self.db.execute("""CREATE TABLE IF NOT EXISTS seen (
                               name  TEXT PRIMARY KEY,
                               mtime REAL NOT NULL,
                               state TEXT NOT NULL)""")  # state: shown / done / error
        self.db.commit()
        self._warned_missing = False

    def _seen(self, name, mtime):
        row = self.db.execute("SELECT mtime FROM seen WHERE name=?", (name,)).fetchone()
        return row is not None and row[0] == mtime  # B 重新產生同名檔（mtime 變了）就重做

    def _mark(self, name, mtime, state):
        self.db.execute("INSERT OR REPLACE INTO seen VALUES (?,?,?)", (name, mtime, state))
        self.db.commit()

    def _read(self, name):
        with open(os.path.join(self.b_dir, name), encoding="utf-8") as f:
            return f.read()

    def check_once(self):
        try:
            names = os.listdir(self.b_dir)
        except FileNotFoundError:
            if not self._warned_missing:  # 只提醒一次，資料夾出現後會自動開始處理
                print(f"[B 資料夾] 找不到 {self.b_dir}，等它出現（B 的程式跑過後就會建立）…")
                self._warned_missing = True
            return
        if self._warned_missing:
            print(f"[B 資料夾] 找到 {self.b_dir} 了，開始處理")
            self._warned_missing = False
        # .part 一律跳過；依修改時間先後處理
        files = [n for n in names if not n.endswith(".part")
                 and (n.endswith(TXT_SUFFIX) or n.endswith(".json"))]
        files.sort(key=lambda n: os.path.getmtime(os.path.join(self.b_dir, n)))

        for name in files:
            mtime = os.path.getmtime(os.path.join(self.b_dir, name))
            if self._seen(name, mtime):
                continue
            try:
                if name.endswith(TXT_SUFFIX):
                    stem = name[: -len(TXT_SUFFIX)]
                    self.on_transcript(stem, self._read(name))
                    self._mark(name, mtime, "shown")
                else:
                    stem = name[:-5]
                    b_doc = json.loads(self._read(name))
                    txt = stem + TXT_SUFFIX
                    if os.path.exists(os.path.join(self.b_dir, txt)):
                        b_doc.setdefault("transcript_text", self._read(txt))
                    self.on_meeting(stem, b_doc)
                    self._mark(name, mtime, "done")
                print(f"[B 資料夾] 已處理 {name}")
            except Exception as e:
                # 讀不了（例如格式錯）：記下來不再重試，等 B 重新產生（mtime 變了）再處理
                print(f"[B 資料夾] {name} 處理失敗：{e}")
                self._mark(name, mtime, "error")

    def run_forever(self):
        import time
        while True:
            self.check_once()
            time.sleep(self.poll_s)


def stem_to_meeting_id(stem):
    """meeting_20261221_1900 → 2026-12-21-1900；看不懂的格式就原樣使用。"""
    d = re.sub(r"\D", "", stem)
    if len(d) >= 12:
        return f"{d[0:4]}-{d[4:6]}-{d[6:8]}-{d[8:12]}"
    return re.sub(r"[^\w-]", "_", stem)
