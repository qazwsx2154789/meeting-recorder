"""C 的 Pi 主程式：讀 B 的結果 → 小螢幕字幕 → 去識別化後存到本機 → Pi 內部網頁。

  名字的處理：
    - 存檔、網頁資料傳輸：一律只有代號（P1、P2…），句子裡提到的名字也換掉。
    - 代號 ↔ 名字的對照表只存在 pseudonyms.db。
    - 只有「顯示」的地方才換回真名：小螢幕字幕、網頁畫面。

  python3 main.py                                  # 讀 B 的資料夾＋字幕＋網頁
  python3 main.py --firebase ~/.secrets/firebase-key.json   # 再加上傳 Firebase
  python3 main.py --mock-cloud                     # 上傳到本機模擬雲端（測試用）
  python3 main.py --inbox                          # 舊交接方式：讀 <root>/inbox（搭配 fake_b.py）

  B 的資料夾（只讀，不搬、不刪）：
    meeting_日期_時間_labeled.txt  逐字稿 → 一出現就顯示字幕
    meeting_日期_時間.json         會議紀錄 → 出現代表整場完成，存到本機，網頁看得到
  C 自己的資料夾（--root）：
    meetings/*.json  每場會議的紀錄（已去識別化，網頁讀這裡）
    pseudonyms.db    代號對照表（只存在 Pi 上）
    state.db         處理過哪些檔（重開機不會重複處理）
    upload_queue.db  離線佇列（有開上傳才用到；斷網時先存這裡，恢復後補傳）
"""
import argparse
import datetime as dt
import json
import os
import re
import time

import web_server
from b_adapter import to_internal
from b_folder_watcher import BFolderWatcher, stem_to_meeting_id
from deidentify import PseudonymStore, deidentify, find_leftover_names
from subtitle import SubtitleScreen, open_device

ap = argparse.ArgumentParser()
ap.add_argument("--b-dir", default="/home/admin/meetings", help="B 的輸出資料夾")
ap.add_argument("--root", default="/home/admin/c_data", help="C 自己的資料夾")
ap.add_argument("--config", default="config.json", help="名單與座位（跟 B 用同一份座位）")
ap.add_argument("--web", type=int, default=8080, help="內部網頁的 port；0 = 不開")
ap.add_argument("--firebase", help="上傳到 Firebase：服務帳戶金鑰路徑")
ap.add_argument("--mock-cloud", action="store_true", help="上傳到本機模擬雲端（<root>/mock_cloud.json，測試用）")
ap.add_argument("--no-upload", action="store_true", help="不上傳（預設就不上傳；start_demo.sh 會帶這個參數）")
ap.add_argument("--inbox", action="store_true", help="舊交接方式：讀 <root>/inbox 的 JSON（搭配 fake_b.py）")
ap.add_argument("--seconds", type=float, help="跑幾秒就結束（測試用）")
args = ap.parse_args()

meetings_dir = os.path.join(args.root, "meetings")
os.makedirs(meetings_dir, exist_ok=True)

cfg = json.load(open(args.config, encoding="utf-8"))
roster, seats = cfg["roster"], cfg.get("seats", {})
aliases = cfg.get("aliases", {})  # 語音辨識常聽錯的寫法，例如「阿姐」→ 阿傑
names_db = os.path.join(args.root, "pseudonyms.db")
store = PseudonymStore(names_db)
for n, pid in roster.items():  # 先依名單順序固定代號：第 1 位 P1、第 2 位 P2…
    store.code_for(pid, n, aliases.get(pid))
COLORS = ["#E8743B", "#19A979", "#5899DA", "#BF399E", "#F2B705"]
participants = [{"person_id": pid, "name": n, "color": c}
                for (n, pid), c in zip(roster.items(), COLORS)]
screen = SubtitleScreen(participants, device=open_device(),
                        png_path=os.path.join(args.root, "screen.png"))
shown = set()  # 已顯示過的句子


