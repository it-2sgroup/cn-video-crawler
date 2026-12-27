"""Giao diện chung của một cách tải."""
from dataclasses import dataclass

from ..domain.models import Candidate, Rejected
from ..domain.relevance import is_relevant
from ..domain.topic import Topic
from ..platforms import PLATFORMS


@dataclass
class DownloadJob:
    """Một cách tải là hàm nhận DownloadJob, ghi video vào `out_path`, trả về tiêu đề, hoặc ném Rejected(lý do)."""
    cand: Candidate
    topic: Topic
    out_path: str
    work_dir: str

    def require_relevant(self, title: str) -> None:
        """Gọi khi đã có tiêu đề thật, trước khi tải."""
        c = self.cand
        if c.direct:
            return
        if not is_relevant(self.topic, title, f"{c.title} {c.snippet}".strip(), c.query, PLATFORMS[c.platform].short_text_ok):
            raise Rejected("irrelevant")

    def require_duration(self, seconds: float) -> None:
        if seconds and not self.topic.duration_ok(seconds):
            raise Rejected("duration")
