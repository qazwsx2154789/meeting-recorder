"""把 B 實際交出的格式，轉成 C 內部用的格式（mock_meeting_output.json 那種）。

B 的會議紀錄（見 B 的交接文件）：
  {"summary": "...", "decisions": [...], "todos": [{"owner","task","due"}], "open_issues": [...]}
B 的逐字稿：每句一行 "[54.4-59.4s] 阿傑：……"
  → 可以放在同一個 JSON 的 "segments"（list）或 "transcript_text"（字串），兩種都接。

C 自己補上 B 沒有的欄位：
  meeting_id（用檔名）、seg_id、todo_id（固定編號，重傳不重複）、person_id、
  字幕顏色、due 換成日期（「禮拜五前」→ 2026-12-25）、發言比例。
"""
import datetime as dt
import re

LINE = re.compile(r"\[\s*([\d.]+)\s*-\s*([\d.]+)\s*s?\s*\]\s*([^：:]{1,20})[：:]\s*(.*)")
LINE_NO_TIME = re.compile(r"^([^：:\[\]]{1,20})[：:]\s*(.+)")
WEEKDAY = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
COLORS = ["#E8743B", "#19A979", "#5899DA", "#BF399E", "#F2B705"]


def parse_transcript(b_doc):
    """回傳 [{start, end, speaker, text}]。"""
    if isinstance(b_doc.get("segments"), list):
        return [
            {"start": float(s["start"]), "end": float(s["end"]),
             "speaker": s.get("speaker"), "text": s["text"]}
            for s in b_doc["segments"]
        ]
    out, t = [], 0.0
    for line in (b_doc.get("transcript_text") or "").splitlines():
        line = line.strip()
        m = LINE.match(line)
        if m:
            out.append({"start": float(m[1]), "end": float(m[2]),
                        "speaker": m[3].strip(), "text": m[4].strip()})
            t = float(m[2])
            continue
        m = LINE_NO_TIME.match(line)
        if m:  # 沒有時間戳記：用字數估計（約每秒 4 字），只用來排順序和算比例
            dur = max(1.0, len(m[2]) / 4)
            out.append({"start": t, "end": t + dur, "speaker": m[1].strip(),
                        "text": m[2].strip(), "approx_time": True})
            t += dur
    return out


def parse_due(text, meeting_date: dt.date):
    """「禮拜五前」「週五」「下週三」「週末前」「明天」→ 日期字串；看不懂就回傳 None。"""
    if not text:
        return None
    t = text.replace("星期", "週").replace("禮拜", "週").replace("周", "週")
    if "明天" in t:
        return (meeting_date + dt.timedelta(days=1)).isoformat()
    if "後天" in t:
        return (meeting_date + dt.timedelta(days=2)).isoformat()
    m = re.search(r"(下)?週([一二三四五六日天])", t)
    if m:
        delta = (WEEKDAY[m[2]] - meeting_date.weekday()) % 7
        if m[1]:
            delta += 7
        return (meeting_date + dt.timedelta(days=delta)).isoformat()
    if "週末" in t:
        delta = (6 - meeting_date.weekday()) % 7  # 當週週日
        return (meeting_date + dt.timedelta(days=delta)).isoformat()
    m = re.search(r"(\d{1,2})[/月](\d{1,2})", t)
    if m:
        d = dt.date(meeting_date.year, int(m[1]), int(m[2]))
        if d < meeting_date:
            d = d.replace(year=d.year + 1)
        return d.isoformat()
    return None


def to_internal(b_doc, meeting_id, roster, group_id, started_at: dt.datetime, seats=None):
    """
    roster: {"小明": "p_ming", "小華": "p_hua", "阿傑": "p_jie"}  名字 → 固定 person_id
    seats:  {"小明": 30, "小華": 150, "阿傑": 270}               跟 B 用同一份座位設定
    """
    seats = seats or {}
    people = [{"person_id": pid, "name": name, "seat_angle_deg": seats.get(name),
               "color": COLORS[i % len(COLORS)]}
              for i, (name, pid) in enumerate(roster.items())]

    segs, talk = [], {pid: 0 for pid in roster.values()}
    for i, s in enumerate(parse_transcript(b_doc), 1):
        pid = roster.get(s["speaker"])
        start_ms, end_ms = round(s["start"] * 1000), round(s["end"] * 1000)
        segs.append({"seg_id": f"{meeting_id}-s{i:04d}", "start_ms": start_ms, "end_ms": end_ms,
                     "speaker_id": pid, "speaker_confidence": None, "direction_deg": None,
                     "overlap": False, "text": s["text"]})
        if pid:
            talk[pid] += end_ms - start_ms
    total = sum(talk.values()) or 1

    day = started_at.date()
    todos = []
    for i, t in enumerate(b_doc.get("todos", []), 1):
        todos.append({"todo_id": f"{meeting_id}-t{i:02d}",
                      "owner_id": roster.get(t.get("owner"), t.get("owner")),
                      "task": t.get("task", ""),
                      "due": parse_due(t.get("due"), day),
                      "due_text": t.get("due"),
                      "status": "open", "source_seg_ids": []})

    end_ms = max((s["end_ms"] for s in segs), default=0)
    return {
        "schema_version": "0.2-from-B",
        "meeting": {"meeting_id": meeting_id, "group_id": group_id, "device_id": "pi4-01",
                    "started_at": started_at.isoformat(),
                    "ended_at": (started_at + dt.timedelta(milliseconds=end_ms)).isoformat(),
                    "duration_ms": end_ms, "previous_meeting_id": None, "deidentified": False},
        "participants": people,
        "transcript": segs,
        "minutes": {
            "summary": b_doc.get("summary", ""),
            "decisions": [{"item_id": f"{meeting_id}-d{i:02d}", "text": x, "source_seg_ids": []}
                          for i, x in enumerate(b_doc.get("decisions", []), 1)],
            "action_items": todos,
            "previous_items_review": [],
            "open_issues": [{"item_id": f"{meeting_id}-q{i:02d}", "text": x, "source_seg_ids": []}
                            for i, x in enumerate(b_doc.get("open_issues", []), 1)],
            "per_person_highlights": [],
            "speaking_stats": [{"person_id": pid, "talk_ms": ms, "ratio": round(ms / total, 3)}
                               for pid, ms in talk.items()],
        },
        "generated_by": {"asr": "SenseVoice", "llm": b_doc.get("model", "Qwen2.5")},
    }


def is_b_format(doc):
    return "meeting" not in doc and any(k in doc for k in ("todos", "segments", "transcript_text", "summary"))
