from types import SimpleNamespace
from unittest import TestCase, mock

from cn_video_crawler.platforms import PLATFORMS, select
from cn_video_crawler.sources import SearchContext, bilibili, build_sources, yahoo
from cn_video_crawler.sources.yahoo_client import YahooBlocked, YahooSearcher, parse_yahoo_html
from tests.helpers import TmpCase

IDS = ("7000000000000000001", "7000000000000000002")
RU = "https://r.search.yahoo.com/_ylt=x/RV=2/RE=1/RO=10/RU=https%3a%2f%2fwww.douyin.com%2fvideo%2f{}/RK=2/RS=y-"
CRUMB = "<span>抖音 www.douyin.com › video › {}</span>"
DESKTOP = "<html><body>" + "".join(
    f'<li><div class="dd algo relsrch"><div class="compTitle"><h3 class="title"><a href="{RU.format(i)}">{CRUMB.format(i)}咖啡拉花 {i}</a></h3></div>'
    f'<div class="compText"><p>Mô tả {i}</p></div></div></li>' for i in IDS) + "</body></html>"
MOBILE = '<html><body><section class="reg">' + "".join(
    f'<section class="dd fst algo"><div class="grp"><div class="compTitle p-r"><h3 class="title"><a href="{RU.format(i)}">{CRUMB.format(i)}咖啡拉花 {i}</a></h3>'
    f'<div><a href="{RU.format(i)}"></a></div></div></div><div class="compText">Mô tả {i}</div></section>' for i in IDS) + "</section></body></html>"
SOFT_ERROR = "<html><body>We had temporary problems searching for web pages.</body></html>"


def client(*replies, **kw):
    it = iter(replies)
    last = replies[-1]
    return YahooSearcher(fetch=lambda p: next(it, last), sleep=lambda s: None, **kw)


class YahooClientTests(TestCase):
    def test_doc_duoc_ca_hai_bo_cuc(self):
        for name, page in (("desktop", DESKTOP), ("mobile", MOBILE)):
            with self.subTest(name):
                rows = parse_yahoo_html(page)
                self.assertEqual([r["href"][-19:] for r in rows], list(IDS))
                self.assertEqual((rows[1]["title"], rows[1]["body"]), (f"咖啡拉花 {IDS[1]}", f"Mô tả {IDS[1]}"))
        self.assertEqual(parse_yahoo_html("<!-- -->"), [])

    def test_loi_tam_thoi_thi_thu_lai_va_khong_coi_la_het_ket_qua(self):
        for bad in ((500, ""), (200, SOFT_ERROR)):
            with self.subTest(bad[0]):
                self.assertEqual(len(client(bad, (200, DESKTOP)).search("q")), 2)
        self.assertEqual(client((200, "<html><body>x</body></html>")).search("q"), [])

    def test_bi_chan_mai_thi_dung_han(self):
        c = client((500, ""), fail_limit=2, pauses=(0,))
        for _ in range(20):
            with self.assertRaises(YahooBlocked):
                c.search("q")
        self.assertTrue(c.stopped)
        self.assertEqual(c.stats["HTTP 500"], 4)

    def test_doi_trinh_duyet_sau_khi_bi_tu_choi(self):
        used = []

        class FakeClient:
            def __init__(self, impersonate, **kw):
                self.name = impersonate

            def get(self, url, params=None):
                used.append(self.name)
                return SimpleNamespace(status_code=500 if len(used) == 1 else 200, text=DESKTOP)

        with mock.patch("cn_video_crawler.sources.yahoo_client.primp.Client", FakeClient):
            c = YahooSearcher(sleep=lambda s: None)
            c.search("a")
            c.search("b")
        self.assertNotEqual(used[0], used[1])
        self.assertEqual(used[1], used[2])


class SourceCase(TmpCase):
    def ctx(self, known=(), **topic):
        self.rejected = {}
        t = self.topic(**topic)
        return SearchContext(t, select(t.platforms), 1, lambda key: key in known, lambda c, why: self.rejected.__setitem__(c.key, why))


class YahooSourceTests(SourceCase):
    def test_chi_tim_nen_tang_duoc_yeu_cau(self):
        asked = []
        fake = YahooSearcher(fetch=lambda p: asked.append(p["p"]) or (200, DESKTOP), sleep=lambda s: None)
        with mock.patch.object(yahoo.time, "sleep"):
            got = yahoo.YahooSource(self.ctx(platforms=["douyin", "bilibili"]), fake).search()
        self.assertEqual(set(asked), {"site:douyin.com/video 咖啡拉花"})
        self.assertEqual({c.key for c in got}, {f"douyin:{i}" for i in IDS})

    def test_bo_tim_khong_ton_tai(self):
        with self.assertRaises(ValueError):
            build_sources(self.ctx(search_engines=["google"]))


class FakeBili:
    """Trả kết quả cho `ok` lượt tìm đầu, sau đó 412."""
    def __init__(self, ok):
        self.ok, self.searches = ok, 0

    def get(self, url, params=None, **kw):
        if url == bilibili.SEARCH_API:
            self.searches += 1
            if self.searches > self.ok:
                return SimpleNamespace(status_code=412, json=dict)
            n = self.searches
            rows = [{"bvid": f"BV{n:010d}", "title": "咖啡拉花", "duration": "0:30"}, {"bvid": f"BX{n:010d}", "title": "咖啡拉花", "duration": "9:30"}]
            return SimpleNamespace(status_code=200, json=lambda: {"code": 0, "data": {"result": rows}})
        if url == bilibili.VIEW_API:
            portrait = int(params["bvid"][-1]) % 2
            dim = {"width": 720, "height": 1280} if portrait else {"width": 1280, "height": 720}
            return SimpleNamespace(status_code=200, json=lambda: {"data": {"duration": 30, "cid": 1, "dimension": dim}})
        return SimpleNamespace(status_code=200, json=dict)


class BilibiliTests(SourceCase):
    def run_source(self, ok, queries, **topic):
        fake = FakeBili(ok)
        with mock.patch.object(bilibili.creq, "Session", return_value=fake), mock.patch.object(bilibili.time, "sleep"), \
                mock.patch.object(bilibili.settings, "BILIBILI_PAGES", 1):
            src = bilibili.BilibiliSource(self.ctx(queries=queries, must_contain_core=["咖啡"], **topic))
            first = src.search()
            left = list(src.deferred)
            fake.ok = 10 ** 6
            return fake, first, left, src.resume()

    def test_bi_chan_thi_nghi_som_roi_chay_not(self):
        qs = [f"q{i}" for i in range(20)]
        _, first, left, later = self.run_source(4, qs)
        self.assertEqual(left, qs[4:])
        self.assertEqual(len(first), 2)
        self.assertEqual(len(later), 8)

    def test_nho_video_ngang(self):
        _, got, _, _ = self.run_source(99, ["a", "b"])
        self.assertEqual([c.item_id for c in got], ["BV0000000001"])
        self.assertEqual(self.rejected, {"bilibili:BV0000000002": "horizontal"})

    def test_yeu_cau_lay_ca_video_ngang(self):
        _, got, _, _ = self.run_source(99, ["a", "b"], vertical_only=False)
        self.assertEqual(len(got), 2)

    def test_khong_yeu_cau_bilibili_thi_khong_goi(self):
        fake, got, _, _ = self.run_source(99, ["a"], platforms=["douyin"])
        self.assertEqual((fake.searches, got), (0, []))
