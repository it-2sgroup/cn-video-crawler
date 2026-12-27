"""Giao diện chung của một bộ tìm link."""
import html
import re
from dataclasses import dataclass
from typing import Callable

from ..domain.models import Candidate
from ..domain.topic import Topic
from ..platforms import Platform


@dataclass
class SearchContext:
    topic: Topic
    platforms: list[Platform]
    page: int
    is_known: Callable[[str], bool]          # nhận key "platform:id": đã tải hoặc đã biết là hỏng
    reject: Callable[[Candidate, str], None]  # ghi nhớ link hỏng ngay từ lúc tìm


class Source:
    """Thêm bộ tìm mới: kế thừa lớp này và đăng ký trong sources/__init__.py."""

    def __init__(self, ctx: SearchContext):
        self.ctx = ctx

    def search(self) -> list[Candidate]:
        raise NotImplementedError

    def resume(self) -> list[Candidate]:
        """Gọi sau khi mọi nguồn khác đã chạy: làm nốt phần bị chặn lúc đầu."""
        return []


def strip_html(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()
