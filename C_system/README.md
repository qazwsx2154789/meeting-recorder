# 會議發言者定位記錄器：C 部分使用說明

負責：小螢幕字幕、Pi 內部網頁、接收 B 的結果、去識別化、離線佇列＋雲端上傳（選用）
硬體：Raspberry Pi 4、TJCTM24028-SPI 2.8 吋螢幕（ILI9341）

---

## 1. 整體流程

```
A（ESP32 錄音＋定位）
      │
      ▼
B（Pi 上：語音轉文字、認人、LLM 會議紀錄）
      │  寫入 /home/admin/meetings/
      │    meeting_日期_時間_labeled.txt   逐字稿（先出現）
      │    meeting_日期_時間.json          會議紀錄（出現＝整場完成）
      ▼
C（Pi 上：main.py）
      ├─ 逐字稿一出現 → 小螢幕顯示字幕（真名）
      ├─ .json 出現   → 去識別化 → 存到 /home/admin/c_data/meetings/（只有代號）
      ├─ Pi 內部網頁  → http://<Pi 的 IP>:8080（畫面上換回真名）
      └─（選用）離線佇列 → Firebase 雲端（也只有代號）
```

B 和 C 跑在**同一台 Pi** 上，用**資料夾交接檔案**，不需要 scp，也不需要 B 的帳號密碼。

### 名字怎麼處理（去識別化）

| 地方 | 看到的 |
|---|---|
| 存在 Pi 上的會議紀錄 `c_data/meetings/*.json` | 只有代號 P1、P2…，句子裡提到的名字也換掉 |
| 網頁的資料傳輸 `/api/docs` | 只有代號 |
| 上傳到雲端的資料（選用） | 只有代號 |
| 代號對照表 `c_data/pseudonyms.db` | 代號 ↔ 名字，**只存在這裡** |
| 小螢幕字幕、網頁畫面 | **真名**（只在顯示時才換回來） |

- 代號依 `config.json` 名單順序固定：小明 P1、小華 P2、阿傑 P3，每場會議都一樣。
- 語音辨識常把名字聽錯，例如「阿傑」被聽成「阿姐」。把聽錯的寫法加進 `config.json` 的 `aliases`，就會一起換成代號，網頁上也會顯示成正確的名字。
- 存檔前會自動檢查：去識別化後還有名字沒換掉，這場就不存，終端機會出現警告。

---

## 2. 資料夾內容

| 位置 | 內容 |
|---|---|
| `README.md` | 這份使用說明 |
| `wiring_diagram.png` | Pi 4 腳位位置＋螢幕接線對照圖 |
| `c-system.service` | 開機自動啟動的設定（第 7 節） |
| `C_system/main.py` | **主程式**：讀 B 的檔案、顯示字幕、去識別化、存檔、開網頁 |
| `C_system/config.json` | 名單、座位角度（**跟 B 用同一份**）、別名 |
| `C_system/web_server.py`、`web/index.html` | Pi 內部網頁 |
| `C_system/b_folder_watcher.py` | 讀 B 的資料夾（只讀，不搬、不刪 B 的檔案） |
| `C_system/b_adapter.py` | 把 B 的格式轉成 C 用的格式 |
| `C_system/deidentify.py` | 去識別化 |
| `C_system/subtitle.py` | 小螢幕字幕（方向、顏色、速度的設定在檔案開頭） |
| `C_system/test_screen.py` | 螢幕點亮測試 |
| `C_system/test_wiring.py` | 白屏診斷：自動試幾種常見接錯 |
| `C_system/test_screen_health.py` | 螢幕健康檢查：直接問晶片、畫紅色方塊 |
| `C_system/offline_queue.py` | 離線佇列：先存 SQLite，有網路才上傳，回覆成功才刪除 |
| `C_system/backends.py` | Firebase 上傳、本機模擬雲端（可製造斷線） |
| `C_system/test_disconnect.py` | 斷線補傳實驗（模擬 20 次） |
| `C_system/demo.py` | 不用 A、B 也能跑的完整模擬流程（含斷網補傳） |
| `C_system/inbox_watcher.py`、`fake_b.py` | 舊交接方式（inbox 資料夾）＋假 B，B 還沒好時測試用 |
| `C_system/examples/` | B 的輸出範例（測試用） |
| `mock/mock_meeting_output.json` | 模擬的完整會議資料（B 的真實輸出出來前用來開發，demo.py、斷線實驗用） |
| `firebase_web/` | （選用）部署到 Firebase Hosting 的雲端網頁 |

