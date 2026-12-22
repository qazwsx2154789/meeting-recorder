"""語音辨識 + 說話者標註
用 A 給的方位資料，把每段話標上說話者；同一段裡換人講話時，會在換人的地方切開再分別辨識。
用法：python3 asr_speakers.py 音檔.wav 方位.csv 座位.json 輸出.txt
  方位.csv：每行 time_sec,angle_deg（從錄音開始算的秒數、聲音來源角度）
  座位.json：{"小明": 30, "小華": 150, "阿傑": 270}
"""
import csv, json, sys, time
from collections import Counter

SR = 16000
WIN = 0.5          # 每 0.5 秒判斷一次是誰在講
MAX_DIFF = 45      # 跟最近座位差超過這個角度，就當作不知道是誰
MIN_PIECE = 0.6    # 切出來太短（秒）的片段併回前一段

def angle_diff(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)

def load_directions(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("angle_deg") not in (None, ""):
                rows.append((float(r["time_sec"]), float(r["angle_deg"])))
    return sorted(rows)

def who_between(dirs, seats, t0, t1):
    votes = Counter()
    for t, ang in dirs:
        if t0 <= t < t1:
            name, d = min(((n, angle_diff(ang, a)) for n, a in seats.items()), key=lambda x: x[1])
            if d <= MAX_DIFF:
                votes[name] += 1
    return votes.most_common(1)[0][0] if votes else None

def split_by_speaker(start, end, dirs, seats):
    """把 [start, end] 依說話者切成 [(s, e, 名字), ...]"""
    pieces = []
    t = start
    while t < end:
        t2 = min(t + WIN, end)
        name = who_between(dirs, seats, t, t2)
        if pieces and (name is None or name == pieces[-1][2]):
            pieces[-1][1] = t2                      # 跟上一塊同一人（或不確定）就接起來
        else:
            pieces.append([t, t2, name])
        t = t2
    merged = []
    for p in pieces:                                # 太短的片段併回前一段
        if merged and (p[1] - p[0] < MIN_PIECE):
            merged[-1][1] = p[1]
        else:
            merged.append(p)
    if len(merged) > 1 and merged[0][1] - merged[0][0] < MIN_PIECE:
        merged[1][0] = merged[0][0]
        merged.pop(0)
    return [(s, e, n or "未知") for s, e, n in merged]

def main():
    import soundfile as sf
    import sherpa_onnx, opencc
    wav, dir_csv, seat_json, out_path = sys.argv[1:5]
    S = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
    cc = opencc.OpenCC("s2tw")
    rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=f"{S}/model.int8.onnx", tokens=f"{S}/tokens.txt",
        num_threads=2, language="zh", use_itn=True)
    cfg = sherpa_onnx.VadModelConfig()
    cfg.silero_vad.model = "silero_vad.onnx"
    cfg.silero_vad.min_silence_duration = 0.3
    cfg.silero_vad.min_speech_duration = 0.25
    cfg.silero_vad.max_speech_duration = 8
    cfg.sample_rate = SR
    vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=100)

    samples, sr = sf.read(wav, dtype="float32")
    assert sr == SR, "音檔要先轉成 16 kHz"
    dirs = load_directions(dir_csv)
    seats = json.load(open(seat_json, encoding="utf-8"))

    lines = []
    def handle_segments():
        while not vad.empty():
            seg = vad.front
            s0 = seg.start / SR
            s1 = s0 + len(seg.samples) / SR
            for a, b, name in split_by_speaker(s0, s1, dirs, seats):
                i0, i1 = int((a - s0) * SR), int((b - s0) * SR)
                st = rec.create_stream()
                st.accept_waveform(SR, seg.samples[i0:i1])
                rec.decode_stream(st)
                text = cc.convert(st.result.text)
                if text:
                    lines.append(f"[{a:5.1f}-{b:5.1f}s] {name}：{text}")
                    print(lines[-1], flush=True)
            vad.pop()

    t0 = time.time()
    win = cfg.silero_vad.window_size
    for i in range(0, len(samples), win):
        vad.accept_waveform(samples[i:i + win])
        handle_segments()
    vad.flush()
    handle_segments()
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    dur = len(samples) / SR
    print(f"音訊長度 {dur:.1f} s，處理時間 {time.time() - t0:.1f} s，已存到 {out_path}")

if __name__ == "__main__":
    main()
