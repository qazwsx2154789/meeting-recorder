# C_system：Pi 上的程式

完整的接線、安裝、跟 B 的交接、執行步驟，請看上一層（`meeting_recorder_C/`）的 `README.md`。

最常用的指令：

```bash
source ~/c_env/bin/activate
cd ~/meeting_recorder_C/C_system
python3 main.py            # 讀 B 的 /home/admin/meetings，開網頁 http://<Pi 的 IP>:8080
python3 main.py --mock-cloud   # 同上，再上傳到本機模擬雲端（測試）
python3 main.py --firebase ~/.secrets/firebase-key.json   # 上傳到 Firebase
```