---

## 3. 螢幕接線（TJCTM24028-SPI → Pi 4）

**接線前一定要先拔掉 Pi 的電源。** 對照圖見 `wiring_diagram.png`。

### 3.1 怎麼找 Pi 的腳位號碼
- Pi 板子上沒有印號碼，要靠位置數。
- **1 號**在排針**離 USB 最遠**的那一端（板子上「J8」字樣旁），位在兩排中**靠板子中間**的那一排。板子背面看，1 號的焊點是方形的。
- **2 號**在 1 號旁邊，靠板子邊緣的那一排。
- 往 USB 的方向號碼越來越大：靠中間那排是 1、3、5…39，靠邊緣那排是 2、4、6…40。

### 3.2 接線表（只接 8 條）

| 螢幕腳位 | Pi 號碼 | GPIO | 說明 |
|---|---|---|---|
| VCC | 1 | 3.3V | 電源（一直白屏可改接 2 號 5V 試試） |
| GND | 6 | GND | 接地 |
| CS | 24 | GPIO8（CE0） | 晶片選擇 |
| RESET | 22 | GPIO25 | 重置 |
| D/C | 18 | GPIO24 | 指令／資料切換，**一定要接** |
| SDI（MOSI） | 19 | GPIO10 | 畫面資料 |
| SCK | 23 | GPIO11 | 時脈 |
| LED | 17 | 3.3V | 背光 |

- **不接**：SDO，以及觸控的 T_CLK、T_CS、T_DIN、T_DO、T_IRQ，還有模組上 SD 卡那排腳（J2）。
- 唯一例外：跑 `test_screen_health.py` 時，要暫時把 SDO 接到 21 號，跑完可以拔掉。
- 我們的排線顏色（螢幕端從 VCC 開始）：灰、紫、藍、綠、黃、橘、紅、藍…。對應的就是 VCC→1、GND→6、CS→24、RESET→22、D/C→18、SDI→19、SCK→23、LED→17。

### 3.3 開啟 SPI 並測試
```bash
sudo raspi-config        # Interface Options → SPI → Enable
sudo reboot
ls /dev/spidev*          # 要看到 /dev/spidev0.0
cd ~/meeting_recorder_C/C_system
python3 test_screen.py   # 應出現：左上「左上」、紅綠藍色塊、中文字
```

### 3.4 畫面不對時

| 看到的情況 | 處理 |
|---|---|
| 字轉了 90° 或顛倒 | `subtitle.py` 開頭 `ROTATE` 改 1、2、3 |
| 紅藍顛倒 | `SWAP_RB = True` |
| 有畫面但花掉 | `SPI_HZ` 降到 `16_000_000` 或 `8_000_000` |
| 一直白屏 | 跑 `python3 test_wiring.py`，看哪一號出現彩色畫面 |
| 還是白屏 | 跑 `python3 test_screen_health.py`（暫時把 SDO 接到 21 號，跑完 `sudo reboot`） |

**健康檢查的看法**：第 2 步顯示「喚醒前 `08xx` → 喚醒後 `9Cxx`」，代表晶片活著、所有線都接對（讀不到型號 9341 沒關係，副廠晶片常這樣）。這時如果第 3 步畫紅色方塊時螢幕**完全沒變化**，就是液晶面板壞了，要換一片螢幕。

---

## 4. 安裝（Pi 上只需要做一次）

```bash
sudo apt update
sudo apt install -y fonts-noto-cjk python3-venv python3-dev python3-rpi.gpio python3-spidev unzip

python3 -m venv --system-site-packages ~/c_env
source ~/c_env/bin/activate
pip install luma.lcd
pip install firebase-admin      # 只有要上傳 Firebase 才需要

cd ~ && unzip -o meeting_recorder_C.zip
```

- 之後每次開新終端機，都要先 `source ~/c_env/bin/activate`。
- 網頁只用 Python 內建功能，不用另外安裝。

---

## 5. 跟 B 的交接方式

