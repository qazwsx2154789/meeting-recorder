# 會議發言者記錄器：B 部分（模型）程式碼

B 負責樹莓派 4（8GB）上的所有模型：把 A 傳來的錄音辨識成文字、標出每句是誰說的，再用 7B 語言模型整理成會議紀錄（JSON），交給 C 顯示。全部在樹莓派本機執行，不需要網路。

另外在 A100 server 上做了層剪枝與知識蒸餾修復，比較剪枝模型在樹莓派上的速度與品質。

## 資料流程

```
A：ESP32 ──UART（經 USB 線）──> record_meeting.py（A 寫的接收程式）
                                   │ ~/meetings/meeting_日期_時間.wav  （16 kHz 單聲道）
                                   │ ~/meetings/meeting_日期_時間.csv  （每 0.1 秒是誰在講）
                                   ▼
B：b_pipeline.py --watch（有新錄音就自動處理）
     ├─ 1. asr_speakers.py：語音辨識 + 說話者標註 → meeting_日期_時間_labeled.txt
     └─ 2. llama-server（Qwen2.5-7B Q4_0）：整理成會議紀錄 → meeting_日期_時間.json
                                   ▼
C：讀 ~/meetings 的 .json 和 _labeled.txt，顯示在網頁（port 8000）和 LCD 螢幕
```

兩個輸出檔都先寫成 `.part`，完整寫好才改名，所以 C 不會讀到寫一半的檔案。

## 檔案說明

```
pi/                          放到樹莓派的 ~/asr
  b_pipeline.py              主程式：標註 → 7B 會議紀錄 → 存檔（--watch 自動處理新錄音）
  asr_speakers.py            語音辨識 + 說話者標註
  sv_vad.py                  只做語音辨識（不分說話者），用來單獨測辨識
  start_demo.sh              一行開好 demo 的四個程式（7B、A 接收、B 處理、C 網頁）
  seats.json                 座位代號：{"小明": 30, "小華": 150, "阿傑": 270}
  eval/
    batch_eval_v2.py         批次評估：每個模型 × 每份逐字稿，產生會議紀錄並自動計分
    refs.json                每場會議的標準答案（待辦的負責人與關鍵字）
    transcripts/             模擬會議逐字稿 meeting2–4（已標好說話者）
  tools/
    cer.py                   計算語音辨識的字元錯誤率（CER）
    make_fake_directions.py  拿到 A 的資料前，產生模擬方位資料來測試
server/                      A100 server 上用的
  prune_layers.py            逆序層剪枝（保留最後一層）
  heal_kd.py                 知識蒸餾修復（只訓練最後 3 層 + lm_head）
  to_gguf.sh                 轉成 GGUF 並量化成 Q4_0，給樹莓派用
```

## 各步驟的做法

**1. 語音辨識**（`asr_speakers.py`、`sv_vad.py`）

- 套件：sherpa-onnx 2.0.4
- silero VAD 找出有人說話的段落（安靜超過 0.3 秒就切開，每段最長 8 秒）
- SenseVoice（int8）把每段辨識成文字，再用 OpenCC（`s2tw`）轉成繁體

**2. 說話者標註**（`asr_speakers.py`）

- 每 0.5 秒查一次 A 的 `.csv`（0.5 秒有 5 筆），用多數決決定這 0.5 秒是誰
- 同一個人的接成一塊，換人就在那裡切開，每塊分別送去辨識
- 短於 0.6 秒的塊不單獨保留，併回前一塊：A 的「哪支麥克風最大聲」判斷會短暫亂跳，這樣可以濾掉雜訊。概念和按鈕防彈跳（debounce）一樣
- 代價：緊接著講、短於 0.6 秒的回應（例如「好」）會被算到前一個人頭上。前面有停頓（超過 0.3 秒）的話，VAD 會把它切成獨立的一段，就不受影響

**3. 會議紀錄**（`b_pipeline.py`）

