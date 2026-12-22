"""斷線補傳實驗（文件中 C 負責的實驗）的模擬版。

20 次：每次上傳一場會議，上傳到一半拔網路，隨機斷 10–120 秒後恢復。
另外有 15% 的請求「雲端寫成功但回覆掉了」（最容易產生重複的情況）。

比較兩種做法：
  A. 本系統：固定文件 ID ＋ set()      → 預期 遺失 0、重複 0
  B. 對照組：每次重傳都 add() 產生新 ID → 會出現重複

指標：資料遺失筆數、重複筆數、恢復網路後補傳完成時間（秒，模擬時鐘）。
真機實驗時，把 MockCloud 換成 FirestoreBackend、改成真的拔網路線即可。
"""
import copy
import json
import os
import random
import tempfile
import uuid

from backends import MockCloud, NetworkError
from offline_queue import OfflineQueue, meeting_to_writes

ROUNDS = 20
CHECK_INTERVAL = 30   # 秒，佇列空時的檢查間隔
RETRY_INTERVAL = 5    # 秒，佇列還有東西時的重試間隔
PER_WRITE_S = 0.15    # 每筆上傳大約花的時間（模擬）
LOST_ACK = 0.15

base = json.load(open(os.path.join(os.path.dirname(__file__), "..", "mock", "mock_meeting_output.json"), encoding="utf-8"))
rng = random.Random(42)


def make_meeting(i):
    m = copy.deepcopy(base)
    old = m["meeting"]["meeting_id"]
    new = f"2026-12-21-g3-{i:03d}"
    return json.loads(json.dumps(m, ensure_ascii=False).replace(old, new))


class SimNet:
    """模擬網路：在第 cut_after 筆寫入後斷線，斷 down_s 秒。"""

    def __init__(self, cloud, cut_after, down_s):
        self.cloud, self.cut_after, self.down_s = cloud, cut_after, down_s
        self.t = 0.0
        self.n = 0
        self.down_from = None

    def online(self):
        return self.down_from is None or self.t >= self.down_from + self.down_s

    def tick(self):
        self.t += PER_WRITE_S
        if self.n == self.cut_after and self.down_from is None:
            self.down_from = self.t
        if not self.online():
            raise NetworkError("offline")
        self.n += 1


class IdempotentClient:   # A：本系統
    def __init__(self, net):
        self.net = net

    def set_doc(self, path, data, merge=False):
        self.net.tick()
        self.net.cloud.set_doc(path, data, merge=merge)


class AddClient:          # B：對照組，每次都產生新 ID
    def __init__(self, net):
        self.net = net

    def set_doc(self, path, data, merge=False):
        self.net.tick()
        coll = path.rsplit("/", 1)[0]
        self.net.cloud.set_doc(f"{coll}/{uuid.uuid4().hex[:8]}", data)


def run(client_cls):
    lost = dup = 0
    catchup = []
    for i in range(1, ROUNDS + 1):
        tmp = tempfile.mkdtemp()
        cloud = MockCloud(os.path.join(tmp, "cloud.json"), lost_ack_rate=LOST_ACK, seed=rng.random())
        q = OfflineQueue(os.path.join(tmp, "q.db"))
        m = make_meeting(i)
        expected = {p for p, _, mg in meeting_to_writes(m) if not mg}
        q.enqueue_meeting(m)

        net = SimNet(cloud, cut_after=rng.randint(2, 18), down_s=rng.uniform(10, 120))
        client = client_cls(net)
        # 背景程式：有待上傳就每 RETRY_INTERVAL 秒重試，直到佇列清空
        while q.pending():
            q.flush(client)
            if q.pending():
                net.t += RETRY_INTERVAL
        back_at = net.down_from + net.down_s if net.down_from is not None else net.t
        catchup.append(max(0.0, net.t - back_at))

        got = [p for p in cloud.docs if p.startswith("groups/")]
        seg_docs = [cloud.docs[p] for p in got if "/segments/" in p]
        seg_ids = [d["seg_id"] for d in seg_docs]
        lost += len({s["seg_id"] for s in m["transcript"]} - set(seg_ids))
        dup += len(seg_ids) - len(set(seg_ids))
        if client_cls is IdempotentClient:
            lost += len(expected - set(got))
    return lost, dup, catchup


for name, cls in [("A 本系統（固定 ID＋set）", IdempotentClient), ("B 對照組（add 新 ID）", AddClient)]:
    rng.seed(42)
    lost, dup, cu = run(cls)
    print(f"{name}：{ROUNDS} 次斷線｜遺失 {lost} 筆｜重複 {dup} 筆｜"
          f"恢復後補傳時間 平均 {sum(cu)/len(cu):.1f} 秒、最長 {max(cu):.1f} 秒")