### 5.1 B 的輸出
- 位置：`/home/admin/meetings/`
- 每場會議兩個檔，檔名前半段相同：
  - `meeting_日期_時間_labeled.txt`：逐字稿，每行一句，例如 `[54.4-59.4s] 阿傑：……`。**先出現。**
  - `meeting_日期_時間.json`：會議紀錄，內容有 `summary`、`decisions`、`todos`、`open_issues`。**出現就代表整場處理完了。**
- 結尾是 `.part` 的檔還沒寫完，C 會跳過。

### 5.2 C 怎麼處理
- **只讀不搬**：不移動、不刪除 B 的檔案。處理過哪些檔記在 `c_data/state.db`，重開機也不會重複處理。
- 看到 `_labeled.txt` → 小螢幕顯示字幕。
- 看到 `.json` → 跟同名的逐字稿合起來 → 轉換格式 → 去識別化 → 存到 `c_data/meetings/` → 網頁重新整理就看得到。
- 會議編號從檔名產生：`meeting_20261221_1900` → `2026-12-21-1900`。
- 待辦期限是文字（例如「禮拜五前」），C 會換成日期（12/25）。
- 逐字稿沒有時間戳記也能讀，只是時間軸會用字數估計。

### 5.3 要跟 B 保持一致的
- `config.json` 的名單和座位角度（目前：小明 30°、小華 150°、阿傑 270°）。
- B 的輸出路徑。如果不是 `/home/admin/meetings`，執行時加 `--b-dir 實際路徑`。

---

## 6. 執行

### 6.1 平常使用
```bash
source ~/c_env/bin/activate
cd ~/meeting_recorder_C/C_system
python3 main.py
```
預設讀 `/home/admin/meetings`，資料存在 `/home/admin/c_data`。看到 `[網頁] http://<Pi 的 IP>:8080` 就代表網頁開好了。終端機不能關（或改用第 7 節的開機自動啟動）。

### 6.2 打開網頁
- 同一個網路的筆電或手機：**`http://<Pi 的 IP>:8080`**
- 在 Pi 上：`http://127.0.0.1:8080`
- 注意：
  - port 是 **8080**，不是 8000。
  - 網址前面要打 **`http://`**。Firefox 出現「安全連線失敗」，是它自動改成 https 了。按「繼續前往 HTTP 網站」，或在設定把「僅限 HTTPS 模式」關掉。
  - IP 換了的話，在 Pi 上執行 `hostname -I` 查。

**網頁上有**：
- 會議列表，每場會議的摘要、決議、待辦、尚無結論
- 「誰在什麼時候說話」時間軸（點色塊跳到那一句）、發言比例
- 完整對話內容
- 搜尋：跨會議找關鍵字，輸入名字可以找出某人說過的話和負責的待辦
- 待辦看板：進行中、已逾期，可依負責人篩選

同一個 Wi-Fi 的人都看得到網頁。

### 6.3 只開網頁（不讀新會議）
```bash
python3 web_server.py
```

### 6.4 B 的資料還沒到之前，用範例測試
```bash
mkdir -p ~/test_meetings
cp examples/B_example_2026-12-21-1900.json ~/test_meetings/meeting_20261221_1900.json
python3 main.py --b-dir ~/test_meetings --root ~/c_data_test
```
打開網頁，應該會看到一場 12/21 的會議。

### 6.5 選項

| 參數 | 預設 | 意思 |
|---|---|---|
| `--b-dir 路徑` | `/home/admin/meetings` | B 的輸出資料夾 |
| `--root 路徑` | `/home/admin/c_data` | C 的資料夾（會議紀錄、代號對照表、處理狀態） |
| `--web port` | `8080` | 網頁的 port，`--web 0` 不開網頁 |
| `--config 檔案` | `config.json` | 名單、座位、別名 |
| `--firebase 金鑰路徑` | 不上傳 | 上傳到 Firebase（第 8 節） |
| `--mock-cloud` | 不上傳 | 上傳到本機模擬雲端 `c_data/mock_cloud.json`（測試用） |
| `--inbox` | 讀 B 的資料夾 | 改用舊交接方式：讀 `c_data/inbox/`（搭配 `fake_b.py`） |

