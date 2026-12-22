"""批次評估：每個模型 × 每份逐字稿，產生會議紀錄並自動計分。
用法：python3 batch_eval_v2.py ~/models/own/*-q4_0.gguf
"""
import glob, json, os, re, subprocess, sys, time, urllib.request
import opencc

LLAMA_SERVER = os.path.expanduser("~/llama.cpp/build/bin/llama-server")
PORT = 8081
ATTENDEES = ["小明", "小華", "阿傑"]
HERE = os.path.dirname(os.path.abspath(__file__))
cc = opencc.OpenCC("s2tw")

SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "maxLength": 80},
        "decisions": {"type": "array", "items": {"type": "string", "maxLength": 60}, "maxItems": 5},
        "todos": {"type": "array", "maxItems": 6, "items": {
            "type": "object",
            "properties": {"owner": {"type": "string", "enum": ATTENDEES},
                           "task": {"type": "string", "maxLength": 40},
                           "due": {"type": "string", "maxLength": 15}},
            "required": ["owner", "task", "due"]}},
        "open_issues": {"type": "array", "items": {"type": "string", "maxLength": 60}, "maxItems": 5},
    },
    "required": ["summary", "decisions", "todos", "open_issues"],
}
RULES = 'decisions 只放大家同意的決定（例如採用哪個方案、時間、地點），不是某個人要去做的工作；凡是某個人要去做的事，一律放進 todos，不要放進 decisions。逐字稿每一行開頭是說話者。如果說話者說「我負責」「我來」「我會」「我去」做某件事，負責人就是這一行的說話者；如果說話者對別人說「某某，你……」，負責人就是被點名的人。每一件被分配或自己認領的工作都要各自列成一項待辦，不要漏掉，也不要合併。範例逐字稿：\n小明：小華，你明天前把投影片做好。\n小華：好。那我負責訂會議室。\n對應的 todos：[{"owner": "小華", "task": "做投影片", "due": "明天前"}, {"owner": "小華", "task": "訂會議室", "due": ""}]'
SYSTEM = ("你是會議記錄助理。請根據逐字稿整理會議紀錄，使用繁體中文。"
          "逐字稿由語音辨識產生，可能有錯字，請依上下文修正，人名以與會者名單為準。"
          "summary 用一句話概括會議；decisions 列出已做成的決定；"
          "todos 列出待辦事項，owner 是負責人，due 是期限（沒提到就留空字串）；"
          "open_issues 列出還沒有結論的議題。只根據逐字稿內容，不要自己編造。" + RULES)

def load_transcript(path):
    lines = []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("音訊長度"):
            continue
        lines.append(re.sub(r"^\[[^\]]*\]\s*", "", line))
    return "\n".join(lines)

def http_json(url, body=None, timeout=600):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))

def wait_ready(proc):
    for _ in range(300):
        if proc.poll() is not None:
            raise RuntimeError("llama-server 啟動失敗")
        try:
            if http_json(f"http://127.0.0.1:{PORT}/health", timeout=2).get("status") == "ok":
                return
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError("llama-server 等太久沒準備好")

def cool_down(limit=60):
    try:
        while True:
            out = subprocess.run(["vcgencmd", "measure_temp"], capture_output=True, text=True).stdout
            temp = float(re.search(r"[\d.]+", out).group())
            if temp < limit:
                return
            print(f"  溫度 {temp:.1f}°C，等待降溫...", flush=True)
            time.sleep(10)
    except Exception:
        return

def summarize(transcript):
    body = {
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": f"與會者：{'、'.join(ATTENDEES)}\n\n逐字稿：\n{transcript}"}],
        "temperature": 0, "repeat_penalty": 1.1, "cache_prompt": False, "max_tokens": 400,
        "response_format": {"type": "json_schema", "json_schema": {"name": "minutes", "schema": SCHEMA}},
    }
    t0 = time.time()
    resp = http_json(f"http://127.0.0.1:{PORT}/v1/chat/completions", body)
    elapsed = time.time() - t0
    content = resp["choices"][0]["message"]["content"]
    try:
        minutes = json.loads(content)
    except json.JSONDecodeError:
        minutes = None
    return minutes, content, elapsed, resp.get("usage", {})

def score(minutes, ref):
    """回傳 (找到的待辦數, 待辦內容對但不管負責人的數量, 標準答案總數)"""
    todos = []
    if minutes:
        for t in minutes.get("todos", []):
            todos.append((t.get("owner", ""), cc.convert(t.get("task", ""))))
    hit = task_hit = 0
    for r in ref["todos"]:
        match = [o for o, task in todos if any(k in task for k in r["keywords"])]
        if match:
            task_hit += 1
            if r["owner"] in match:
                hit += 1
    return hit, task_hit, len(ref["todos"])

def main():
    models = sys.argv[1:]
    refs = json.load(open(os.path.join(HERE, "refs.json"), encoding="utf-8"))
    tfiles = sorted(glob.glob(os.path.join(HERE, "transcripts", "*.txt")))
    os.makedirs(os.path.join(HERE, "results_v2"), exist_ok=True)
    table = []
    for model in models:
        name = os.path.basename(model).replace("-q4_0.gguf", "")
        print(f"\n=== {name} ===", flush=True)
        cool_down()
        proc = subprocess.Popen([LLAMA_SERVER, "-m", model, "-t", "4", "-c", "4096", "--port", str(PORT)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wait_ready(proc)
            row = {"model": name, "valid": 0, "n": 0, "hit": 0, "task_hit": 0, "total": 0, "time": 0.0, "out_tok": 0}
            for tf in tfiles:
                mid = os.path.basename(tf).replace(".txt", "")
                minutes, raw, elapsed, usage = summarize(load_transcript(tf))
                hit, task_hit, total = score(minutes, refs[mid]) if mid in refs else (0, 0, 0)
                row["n"] += 1
                row["valid"] += minutes is not None
                row["hit"] += hit; row["task_hit"] += task_hit; row["total"] += total
                row["time"] += elapsed; row["out_tok"] += usage.get("completion_tokens", 0)
                print(f"  {mid}: JSON {'✓' if minutes else '✗'}  待辦 {hit}/{total}"
                      f"（內容對 {task_hit}）  {elapsed:.1f} s", flush=True)
                with open(os.path.join(HERE, "results_v2", f"{name}__{mid}.json"), "w", encoding="utf-8") as f:
                    f.write(raw)
            table.append(row)
        finally:
            proc.terminate()
            proc.wait()

    print("\n| 模型 | JSON 有效 | 待辦（人和事都對） | 待辦（只看內容） | 平均時間 (s) | 平均輸出 tokens |")
    print("|---|---|---|---|---|---|")
    for r in table:
        print(f"| {r['model']} | {r['valid']}/{r['n']} | {r['hit']}/{r['total']} | {r['task_hit']}/{r['total']} "
              f"| {r['time'] / r['n']:.1f} | {r['out_tok'] / r['n']:.0f} |")
    json.dump(table, open(os.path.join(HERE, "results_v2", "summary.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
