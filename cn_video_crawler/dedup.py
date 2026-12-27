"""Deduplication manager against existing Google Drive clips and previous crawl runs."""
import hashlib
import json
import os
import re
import shutil
import time
from typing import Set, Dict, Any

VID_PATTERN = re.compile(r"(?:^|[^0-9a-zA-Z])(v[0-9a-z]{4}f[0-9a-z]{18,34})(?:$|[^0-9a-zA-Z])", re.I)
BVID_PATTERN = re.compile(r"\b(BV[0-9A-Za-z]{10})\b")


class DedupManager:
    def __init__(self, drive_root: str, history_path: str):
        self.drive_root = drive_root
        self.history_path = history_path
        self.known_vids: Set[str] = set()
        self.known_urls: Set[str] = set()
        self.known_platform_ids: Set[str] = set()
        self.known_md5s: Set[str] = set()
        self.history_records: list[Dict[str, Any]] = []
        self._load_existing_drive_ids()
        self._load_history()

    def _load_existing_drive_ids(self) -> None:
        if not self.drive_root or not os.path.exists(self.drive_root):
            return
        for dirpath, _, filenames in os.walk(self.drive_root):
            # Do not treat our own target folder as pre-existing skip if re-verifying,
            # except we DO want to avoid re-downloading what's already saved there too!
            for fn in filenames:
                for m in VID_PATTERN.findall(fn):
                    self.known_vids.add(m.lower())
                for m in BVID_PATTERN.findall(fn):
                    self.known_platform_ids.add(f"bilibili:{m}")

    def _load_history(self) -> None:
        if not os.path.exists(self.history_path):
            return
        bak = self.history_path + ".bak"
        try:
            self.history_records = self._read_records(self.history_path)
        except (ValueError, AttributeError) as ex:
            # Không bao giờ coi file hỏng là lịch sử rỗng: lần ghi sau sẽ xóa sạch lịch sử thật.
            try:
                self.history_records = self._read_records(bak)
            except (OSError, ValueError, AttributeError):
                raise RuntimeError(
                    f"Lịch sử chống trùng bị hỏng và không có bản sao lưu dùng được: {self.history_path} ({ex}). "
                    "Dừng lại để không ghi đè; hãy khôi phục file này trước."
                ) from ex
            broken = f"{self.history_path}.hong-{time.strftime('%Y%m%d-%H%M%S')}"
            shutil.copy2(self.history_path, broken)
            print(f"[Dedup] Lịch sử bị hỏng, đã khôi phục {len(self.history_records)} dòng từ {bak} (bản hỏng giữ ở {broken})", flush=True)
            self.save()
        else:
            shutil.copy2(self.history_path, bak + ".tmp")
            os.replace(bak + ".tmp", bak)
        for rec in self.history_records:
            if rec.get("url"):
                self.known_urls.add(rec["url"])
            if rec.get("platform_id"):
                self.known_platform_ids.add(rec["platform_id"])
            if rec.get("douyin_vid"):
                self.known_vids.add(rec["douyin_vid"].lower())
            if rec.get("md5"):
                self.known_md5s.add(rec["md5"])

    @staticmethod
    def _read_records(path: str) -> list[Dict[str, Any]]:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f).get("records", [])

    def is_duplicate_candidate(self, url: str, platform: str, item_id: str) -> bool:
        pid = f"{platform}:{item_id}"
        return (url in self.known_urls) or (pid in self.known_platform_ids)

    def is_duplicate_file(self, filepath: str, douyin_vid: str = "") -> tuple[bool, str]:
        if douyin_vid and douyin_vid.lower() in self.known_vids:
            return True, f"douyin_vid:{douyin_vid}"
        md5 = self.compute_md5(filepath)
        if md5 in self.known_md5s:
            return True, f"md5:{md5}"
        return False, md5

    @staticmethod
    def compute_md5(filepath: str) -> str:
        h = hashlib.md5()
        with open(filepath, "rb") as f:
            while chunk := f.read(1024 * 512):
                h.update(chunk)
        return h.hexdigest()

    def register(self, record: Dict[str, Any]) -> None:
        if record.get("url"):
            self.known_urls.add(record["url"])
        if record.get("platform_id"):
            self.known_platform_ids.add(record["platform_id"])
        if record.get("douyin_vid"):
            self.known_vids.add(record["douyin_vid"].lower())
        if record.get("md5"):
            self.known_md5s.add(record["md5"])
        self.history_records.append(record)
        self.save()

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.history_path), exist_ok=True)
        # Ghi ra file tạm rồi đổi tên, để tắt máy giữa chừng không làm hỏng file chính
        tmp = f"{self.history_path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"records": self.history_records}, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(5):
            try:
                os.replace(tmp, self.history_path)
                return
            except PermissionError:  # Windows: chương trình khác đang mở file
                if attempt == 4:
                    raise
                time.sleep(0.2 * (attempt + 1))
