"""Bảng kê CSV của một chủ đề, dựng lại từ các file đang có trong thư mục."""
import csv
import os

from ..domain.naming import csv_label
from ..domain.topic import Topic
from ..platforms import PLATFORMS

HEADER = ["STT", "Ten_File_Video", "Phan_Loai_Khung_Hinh", "Nen_Tang_TQ", "Dung_Luong", "Mo_Ta_Chi_Tiet", "Link_Goc"]


def _platform_of(filename: str, record: dict) -> str:
    name = record.get("platform") or next((p.name for p in PLATFORMS.values() if f"_{p.display}_" in filename), "")
    return PLATFORMS[name].display if name in PLATFORMS else name.capitalize()


def write_manifest(topic: Topic, records: list[dict]) -> int:
    by_name = {r["filename"]: r for r in records if r.get("filename")}
    rows = []
    for name in sorted(n for n in os.listdir(topic.output_dir) if n.lower().endswith(".mp4")):
        rec = by_name.get(name, {})
        size = os.path.getsize(os.path.join(topic.output_dir, name)) / 1048576
        desc = rec.get("summary_vi") or rec.get("title") or name
        res = rec.get("resolution", "")
        if res and res not in desc:
            desc = f"[{res}, {rec.get('duration_sec', '?')}s] {desc}"
        rows.append([len(rows) + 1, name, csv_label(topic.label, name), _platform_of(name, rec), f"{size:.2f} MB", desc[:240], rec.get("url", "")])
    with open(topic.csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        writer.writerows(rows)
    return len(rows)
