"""Các kiểu dữ liệu dùng chung giữa các lớp."""
import re
from dataclasses import dataclass, field

MIN_PORTRAIT_RATIO = 1.12  # cao/rộng tối thiểu để coi là khung dọc (loại 16:9, 4:3 và 1:1)


def is_portrait(width: int, height: int) -> bool:
    return width > 0 and height / width >= MIN_PORTRAIT_RATIO


@dataclass
class Candidate:
    """Một link tìm được, chưa tải."""
    platform: str
    item_id: str
    url: str
    title: str = ""
    snippet: str = ""
    query: str = ""
    direct: bool = False  # link người dùng đưa thẳng: không lọc theo từ khóa, không bỏ qua vì từng hỏng
    raw_url: str = ""     # link nguyên gốc khi có tham số cần giữ (ví dụ xsec_token)
    extra: dict = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.platform}:{self.item_id}"

    @property
    def short_id(self) -> str:
        return re.sub(r"[^A-Za-z0-9]", "", self.item_id)[-12:]


@dataclass
class MediaInfo:
    width: int
    height: int
    duration: float
    has_audio: bool = True
    douyin_vid: str = ""

    @property
    def is_portrait(self) -> bool:
        return is_portrait(self.width, self.height)


@dataclass
class Downloaded:
    candidate: Candidate
    path: str
    title: str
    media: MediaInfo


class Rejected(Exception):
    """Link không dùng được. `reason` được ghi vào SkipCache và báo cáo cuối đợt."""

    # Lý do thuộc về chính video: cách tải khác cũng không đổi được kết quả
    FINAL = {"horizontal", "image_note", "duration", "irrelevant"}

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason

    @property
    def is_final(self) -> bool:
        return self.reason in self.FINAL
