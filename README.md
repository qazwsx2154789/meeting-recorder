# 會議發言者記錄器

嵌入式系統期末專題。三支麥克風錄下會議，樹莓派 4 在本機辨識每句話、標出是誰說的，再用 7B 語言模型整理成摘要、決議和待辦，最後顯示在網頁和螢幕上。全程不需要網路；錄音結束後約 5 分鐘出現在網頁。

## Demo 影片

完整流程（樹莓派畫面）：按鍵錄音 → 標好說話者的逐字稿 → 7B 產生會議紀錄

https://github.com/user-attachments/assets/da36ddd1-762e-42ab-98e7-70a4c337eb36

## 資料流程

![會議發言者記錄器資料流程](docs/data_flow.png)

| 階段 | 做什麼 | 程式碼 |
|---|---|---|
| **收音**（ESP32） | 3 支 INMP441 一人一支，哪支最大聲就是誰在講；燈環即時亮出說話者；經 UART 每 0.1 秒送一包聲音＋說話者 | [`A_esp32/firmware/`](A_esp32/firmware/) |
| **辨識與整理**（樹莓派 4） | 接收程式驗證檢查碼、漏包補靜音，存成 `.wav`＋`.csv` | [`A_esp32/receiver/`](A_esp32/receiver/) |
| | 語音辨識：VAD 切段 → SenseVoice | [`B_models/`](B_models/) |
| | 說話者標註：每 0.5 秒查 `.csv` 多數決，短於 0.6 秒併回前一段 → 逐字稿 | [`B_models/`](B_models/) |
| | 7B 語言模型：Qwen2.5-7B（Q4_0）用 JSON 格式整理成會議紀錄 | [`B_models/`](B_models/) |
| **顯示**（網頁＋螢幕） | 網頁（port 8000）讀 `.json`＋逐字稿，顯示時間軸、發言比例、決議、待辦 | [`C_system/`](C_system/) |
| | LCD 螢幕（SPI）顯示字幕 | [`C_system/`](C_system/) |

使用時只要按一下 ESP32 的按鍵開始錄音，再按一下結束，後面全部自動完成。檔案先寫成 `.part`，寫完才改名，下一階段不會讀到寫一半的檔案。

顯示的程式另外做了去識別化、離線佇列和 Firebase 上傳，Demo 時沒有開啟上傳，見 [`C_system/README.md`](C_system/README.md)。

[`samples/`](samples/) 有一段 60 秒的真實錄音（WAV + CSV），可以直接拿來測語音辨識和說話者標註。

## 分工

| 組員 | 負責 | 程式碼 |
|---|---|---|
| 呂紀緯 | ESP32 韌體、三支麥克風同步收音、發言者判斷、燈環與按鍵、UART 傳輸、樹莓派接收程式 | [`A_esp32/`](A_esp32/) |
| 洪崇祐 | 語音辨識、說話者標註、7B 會議紀錄、剪枝與知識蒸餾實驗、Demo 啟動腳本 | [`B_models/`](B_models/) |
| 王凱德 | LCD 螢幕字幕、網頁、去識別化、離線佇列與 Firebase 上傳 | [`C_system/`](C_system/) |

## 硬體

| 零件 | 用途 |
|---|---|
| ESP32-S3-DevKitC-1（WROOM-1） | 收音、判斷發言者、燈環、按鍵 |
| INMP441 I2S 數位麥克風 ×3 | 一人一支 |
| WS2812 LED 燈環（12 顆） | 顯示發言者 |
| 按鍵模組 | 開始／結束錄音 |
| Raspberry Pi 4 Model B（8GB） | 執行所有模型與網頁 |
| TJCTM24028-SPI 2.8 吋螢幕（ILI9341） | 顯示字幕 |

## 硬體接線

**接線前先拔掉電源。**

```
ESP32-S3 ──┬── 3 支 INMP441 麥克風
           ├── WS2812 燈環
           ├── 按鍵模組
           └── UART 孔 ──Micro-USB 線──► 樹莓派 USB-A 孔
                                         樹莓派 GPIO ──► TJCTM24028 螢幕
```

### ESP32 ↔ 麥克風

三支麥克風的 SCK、WS 接在一起，共用同一組時脈；L/R 決定麥克風走左聲道還是右聲道。

| 麥克風腳位 | 麥克風 1 | 麥克風 2 | 麥克風 3 |
|---|---|---|---|
| VDD | 3V3 | 3V3 | 3V3 |
| GND | GND | GND | GND |
| SCK | GPIO4 | GPIO4 | GPIO4 |
| WS | GPIO5 | GPIO5 | GPIO5 |
| SD | GPIO6 | GPIO6 | GPIO7 |
| L/R | GND（左） | 3V3（右） | GND（左） |

