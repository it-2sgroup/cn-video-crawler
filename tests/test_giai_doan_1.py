"""Chạy: python -X utf8 -m unittest discover -s tests"""
import json
import os
import sys
import tempfile
import time
import unittest
from collections import defaultdict
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cn_video_crawler import config, vertical_crawler as vc
from cn_video_crawler.dedup import DedupManager
from cn_video_crawler.skip_cache import SkipCache, terms_fingerprint
from cn_video_crawler.yahoo_search import YahooBlocked, YahooSearcher, parse_yahoo_html

RU = "https://r.search.yahoo.com/_ylt=x/RV=2/RE=1/RO=10/RU=https%3a%2f%2fwww.douyin.com%2fvideo%2f{}/RK=2/RS=y-"
DESKTOP = "<html><body>" + "".join(
    f'<li><div class="dd algo relsrch"><div class="compTitle"><h3 class="title"><a href="{RU.format(i)}"><span>抖音 www.douyin.com › video › {i}</span>Tiêu đề {i}</a></h3></div>'
    f'<div class="compText"><p>Mô tả {i}</p></div></div></li>' for i in (7000000000000000001, 7000000000000000002)) + "</body></html>"
MOBILE = '<html><body><section class="reg">' + "".join(
    f'<section class="dd fst algo"><div class="grp"><div class="compTitle p-r"><h3 class="title"><a href="{RU.format(i)}"><span>抖音 www.douyin.com › video › {i}</span>Tiêu đề {i}</a></h3>'
    f'<div><a href="{RU.format(i)}"></a></div></div></div><div class="compText">Mô tả {i}</div></section>'
    for i in (7000000000000000001, 7000000000000000002)) + "</section></body></html>"


class YahooTests(unittest.TestCase):
    def test_doc_duoc_ca_hai_bo_cuc(self):
        for name, page in (("desktop", DESKTOP), ("mobile", MOBILE)):
            with self.subTest(name):
                rows = parse_yahoo_html(page)
                self.assertEqual([r["href"][-19:] for r in rows], ["7000000000000000001", "7000000000000000002"])
                self.assertEqual(rows[1]["title"], "Tiêu đề 7000000000000000002")
                self.assertEqual(rows[1]["body"], "Mô tả 7000000000000000002")

    def test_trang_rong_khong_loi(self):
        self.assertEqual(parse_yahoo_html(""), [])
        self.assertEqual(parse_yahoo_html("<html><body>none</body></html>"), [])

    def test_loi_mot_lan_thi_thu_lai(self):
        replies = iter([(500, ""), (200, DESKTOP)])
        s = YahooSearcher(fetch=lambda p: next(replies), sleep=lambda x: None)
        self.assertEqual(len(s.search("q")), 2)
        self.assertEqual(s.stats["HTTP 500"], 1)

    def test_trang_bao_loi_tam_thoi_khong_bi_coi_la_het_ket_qua(self):
        loi = "<html><body>We had temporary problems searching for web pages.</body></html>"
        replies = iter([(200, loi), (200, DESKTOP)])
        s = YahooSearcher(fetch=lambda p: next(replies), sleep=lambda x: None)
        self.assertEqual(len(s.search("q")), 2)
        self.assertEqual(s.stats["trang báo lỗi tạm thời"], 1)

    def test_doi_trinh_duyet_sau_khi_bi_tu_choi(self):
        used = []

        class FakeClient:
            def __init__(self, impersonate, **kw):
                self.name = impersonate

            def get(self, url, params=None):
                used.append(self.name)
                return SimpleNamespace(status_code=500 if len(used) == 1 else 200, text="" if len(used) == 1 else DESKTOP)

        with mock.patch("cn_video_crawler.yahoo_search.primp.Client", FakeClient):
            s = YahooSearcher(sleep=lambda x: None)
            s.search("a")
            s.search("b")
        self.assertNotEqual(used[0], used[1])
        self.assertEqual(used[1], used[2])

    def test_bi_chan_mai_thi_dung_han(self):
        calls = []
        s = YahooSearcher(fail_limit=2, pauses=(0,), fetch=lambda p: calls.append(1) or (500, ""), sleep=lambda x: None)
        for _ in range(20):
            with self.assertRaises(YahooBlocked):
                s.search("q")
        self.assertTrue(s.stopped)
        self.assertEqual(len(calls), 4)

    def test_khong_co_ket_qua_khac_bi_chan(self):
        s = YahooSearcher(fetch=lambda p: (200, "<html><body>x</body></html>"), sleep=lambda x: None)
        self.assertEqual(s.search("q"), [])
        self.assertFalse(s.stopped)


