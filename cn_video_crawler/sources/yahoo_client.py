"""Tìm kiếm Yahoo ổn định cho crawler.

Vì sao không dùng ddgs: ddgs giả dạng trình duyệt ngẫu nhiên. Khi trúng điện thoại, Yahoo trả bố cục mobile
mà ddgs không đọc được, nên báo "No results found" dù trang có đủ kết quả. ddgs cũng giấu mã HTTP lỗi.
Ở đây luôn dùng Chrome trên Windows (đổi phiên bản khi bị từ chối), đọc được cả hai bố cục, và tự nghỉ khi Yahoo từ chối.
"""
import logging
import re
import threading
import time
from collections import Counter
from urllib.parse import unquote

import primp
from lxml import etree, html as lxml_html

log = logging.getLogger(__name__)

SEARCH_URL = "https://search.yahoo.com/search"
# Phiên bản Chrome đã thử thật với Yahoo ngày 27/12/2026 (mỗi bản 9/9 lượt có kết quả). Không dùng "chrome" chung
# chung: primp sẽ bốc ngẫu nhiên, và có bản (chrome_149) luôn bị Yahoo trả trang lỗi SOFT_ERROR kèm HTTP 200.
BROWSERS = ("chrome_153", "chrome_157", "chrome_155", "chrome_158", "chrome_150", "chrome_146", "chrome_144")
SOFT_ERROR = "temporary problems searching"
_RU_RE = re.compile(r"/RU=(.+?)/R[KS]=")


class YahooBlocked(Exception):
    """Yahoo từ chối phục vụ (khác với "không có kết quả")."""


def _clean(text: str) -> str:
    return " ".join((text or "").split())


def _real_url(href: str) -> str:
    m = _RU_RE.search(href)
    return unquote(m.group(1)) if m else href


def _title(box, link) -> str:
    """Tiêu đề không kèm dòng địa chỉ 'www.douyin.com › video › 123' mà Yahoo đặt trong cùng thẻ."""
    parts = box.xpath(".//h3//text()[not(ancestor::*[self::span or self::div or self::p][ancestor::h3][contains(., '›')])]")
    return _clean("".join(parts)) or _clean(link.text_content())


def parse_yahoo_html(text: str) -> list[dict]:
    """Đọc kết quả từ trang Yahoo, cả bố cục máy tính lẫn mobile. Trả về [{href, title, body}]."""
    if not (text or "").strip():
        return []
    try:
        tree = lxml_html.fromstring(text)
    except (etree.ParserError, ValueError):
        return []
    out, seen = [], set()
    for box in tree.xpath("//div[contains(@class,'compTitle')]"):
        links = box.xpath(".//a[@href]")
        if not links:
            continue
        href = _real_url(links[0].get("href"))
        if not href.startswith("http") or "bing.com/aclick" in href or href in seen:
            continue
        seen.add(href)
        title = _title(box, links[0])
        # Đoạn mô tả nằm trong khối cha gần nhất chỉ chứa đúng một kết quả
        body, node = "", box.getparent()
        while node is not None and len(node.xpath(".//div[contains(@class,'compTitle')]")) == 1:
            body = _clean(" ".join(node.xpath(".//div[contains(@class,'compText')]//text()")))
            if body:
                break
            node = node.getparent()
        out.append({"href": href, "title": title, "body": body})
    return out


class YahooSearcher:
    """Dùng chung cho nhiều luồng. Bị từ chối liên tiếp thì cả nhóm cùng nghỉ; nghỉ đủ số lần thì dừng hẳn."""

    def __init__(self, fail_limit: int = 6, pauses: tuple = (45, 90), retries: int = 2, timeout: int = 10,
                 fetch=None, sleep=time.sleep):
        self.fail_limit, self.pauses, self.retries, self.timeout = fail_limit, pauses, retries, timeout
        self.stats: Counter = Counter()
        self.stopped = False
        self._fetch = fetch or self._http_fetch
        self._sleep = sleep
        self._lock = threading.Lock()
        self._local = threading.local()
        self._fails = 0
        self._pause_idx = 0
        self._browser_idx = 0
        self._resume_at = 0.0

    def _http_fetch(self, params: dict) -> tuple[int, str]:
        client = getattr(self._local, "client", None)
        if client is None:
            with self._lock:
                browser = BROWSERS[self._browser_idx % len(BROWSERS)]
                self._browser_idx += 1
            client = primp.Client(impersonate=browser, impersonate_os="windows", timeout=self.timeout)
            self._local.client = client
        r = client.get(SEARCH_URL, params=params)
        return r.status_code, r.text

    def _note_failure(self, label: str) -> None:
        with self._lock:
            self.stats[label] += 1
            if time.time() < self._resume_at:
                return  # luồng khác vừa cho cả nhóm nghỉ
            self._fails += 1
            if self._fails < self.fail_limit:
                return
            self._fails = 0
            if self._pause_idx >= len(self.pauses):
                self.stopped = True
                log.warning("[Yahoo] Vẫn bị từ chối sau %d lần nghỉ, bỏ các lượt tìm còn lại. %s", len(self.pauses), dict(self.stats))
                return
            wait = self.pauses[self._pause_idx]
            self._pause_idx += 1
            self._resume_at = time.time() + wait
            log.warning("[Yahoo] Bị từ chối %d lượt liên tiếp (%s), nghỉ %ss", self.fail_limit, label, wait)

    def search(self, query: str, page: int = 1) -> list[dict]:
        """Trả về [] khi thật sự không có kết quả; ném YahooBlocked khi bị từ chối."""
        params = {"p": query}
        if page > 1:
            params["b"] = str((page - 1) * 7 + 1)
        for attempt in range(self.retries + 1):
            wait = self._resume_at - time.time()
            if wait > 0:
                self._sleep(wait)
            if self.stopped:
                break
            try:
                status, text = self._fetch(params)
                label = f"HTTP {status}"
            except Exception as ex:
                status, text, label = 0, "", type(ex).__name__
            if status == 200 and SOFT_ERROR in text:
                label = "trang báo lỗi tạm thời"
            elif status == 200 and text.strip():
                with self._lock:
                    self._fails = 0
                    rows = parse_yahoo_html(text)
                    self.stats["có kết quả" if rows else "không có kết quả"] += 1
                return rows
            self._local.client = None  # lần sau dùng phiên bản trình duyệt khác
            self._note_failure(label)
            if attempt < self.retries:
                self._sleep(1.5 * (attempt + 1))
        raise YahooBlocked(query)

