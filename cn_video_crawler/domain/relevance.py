"""Lọc tiêu đề theo yêu cầu của người dùng."""
import re

from .topic import Topic

MIN_QUERY_OVERLAP = 1 / 3


def _pieces(text: str) -> set:
    """Cắt câu thành cặp chữ Hán liền nhau và từ Latin, để so gần đúng mà không cần bộ tách từ."""
    out = set(re.findall(r"[a-z0-9]{2,}", text.lower()))
    for run in re.findall(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]+", text):
        out.update(run[i:i + 2] for i in range(len(run) - 1))
    return out


def matches_query(text: str, query: str) -> bool:
    want = _pieces(query)
    if not want or query in text:
        return True
    hit = len(want & _pieces(text))
    return hit >= min(2, len(want)) and hit / len(want) >= MIN_QUERY_OVERLAP


def is_relevant(topic: Topic, title: str, snippet: str = "", query: str = "", short_text_ok: bool = False) -> bool:
    """`short_text_ok`: nền tảng hay thiếu tiêu đề, chữ quá ngắn thì chưa vội loại (sẽ xét lại khi có tiêu đề thật).

    Có core_terms thì lọc theo đó. Không có thì so với chính từ khóa đã tìm ra link.
    """
    text = f"{title} {snippet}".strip()
    if not text:
        return short_text_ok
    if any(term and term in text for term in topic.exclude_terms):
        return False
    if short_text_ok and len(text) < 12:
        return True
    if topic.core_terms:
        core = any(term in text for term in topic.core_terms)
    else:
        core = matches_query(text, query)
    return core and (not topic.action_terms or any(term in text for term in topic.action_terms))
