# MIAT 方法論：GRAFCET 高階合成版

依課程的 MIAT 方法論（IDEF0 → GRAFCET → 高階合成 → 驗證），把呂紀緯負責的 ESP32 主程式與樹莓派接收程式重新合成為 GRAFCET 控制器。行為與原版完全相同（見 `sim/` 的等價性測試）。

| 資料夾 | 內容 |
|---|---|
| `firmware/meeting_recorder_grafcet/` | ESP32 韌體：`grafcet.h` 是 G1、G13、G14 的控制器，`.ino` 是硬體相關的函式（沿用原版） |
| `receiver/record_meeting_grafcet.py` | 接收程式：G2 的控制器，資料處理沿用 `A_esp32/receiver/record_meeting.py` |
| `sim/` | 等價性測試：GRAFCET 版與原版逐塊／逐位元組比對，以及測試結果 |
| `report/` | 報告的產生程式與 IDEF0、GRAFCET 圖（`diagrams.py` 產生 `img/*.svg`） |

## 編譯與測試

- 韌體：Arduino IDE 1.8.19、esp32 開發板套件 2.0.14，開發板選 ESP32S3 Dev Module。用法與原版相同。
- ESP32 控制器測試（需要 gcc）：
  ```
  cd sim
  gcc -O2 -std=c11 -o test_esp32_equiv test_esp32_equiv.c -lm && ./test_esp32_equiv
  ```
- 接收端測試（需要 pyserial）：
  ```
  python MIAT/sim/test_receiver_equiv.py A_esp32/receiver MIAT/receiver
  ```
  在 repo 根目錄執行。

## 結果

- 編譯：Flash 286,789 bytes（原版 285,761，+0.36%），RAM 68,300 bytes（原版 68,244）。
- ESP32 控制器：300 個情境、230,167 個區塊，封包與燈環輸出與原版完全相同；按鍵 949 次按壓切換次數相同。
- 接收端：120 個情境、330 個檔案逐位元組相同（含漏包、損壞封包、ESP32 重開機）。
- GRAFCET 版韌體尚未燒錄到開發板實測。
