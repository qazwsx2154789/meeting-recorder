"""假 B：B 的模型還沒好之前，用模擬 JSON 假裝 B 一段一段交檔。

  python3 fake_b.py exchange/inbox ../mock/mock_meeting_output.json [每段幾句] [間隔秒]

每段只含逐字稿（part 檔），最後交一份完整的會議紀錄。
也示範 B 該怎麼寫檔：先寫 .tmp，寫完再 os.replace 改名。
"""
import json
import os
import sys
import time


def write_atomic(path, doc):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)  # 改名是一瞬間完成的，C 不會讀到一半


def main():
    inbox = sys.argv[1] if len(sys.argv) > 1 else "exchange/inbox"
    src = sys.argv[2] if len(sys.argv) > 2 else "../mock/mock_meeting_output.json"
    per = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    gap = float(sys.argv[4]) if len(sys.argv) > 4 else 2.0
    os.makedirs(inbox, exist_ok=True)

    full = json.load(open(src, encoding="utf-8"))
    mid = full["meeting"]["meeting_id"]
    segs = full["transcript"]
    for i in range(0, len(segs), per):
        part = {"meeting": full["meeting"], "participants": full["participants"],
                "transcript": segs[i:i + per]}
        name = f"{mid}_part{i // per + 1:03d}.json"
        write_atomic(os.path.join(inbox, name), part)
        print(f"[假B] 交出 {name}（{len(part['transcript'])} 句）")
        time.sleep(gap)
    write_atomic(os.path.join(inbox, f"{mid}_final.json"), full)
    print(f"[假B] 交出 {mid}_final.json（完整紀錄）")


if __name__ == "__main__":
    main()
