"""逆序層剪枝：把指定的 decoder 層整層拿掉，保留最後一層。
用法（在 A100 server 上）：
  python3 prune_layers.py --dst qwen2.5-1.5b-prune2 --drop 25 26
  python3 prune_layers.py --dst qwen2.5-1.5b-prune4 --drop 23 24 25 26
Qwen2.5-1.5B 共 28 層（0–27），兩個版本都保留最後一層 27。
"""
import argparse
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

ap = argparse.ArgumentParser()
ap.add_argument("--src", default="qwen2.5-1.5b-instruct", help="原始模型資料夾")
ap.add_argument("--dst", required=True, help="剪完存到哪個資料夾")
ap.add_argument("--drop", type=int, nargs="+", required=True, help="要拿掉的層編號")
args = ap.parse_args()

tok = AutoTokenizer.from_pretrained(args.src)
model = AutoModelForCausalLM.from_pretrained(args.src, dtype=torch.bfloat16)

# 1. 拔層：只留下不在 drop 裡的層
kept = [layer for i, layer in enumerate(model.model.layers) if i not in args.drop]
model.model.layers = torch.nn.ModuleList(kept)

# 2. 重新編號：每層的 layer_idx 要連續，KV cache 才不會錯位
for new_idx, layer in enumerate(model.model.layers):
    layer.self_attn.layer_idx = new_idx
    if hasattr(layer, "layer_idx"):
        layer.layer_idx = new_idx

# 3. 修正 config：層數，以及長度等於層數的欄位
cfg = model.config
cfg.num_hidden_layers = len(kept)
if getattr(cfg, "layer_types", None):
    cfg.layer_types = [t for i, t in enumerate(cfg.layer_types) if i not in args.drop]
cfg.max_window_layers = min(cfg.max_window_layers, len(kept))

model.save_pretrained(args.dst)
tok.save_pretrained(args.dst)
print(f"剩下 {len(kept)} 層，已存到 {args.dst}")

# 4. 簡單測試：剪完還會不會正常講話
if torch.cuda.is_available():
    model.to("cuda").eval()
    msgs = [{"role": "user", "content": "請用一句話說明什麼是會議紀錄。"}]
    text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    inputs = tok(text, return_tensors="pt").to("cuda")
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=60, do_sample=False)
    print(tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True))
