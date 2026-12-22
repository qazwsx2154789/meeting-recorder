"""知識蒸餾修復：用原始模型（老師）教剪枝後的模型（學生），補回剪枝損失的能力。
只訓練最後 3 層和 lm_head，其餘凍結；loss 是助理回答部分的 KL(老師‖學生)。
用法（在 A100 server 上，CUDA_VISIBLE_DEVICES=0）：
  python3 heal_kd.py --student qwen2.5-1.5b-prune2 --out qwen2.5-1.5b-prune2-kdtw
  python3 heal_kd.py --student qwen2.5-1.5b-prune4 --out qwen2.5-1.5b-prune4-kdtw
第一版用簡體資料集 shibing624/alpaca-zh（-kd），最後改用繁體的 erhwenkuo/alpaca-data-gpt4-chinese-zhtw（-kdtw）。
"""
import argparse, math, random, time
import torch
import torch.nn.functional as F
from datasets import load_dataset
from transformers import AutoModelForCausalLM, AutoTokenizer

ap = argparse.ArgumentParser()
ap.add_argument("--teacher", default="qwen2.5-1.5b-instruct")
ap.add_argument("--student", required=True, help="剪枝後的模型資料夾")
ap.add_argument("--out", required=True, help="修復完存到哪個資料夾")
ap.add_argument("--dataset", default="erhwenkuo/alpaca-data-gpt4-chinese-zhtw")
ap.add_argument("--steps", type=int, default=800)
ap.add_argument("--lr", type=float, default=2e-5)
args = ap.parse_args()

TEACHER, STUDENT, OUT = args.teacher, args.student, args.out
STEPS, BATCH, MAX_LEN, LR, WARMUP = args.steps, 8, 512, args.lr, 20
torch.manual_seed(0); random.seed(0)

tok = AutoTokenizer.from_pretrained(TEACHER)
teacher = AutoModelForCausalLM.from_pretrained(TEACHER, dtype=torch.bfloat16).cuda().eval()
student = AutoModelForCausalLM.from_pretrained(STUDENT, dtype=torch.float32).cuda()

# 只訓練 lm_head（和 embedding 共用）與最後三層，其餘凍結
for p in student.parameters():
    p.requires_grad = False
for layer in student.model.layers[-3:]:
    for p in layer.parameters():
        p.requires_grad = True
student.lm_head.weight.requires_grad = True
params = [p for p in student.parameters() if p.requires_grad]
print(f"可訓練參數：{sum(p.numel() for p in params) / 1e6:.1f} M")

# 資料：中文指令 → 套上 Qwen 對話格式，只在助理回答的部分算 loss
data = load_dataset(args.dataset, split="train").shuffle(seed=0)
def encode(ex):
    user = ex["instruction"] + (("\n" + ex["input"]) if ex["input"] else "")
    msgs = [{"role": "user", "content": user}]
    prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    full = tok.apply_chat_template(msgs + [{"role": "assistant", "content": ex["output"]}], tokenize=False)
    p_len = len(tok(prompt)["input_ids"])
    ids = tok(full)["input_ids"][:MAX_LEN]
    mask = [0] * min(p_len, len(ids)) + [1] * max(0, len(ids) - p_len)
    return ids, mask

def batches():
    i = 0
    while True:
        rows = [encode(data[(i + k) % len(data)]) for k in range(BATCH)]
        i += BATCH
        L = max(len(r[0]) for r in rows)
        ids = torch.full((BATCH, L), tok.pad_token_id)
        att = torch.zeros((BATCH, L), dtype=torch.long)
        msk = torch.zeros((BATCH, L))
        for b, (x, m) in enumerate(rows):
            ids[b, :len(x)] = torch.tensor(x)
            att[b, :len(x)] = 1
            msk[b, :len(m)] = torch.tensor(m, dtype=torch.float)
        yield ids.cuda(), att.cuda(), msk.cuda()

opt = torch.optim.AdamW(params, lr=LR, weight_decay=0.0)
sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / WARMUP)
                                          * 0.5 * (1 + math.cos(math.pi * s / STEPS)))
student.train()
t0 = time.time()
for step, (ids, att, msk) in zip(range(STEPS), batches()):
    with torch.no_grad():
        t_logits = teacher(input_ids=ids, attention_mask=att).logits[:, :-1].float()
    with torch.autocast("cuda", dtype=torch.bfloat16):
        s_logits = student(input_ids=ids, attention_mask=att).logits[:, :-1]
    t_logp = F.log_softmax(t_logits, -1)
    s_logp = F.log_softmax(s_logits.float(), -1)
    kl = (t_logp.exp() * (t_logp - s_logp)).sum(-1)       # 每個位置的 KL(老師‖學生)
    m = msk[:, 1:]                                        # 位置 t 預測的是第 t+1 個 token
    loss = (kl * m).sum() / m.sum().clamp(min=1)
    opt.zero_grad(set_to_none=True)
    loss.backward()
    torch.nn.utils.clip_grad_norm_(params, 1.0)
    opt.step(); sched.step()
    if step % 20 == 0 or step == STEPS - 1:
        print(f"step {step:4d}  KD loss {loss.item():.4f}  lr {sched.get_last_lr()[0]:.2e}  {time.time() - t0:.0f}s", flush=True)

student.eval()
student.to(torch.bfloat16).save_pretrained(OUT)
tok.save_pretrained(OUT)
print(f"已存到 {OUT}")

msgs = [{"role": "user", "content": "請用一句話說明什麼是會議紀錄。"}]
text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
inputs = tok(text, return_tensors="pt").to("cuda")
with torch.no_grad():
    out = student.generate(**inputs, max_new_tokens=60, do_sample=False)
print(tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True))