麥克風 1、2 共用 GPIO6，靠 L/R 分成左右聲道。麥克風 3 接第二組 I2S，它的時脈由程式在晶片內部接到 GPIO4、GPIO5，不需要另外接線。

### ESP32 ↔ 燈環、按鍵

| 元件 | 元件腳位 | ESP32 |
|---|---|---|
| WS2812 燈環 | V | 5V |
| | G | GND |
| | DI | GPIO17 |
| 按鍵模組 | OUT | GPIO12 |
| | VCC | 3V3（**不可接 5V**） |
| | GND | GND |

燈環用有 DI 的那一側，DO 不接。燈環接 5V、按鍵接 3V3，兩個不要對調。

### ESP32 ↔ 樹莓派

用 Micro-USB 轉 USB-A 的**資料線**，把 ESP32 標示 **UART** 的孔接到樹莓派任一個 USB-A 孔。ESP32 的電由這條線供應。樹莓派的 Type-C 孔只用來接樹莓派自己的電源。

### 樹莓派 ↔ 螢幕（TJCTM24028-SPI）

| 螢幕腳位 | 樹莓派實體腳位 | GPIO |
|---|---|---|
| VCC | 1 | 3.3V |
| GND | 6 | GND |
| CS | 24 | GPIO8（CE0） |
| RESET | 22 | GPIO25 |
| D/C | 18 | GPIO24 |
| SDI（MOSI） | 19 | GPIO10 |
| SCK | 23 | GPIO11 |
| LED（背光） | 17 | 3.3V |

SDO 和觸控的 T_CLK、T_CS、T_DIN、T_DO、T_IRQ 都不接。腳位 1 在排針離 USB 最遠的那一端：

![樹莓派腳位與螢幕接線](C_system/wiring_diagram.png)

更多細節見 [`A_esp32/README.md`](A_esp32/README.md)（燒錄、測試程式）和 [`C_system/README.md`](C_system/README.md)（螢幕設定、畫面不對時的處理）。

## 執行

**1. ESP32**：用 Arduino IDE 1.8.19 和 esp32 開發板套件 2.0.14 燒錄 `A_esp32/firmware/meeting_recorder`，再用 USB 線把 ESP32 的 UART 孔接到樹莓派。

**2. 樹莓派**：照 [`B_models/README.md`](B_models/README.md) 下載模型、安裝套件，照 [`C_system/README.md`](C_system/README.md) 安裝螢幕和網頁，把 `A_esp32/receiver/record_meeting.py` 複製到 `~/asr`。

**3. 啟動**：

```bash
bash ~/asr/start_demo.sh      # 開好 7B 伺服器、接收程式、辨識處理、字幕和網頁
tmux attach -t demo           # 看畫面
```

網頁在 `http://<樹莓派的 IP>:8000`（7B 伺服器用了 8080，所以 Demo 時網頁改用 8000）。

## 結果

| 項目 | 結果 |
|---|---|
| 三支麥克風同步 | 重新開機 6 次、比對 75 次，兩組 I2S 誤差都是 0 個取樣點 |
| USB 傳輸 | 61.6 秒錄音，漏掉 0 包、壞掉 0 包 |
| 說話者判斷（照稿 6 句） | 6 句全部正確 |
| 語音辨識（照稿念） | 錯字率約 5%，60 秒錄音 19 秒處理完 |
| 會議紀錄（Qwen2.5-7B，15 項待辦） | 14 項正確，每場約 7 分鐘 |
| 會議紀錄（Qwen2.5-1.5B） | 7 項正確，每場約 78 秒 |
| 斷線補傳（20 次斷線） | 遺失 0 筆、重複 0 筆 |

## MIAT 方法論版本

[MIAT/](MIAT/) 依課程的 MIAT 方法論（IDEF0 → GRAFCET → 高階合成），把 ESP32 主程式與樹莓派接收程式重新合成為 GRAFCET 控制器，並附上與原版逐位元比對的等價性測試。

## 限制

- 發言者是看哪支麥克風最大聲，不是量測聲音方向；CSV 的 `angle_deg`（30、150、270）是座位代號
- 兩個人同時講話時只會標其中一人
- 緊接著講、短於 0.6 秒的短句會算到前一個人頭上
- 7B 整理一場會議要 5–7 分鐘，適合會後整理，不適合即時顯示
