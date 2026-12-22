"""離線佇列：會議資料先拆成多筆「文件寫入」存進 SQLite，背景程式有網路就依序上傳。

雲端資料結構（Firestore）：
  groups/{group_id}/meetings/{meeting_id}                 會議資訊＋會議紀錄（不含逐字稿）
  groups/{group_id}/meetings/{meeting_id}/segments/{seg_id} 逐字稿，一段一份文件（避開 1 MiB 上限）
  groups/{group_id}/todos/{todo_id}                        待辦（跨會議追蹤用）

規則：
- 每筆都有固定的文件路徑，上傳用 set() 覆寫 → 重傳不會重複。
- 雲端回覆成功才從佇列刪除 → 斷線不會遺失。
- 同一場會議的所有寫入在同一個 SQLite 交易裡放進佇列 → 不會只進一半。
"""
import json
import sqlite3
import threading
import time

from backends import NetworkError


def meeting_to_writes(doc: dict):
    """把一份會議 JSON 拆成 [(文件路徑, 資料, 是否 merge)]。"""
    m = doc["meeting"]
    gid, mid = m["group_id"], m["meeting_id"]
    base = f"groups/{gid}/meetings/{mid}"
    minutes = doc["minutes"]

    writes = [(base, {
        "meeting": m,
        "participants": doc["participants"],
        "summary": minutes.get("summary", ""),
        "decisions": minutes["decisions"],
        "open_issues": minutes["open_issues"],
        "per_person_highlights": minutes.get("per_person_highlights", []),
        "speaking_stats": minutes["speaking_stats"],
        "segment_count": len(doc["transcript"]),
        "generated_by": doc.get("generated_by", {}),
    }, False)]
    for seg in doc["transcript"]:
        writes.append((f"{base}/segments/{seg['seg_id']}", seg, False))
    for t in minutes["action_items"]:
        writes.append((f"groups/{gid}/todos/{t['todo_id']}", {**t, "meeting_id": mid}, False))
    # 上次待辦：只更新狀態欄位（merge），保留原本的期限、建立會議等資料
    for t in minutes["previous_items_review"]:
        writes.append((f"groups/{gid}/todos/{t['todo_id']}",
                       {"status": t["status"], "note": t.get("note"), "reviewed_in": mid}, True))
    return writes


class OfflineQueue:
    def __init__(self, db_path="upload_queue.db"):
        self.db_path = db_path
        self.lock = threading.Lock()
        with self._conn() as c:
            c.execute(
                """CREATE TABLE IF NOT EXISTS queue (
                       id        INTEGER PRIMARY KEY AUTOINCREMENT,
                       doc_path  TEXT NOT NULL,
                       data      TEXT NOT NULL,
                       merge     INTEGER NOT NULL DEFAULT 0,
                       tries     INTEGER NOT NULL DEFAULT 0,
                       queued_at REAL NOT NULL)"""
            )

    def _conn(self):
        return sqlite3.connect(self.db_path)

    def enqueue_meeting(self, doc: dict) -> int:
        writes = meeting_to_writes(doc)
        now = time.time()
        with self.lock, self._conn() as c:  # with 區塊 = 一個交易
            c.executemany(
                "INSERT INTO queue (doc_path, data, merge, queued_at) VALUES (?,?,?,?)",
                [(p, json.dumps(d, ensure_ascii=False), int(mg), now) for p, d, mg in writes],
            )
        return len(writes)

    def pending(self) -> int:
        with self._conn() as c:
            return c.execute("SELECT COUNT(*) FROM queue").fetchone()[0]

    def flush(self, backend) -> int:
        """依序上傳；遇到網路錯誤就停下，等下次再試。回傳本次成功筆數。"""
        sent = 0
        while True:
            with self.lock, self._conn() as c:
                row = c.execute(
                    "SELECT id, doc_path, data, merge FROM queue ORDER BY id LIMIT 1"
                ).fetchone()
            if row is None:
                return sent
            qid, path, data, merge = row
            try:
                backend.set_doc(path, json.loads(data), merge=bool(merge))
            except NetworkError:
                with self.lock, self._conn() as c:
                    c.execute("UPDATE queue SET tries = tries + 1 WHERE id=?", (qid,))
                return sent
            with self.lock, self._conn() as c:  # 雲端回覆成功才刪
                c.execute("DELETE FROM queue WHERE id=?", (qid,))
            sent += 1


class Uploader(threading.Thread):
    """背景上傳程式：佇列空的時候每 interval 秒檢查一次；
    還有東西沒傳完（剛斷線或回覆掉了）就每 retry 秒重試，恢復網路後能更快補完。"""

    def __init__(self, queue: OfflineQueue, backend, interval=30.0, retry=5.0, on_status=None):
        super().__init__(daemon=True)
        self.queue, self.backend = queue, backend
        self.interval, self.retry = interval, retry
        self.on_status = on_status or (lambda pending: None)
        self._stop = threading.Event()

    def run(self):
        while not self._stop.is_set():
            self.queue.flush(self.backend)
            pending = self.queue.pending()
            self.on_status(pending)  # 給螢幕角落顯示「待上傳 N 筆」
            self._stop.wait(self.retry if pending else self.interval)

    def stop(self):
        self._stop.set()
