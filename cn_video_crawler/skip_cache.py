"""Nhớ những link đã thử và hỏng, để đợt sau không tải lại vô ích.

File skip_candidates.jsonl chỉ ghi nối thêm: máy tắt giữa chừng cùng lắm mất dòng cuối.
- Lý do cố định (video ngang, bài ảnh, sai thời lượng, trùng file): bỏ qua luôn.
- Lạc đề: chỉ bỏ qua khi bộ từ khóa lọc giống hệt; sửa preset thì link được xét lại.
- Lý do tạm thời (lỗi mạng, hết giờ...): cho thử tối đa MAX_TRIES lần trong RETRY_DAYS ngày.
"""
import hashlib
import json
import os
import threading
import time

PERMANENT = {"horizontal", "image_note", "duration", "duplicate"}
MAX_TRIES = 2
RETRY_DAYS = 7


def terms_fingerprint(*term_lists) -> str:
    raw = json.dumps([sorted(t or []) for t in term_lists], ensure_ascii=False)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:10]


class SkipCache:
    def __init__(self, path: str, vertical_only: bool = True, terms: str = ""):
        self.path = path
        self.vertical_only = vertical_only
        self.terms = terms
        self._lock = threading.Lock()
        self._permanent: dict[str, set] = {}
        self._irrelevant: set = set()
        self._tries: dict[str, list] = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                        self._apply(rec["id"], rec["reason"], rec.get("ts", 0), rec.get("terms", ""))
                    except (ValueError, KeyError, TypeError):
                        continue  # dòng ghi dở

    def __len__(self) -> int:
        return len(set(self._permanent) | {pid for pid, _ in self._irrelevant} | set(self._tries))

    def _apply(self, pid: str, reason: str, ts: float, terms: str) -> None:
        if reason in PERMANENT:
            self._permanent.setdefault(pid, set()).add(reason)
        elif reason == "irrelevant":
            self._irrelevant.add((pid, terms))
        else:
            self._tries.setdefault(pid, []).append(ts)

    def should_skip(self, platform: str, item_id: str) -> bool:
        pid = f"{platform}:{item_id}"
        reasons = self._permanent.get(pid, set())
        if reasons - {"horizontal"} or (reasons and self.vertical_only):
            return True
        if (pid, self.terms) in self._irrelevant:
            return True
        cutoff = time.time() - RETRY_DAYS * 86400
        return sum(1 for ts in self._tries.get(pid, []) if ts >= cutoff) >= MAX_TRIES

    def add(self, platform: str, item_id: str, reason: str) -> None:
        rec = {"id": f"{platform}:{item_id}", "reason": reason, "ts": int(time.time())}
        if reason == "irrelevant":
            rec["terms"] = self.terms
        with self._lock:
            self._apply(rec["id"], reason, rec["ts"], rec.get("terms", ""))
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
