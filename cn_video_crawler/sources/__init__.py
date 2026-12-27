"""Các bộ tìm link. Mỗi bộ trả về list[Candidate], không tải gì."""
from .base import SearchContext, Source
from .bilibili import BilibiliSource
from .mainland import MainlandSource
from .yahoo import YahooSource

SOURCES: dict[str, type[Source]] = {"bilibili": BilibiliSource, "yahoo": YahooSource, "mainland": MainlandSource}
# mainland (Baidu mobile + 360) phải ghi rõ trong search_engines mới chạy: đo 44 đợt gần như không ra link
DEFAULT_SOURCES = ("bilibili", "yahoo")


def build_sources(ctx: SearchContext) -> list[Source]:
    names = ctx.topic.search_engines or DEFAULT_SOURCES
    unknown = [n for n in names if n not in SOURCES]
    if unknown:
        raise ValueError(f"Bộ tìm không hỗ trợ: {', '.join(unknown)}. Có: {', '.join(SOURCES)}")
    return [SOURCES[n](ctx) for n in names]
