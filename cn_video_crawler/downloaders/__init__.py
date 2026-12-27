"""Tải một Candidate: thử lần lượt các cách tải của nền tảng rồi kiểm tra file thật."""
import logging
import os
import re
import uuid

from ..domain.models import Candidate, Downloaded, Rejected
from ..domain.topic import Topic
from ..infra import media
from . import direct, parsers
from .base import DownloadJob

log = logging.getLogger(__name__)

# Cách tải theo nền tảng, thử lần lượt. Nền tảng không có ở đây dùng DEFAULT.
DOWNLOADERS = {
    "bilibili": (direct.bilibili,),
    "haokan": (direct.haokan,),
    "zhihu": (direct.ytdlp,),
    "xiaohongshu": (direct.xiaohongshu, parsers.kedou),
    "weibo": (direct.weibo, parsers.kedou),
    "acfun": (parsers.kedou, parsers.acfun),
    "tiktok": (direct.tiktok,),
}
DEFAULT = (parsers.kedou,)


def fetch(cand: Candidate, topic: Topic, staging: str) -> Downloaded:
    """Trả về video đã kiểm tra, hoặc ném Rejected. Không để lại file rác khi hỏng."""
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", cand.item_id)
    path = os.path.join(staging, f"{cand.platform}_{safe_id}_{uuid.uuid4().hex[:7]}.mp4")
    try:
        title = _first_that_works(DownloadJob(cand, topic, path, staging))
        info = media.probe(path)
        if not info:
            raise Rejected("bad_file")
        if topic.vertical_only and not info.is_portrait:
            raise Rejected("horizontal")
        if not topic.duration_ok(info.duration):
            raise Rejected("duration")
        return Downloaded(cand, path, title or cand.title, info)
    except BaseException:
        media.remove(path)
        raise


def _first_that_works(job: DownloadJob) -> str:
    failure = Rejected("parse_failed")
    for download in DOWNLOADERS.get(job.cand.platform, DEFAULT):
        try:
            return download(job)
        except Rejected as ex:
            if ex.is_final:
                raise
            failure = ex
        except Exception as ex:  # thư viện bên ngoài và mạng có thể ném đủ loại lỗi: ghi tên lỗi rồi thử cách khác
            log.debug("%s %s: %r", download.__name__, job.cand.url, ex)
            failure = Rejected(f"error:{type(ex).__name__}")
    raise failure