def started_at_from(mid):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})", mid)
    tz = dt.timezone(dt.timedelta(hours=8))
    return dt.datetime(*map(int, m.groups()), tzinfo=tz) if m else dt.datetime.now(tz)


def convert(stem, b_doc):
    mid = stem_to_meeting_id(stem)
    return to_internal(b_doc, mid, roster, cfg["group_id"], started_at_from(mid), seats)


def show_new(doc):
    for seg in doc["transcript"]:
        if seg["seg_id"] not in shown:
            shown.add(seg["seg_id"])
            screen.add_segment(seg)


def on_transcript(stem, text):
    show_new(convert(stem, {"transcript_text": text}))


# ---- 上傳（選用）：雲端收到的也是去識別化後的資料 ----
queue = None
if args.firebase or args.mock_cloud:
    from backends import FirestoreBackend, MockCloud
    from offline_queue import OfflineQueue, Uploader
    backend = (FirestoreBackend(args.firebase) if args.firebase
               else MockCloud(os.path.join(args.root, "mock_cloud.json")))
    queue = OfflineQueue(os.path.join(args.root, "upload_queue.db"))
    Uploader(queue, backend, interval=30, retry=5,
             on_status=lambda n: screen.set_status(pending=n)).start()
    print(f"[上傳] 開啟：{'Firebase' if args.firebase else '本機模擬雲端'}（離線佇列：斷網會先存著，恢復後補傳）")


def on_meeting(stem, b_doc):
    save_meeting(convert(stem, b_doc))


def save_meeting(doc):
    show_new(doc)  # 逐字稿若沒先到，這時補上字幕（小螢幕是顯示端，顯示真名）
    doc = deidentify(doc, store, aliases=aliases)
    left = find_leftover_names(doc, store)
    if left:
        print(f"[警告] {doc['meeting']['meeting_id']} 去識別化後仍有名字沒換掉，這場先不存。"
              "請檢查 config.json 的名單與 aliases（辨識聽錯的寫法）")
        return
    path = os.path.join(meetings_dir, doc["meeting"]["meeting_id"] + ".json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)
    print(f"[本機] 已存 {doc['meeting']['meeting_id']}，網頁重新整理即可看到")
    if queue is not None:
        print(f"[上傳] {doc['meeting']['meeting_id']} 放入佇列 {queue.enqueue_meeting(doc)} 筆")


if args.web:
    web_server.start(meetings_dir, args.web, names_db)

if args.inbox:
    # 舊交接方式：檔案放進 <root>/inbox，處理完搬到 done/（壞檔搬到 error/）
    from b_adapter import is_b_format
    from inbox_watcher import InboxWatcher

    def inbox_convert(doc, name):
        if not is_b_format(doc):
            return doc  # 已經是內部格式（例如 fake_b.py 送的模擬檔）
        out = convert(re.sub(r"(_part\d+|_final)?\.json$", "", name), doc)
        if not any(k in doc for k in ("todos", "summary", "decisions", "open_issues")):
            del out["minutes"]  # 只有逐字稿的分段檔：只顯示字幕
        return out

    def inbox_segment(seg):
        if seg["seg_id"] not in shown:
            shown.add(seg["seg_id"])
            screen.add_segment(seg)

    watcher = InboxWatcher(args.root, inbox_segment, save_meeting, convert=inbox_convert)
    print(f"[C] 等待 inbox 的檔案：{watcher.dirs['inbox']}")
else:
    watcher = BFolderWatcher(args.b_dir, os.path.join(args.root, "state.db"),
                             on_transcript, on_meeting)
    print(f"[C] 讀取 B 的資料夾（只讀不搬）：{args.b_dir}")

end = time.time() + args.seconds if args.seconds else None
while end is None or time.time() < end:
    watcher.check_once()
    time.sleep(watcher.poll_s)
if queue is not None and args.seconds:
    queue.flush(backend)
    print(f"[上傳] 結束，佇列剩 {queue.pending()} 筆")
