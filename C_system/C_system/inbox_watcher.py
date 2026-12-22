"""接收 B 交來的 JSON 檔：B 存進 inbox/，這支程式每秒檢查一次，處理完搬到 done/。

跟 B 的約定（只有兩條）：
  1. 檔案放在 inbox/，副檔名 .json，格式照 mock_meeting_output.json。
  2. 先寫成 xxx.json.tmp，寫完再改名成 xxx.json（os.replace）。
     這樣你不會讀到寫到一半的檔案。

處理流程：
  有 transcript → 新的句子顯示成字幕（用 seg_id 去重，同一句不會顯示兩次）
  有 minutes    → 去識別化 → 放進離線佇列（背景程式會上傳）
  讀檔失敗      → 搬到 error/，不會卡住後面的檔案

所以 B 可以「整場會議一個檔」，也可以「錄一段交一個檔、最後再交完整紀錄」，兩種都能接。
"""
import json
import os
import shutil
import time

INBOX, DONE, ERROR = "inbox", "done", "error"


class InboxWatcher:
    def __init__(self, root, on_segment, on_meeting, poll_s=1.0, convert=None):
        self.dirs = {k: os.path.join(root, k) for k in (INBOX, DONE, ERROR)}
        for d in self.dirs.values():
            os.makedirs(d, exist_ok=True)
        self.on_segment, self.on_meeting, self.poll_s = on_segment, on_meeting, poll_s
        self.shown = set()  # 已顯示過的 seg_id
        self.convert = convert or (lambda doc, name: doc)  # B 的格式 → 內部格式

    def _move(self, path, where):
        dst = os.path.join(self.dirs[where], os.path.basename(path))
        if os.path.exists(dst):  # 同名檔：加時間避免覆蓋
            dst = dst[:-5] + time.strftime("_%H%M%S") + ".json"
        shutil.move(path, dst)

    def check_once(self):
        """處理目前 inbox 裡所有的 .json（依寫入時間先後），回傳處理了幾個。"""
        inbox = self.dirs[INBOX]
        names = sorted((n for n in os.listdir(inbox) if n.endswith(".json")),
                       key=lambda n: (os.path.getmtime(os.path.join(inbox, n)), n))
        for name in names:
            path = os.path.join(self.dirs[INBOX], name)
            try:
                with open(path, encoding="utf-8") as f:
                    doc = self.convert(json.load(f), name)
                if "transcript" not in doc and "minutes" not in doc:
                    raise ValueError("沒有 transcript 也沒有 minutes")
            except Exception as e:
                print(f"[inbox] {name} 讀取失敗，搬到 error/：{e}")
                self._move(path, ERROR)
                continue

            new = [s for s in doc.get("transcript", []) if s["seg_id"] not in self.shown]
            for seg in sorted(new, key=lambda s: s["start_ms"]):
                self.on_segment(seg)
                self.shown.add(seg["seg_id"])
            if "minutes" in doc:
                self.on_meeting(doc)
            print(f"[inbox] {name}：新字幕 {len(new)} 句"
                  + ("，會議紀錄已處理" if "minutes" in doc else ""))
            self._move(path, DONE)
        return len(names)

    def run_forever(self):
        while True:
            self.check_once()
            time.sleep(self.poll_s)