class TmpCase(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.hist = os.path.join(t.name, "crawl_history.json")

    def read(self, raw=False):
        with open(self.hist, encoding="utf-8") as f:
            return f.read() if raw else json.load(f)


class DedupTests(TmpCase):
    def seed(self, n=3):
        d = DedupManager("", self.hist)
        for i in range(n):
            d.register({"platform_id": f"douyin:{i}", "url": f"u{i}", "md5": f"m{i}"})
        return d

    def test_ghi_roi_doc_lai(self):
        self.seed()
        self.assertTrue(DedupManager("", self.hist).is_duplicate_candidate("u2", "douyin", "2"))
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith(".tmp")], [])

    def test_file_hong_duoc_khoi_phuc_tu_bak(self):
        self.seed()
        DedupManager("", self.hist)  # tạo .bak
        with open(self.hist, "w", encoding="utf-8") as f:
            f.write('{"records": [{"url": "u0"')
        self.assertEqual(len(DedupManager("", self.hist).history_records), 3)
        self.assertEqual(len(self.read()["records"]), 3)
        self.assertTrue(any(".hong-" in f for f in os.listdir(self.dir)))

    def test_file_hong_khong_co_bak_thi_dung_va_giu_nguyen(self):
        with open(self.hist, "w", encoding="utf-8") as f:
            f.write("{hong")
        with self.assertRaises(RuntimeError):
            DedupManager("", self.hist)
        self.assertEqual(self.read(raw=True), "{hong")

    def test_loi_giua_luc_ghi_khong_hong_file_chinh(self):
        d = self.seed()
        with mock.patch("cn_video_crawler.dedup.json.dump", side_effect=OSError("mất điện")):
            with self.assertRaises(OSError):
                d.register({"url": "u9"})
        self.assertEqual(len(self.read()["records"]), 3)


class SkipCacheTests(TmpCase):
    def cache(self, **kw):
        return SkipCache(os.path.join(self.dir, "skip.jsonl"), **kw)

    def test_video_ngang_chi_bo_khi_can_doc(self):
        self.cache().add("haokan", "1", "horizontal")
        self.assertTrue(self.cache().should_skip("haokan", "1"))
        self.assertFalse(self.cache(vertical_only=False).should_skip("haokan", "1"))

    def test_lac_de_theo_bo_tu_khoa(self):
        a, b = terms_fingerprint(["x"], []), terms_fingerprint(["y"], [])
        self.cache(terms=a).add("douyin", "1", "irrelevant")
        self.assertTrue(self.cache(terms=a).should_skip("douyin", "1"))
        self.assertFalse(self.cache(terms=b).should_skip("douyin", "1"))

    def test_loi_tam_thoi_duoc_thu_lai_va_het_han(self):
        c = self.cache()
        c.add("douyin", "1", "timeout")
        self.assertFalse(c.should_skip("douyin", "1"))
        c.add("douyin", "1", "parse_failed")
        self.assertTrue(c.should_skip("douyin", "1"))
        with mock.patch("cn_video_crawler.skip_cache.time.time", return_value=time.time() + 8 * 86400):
            self.assertFalse(c.should_skip("douyin", "1"))

    def test_dong_ghi_do_khong_lam_hong(self):
        self.cache().add("douyin", "1", "duration")
        with open(os.path.join(self.dir, "skip.jsonl"), "a", encoding="utf-8") as f:
            f.write('{"id": "dou')
        self.assertTrue(self.cache().should_skip("douyin", "1"))


class FakeBili:
    """200 cho `ok` lượt tìm đầu, sau đó 412."""
    def __init__(self, ok):
        self.ok, self.searches = ok, 0

    def get(self, url, params=None, **kw):
        if "search/type" in url:
            self.searches += 1
            if self.searches > self.ok:
                return SimpleNamespace(status_code=412, json=lambda: {})
            n = self.searches
            res = [{"bvid": f"BV{n:010d}", "title": "洗衣机清洗", "duration": "0:30"},
                   {"bvid": f"BX{n:010d}", "title": "洗衣机清洗", "duration": "9:30"}]
            return SimpleNamespace(status_code=200, json=lambda: {"code": 0, "data": {"result": res}})
        if "view" in url:
            odd = int(url[-1]) % 2
            dim = {"width": 720, "height": 1280} if odd else {"width": 1280, "height": 720}
            return SimpleNamespace(status_code=200, json=lambda: {"data": {"duration": 30, "cid": 1, "dimension": dim}})
        return SimpleNamespace(status_code=200, json=lambda: {})


