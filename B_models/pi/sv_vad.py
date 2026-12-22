import sys, time
import soundfile as sf
import sherpa_onnx
import opencc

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
cfg.sample_rate = 16000
vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=100)

samples, sr = sf.read(sys.argv[1], dtype="float32")
assert sr == 16000, "音檔要先轉成 16 kHz"

segs = []
def decode_ready_segments():
    while not vad.empty():
        seg = vad.front
        st = rec.create_stream()
        st.accept_waveform(16000, seg.samples)
        rec.decode_stream(st)
        start = seg.start / 16000
        end = start + len(seg.samples) / 16000
        segs.append((start, end, cc.convert(st.result.text)))
        vad.pop()

t0 = time.time()
win = cfg.silero_vad.window_size
for i in range(0, len(samples), win):
    vad.accept_waveform(samples[i:i + win])
    decode_ready_segments()
vad.flush()
decode_ready_segments()
elapsed = time.time() - t0

for start, end, text in segs:
    print(f"[{start:5.1f}-{end:5.1f}s] {text}")
dur = len(samples) / 16000
print(f"音訊長度 {dur:.1f} s，處理時間 {elapsed:.1f} s，RTF = {elapsed / dur:.3f}")
