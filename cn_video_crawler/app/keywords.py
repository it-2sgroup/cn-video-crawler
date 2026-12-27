"""Mở rộng từ khóa bằng gợi ý tìm kiếm thật, luôn bám theo bộ lọc của chủ đề."""
import logging
import time
import urllib.parse

from curl_cffi import requests as creq

from ..domain.relevance import is_relevant, matches_query
from ..domain.topic import Topic

log = logging.getLogger(__name__)
ENGINES = (
    ("https://suggestion.baidu.com/su?wd={}&action=opensearch&ie=utf-8", lambda d: d[1]),
    ("https://s.search.bilibili.com/main/suggest?term={}", lambda d: [x["value"] for x in d["result"]["tag"]]),
    ("https://sug.so.360.cn/suggest?encodein=utf-8&encodeout=utf-8&format=json&word={}", lambda d: [x["word"] for x in d["result"]]),
)
MIN_LEN, MAX_LEN = 3, 22


def fetch_suggestions(word: str) -> list[str]:
    out = []
    for url, read in ENGINES:
        try:
            out += read(creq.get(url.format(urllib.parse.quote(word)), impersonate="chrome", timeout=10).json())
        except (creq.RequestsError, ValueError, KeyError, IndexError, TypeError) as ex:
            log.debug("Gợi ý hỏng %s: %r", url[:40], ex)
        time.sleep(0.15)
    return out


class KeywordExpander:
    """Gốc là expand.stems (hoặc chính các từ khóa của chủ đề); từ tìm được lại trở thành gốc cho vòng sau."""

    def __init__(self, topic: Topic, suggest=fetch_suggestions):
        self.topic, self.suggest = topic, suggest
        stems = topic.expand.get("stems") or topic.queries
        suffixes = topic.expand.get("suffixes") or [""]
        self.exclude = tuple(topic.expand.get("exclude") or ())
        self.used = set(topic.queries)
        self.frontier = list(dict.fromkeys(stem + suffix for suffix in suffixes for stem in stems))

    def _wanted(self, word: str) -> bool:
        if not MIN_LEN <= len(word) <= MAX_LEN or word in self.used or any(x in word for x in self.exclude):
            return False
        if self.topic.core_terms:
            return is_relevant(self.topic, word)
        return is_relevant(self.topic, word, query=word) and any(matches_query(word, q) for q in self.topic.queries)

    def next_batch(self, want: int = 60, max_lookups: int = 28) -> list[str]:
        found: list[str] = []
        while self.frontier and max_lookups > 0 and len(found) < want:
            max_lookups -= 1
            for word in map(str.strip, self.suggest(self.frontier.pop(0))):
                if self._wanted(word):
                    self.used.add(word)
                    found.append(word)
        self.frontier += found
        return found
