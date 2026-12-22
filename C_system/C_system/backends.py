"""雲端後端。

- FirestoreBackend：真正的 Firebase（firebase-admin，走 HTTPS/TLS）。
- MockCloud：本機模擬雲端，存成 JSON 檔，可以人為製造斷線，用來開發與做斷線補傳實驗。

兩者介面相同：set_doc(path, data) / query_open_todos(group_id)。
set_doc 一律用固定的文件 ID 覆寫，所以重傳不會產生重複資料。
"""
import json
import os
import random


class NetworkError(Exception):
    """上傳失敗（沒網路、逾時、連線中斷）。"""


class FirestoreBackend:
    """firebase-admin 版本。需要：pip install firebase-admin，與服務帳戶金鑰檔。

    金鑰只放在樹莓派本機（例如 /home/pi/.secrets/），不要放進 git。
    """

    def __init__(self, key_path: str):
        import firebase_admin
        from firebase_admin import credentials, firestore

        if not firebase_admin._apps:
            firebase_admin.initialize_app(credentials.Certificate(key_path))
        self.db = firestore.client()

    def set_doc(self, path: str, data: dict, merge: bool = False):
        try:
            # set() = 固定 ID 覆寫，重傳安全；merge=True 只更新給的欄位
            self.db.document(path).set(data, merge=merge)
        except Exception as e:  # google.api_core 的各種連線例外
            raise NetworkError(str(e)) from e

    def query_open_todos(self, group_id: str):
        try:
            docs = (
                self.db.collection(f"groups/{group_id}/todos")
                .where("status", "==", "open")
                .stream()
            )
            return [d.to_dict() for d in docs]
        except Exception as e:
            raise NetworkError(str(e)) from e


class MockCloud:
    """本機模擬雲端。

    fail_rate:        每次請求直接失敗的機率（模擬沒網路）
    lost_ack_rate:    「雲端其實寫成功了，但回覆在路上掉了」的機率。
                      這是最容易造成重複資料的情況，用來驗證 set() 的冪等性。
    """

    def __init__(self, path="mock_cloud.json", fail_rate=0.0, lost_ack_rate=0.0, seed=None):
        self.path = path
        self.fail_rate = fail_rate
        self.lost_ack_rate = lost_ack_rate
        self.online = True
        self.rng = random.Random(seed)
        self.write_count = 0  # 雲端實際收到的寫入次數（含重傳）
        self.docs = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.docs = json.load(f)

    def _save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.docs, f, ensure_ascii=False, indent=1)

    def set_doc(self, path: str, data: dict, merge: bool = False):
        if not self.online or self.rng.random() < self.fail_rate:
            raise NetworkError("offline")
        self.docs[path] = {**self.docs.get(path, {}), **data} if merge else data
        self.write_count += 1
        self._save()
        if self.rng.random() < self.lost_ack_rate:
            raise NetworkError("ack lost")  # 寫進去了，但客戶端以為失敗

    def query_open_todos(self, group_id: str):
        if not self.online:
            raise NetworkError("offline")
        prefix = f"groups/{group_id}/todos/"
        # 回傳副本，跟真的 Firestore 一樣：改動不會影響雲端資料
        return [json.loads(json.dumps(d)) for p, d in self.docs.items()
                if p.startswith(prefix) and d.get("status") == "open"]
