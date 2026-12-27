"""Danh mục nền tảng: thêm nền tảng mới thì thêm một dòng ở đây và (nếu cần) một cách tải trong downloaders/."""
import re
from dataclasses import dataclass

from .domain.models import Candidate


@dataclass(frozen=True)
class Platform:
    name: str
    display: str
    regex: re.Pattern
    url_template: str = ""        # rỗng = giữ nguyên link khớp được
    site: str = ""                # bộ lọc site: khi tìm qua Yahoo/Baidu/360; rỗng = có bộ tìm riêng
    default: bool = True          # có dùng khi yêu cầu không ghi rõ platforms
    weight: int = 1               # số link lấy mỗi vòng khi xếp hàng tải
    pages: int = 2                # số trang tìm cho mỗi từ khóa
    max_queries: int = 55         # số từ khóa tối đa mỗi đợt
    title_in_search: bool = True  # tiêu đề ở trang tìm kiếm đủ tin để lọc sớm
    short_text_ok: bool = False

    def candidate(self, match: re.Match, **kw) -> Candidate:
        item_id = match.group(1)
        url = self.url_template.format(id=item_id) if self.url_template else match.group(0)
        return Candidate(self.name, item_id, url, **kw)


def _p(name, display, pattern, url_template="", site="", **kw) -> Platform:
    return Platform(name, display, re.compile(pattern, re.I), url_template, site, **kw)


# Thứ tự cũng là thứ tự tìm: nguồn cho nhiều video dùng được nhất đứng trước, phòng khi bộ tìm từ chối giữa chừng.
_ALL = [
    _p("douyin", "Douyin", r"https?://(?:www\.|m\.)?(?:douyin|iesdouyin)\.com/(?:share/)?video/(\d{15,21})",
       "https://www.douyin.com/video/{id}", "site:douyin.com/video", weight=5, pages=3, max_queries=1000),
    _p("bilibili", "Bilibili", r"https?://(?:www\.|m\.)?bilibili\.com/(?:[a-z-]+/)?video/(BV[0-9A-Za-z]{10})",
       "https://www.bilibili.com/video/{id}/", weight=3),
    _p("zhihu", "Zhihu", r"https?://(?:www\.)?zhihu\.com/zvideo/(\d{12,24})",
       "https://www.zhihu.com/zvideo/{id}", "site:zhihu.com/zvideo"),
    _p("xiaohongshu", "Xiaohongshu",
       r"https?://(?:[a-z0-9-]+\.)?(?:xiaohongshu|rednote)\.com/(?:explore/|discovery/item/)([0-9a-f]{8}00000000[0-9a-f]{8})",
       "https://www.xiaohongshu.com/explore/{id}", "site:xiaohongshu.com", max_queries=1000, title_in_search=False),
    _p("weibo", "Weibo", r"(1034:\d{12,24})",
       "https://weibo.com/tv/show/{id}", "site:weibo.com/tv/show", weight=2, max_queries=1000, short_text_ok=True),
    _p("ixigua", "Ixigua", r"https?://(?:www\.|m\.)?ixigua\.com/(?:video/)?(\d{15,22})(?:[/?#]|$)",
       "https://www.ixigua.com/{id}", "site:ixigua.com"),
    _p("acfun", "AcFun", r"https?://(?:www\.)?acfun\.cn/v/(ac\d+)",
       "https://www.acfun.cn/v/{id}", "site:acfun.cn/v"),
    _p("haokan", "Haokan", r"https?://(?:www\.)?haokan\.baidu\.com/v(?:/|\?(?:[^\s\"'<>]*&)?vid=)(\d{12,24})",
       "https://haokan.baidu.com/v?vid={id}", "site:haokan.baidu.com"),
    _p("kuaishou", "Kuaishou", r"https?://(?:www\.)?kuaishou\.com/short-video/([A-Za-z0-9_-]{10,32})",
       "https://www.kuaishou.com/short-video/{id}", "site:kuaishou.com/short-video", default=False, short_text_ok=True),
    _p("weishi", "Weishi", r"https?://isee\.weishi\.qq\.com/ws/app-pages/share/index\.html\?[^\s\"'<>]*id=([A-Za-z0-9_-]{10,28})",
       "https://isee.weishi.qq.com/ws/app-pages/share/index.html?id={id}", "site:weishi.qq.com", default=False, short_text_ok=True),
    _p("tiktok", "TikTok", r"https?://(?:www\.)?tiktok\.com/@[^/\s\"<>?#]+/video/(\d+)", site="site:tiktok.com", default=False),
]
PLATFORMS = {p.name: p for p in _ALL}


def select(names) -> list[Platform]:
    """Nền tảng dùng cho một yêu cầu; không ghi rõ thì lấy nhóm mặc định."""
    if not names:
        return [p for p in _ALL if p.default]
    unknown = [n for n in names if n not in PLATFORMS]
    if unknown:
        raise ValueError(f"Nền tảng không hỗ trợ: {', '.join(unknown)}. Có: {', '.join(PLATFORMS)}")
    return [p for p in _ALL if p.name in names]


def parse_url(url: str) -> Candidate | None:
    """Link người dùng đưa thẳng -> Candidate, hoặc None nếu không thuộc nền tảng nào."""
    url = url.strip()
    for p in _ALL:
        m = p.regex.search(url)
        if m:
            return p.candidate(m, raw_url=url, direct=True)
    return None
