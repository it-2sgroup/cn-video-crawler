"""Tìm link của mọi nền tảng qua Yahoo với bộ lọc site:."""
import logging
import random
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from .. import settings
from ..domain.models import Candidate
from ..domain.relevance import is_relevant
from ..platforms import Platform
from .base import Source, strip_html
from .yahoo_client import YahooBlocked, YahooSearcher

log = logging.getLogger(__name__)


class YahooSource(Source):
    def __init__(self, ctx, client: YahooSearcher | None = None):
        super().__init__(ctx)
        self.client = client or YahooSearcher()

    def search(self) -> list[Candidate]:
        # Đi hết từng nền tảng theo thứ tự danh mục: bị từ chối giữa chừng thì phần đáng giá nhất đã xong
        jobs = [(p, q) for p in self.ctx.platforms if p.site for q in self.ctx.topic.queries[:p.max_queries]]
        found: dict[str, Candidate] = {}
        with ThreadPoolExecutor(settings.YAHOO_WORKERS) as pool:
            for fut in as_completed([pool.submit(self._search_one, *job) for job in jobs]):
                for cand in fut.result():
                    found.setdefault(cand.key, cand)
        log.info("[Yahoo] %d lượt tìm: %s | Phản hồi: %s", len(jobs),
                 dict(Counter(c.platform for c in found.values())), dict(self.client.stats))
        return list(found.values())

    def _search_one(self, platform: Platform, query: str) -> list[Candidate]:
        out = []
        for page in range(self.ctx.page, self.ctx.page + platform.pages):
            if self.client.stopped:
                break
            time.sleep(random.uniform(*settings.YAHOO_DELAY))
            try:
                rows = self.client.search(f"{platform.site} {query}", page)
            except YahooBlocked:
                break  # client đã đếm và ghi lý do
            if not rows:
                break
            for row in rows:
                match = platform.regex.search(row["href"])
                if not match:
                    continue
                title, body = strip_html(row["title"]), strip_html(row["body"])
                if platform.title_in_search and not is_relevant(self.ctx.topic, title, body, query, platform.short_text_ok):
                    continue
                out.append(platform.candidate(match, title=title, snippet=body, query=query))
        return out
