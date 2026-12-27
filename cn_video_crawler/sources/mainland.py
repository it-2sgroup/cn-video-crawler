"""Tìm qua Baidu mobile và 360 (chỉ lấy được mã video, không có tiêu đề)."""
import html
import logging
import random
import time
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from curl_cffi import requests as creq

from ..domain.models import Candidate
from .base import Source

log = logging.getLogger(__name__)
ENGINES = ("https://m.baidu.com/s?word=", "https://www.so.com/s?q=")
CAPTCHA_MARKS = ("百度安全验证", "访问过于频繁")


class MainlandSource(Source):
    def search(self) -> list[Candidate]:
        jobs = [(e, p, q) for p in self.ctx.platforms if p.site for q in self.ctx.topic.queries[:p.max_queries] for e in ENGINES]
        self._stats = Counter()
        with ThreadPoolExecutor(3) as pool:
            found = {c.key: c for cands in pool.map(self._search_one, jobs) for c in cands}
        log.info("[Baidu+360] %d lượt tìm: %d link | Phản hồi: %s", len(jobs), len(found), dict(self._stats))
        return list(found.values())

    def _search_one(self, job) -> list[Candidate]:
        engine, platform, query = job
        time.sleep(random.uniform(0.3, 0.7))
        try:
            r = creq.get(engine + urllib.parse.quote_plus(f"{platform.site} {query}"), impersonate="chrome", timeout=10)
        except creq.RequestsError as ex:
            self._stats[type(ex).__name__] += 1
            return []
        blocked = r.status_code != 200 or any(mark in r.text for mark in CAPTCHA_MARKS)
        self._stats["bị chặn" if blocked else "đọc được"] += 1
        if blocked:
            return []
        text = urllib.parse.unquote(html.unescape(r.text.replace("\\/", "/")))
        return [platform.candidate(m, query=query) for m in platform.regex.finditer(text)]
