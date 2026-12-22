#!/bin/bash
# 把 Hugging Face 格式的模型資料夾轉成 GGUF，再量化成 4-bit（Q4_0），給樹莓派上的 llama.cpp 用
# 用法：bash to_gguf.sh qwen2.5-1.5b-prune2-kdtw
# 產生：qwen2.5-1.5b-prune2-kdtw-q4_0.gguf
set -e
LLAMA=~/course_prune/llama.cpp     # llama.cpp 原始碼資料夾（已編譯），位置不同就改這裡
M=$1
python3 $LLAMA/convert_hf_to_gguf.py $M --outtype f16 --outfile $M-f16.gguf
$LLAMA/build/bin/llama-quantize $M-f16.gguf $M-q4_0.gguf Q4_0
rm $M-f16.gguf
echo "完成：$M-q4_0.gguf"
