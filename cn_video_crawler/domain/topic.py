"""Chủ đề crawl: toàn bộ những gì phụ thuộc vào yêu cầu của người dùng nằm ở đây, nạp từ file JSON hoặc dòng lệnh."""
import hashlib
import json
import os
from dataclasses import dataclass, field, fields, replace

from .naming import sanitize_slug


@dataclass(frozen=True)
class Topic:
    name: str
    prefix: str
    output_dir: str
    queries: tuple = ()
    core_terms: tuple = ()       # tiêu đề phải chứa ít nhất một từ
    action_terms: tuple = ()     # ... và ít nhất một từ ở đây (nếu có khai báo)
    exclude_terms: tuple = ()
    default_slug: str = ""
    label: str = ""              # cột phân loại trong CSV
    vertical_only: bool = True
    min_duration: float = 4.5
    max_duration: float = 300.0
    platforms: tuple = ()        # rỗng = các nền tảng mặc định trong platforms.py
    search_engines: tuple = ()   # rỗng = các bộ tìm mặc định trong sources/
    slug_rules: tuple = ()       # nhóm luật đặt tên file, xem naming.build_slug
    dedup_dirs: tuple = ()       # thư mục chỉ đọc tên file để chống trùng
    expand: dict = field(default_factory=dict)  # {"stems", "suffixes", "exclude"} cho lệnh auto

    @property
    def csv_path(self) -> str:
        return os.path.join(self.output_dir, f"_DANH_SACH_VIDEO_{self.prefix.upper()}.csv")

    @property
    def filter_fingerprint(self) -> str:
        """Đổi khi bộ lọc đổi, để link từng bị coi là lạc đề được xét lại."""
        raw = json.dumps([sorted(self.core_terms), sorted(self.action_terms), sorted(self.exclude_terms)], ensure_ascii=False)
        return hashlib.md5(raw.encode("utf-8")).hexdigest()[:10]

    def duration_ok(self, seconds: float) -> bool:
        return self.min_duration <= seconds <= self.max_duration

    def with_queries(self, queries) -> "Topic":
        return replace(self, queries=tuple(queries))


# Tên trường trong file JSON -> tên thuộc tính (giữ tên cũ để file preset cũ dùng được ngay)
_JSON_NAMES = {"must_contain_core": "core_terms", "must_contain_action": "action_terms"}
_FIELDS = {f.name for f in fields(Topic)}


def build_topic(data: dict, outputs_dir: str) -> Topic:
    values = {}
    for key, value in data.items():
        if key.startswith("_"):
            continue  # ghi chú trong file JSON
        name = _JSON_NAMES.get(key, key)
        if name not in _FIELDS:
            raise ValueError(f"Trường không hợp lệ trong yêu cầu crawl: {key!r}. Các trường dùng được: "
                             f"{', '.join(sorted((_FIELDS - set(_JSON_NAMES.values())) | set(_JSON_NAMES)))}")
        values[name] = tuple(value) if isinstance(value, list) else value
    if not values.get("name") and not values.get("prefix"):
        raise ValueError("Yêu cầu crawl cần có 'name' hoặc 'prefix'")
    prefix = sanitize_slug(values.get("prefix") or values["name"])
    values["prefix"] = prefix
    values["name"] = values.get("name") or prefix.lower()
    values["default_slug"] = sanitize_slug(values.get("default_slug") or prefix)
    values["label"] = values.get("label") or f"Video {prefix}"
    values["output_dir"] = values.get("output_dir") or os.path.join(outputs_dir, values["name"])
    return Topic(**values)


def find_topic_file(name_or_path: str, topics_dir: str) -> str:
    for path in (name_or_path, os.path.join(topics_dir, name_or_path), os.path.join(topics_dir, f"{name_or_path}.json")):
        if os.path.isfile(path):
            return path
    raise FileNotFoundError(f"Không thấy chủ đề {name_or_path!r} trong {topics_dir}")


def read_topic_file(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)
