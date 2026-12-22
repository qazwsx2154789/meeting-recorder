import sys, re, opencc
cc = opencc.OpenCC('s2twp')
ref = """好，那我們開始吧。今天主要討論期末專題的進度。小華，你先說一下麥克風那邊的狀況。好。四顆麥克風的同步收音已經測好了，拍手測試的誤差在兩個取樣點以內。不過教室回音有點大，定位偶爾會跳。回音的話，我們可以先在小房間測，demo前再去教室調參數。好，那就這樣決定，先在小房間開發。那模型這邊呢？語音轉文字在樹莓派上可以跑到即時，速度大概是兩倍。但是LLM比較慢，一點五B的模型產生一份紀錄要一分半左右。一分半有點久耶，評審會等不及吧？對，所以我在考慮用零點五B，或是把一點五B剪掉幾層。這個我還要再測，下次開會再決定。好。那待辦事項整理一下：小華，你禮拜五前把定位的誤差數據整理好。阿傑，你週末前把剪枝模型的速度測完。我這邊負責跟老師確認demo的時間。沒問題。好，我週末前給大家。那今天就先這樣，謝謝大家。"""
def norm(t):
    t = cc.convert(t).lower()
    return [c for c in re.sub(r"[^\w]", "", t) if c != "_"]
hyp = open(sys.argv[1]).read()
hyp = re.sub(r"\[[^\]]*\]", "", hyp)
r, h = norm(ref), norm(hyp)
d = list(range(len(h)+1))
for i in range(1, len(r)+1):
    p, d[0] = d[0], i
    for j in range(1, len(h)+1):
        p, d[j] = d[j], min(d[j]+1, d[j-1]+1, p+(r[i-1]!=h[j-1]))
print(f"ref chars={len(r)} hyp chars={len(h)} CER={d[-1]/len(r):.3f}")
