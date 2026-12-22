"""Pi 上的內部網頁：同一個 Wi-Fi 下用瀏覽器打開 http://<Pi 的 IP>:8080

只用 Python 內建模組，不用另外安裝。
資料來自 main.py 存在本機的會議紀錄（<root>/meetings/*.json，已去識別化）。

  /            網頁（web/index.html）
  /api/docs    所有會議資料（只有代號 P1、P2…）
  /api/names   代號 → 名字（網頁畫面要顯示真名時才用；資料本身不含名字）
"""
import glob
import json
import os
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(HERE, "web")


def meeting_to_docs(doc):
    """一場會議 → {文件路徑: 資料}，網頁用這個結構顯示。"""
    m = doc["meeting"]
    gid, mid = m["group_id"], m["meeting_id"]
    base = f"groups/{gid}/meetings/{mid}"
    mn = doc.get("minutes", {})
    out = {base: {
        "meeting": m,
        "participants": doc["participants"],
        "summary": mn.get("summary", ""),
        "decisions": mn.get("decisions", []),
        "open_issues": mn.get("open_issues", []),
        "speaking_stats": mn.get("speaking_stats", []),
    }}
    for seg in doc["transcript"]:
        out[f"{base}/segments/{seg['seg_id']}"] = seg
    for t in mn.get("action_items", []):
        out[f"groups/{gid}/todos/{t['todo_id']}"] = {**t, "meeting_id": mid}
    return out


def load_docs(meetings_dir):
    """讀本機所有會議 JSON。"""
    docs = {}
    for f in sorted(glob.glob(os.path.join(meetings_dir, "*.json")), key=os.path.getmtime):
        try:
            docs.update(meeting_to_docs(json.load(open(f, encoding="utf-8"))))
        except Exception as e:
            print(f"[網頁] 讀不了 {os.path.basename(f)}：{e}")
    return docs


def load_names(names_db):
    """代號 → 名字。每次請求重新開一次連線（伺服器是多執行緒）。"""
    if not names_db or not os.path.exists(names_db):
        return {}
    con = sqlite3.connect(names_db)
    try:
        rows = con.execute("SELECT code, name, aliases FROM pseudonyms").fetchall()
    finally:
        con.close()
    return {code: name for code, name, _ in rows}


def make_handler(meetings_dir, names_db=None):
    class H(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/docs":
                body = json.dumps(load_docs(meetings_dir), ensure_ascii=False)
                return self._send(200, body.encode("utf-8"), "application/json; charset=utf-8")
            if path == "/api/names":
                body = json.dumps(load_names(names_db), ensure_ascii=False)
                return self._send(200, body.encode("utf-8"), "application/json; charset=utf-8")
            if path in ("/", "/index.html"):
                with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            self._send(404, "找不到".encode("utf-8"), "text/plain; charset=utf-8")

        def log_message(self, *a):  # 不要每個請求都印一行
            pass

    return H


def start(meetings_dir, port=8080, names_db=None, host="0.0.0.0"):
    """在背景執行緒啟動網頁伺服器。host 改成 127.0.0.1 就只有 Pi 自己看得到。"""
    srv = ThreadingHTTPServer((host, port), make_handler(meetings_dir, names_db))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"[網頁] http://<Pi 的 IP>:{port}  （本機：http://127.0.0.1:{port}）")
    return srv


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/home/admin/c_data", help="跟 main.py 的 --root 一樣")
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args()
    start(os.path.join(a.root, "meetings"), a.port, os.path.join(a.root, "pseudonyms.db"))
    threading.Event().wait()
