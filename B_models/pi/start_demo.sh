#!/bin/bash
# 一行開好 demo 要的所有程式：bash ~/asr/start_demo.sh
# 會開一個叫 demo 的 tmux，裡面四個視窗：
#   llm   7B 伺服器（llama-server，port 8080）
#   rec   A 的接收程式 record_meeting.py，一直等按鍵錄音
#   proc  B 的處理程式 b_pipeline.py --watch，有新錄音就自動做標註和會議紀錄
#   c     C 的螢幕和網頁（port 8000）
# 看畫面：tmux attach -t demo，Ctrl+b 再按 n 切換視窗，Ctrl+b 再按 d 離開
# 全部關掉：tmux kill-session -t demo（關掉後等 5 秒再重開，port 才會釋放）

MODEL=~/models/own/qwen2.5-7b-instruct-q4_0.gguf
C_DIR=~/c_system/C_system
C_ARGS="--b-dir $HOME/meetings --root $HOME/c_data --no-upload --web 8000"   # 8080 給 7B 用了

if tmux has-session -t demo 2>/dev/null; then
    echo "demo 已經在跑了：tmux attach -t demo 看畫面，tmux kill-session -t demo 關掉"
    exit 1
fi

# 鎖頻率，避免過熱（每次開機都會被重設）
echo 1500000 | sudo tee /sys/devices/system/cpu/cpufreq/policy0/scaling_max_freq > /dev/null
mkdir -p ~/meetings

# 每個視窗最後的 exec bash：程式停下來時視窗不會關掉，錯誤訊息還看得到
tmux new-session -d -s demo -n llm "$HOME/llama.cpp/build/bin/llama-server -m $MODEL -t 4 -c 4096 --port 8080; exec bash"
tmux new-window -t demo -n rec  "source ~/venv/bin/activate; cd ~/asr; python3 record_meeting.py; exec bash"
tmux new-window -t demo -n proc "source ~/venv/bin/activate; cd ~/asr; python3 b_pipeline.py --watch; exec bash"
tmux new-window -t demo -n c    "source ~/c_env/bin/activate; cd $C_DIR; python3 main.py $C_ARGS; exec bash"
tmux select-window -t demo:rec

echo "已啟動。7B 要載入一兩分鐘，期間就可以先錄音。"
echo "看畫面：tmux attach -t demo（Ctrl+b 再按 n 切換視窗，Ctrl+b 再按 d 離開）"
echo "全部關掉：tmux kill-session -t demo"
