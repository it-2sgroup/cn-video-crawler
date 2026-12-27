"""Đặt tên file và nhãn CSV."""
import re


def sanitize_slug(text: str, fallback: str = "Video") -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]+", "_", text or "").strip("_")
    return re.sub(r"_+", "_", clean)[:48] or fallback


def build_slug(text: str, slug_rules, default: str) -> str:
    """slug_rules là danh sách nhóm; mỗi nhóm lấy luật khớp đầu tiên: {"any": [từ...], "tag": "TenTag"}."""
    tags = []
    for group in slug_rules:
        for rule in group:
            if any(word in text for word in rule["any"]):
                tags.append(rule["tag"])
                break
    return sanitize_slug("_".join(dict.fromkeys(tags)), default)


def build_filename(prefix: str, slug: str, platform_display: str, short_id: str, portrait: bool) -> str:
    return f"{prefix}_{'Doc9x16' if portrait else 'Ngang'}_{slug}_{platform_display}_{short_id}.mp4"


def csv_label(label: str, filename: str) -> str:
    return f"{label} ({'Khung ngang' if '_Ngang_' in filename else 'Khung dọc 9:16'})"