- llama.cpp 的 `llama-server` 載入 Qwen2.5-7B-Instruct（Q4_0），開在 `127.0.0.1:8080`，只有樹莓派自己連得到
- 用 JSON schema 限制輸出格式：summary（摘要）、decisions（決議）、todos（待辦：owner、task、due）、open_issues（待討論）；owner 只能從與會者名單選
- prompt 和 JSON 格式直接從 `eval/batch_eval_v2.py` 讀取，所以 demo 跟評估用的是同一套
- 辨識常錯的字在送給 7B 前先替換（`FIXES`，例如「剪脂」→「剪枝」）

## 實驗結果

**語音辨識**

| 錄音來源 | 字元錯誤率 | 速度 |
|---|---|---|
| 手機錄音（79 秒） | 約 12% | RTF 0.52 |
| A 的 INMP441 麥克風（照稿念的部分） | 約 5%（93 字錯 5 字） | 60 秒錄音 19 秒處理完 |

**說話者標註**

- 模擬方位資料：16 句中 14 句主要說話者正確，錯誤都來自手寫模擬資料的換人時間誤差
- A 的真實資料：照稿念的 6 句全部正確；一段 22 秒的錄音，A 的原始判斷切換 17 次，平滑後剩 7 句，6 句正確

**會議紀錄（樹莓派 4，1.5 GHz，5 份逐字稿共 15 項待辦）**

| 模型 | 待辦（人和事都對） | 待辦（只看內容） | 平均等待 |
|---|---|---|---|
| Qwen2.5-1.5B Q4_0 | 7/15 | 8/15 | 77.6 秒 |
| Qwen2.5-7B Q4_0 | 14/15 | 14/15 | 412 秒 |

Demo 用 7B：品質最好，等待時間在影片中剪掉。評分方式：負責人和答案一樣，而且內容提到答案裡任一個關鍵字，才算對。

**剪枝實驗（Qwen2.5-1.5B，逆序拿掉保留最後一層前的幾層，舊版 prompt，4 場會議共 12 項待辦）**

| 模型 | 待辦正確 | 平均時間 |
|---|---|---|
| 原始 1.5B | 7/12 | 57.2 秒 |
| 剪 2 層 ＋ 蒸餾修復 | 6/12 | 52.1 秒 |
| 剪 2 層，不修復 | 5/12 | 58.7 秒 |
| 剪 4 層 ＋ 蒸餾修復 | 3/12 | 59.7 秒 |
| 剪 4 層，不修復 | 0/12（輸出亂碼） | 66.8 秒 |

結論：剪 2 層加蒸餾，品質接近原模型、速度快約 9%；剪 4 層就太多了。同一個模型重測也可能差 1 題。

**llama-bench（樹莓派 4，Q4_0，4 執行緒，1.5 GHz）**

| 模型 | 讀入速度 pp512（tok/s） | 生成速度 tg128（tok/s） | 大小 |
|---|---|---|---|
| Qwen2.5-1.5B | 17.13 | 3.58 | 886 MiB |
| 1.5B 剪 4 層 | 19.85 | 4.01 | 785 MiB |
| Qwen2.5-7B | 3.27 | 0.79 | 4.2 GB |
| Qwen2.5-1.5B（Q4_K_M） | 7.57 | 3.38 | — |

Q4_0 在樹莓派 4 上比 Q4_K_M 快很多。生成速度主要受記憶體頻寬限制，所以把 CPU 從 1.8 GHz 鎖到 1.5 GHz 幾乎不影響速度，卻能避免沒有風扇時過熱降速。

## 下載模型

模型檔太大，沒有放在壓縮檔裡。除了剪枝後的模型（自己做的，要用 `server/` 的程式重新產生），其他都可以自己下載。

**1. 語音辨識：SenseVoice（約 1 GB，實際只用到其中的 `model.int8.onnx`）**

