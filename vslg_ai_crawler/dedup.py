"""Deduplication manager against existing Google Drive clips and previous crawl runs."""
import hashlib
import json
import os
import re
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
        try:
            with open(self.history_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.history_records = data.get("records", [])
            for rec in self.history_records:
                if rec.get("url"):
                    self.known_urls.add(rec["url"])
                if rec.get("platform_id"):
                    self.known_platform_ids.add(rec["platform_id"])
                if rec.get("douyin_vid"):
                    self.known_vids.add(rec["douyin_vid"].lower())
                if rec.get("md5"):
                    self.known_md5s.add(rec["md5"])
        except Exception:
            pass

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
        with open(self.history_path, "w", encoding="utf-8") as f:
            json.dump({"records": self.history_records}, f, ensure_ascii=False, indent=2)