### 6.6 其他測試
```bash
python3 demo.py               # 完整模擬流程：字幕 → 去識別化 → 上傳到一半斷網 → 補傳（字幕存成 PNG 在 demo_out/）
python3 test_disconnect.py    # 斷線補傳實驗：20 次斷線，遺失 0、重複 0

# 舊交接方式＋假 B（另開兩個終端機）
python3 main.py --inbox --root ~/c_data_inbox
python3 fake_b.py ~/c_data_inbox/inbox ../mock/mock_meeting_output.json
```

---

## 7. 開機自動啟動（demo 用，不用接鍵盤）

```bash
sudo cp ~/meeting_recorder_C/c-system.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now c-system
systemctl status c-system            # 看有沒有在跑
journalctl -u c-system -f            # 看即時訊息（Ctrl+C 離開）
```
- 停止：`sudo systemctl stop c-system`；取消開機啟動：`sudo systemctl disable c-system`
- 路徑或帳號不一樣時，先改 `c-system.service` 裡的 `User`、`WorkingDirectory`、`ExecStart`。

---

## 8. 雲端上傳（選用）

### 8.1 Pi 端上傳
1. Firebase 主控台建專案 → 專案設定 → 服務帳戶 → 產生新的私密金鑰，存到 Pi 的 `~/.secrets/firebase-key.json`，再執行 `chmod 600 ~/.secrets/firebase-key.json`。不要放進 git，也不要傳到群組。
2. `pip install firebase-admin`
3. 執行：`python3 main.py --firebase ~/.secrets/firebase-key.json`
4. 先測試可以用 `--mock-cloud`，資料會寫到 `c_data/mock_cloud.json`。

**離線佇列怎麼運作**
- 每場會議拆成多筆固定路徑的文件，先存進 `c_data/upload_queue.db`。
- 背景程式在佇列空的時候每 30 秒檢查一次，還有東西沒傳完時每 5 秒重試。
- 雲端回覆成功才從佇列刪除，所以斷線不會遺失。
- 一律用固定 ID 加 `set()` 寫入，重傳只會覆寫，不會重複。
- 斷線補傳實驗（`test_disconnect.py`）的結果：遺失 0、重複 0；對照組（每次重傳都產生新 ID）重複 57 筆。

**雲端資料結構**
```
groups/{group_id}/meetings/{meeting_id}                   會議資訊＋紀錄
groups/{group_id}/meetings/{meeting_id}/segments/{seg_id} 逐字稿，一句一份
groups/{group_id}/todos/{todo_id}                         待辦（跨會議追蹤）
```

### 8.2 雲端網頁（`firebase_web/`）
- 在**電腦上**部署到 Firebase Hosting，步驟見 `firebase_web/README.md`。
- 要用 Google 帳號登入，`firestore.rules` 只讓名單上的組員讀取，網頁本身不能寫入。
- 對照表只在 Pi 上，所以**雲端網頁只會顯示代號**。要看真名，請用 Pi 內部網頁。
- 沒有填 Firebase 設定時，直接打開 `public/index.html` 會顯示示範資料。

---

## 9. 常見問題

| 問題 | 原因／處理 |
|---|---|
| 網頁「安全連線失敗」 | 網址要打 `http://`，不是 https（見 6.2） |
| 網頁空白 | 在 Pi 上執行 `curl -s http://127.0.0.1:8080/ \| head -3`，有 `<!DOCTYPE html>` 就是瀏覽器問題，按 Ctrl+Shift+R |
| 網頁有畫面但沒有會議 | `curl -s http://127.0.0.1:8080/api/docs` 回傳 `{}`，代表還沒處理過任何 `.json`，先用 6.4 的範例測 |
| 「找不到 /home/admin/meetings」 | B 的資料夾還沒建立，或路徑不同，用 `--b-dir` 指定 |
| 「去識別化後仍有名字沒換掉」 | 把辨識聽錯的寫法加進 `config.json` 的 `aliases`，例如 `"p_jie": ["阿姐"]` |
| 終端機出現「找不到螢幕，改存 PNG」 | 小螢幕沒連上（沒裝 luma.lcd 或 SPI 沒開），網頁照常可用 |
| 剛跑完 `test_screen_health.py`，螢幕或程式怪怪的 | 健康檢查會暫時接管 SPI 腳位，先 `sudo reboot` |
| 字幕更新很慢 | B 跑 7B 模型時 CPU 很忙，屬於正常現象 |
