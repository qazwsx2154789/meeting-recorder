# ESP32 收音與發言者判斷（呂紀緯）

ESP32-S3 同時收三支麥克風，每 0.1 秒比較音量，最大聲的那支就是發言者。燈環亮出發言者的顏色，按鍵控制開始和結束；聲音和發言者經 UART 送到樹莓派，由接收程式存成 B 要的 WAV 和 CSV。

## 檔案

```
firmware/meeting_recorder/   正式版韌體
receiver/
  record_meeting.py          樹莓派接收程式（Python，pyserial）
  record_windows.ps1         Windows 測試用接收程式
tests/                       硬體測試程式，接線時依序使用
```

## 硬體

| 零件 | 數量 |
|---|---|
| ESP32-S3-DevKitC-1（WROOM-1） | 1 |
| INMP441 I2S 數位麥克風 | 3 |
| WS2812 LED 燈環（12 顆） | 1 |
| 按鍵模組（OUT、VCC、GND） | 1 |
| 麵包板、杜邦線 | — |

## 接線

| 元件 | 腳位 | 接到 ESP32 |
|---|---|---|
| 麥克風 1、2、3 | VDD / GND | 3V3 / GND |
| 麥克風 1、2、3 | SCK / WS | GPIO4 / GPIO5（三支共用） |
| 麥克風 1、2 | SD | GPIO6 |
| 麥克風 3 | SD | GPIO7 |
| 麥克風 1、3 | L/R | GND（左聲道） |
| 麥克風 2 | L/R | 3V3（右聲道） |
| 燈環 | V / G / DI | 5V / GND / GPIO17 |
| 按鍵 | OUT / VCC / GND | GPIO12 / 3V3 / GND（不可接 5V） |

麥克風 3 用第二組 I2S（I2S1，從屬模式）。它的時脈由程式在晶片內部接到 GPIO4、GPIO5，不需要另外接線。

## 燒錄

課程指定版本：

- Arduino IDE 1.8.19（不要用 2.x）
- esp32 開發板套件 2.0.14（用舊版 `driver/i2s.h`）
- 開發板選 **ESP32S3 Dev Module**

用 USB 線接 ESP32 標示 **UART** 的孔，開啟 `firmware/meeting_recorder/meeting_recorder.ino` 上傳。Windows 若出現 `Wrong boot mode (0x8)`，請把 CP210x 驅動更新到 11.x 以上。

## 接收程式

樹莓派：

```bash
sudo apt install -y python3-serial
sudo usermod -aG dialout $USER     # 做完要重新開機
python3 record_meeting.py --seconds 10   # 測試：不用按鍵，直接錄 10 秒
python3 record_meeting.py                # 正式：按一下按鍵開始，再按一下結束
```

檔案存在 `~/meetings`，錄音中檔名帶 `.part`，完整存好才改名。漏掉的封包會補上靜音，時間不會跑掉。

Windows 測試：

```powershell
powershell -ExecutionPolicy Bypass -File receiver\record_windows.ps1 -Seconds 10
```

## 燈環

| 燈 | 意思 |
|---|---|
| 一顆藍燈 | 待機 |
| 一顆白燈 | 錄音中，沒人講話 |
| 4 顆紅 / 綠 / 黃 | 麥克風 1 / 2 / 3 在講 |

## 傳輸格式

921600 baud，每 0.1 秒一包，共 3214 位元組，數字都是低位元組在前：

| 位置 | 大小 | 內容 |
|---|---|---|
| 0 | 4 | 固定開頭 `A5 5A 4D 52` |
| 4 | 4 | 流水號，每包加 1 |
| 8 | 2 | 座位代號：30、150、270 |
| 10 | 1 | 旗標：第 0 位元 = 有人說話，第 1 位元 = 錄音中 |
| 11 | 1 | 麥克風編號 1–3 |
| 12 | 3200 | 聲音：1600 個 16 位元整數，16 kHz |
| 3212 | 2 | 檢查碼（算法見 `record_meeting.py` 的 `checksum()`） |

## 發言者判斷

- **有人說話**：最大聲的麥克風，音量超過自己背景音的 3 倍
- **換人**：新的麥克風比目前發言者大聲 1.3 倍，而且連續 2 次（0.2 秒）
- 晚一包送出：確定換人時，前 0.1 秒也算給新的人
- 換人時聲音淡入淡出 20 毫秒，避免「啪」一聲

這些數字在 `meeting_recorder.ino` 開頭的 `VOICE_RATIO`、`SWITCH_RATIO`、`SWITCH_COUNT` 調整，三支麥克風的錄音音量在 `GAIN`。

## 測試程式

接線時依序使用，每個都用 115200 baud 的序列埠監控視窗看結果：

| 程式 | 用途 |
|---|---|
| `step0_board_led` | 板上 RGB LED（GPIO38）閃爍，確認燒錄正常 |
| `step1_one_mic` | 單支麥克風音量，拍手確認有反應 |
| `step2_three_mics` | 三支麥克風同時收音 |
| `step3_ring_button` | 燈環繞圈，按鍵切換顏色 |
| `step4_who_speaks` | 以文字印出現在是誰在講 |
| `check_wiring` | 檢查各腳位和 I2S 有沒有接對 |
| `check_sync` | 把麥克風 1 的資料同時送進兩組 I2S，量兩組的時間差 |
| `check_button` | 按下按鍵時印出哪一支腳有變化 |