```bash
cd ~/asr
wget https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17.tar.bz2
tar xvf sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17.tar.bz2
rm sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17.tar.bz2
```

**2. 找出說話段落：silero VAD（約 2 MB）**

```bash
cd ~/asr
wget https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx
```

**3. 會議紀錄：Qwen2.5-7B-Instruct，Q4_0（約 4.4 GB）**

Qwen 官方在 Hugging Face 的 `Qwen/Qwen2.5-7B-Instruct-GGUF` 提供已經量化好的版本，Q4_0 被切成兩個檔案。下載後用 llama.cpp 合併成一個，檔名跟程式裡的設定一樣：

```bash
pip install -U huggingface_hub
mkdir -p ~/models/own && cd ~/models/own
hf download Qwen/Qwen2.5-7B-Instruct-GGUF --include "qwen2.5-7b-instruct-q4_0*.gguf" --local-dir .
~/llama.cpp/build/bin/llama-gguf-split --merge qwen2.5-7b-instruct-q4_0-00001-of-00002.gguf qwen2.5-7b-instruct-q4_0.gguf
```

也可以直接到 Hugging Face 網頁下載這兩個檔案。我們實際用的版本，是在 server 上從原始模型自己轉換、量化的（`server/to_gguf.sh`），結果是一樣的 Q4_0 格式。

**4. 剪枝實驗：Qwen2.5-1.5B-Instruct（選用）**

只有要重做剪枝實驗才需要。在 server 上下載 Hugging Face 的原始模型 `Qwen/Qwen2.5-1.5B-Instruct`，再依序執行 `server/` 的三個程式（見下方「剪枝流程」）。

## 在樹莓派上執行

環境：Raspberry Pi OS 64-bit，Python 虛擬環境 `~/venv`。

```bash
source ~/venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` 依程式碼實際用到的套件整理：sherpa-onnx 2.0.4、soundfile、numpy、opencc、pyserial。`server/` 的剪枝程式另有自己的 `server/requirements.txt`。

模型放的位置：

```
~/asr/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/   SenseVoice（sherpa-onnx 官方 release）
~/asr/silero_vad.onnx                                       silero VAD
~/models/own/qwen2.5-7b-instruct-q4_0.gguf                  7B 會議紀錄模型
~/llama.cpp/build/bin/llama-server                          llama.cpp 編譯好的伺服器
```

Demo：

```bash
bash ~/asr/start_demo.sh      # 開好全部程式
tmux attach -t demo           # 看畫面
```

然後按 ESP32 的按鍵開始錄音，再按一次結束，其餘全部自動完成。

只處理一場：`python3 b_pipeline.py ~/meetings/meeting_xxx.wav`

批次評估：`cd ~/asr/eval && python3 batch_eval_v2.py ~/models/own/qwen2.5-1.5b-instruct-q4_0.gguf ~/models/own/qwen2.5-7b-instruct-q4_0.gguf`

## 剪枝流程（A100 server）

```bash
python3 prune_layers.py --dst qwen2.5-1.5b-prune2 --drop 25 26
python3 heal_kd.py --student qwen2.5-1.5b-prune2 --out qwen2.5-1.5b-prune2-kdtw
bash to_gguf.sh qwen2.5-1.5b-prune2-kdtw
```

環境：PyTorch 2.15、transformers 5.27、單張 A100。蒸餾設定：800 步、batch 8、最長 512 token、學習率 2e-5（前 20 步 warmup，之後 cosine）。

## 限制

- 說話者是用「哪支麥克風最大聲」判斷，不是量測聲音方向；兩人同時講話時只會標其中一人
- 緊接著講、短於 0.6 秒的短句會被算到前一個人頭上；如果那句是在認領工作（例如「我來」），待辦的負責人可能會錯
- 專業詞容易辨識成同音字（剪枝→剪脂），目前用固定的替換表修正
- 7B 一場會議要約 5–7 分鐘，適合會後整理，不適合即時顯示
