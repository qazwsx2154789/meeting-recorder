"""用模擬 JSON 跑一次 C 的完整流程（不需要 ESP32、B 的模型或真的 Firebase）。

  開場：從雲端抓上次未完成待辦 → 代號換回真名 → 螢幕顯示
  會議中：逐段餵字幕 → 螢幕捲動
  會後：去識別化 → 殘名檢查 → 放進離線佇列 → 中途斷網 → 恢復後補傳

執行：python3 demo.py ../mock/mock_meeting_output.json
"""
import json
import os
import sys

from backends import MockCloud, NetworkError
from deidentify import PseudonymStore, deidentify, find_leftover_names
from offline_queue import OfflineQueue
from subtitle import SubtitleScreen, open_device

OUT = "demo_out"
os.makedirs(OUT, exist_ok=True)
for f in ("pseudonyms.db", "upload_queue.db", "mock_cloud.json"):
    p = os.path.join(OUT, f)
    if os.path.exists(p):
        os.remove(p)

src = sys.argv[1] if len(sys.argv) > 1 else "../mock/mock_meeting_output.json"
meeting = json.load(open(src, encoding="utf-8"))
gid = meeting["meeting"]["group_id"]

store = PseudonymStore(os.path.join(OUT, "pseudonyms.db"))
cloud = MockCloud(os.path.join(OUT, "mock_cloud.json"), seed=1)
queue = OfflineQueue(os.path.join(OUT, "upload_queue.db"))

# ---- 模擬「上次會議」已經留在雲端的待辦（已去識別化，只有代號）----
for p in meeting["participants"]:
    store.code_for(p["person_id"], p["name"], {"p_gary": ["蓋瑞"]}.get(p["person_id"]))
cloud.set_doc(f"groups/{gid}/todos/2026-12-14-g3-001-t02", {
    "todo_id": "2026-12-14-g3-001-t02", "owner_id": store.code_for("p_hua", "小華"),
    "task": "整理文獻表", "due": "2026-12-18", "status": "open",
    "meeting_id": "2026-12-14-g3-001"})

# ---- 開場：抓上次待辦，顯示在螢幕 ----
screen = SubtitleScreen(meeting["participants"], device=open_device(),
                        png_path=os.path.join(OUT, "screen_00_todos.png"))
try:
    todos = cloud.query_open_todos(gid)
except NetworkError:
    todos = []  # 實際要改讀本機快取
for t in todos:
    t["owner_id"] = store.person_for_code(t["owner_id"]) or t["owner_id"]
screen.draw_todos(todos)
print(f"[開場] 上次未完成待辦 {len(todos)} 筆：", [t["task"] for t in todos])

# ---- 會議中：逐段餵字幕（挑幾個時間點存圖）----
snap_at = {7: "overlap", 12: "swap_seat", len(meeting["transcript"]): "end"}
for i, seg in enumerate(meeting["transcript"], 1):
    sec = seg["end_ms"] // 1000
    screen.status.update(clock=f"{sec // 60:02d}:{sec % 60:02d}", cpu_temp=58 + i * 0.5)
    screen.png_path = os.path.join(OUT, f"screen_{i:02d}.png")
    screen.add_segment(seg)
    if i in snap_at:
        os.replace(screen.png_path, os.path.join(OUT, f"screen_{i:02d}_{snap_at[i]}.png"))
    else:
        os.remove(screen.png_path)

# ---- 會後：去識別化 ----
safe = deidentify(meeting, store, aliases={"p_gary": ["蓋瑞"]})
left = find_leftover_names(safe, store)
assert not left, f"還有名字沒換掉：{left}"
json.dump(safe, open(os.path.join(OUT, "deidentified.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)
print("[去識別化] 例：", safe["transcript"][9]["text"])
print("[去識別化] 例：", safe["minutes"]["action_items"][1])

# ---- 放進佇列，上傳到一半斷網 ----
n = queue.enqueue_meeting(safe)
print(f"[佇列] 放入 {n} 筆")
cloud.fail_rate = 0.0
sent = 0
cloud_online_after = 8
class Flaky:  # 傳 8 筆後拔網路
    def set_doc(self, *a, **k):
        global sent
        if sent >= cloud_online_after and not cloud_back:
            raise NetworkError("offline")
        cloud.set_doc(*a, **k); sent += 1
cloud_back = False
queue.flush(Flaky())
print(f"[上傳] 斷網前傳了 {sent} 筆，佇列剩 {queue.pending()} 筆")
cloud_back = True
queue.flush(Flaky())
print(f"[上傳] 恢復後補傳完成，佇列剩 {queue.pending()} 筆")

# ---- 驗證雲端內容 ----
docs = json.load(open(os.path.join(OUT, "mock_cloud.json"), encoding="utf-8"))
segs = [p for p in docs if "/segments/" in p]
print(f"[雲端] 文件 {len(docs)} 份，逐字稿 {len(segs)} 段（應為 {len(meeting['transcript'])}）")
prev = docs[f"groups/{gid}/todos/2026-12-14-g3-001-t02"]
print("[雲端] 上次待辦更新後：", prev)
print("[雲端] 下次開會會列出的待辦：",
      [(t["owner_id"], t["task"]) for t in cloud.query_open_todos(gid)])