class CrawlerTests(TmpCase):
    def bili(self, ok, queries):
        fake, deferred = FakeBili(ok), []
        skip = SkipCache(os.path.join(self.dir, "s.jsonl"))
        with mock.patch.object(vc.creq, "Session", return_value=fake), mock.patch.object(vc.time, "sleep"), mock.patch("builtins.print"):
            got = vc.discover_bilibili_vertical(queries, DedupManager("", self.hist), set(), pages_per_q=1, skip=skip, deferred=deferred)
        return fake, got, deferred, skip

    def test_bilibili_bi_chan_thi_nghi_som_va_de_lai_tu_khoa(self):
        qs = [f"q{i}" for i in range(60)]
        fake, got, deferred, _ = self.bili(4, qs)
        self.assertEqual(deferred, qs[4:])
        self.assertEqual(fake.searches, 4 + 3 * 2)
        self.assertEqual(len(got), 2)

    def test_bilibili_nho_video_ngang(self):
        _, got, deferred, skip = self.bili(99, ["a", "b"])
        self.assertEqual(deferred, [])
        self.assertEqual([c["item_id"] for c in got], ["BV0000000001"])
        self.assertTrue(skip.should_skip("bilibili", "BV0000000002"))

    def test_haokan_loai_video_ngang_truoc_khi_tai(self):
        ngang = {"clarityUrl": [{"url": "http://a", "vodVideoHW": "360$$640", "videoSize": 5}]}
        doc = {"clarityUrl": [{"url": "http://a", "vodVideoHW": "640$$360", "videoSize": 5}]}
        self.assertEqual(vc.pick_haokan_stream(ngang), ("", "horizontal"))
        self.assertEqual(vc.pick_haokan_stream(ngang, vertical_only=False), ("http://a", ""))
        self.assertEqual(vc.pick_haokan_stream(doc), ("http://a", ""))
        self.assertEqual(vc.pick_haokan_stream({}), ("", "parse_failed"))

    def test_kuaishou_duoc_xep_hang(self):
        pool = defaultdict(dict, douyin={str(i): f"d{i}" for i in range(12)}, kuaishou={"k": "k1"}, weishi={"w": "w1"})
        q = vc.build_download_queue(pool, ["douyin", "bilibili", "kuaishou", "weishi"])
        self.assertEqual(len(q), 14)
        self.assertLess(q.index("k1"), 8)
        self.assertEqual(q[:5], ["d0", "d1", "d2", "d3", "d4"])

    def test_ca_dot_link_chua_kip_chay_duoc_xep_lai(self):
        """8 link đầu treo tới hết giờ; các link chưa bắt đầu vẫn phải được tải ở lô sau."""
        import threading
        release, tried = threading.Event(), []

        def fake_dl(c, staging):
            tried.append(c["item_id"])
            if c["item_id"].startswith("treo"):
                release.wait(5)
            c["fail"] = "horizontal"
            return None

        ids = [f"treo{i:012d}" for i in range(8)] + [f"ok{i:012d}" for i in range(10)]
        cands = [{"platform": "bilibili", "item_id": i, "url": i} for i in ids]
        real_wait = vc.concurrent.futures.wait
        topic = dict(vc.ACTIVE_TOPIC, name="t", prefix="T", output_dir=os.path.join(self.dir, "out"), csv_path=os.path.join(self.dir, "out", "a.csv"), queries=["q"])
        with mock.patch.object(vc, "ACTIVE_TOPIC", topic), mock.patch.object(vc, "FAST_SSD_STAGING", os.path.join(self.dir, "st")), \
                mock.patch.object(config, "HISTORY_PATH", self.hist), mock.patch.object(config, "SKIP_CACHE_PATH", os.path.join(self.dir, "s.jsonl")), \
                mock.patch.object(vc, "discover_bilibili_vertical", return_value=cands), mock.patch.object(vc, "discover_haokan_api", return_value=[]), \
                mock.patch.object(vc, "discover_yahoo_multi_cn", return_value={}), mock.patch.object(vc, "discover_mbaidu_and_360_cn", return_value={}), \
                mock.patch.object(vc, "download_cn_candidate", fake_dl), mock.patch.object(vc, "BOOSTER_LOG_JSON", "khong-co"), \
                mock.patch.object(vc.concurrent.futures, "wait", lambda f, timeout: real_wait(f, timeout=0.5)), mock.patch("builtins.print"):
            vc.run_massive_vertical_campaign(max_new_videos=5)
        release.set()
        self.assertEqual(sorted(tried), sorted(ids))
        skip = SkipCache(os.path.join(self.dir, "s.jsonl"))
        self.assertTrue(skip.should_skip("bilibili", ids[-1]))
        self.assertFalse(skip.should_skip("bilibili", ids[0]))  # hết giờ một lần: vẫn được thử lại

    def test_nhan_csv_theo_chu_de(self):
        khac = {"name": "tay_da_nang", "prefix": "TayDaNang"}
        self.assertNotIn("VSLG", vc.csv_category("TayDaNang_Doc9x16_a.mp4", khac))
        self.assertIn("ngang", vc.csv_category("TayDaNang_Ngang_a.mp4", khac))
        self.assertIn("VSLG", vc.csv_category("VslgCan_Doc9x16_a.mp4", {"name": "vslg_can_ban_auto3", "prefix": "VslgCan"}))

    def test_mac_dinh_khong_ghi_len_drive(self):
        for p in (config.DEFAULT_OUTPUT_DIR, vc.VERT_OUTPUT_DIR, vc.VERT_CSV_PATH):
            self.assertTrue(p.startswith(config.LOCAL_WORK_DIR), p)


if __name__ == "__main__":
    unittest.main()
