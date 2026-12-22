"""去識別化：把姓名換成固定代號（P1、P2…），對照表只存在樹莓派本機。

重點：
- 代號跨會議固定綁同一個人（person_id → 代號），下次開會時才對得回待辦。
- 除了欄位，逐字稿與會議紀錄「內文」裡出現的名字也會被換掉。
- 可以替每個人登記別名（綽號、只叫名字等），一起替換。
"""
import copy
import json
import re
import sqlite3

# 會被當作內文、需要替換姓名的欄位
TEXT_KEYS = {"text", "task", "note", "summary", "due_text"}


class PseudonymStore:
    """person_id ↔ 代號 的永久對照表（SQLite，只存在本機）。"""

    def __init__(self, db_path: str):
        self.db = sqlite3.connect(db_path)
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS pseudonyms (
                   person_id TEXT PRIMARY KEY,
                   code      TEXT UNIQUE NOT NULL,
                   name      TEXT NOT NULL,
                   aliases   TEXT NOT NULL DEFAULT '[]')"""
        )
        self.db.commit()

    def code_for(self, person_id: str, name: str, aliases=None) -> str:
        row = self.db.execute(
            "SELECT code, aliases FROM pseudonyms WHERE person_id=?", (person_id,)
        ).fetchone()
        if row:
            code = row[0]
            # 名字或別名有更新時一併記下
            merged = sorted(set(json.loads(row[1])) | set(aliases or []))
            self.db.execute(
                "UPDATE pseudonyms SET name=?, aliases=? WHERE person_id=?",
                (name, json.dumps(merged, ensure_ascii=False), person_id),
            )
        else:
            n = self.db.execute("SELECT COUNT(*) FROM pseudonyms").fetchone()[0]
            code = f"P{n + 1}"
            self.db.execute(
                "INSERT INTO pseudonyms VALUES (?,?,?,?)",
                (person_id, code, name, json.dumps(aliases or [], ensure_ascii=False)),
            )
        self.db.commit()
        return code

    def person_for_code(self, code: str):
        """代號 → person_id（需要時用來換回真名）。"""
        row = self.db.execute(
            "SELECT person_id FROM pseudonyms WHERE code=?", (code,)
        ).fetchone()
        return row[0] if row else None

    def all_names(self):
        """回傳 [(要替換的字串, 代號)]，已依長度由長到短排序，避免短名字先被換掉。"""
        pairs = []
        for _, code, name, aliases in self.db.execute("SELECT * FROM pseudonyms"):
            for s in [name, *json.loads(aliases)]:
                if s:
                    pairs.append((s, code))
        return sorted(pairs, key=lambda p: -len(p[0]))


def _replace_names(text: str, pairs) -> str:
    if not text or not pairs:
        return text
    lookup = dict(pairs)
    pattern = re.compile("|".join(re.escape(s) for s, _ in pairs))
    return pattern.sub(lambda m: lookup[m.group(0)], text)


def _walk(obj, id_map, pairs):
    """遞迴處理整份 JSON：person_id 換代號、文字欄位換名字。"""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "name":
                continue  # 姓名欄位直接拿掉
            if k in ("person_id", "speaker_id", "owner_id") and v in id_map:
                out[k] = id_map[v]
            elif k == "overlap_speakers":
                out[k] = [id_map.get(x, x) for x in v]
            elif k in TEXT_KEYS and isinstance(v, str):
                out[k] = _replace_names(v, pairs)
            elif k == "points" and isinstance(v, list):
                out[k] = [_replace_names(x, pairs) for x in v]
            else:
                out[k] = _walk(v, id_map, pairs)
        return out
    if isinstance(obj, list):
        return [_walk(x, id_map, pairs) for x in obj]
    return obj


def deidentify(meeting: dict, store: PseudonymStore, aliases=None) -> dict:
    """回傳一份新的、去識別化後的會議資料（不改動原本的 dict）。

    aliases: {person_id: ["綽號", ...]}
    """
    aliases = aliases or {}
    id_map = {
        p["person_id"]: store.code_for(p["person_id"], p["name"], aliases.get(p["person_id"]))
        for p in meeting["participants"]
    }
    result = _walk(copy.deepcopy(meeting), id_map, store.all_names())
    result["meeting"]["deidentified"] = True
    return result


def find_leftover_names(doc: dict, store: PseudonymStore):
    """存檔前的保險檢查：找出去識別化後還殘留的名字。"""
    blob = json.dumps(doc, ensure_ascii=False)
    return [s for s, _ in store.all_names() if s in blob]
