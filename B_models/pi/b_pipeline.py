#!/usr/bin/env python3
"""一場會議的完整處理：說話者標註 → 7B 會議紀錄，存到 A 的錄音旁邊。

用法：
  python3 b_pipeline.py                              處理 ~/meetings 裡最新、還沒處理過的那場
  python3 b_pipeline.py ~/meetings/meeting_xxx.wav   處理指定的那場
  python3 b_pipeline.py --watch                      一直等，有新的錄音就自動處理（demo 用）

輸出（跟 A 的 .wav/.csv 放在同一個資料夾、同一個名字）：
  meeting_xxx_labeled.txt   逐字稿（每句前面有說話者）
  meeting_xxx.json          會議紀錄
兩個檔都先寫成 .part，完整寫好才改名，所以 C 只要抓沒有 .part 的檔案。
處理失敗會存 meeting_xxx_error.txt，--watch 模式就不會一直重試同一場。

使用前要先開好 llama-server（port 8080），例如：
  ~/llama.cpp/build/bin/llama-server -m ~/models/own/qwen2.5-7b-instruct-q4_0.gguf -t 4 -c 4096 --port 8080
"""
import glob, json, os, subprocess, sys, time, traceback, urllib.request

ASR_DIR = os.path.expanduser("~/asr")          # asr_speakers.py、模型、seats.json 在這裡
MEET_DIR = os.path.expanduser("~/meetings")    # A 的接收程式存檔的地方
PORT = 8080
FIXES = {"剪脂": "剪枝", "剪子": "剪枝", "錄音黨": "錄音檔", "阿姐": "阿傑"}   # 辨識常錯的字

# 直接沿用評估時（14/15）的 prompt 和 JSON 格式，確保 demo 跟評估一模一樣
sys.path.insert(0, os.path.join(ASR_DIR, "eval"))
from batch_eval_v2 import SYSTEM, SCHEMA, ATTENDEES, load_transcript


def pending():
    """還沒處理、而且 A 已經存好 .wav 和 .csv 的會議，由新到舊"""
    out = []
    for wav in sorted(glob.glob(os.path.join(MEET_DIR, "meeting_*.wav")), reverse=True):
        base = wav[:-4]
        if os.path.exists(base + ".json") or os.path.exists(base + "_error.txt"):
            continue
        if os.path.exists(base + ".csv"):
            out.append(wav)
    return out


def http_json(url, body=None, timeout=900):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def wait_server():
    """等 llama-server 載入完成（剛啟動時會回 503）"""
    for i in range(180):
        try:
            if http_json(f"http://127.0.0.1:{PORT}/health", timeout=2).get("status") == "ok":
                return
        except Exception:
            pass
        if i == 0:
            print("等待 llama-server 準備好...", flush=True)
        time.sleep(2)
    raise RuntimeError(f"連不上 llama-server（port {PORT}），請確認它有開著")


def write_atomic(path, text):
    """先寫 .part，寫完才改名"""
    with open(path + ".part", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".part", path)


def process(wav):
    base = wav[:-4]
    csv_path = base + ".csv"
    if not os.path.exists(csv_path):
        raise RuntimeError(f"找不到方位檔 {csv_path}")
    labeled = base + "_labeled.txt"
    print(f"\n處理 {os.path.basename(base)}", flush=True)

    # 1. 說話者標註
    t0 = time.time()
    subprocess.run([sys.executable, "asr_speakers.py", wav, csv_path,
                    os.path.join(ASR_DIR, "seats.json"), labeled + ".part"],
                   cwd=ASR_DIR, check=True)
    text = open(labeled + ".part", encoding="utf-8").read()
    for wrong, right in FIXES.items():
        text = text.replace(wrong, right)
    write_atomic(labeled, text)
    print(f"逐字稿完成：{labeled}（{time.time() - t0:.1f} 秒）", flush=True)

    # 2. 會議紀錄
    wait_server()
    print("產生會議紀錄中，7B 大約要幾分鐘...", flush=True)
    t0 = time.time()
    body = {
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": f"與會者：{'、'.join(ATTENDEES)}\n\n逐字稿：\n{load_transcript(labeled)}"}],
        "temperature": 0, "repeat_penalty": 1.1, "cache_prompt": False, "max_tokens": 400,
        "response_format": {"type": "json_schema", "json_schema": {"name": "minutes", "schema": SCHEMA}},
    }
    content = http_json(f"http://127.0.0.1:{PORT}/v1/chat/completions", body)["choices"][0]["message"]["content"]
    try:
        minutes = json.loads(content)
    except json.JSONDecodeError:
        raise RuntimeError("模型輸出的 JSON 不完整：\n" + content)

    out = base + ".json"
    write_atomic(out, json.dumps(minutes, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(minutes, ensure_ascii=False, indent=2))
    print(f"會議紀錄完成：{out}（{time.time() - t0:.1f} 秒）", flush=True)


def process_safe(wav):
    """--watch 用：失敗時把原因存成 _error.txt，程式繼續等下一場"""
    try:
        process(wav)
    except Exception:
        msg = traceback.format_exc()
        print(msg, flush=True)
        write_atomic(wav[:-4] + "_error.txt", msg)


def main():
    args = sys.argv[1:]
    if args == ["--watch"]:
        print(f"等待新的錄音（{MEET_DIR}），按 Ctrl+C 離開", flush=True)
        while True:
            for wav in pending():
                process_safe(wav)
            time.sleep(5)
    elif args:
        process(os.path.abspath(args[0]))
    else:
        todo = pending()
        if not todo:
            sys.exit(f"{MEET_DIR} 裡沒有還沒處理的會議")
        process(todo[0])


if __name__ == "__main__":
    main()
