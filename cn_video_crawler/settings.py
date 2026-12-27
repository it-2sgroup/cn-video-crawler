"""Đường dẫn dữ liệu và nhịp độ chạy. Không chứa gì thuộc về một chủ đề cụ thể."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Paths:
    data_dir: str

    @classmethod
    def from_env(cls) -> "Paths":
        root = os.environ.get("DATA_ROOT", r"D:\data")  # theo D:\project\AGENTS.md
        return cls(os.environ.get("CN_CRAWLER_DATA") or os.path.join(root, "cn-video-crawler"))

    def _p(self, *parts) -> str:
        return os.path.join(self.data_dir, *parts)

    @property
    def topics(self) -> str: return self._p("topics")
    @property
    def outputs(self) -> str: return self._p("outputs")
    @property
    def history(self) -> str: return self._p("crawl_history.json")
    @property
    def skip_cache(self) -> str: return self._p("skip_candidates.jsonl")
    @property
    def staging(self) -> str: return self._p("staging")
    @property
    def runs(self) -> str: return self._p("runs")
    @property
    def lock(self) -> str: return self._p("crawler.lock")


# Tải
DOWNLOAD_WORKERS = 8
BATCH_SIZE = 24
BATCH_TIMEOUT = 50           # giây cho mỗi lô
MAX_FILE_MB = 95
MIN_FILE_BYTES = 60_000

# Tìm
YAHOO_WORKERS = 3
YAHOO_DELAY = (0.12, 0.35)
BILIBILI_DELAY = (0.22, 0.45)
BILIBILI_VIEW_DELAY = (0.12, 0.24)
BILIBILI_BLOCK_LIMIT = 3     # số từ khóa liên tiếp bị chặn thì tạm nghỉ
BILIBILI_MAX_CHECK = 420     # số video tối đa kiểm tra khung hình mỗi đợt
BILIBILI_PAGES = 2
