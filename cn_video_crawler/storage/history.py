"""Lịch sử tải toàn cục, dùng để chống trùng giữa mọi chủ đề."""
import hashlib
import json
import logging
import os
import re
import shutil
import time

log = logging.getLogger(__name__)
_VID_IN_NAME = re.compile(r"(?:^|[^0-9a-zA-Z])(v[0-9a-z]{4}f[0-9a-z]{18,34})(?:$|[^0-9a-zA-Z])", re.I)
_BVID_IN_NAME = re.compile(r"(?<![0-9A-Za-z])(BV[0-9A-Za-z]{10})(?![0-9A-Za-z])")


class History:
    def __init__(self, path: str, scan_dirs=()):
        """`scan_dirs`: thư mục chỉ đọc tên file để nhận ra video đã có."""
        self.path = path
        self.records: list[dict] = []
        self.urls: set[str] = set()
        self.ids: set[str] = set()
        self.vids: set[str] = set()
        self.md5s: set[str] = set()
        for folder in scan_dirs:
            for _, _, names in os.walk(folder):
                for name in names:
                    self.vids.update(m.lower() for m in _VID_IN_NAME.findall(name))
                    self.ids.update(f"bilibili:{m}" for m in _BVID_IN_NAME.findall(name))
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.path):
            return
        bak = self.path + ".bak"
        try:
            self.records = self._read(self.path)
        except (ValueError, AttributeError) as ex:
            # Không bao giờ coi file hỏng là lịch sử rỗng: lần ghi sau sẽ xóa sạch lịch sử thật.
            try:
                self.records = self._read(bak)
            except (OSError, ValueError, AttributeError):
                raise RuntimeError(
                    f"Lịch sử chống trùng bị hỏng và không có bản sao lưu dùng được: {self.path} ({ex}). "
                    "Dừng lại để không ghi đè; hãy khôi phục file này trước."
                ) from ex
            broken = f"{self.path}.hong-{time.strftime('%Y%m%d-%H%M%S')}"
            shutil.copy2(self.path, broken)
            log.warning("Lịch sử bị hỏng, đã khôi phục %d dòng từ %s (bản hỏng giữ ở %s)", len(self.records), bak, broken)
            self._save()
        else:
            shutil.copy2(self.path, bak + ".tmp")
            os.replace(bak + ".tmp", bak)
        for rec in self.records:
            self._index(rec)

    @staticmethod
    def _read(path: str) -> list[dict]:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("records", [])

    def _index(self, rec: dict) -> None:
        for field, target in (("url", self.urls), ("platform_id", self.ids), ("md5", self.md5s)):
            if rec.get(field):
                target.add(rec[field])
        if rec.get("douyin_vid"):
            self.vids.add(rec["douyin_vid"].lower())

    def has_link(self, key: str, url: str = "") -> bool:
        return key in self.ids or url in self.urls

    def has_file(self, md5: str, douyin_vid: str = "") -> bool:
        return md5 in self.md5s or (bool(douyin_vid) and douyin_vid.lower() in self.vids)

    def add(self, record: dict) -> None:
        self._index(record)
        self.records.append(record)
        self._save()

    def _save(self) -> None:
        # Ghi ra file tạm rồi đổi tên, để tắt máy giữa chừng không làm hỏng file chính
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = f"{self.path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"records": self.records}, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(5):
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:  # Windows: chương trình khác đang mở file
                if attempt == 4:
                    raise
                time.sleep(0.2 * (attempt + 1))


def file_md5(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "md5").hexdigest()
