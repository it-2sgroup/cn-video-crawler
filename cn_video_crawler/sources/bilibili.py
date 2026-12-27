"""Tìm Bilibili qua API, kiểm tra khung hình trước khi tải."""
import logging
import random
import time

from curl_cffi import requests as creq

from .. import settings
from ..domain.models import Candidate, is_portrait
from ..domain.relevance import is_relevant
from ..platforms import PLATFORMS
from .base import Source, strip_html

log = logging.getLogger(__name__)
SEARCH_API = "https://api.bilibili.com/x/web-interface/search/type"
VIEW_API = "https://api.bilibili.com/x/web-interface/view"
VIEW_FAIL_LIMIT = 8


def parse_duration(text: str) -> int | None:
    try:
        parts = [int(p) for p in str(text).strip().split(":")]
    except ValueError:
        return None
    return sum(p * 60 ** i for i, p in enumerate(reversed(parts))) if 2 <= len(parts) <= 3 else None


class BilibiliSource(Source):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.deferred: list[str] = []

    def search(self) -> list[Candidate]:
        if PLATFORMS["bilibili"] not in self.ctx.platforms:
            return []
        return self._run(list(self.ctx.topic.queries))

    def resume(self) -> list[Candidate]:
        if not self.deferred:
            return []
        queries, self.deferred = self.deferred, []
        log.info("[Bilibili] Chạy tiếp %d từ khóa để lại lúc bị chặn", len(queries))
        found = self._run(queries)
        if self.deferred:
            log.warning("[Bilibili] Vẫn bị chặn: %d từ khóa chưa tìm được trong đợt này", len(self.deferred))
        return found

    def _run(self, queries: list[str]) -> list[Candidate]:
        session = creq.Session(impersonate="chrome")
        try:
            session.get("https://www.bilibili.com/", timeout=10)  # lấy cookie
        except creq.RequestsError as ex:
            log.warning("[Bilibili] Không mở được trang chủ: %s", type(ex).__name__)
        found = self._search_all(session, queries)
        return self._keep_wanted_shape(session, found[:settings.BILIBILI_MAX_CHECK])

    def _search_page(self, session, query: str, page: int) -> tuple[list | None, str]:
        """(kết quả, "") hoặc (None, lý do) khi bị chặn. Chỉ thử lại một lần."""
        reason = ""
        for attempt in range(2):
            if attempt:
                time.sleep(3)
            try:
                r = session.get(SEARCH_API, params={"search_type": "video", "keyword": query, "page": page},
                                headers={"Referer": "https://search.bilibili.com/"}, timeout=10)
                body = r.json() if r.status_code == 200 else {}
            except (creq.RequestsError, ValueError) as ex:
                reason = type(ex).__name__
                continue
            if body.get("code") == 0:
                return (body.get("data") or {}).get("result") or [], ""
            reason = f"HTTP {r.status_code} code={body.get('code')}"
        return None, reason

    def _search_all(self, session, queries: list[str]) -> list[Candidate]:
        found: dict[str, Candidate] = {}
        blocked: list[str] = []
        for idx, query in enumerate(queries, 1):
            for page in range(self.ctx.page, self.ctx.page + settings.BILIBILI_PAGES):
                time.sleep(random.uniform(*settings.BILIBILI_DELAY))
                items, reason = self._search_page(session, query, page)
                if items is None:
                    blocked.append(query)
                    break
                blocked.clear()
                if not items:
                    break
                for item in items:
                    cand = self._to_candidate(item, query)
                    if cand:
                        found.setdefault(cand.item_id, cand)
            if len(blocked) >= settings.BILIBILI_BLOCK_LIMIT:
                self.deferred = blocked + queries[idx:]
                log.warning("[Bilibili] Bị chặn %d từ khóa liên tiếp (%s) ở %d/%d, tạm nghỉ và để lại %d từ khóa",
                            len(blocked), reason, idx, len(queries), len(self.deferred))
                return list(found.values())
            if len(found) >= settings.BILIBILI_MAX_CHECK:
                break
        self.deferred = blocked
        log.info("[Bilibili] Tìm xong %d từ khóa, %d video chưa biết", len(queries), len(found))
        return list(found.values())

    def _to_candidate(self, item: dict, query: str) -> Candidate | None:
        bvid = item.get("bvid")
        if not bvid or self.ctx.is_known(f"bilibili:{bvid}"):
            return None
        seconds = parse_duration(item.get("duration") or "")
        if seconds is not None and not self.ctx.topic.duration_ok(seconds):
            return None
        title, desc = strip_html(item.get("title")), strip_html(item.get("description"))
        if not is_relevant(self.ctx.topic, title, desc, query):
            return None
        return Candidate("bilibili", bvid, PLATFORMS["bilibili"].url_template.format(id=bvid), title, desc, query)

    def _keep_wanted_shape(self, session, cands: list[Candidate]) -> list[Candidate]:
        kept, fails = [], 0
        for idx, cand in enumerate(cands, 1):
            time.sleep(random.uniform(*settings.BILIBILI_VIEW_DELAY))
            try:
                r = session.get(VIEW_API, params={"bvid": cand.item_id}, timeout=8)
                data = (r.json().get("data") or {}) if r.status_code == 200 else {}
                reason = f"HTTP {r.status_code}"
            except (creq.RequestsError, ValueError) as ex:
                data, reason = {}, type(ex).__name__
            dim = data.get("dimension") or {}
            w, h = int(dim.get("width") or 0), int(dim.get("height") or 0)
            if w <= 0 or h <= 0:
                fails += 1
                if fails >= VIEW_FAIL_LIMIT:
                    log.warning("[Bilibili] API chi tiết lỗi %d lần liên tiếp (%s), bỏ %d video chưa kiểm tra", fails, reason, len(cands) - idx)
                    break
                continue
            fails = 0
            if int(dim.get("rotate") or 0) in (1, 90, 270):
                w, h = h, w
            if not self.ctx.topic.duration_ok(int(data.get("duration") or 0)):
                self.ctx.reject(cand, "duration")
            elif self.ctx.topic.vertical_only and not is_portrait(w, h):
                self.ctx.reject(cand, "horizontal")
            else:
                cand.extra["cid"] = data.get("cid")
                kept.append(cand)
        log.info("[Bilibili] %d/%d video đúng khung hình", len(kept), len(cands))
        return kept
