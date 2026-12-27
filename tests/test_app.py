import os
import threading
import time
from argparse import Namespace
from unittest import mock

from cn_video_crawler import cli, downloaders
from cn_video_crawler.app import crawl
from cn_video_crawler.app.auto import AutoOptions, run_until_target
from cn_video_crawler.app.keywords import KeywordExpander
from cn_video_crawler.domain.models import Candidate, Downloaded, MediaInfo, Rejected
from cn_video_crawler.downloaders import parsers
from cn_video_crawler.downloaders.base import DownloadJob
from cn_video_crawler.downloaders.direct import pick_haokan_stream
from cn_video_crawler.infra.media import parse_probe
from cn_video_crawler.storage.history import History
from cn_video_crawler.storage.skip_cache import SkipCache
from tests.helpers import TmpCase


def cands(platform, n, start=0):
    return [Candidate(platform, f"{i:015d}", f"{platform}/{i}", f"咖啡 {i}") for i in range(start, start + n)]


class CrawlTests(TmpCase):
    def crawl(self, found, fetch, max_new=100, **kw):
        run = crawl.CrawlRun(self.topic(slug_rules=[[{"any": ["咖啡"], "tag": "CaPhe"}]]), self.paths)
        with mock.patch.object(run, "discover", return_value=found), mock.patch.object(crawl, "fetch", fetch):
            return run.run(max_new, **kw)

    @staticmethod
    def good(cand, topic, staging):
        path = os.path.join(staging, cand.item_id + ".mp4")
        with open(path, "w") as f:
            f.write(cand.key)
        return Downloaded(cand, path, cand.title, MediaInfo(720, 1280, 20.0))

    def test_luu_ghi_lich_su_va_khong_tai_lai(self):
        report = self.crawl(cands("douyin", 3), self.good)
        self.assertEqual((report.new, report.total_files), (3, 3))
        self.assertIn("chu_de_Doc9x16_CaPhe_Douyin_000000000001.mp4", os.listdir(self.topic().output_dir))
        self.assertEqual(len(History(self.paths.history).records), 3)
        self.assertEqual(self.crawl(cands("douyin", 3), self.good).new, 0)
        self.assertEqual(os.listdir(self.paths.staging), [])

    def test_dung_dung_so_luong(self):
        self.assertEqual(self.crawl(cands("douyin", 10), self.good, max_new=4).new, 4)

    def test_link_hong_duoc_nho_nhung_link_dua_thang_van_thu_lai(self):
        calls = []

        def bad(cand, topic, staging):
            calls.append(cand.key)
            raise Rejected("image_note")

        url = "https://www.douyin.com/video/700000000000000001"
        self.crawl([], bad, urls=[url], search=False)
        self.crawl([], bad, urls=[url], search=False)
        self.assertEqual(len(calls), 2)
        self.crawl([Candidate("douyin", "700000000000000001", "x")], bad)
        self.assertEqual(len(calls), 2)

    def test_link_chua_kip_chay_duoc_xep_lai(self):
        release, tried = threading.Event(), []

        def slow(cand, topic, staging):
            tried.append(cand.key)
            if cand.platform == "douyin":
                release.wait(5)
            raise Rejected("horizontal")

        found = cands("douyin", 8) + cands("zhihu", 10)
        with mock.patch.object(crawl.settings, "BATCH_TIMEOUT", 0.5), mock.patch.object(crawl, "interleave", lambda c: c):
            report = self.crawl(found, slow)
        release.set()
        self.assertEqual(sorted(tried), sorted(c.key for c in found))
        self.assertEqual(report.failures["douyin"]["timeout"], 8)
        skip = SkipCache(self.paths.skip_cache)
        self.assertTrue(skip.should_skip(found[-1].key))
        self.assertFalse(skip.should_skip(found[0].key))

    def test_xep_xen_ke_khong_bo_roi_nen_tang(self):
        queue = crawl.interleave(cands("douyin", 12) + cands("kuaishou", 1) + cands("weishi", 1))
        self.assertEqual(len(queue), 14)
        self.assertEqual([c.platform for c in queue[:7]], ["douyin"] * 5 + ["kuaishou", "weishi"])


class DownloaderTests(TmpCase):
    def fetch(self, *chain, **topic):
        with mock.patch.dict(downloaders.DOWNLOADERS, douyin=chain), \
                mock.patch.object(downloaders.media, "probe", return_value=MediaInfo(720, 1280, 20)):
            return downloaders.fetch(Candidate("douyin", "1", "u"), self.topic(**topic), self.dir)

    def test_cach_dau_hong_thi_thu_cach_sau(self):
        def boom(job):
            raise KeyError("x")
        self.assertEqual(self.fetch(boom, lambda job: "ok").title, "ok")
        with self.assertRaisesRegex(Rejected, "error:KeyError"):
            self.fetch(boom)

    def test_ly_do_cuoi_cung_thi_khong_thu_tiep(self):
        def final(job):
            raise Rejected("horizontal")
        with self.assertRaisesRegex(Rejected, "horizontal"):
            self.fetch(final, lambda job: "ok")

    def test_kiem_tra_file_that_theo_yeu_cau(self):
        with self.assertRaisesRegex(Rejected, "duration"):
            self.fetch(lambda job: "ok", max_duration=10)

    def test_haokan_loai_video_ngang_truoc_khi_tai(self):
        def meta(shape):
            return {"clarityUrl": [{"url": "http://a", "vodVideoHW": shape, "videoSize": 5}]}
        with self.assertRaisesRegex(Rejected, "horizontal"):
            pick_haokan_stream(meta("360$$640"), True)
        self.assertEqual(pick_haokan_stream(meta("360$$640"), False), "http://a")
        self.assertEqual(pick_haokan_stream(meta("640$$360"), True), "http://a")

    def test_luong_hls_di_qua_ffmpeg(self):
        info = {"download_url": "https://x/a.m3u8?k=1", "title": "咖啡拉花"}
        fake = mock.Mock(return_value=mock.Mock(parsefromurl=mock.Mock(return_value=[info])))
        job = DownloadJob(Candidate("acfun", "ac1", "u", query="咖啡拉花"), self.topic(), "out.mp4", self.dir)
        with mock.patch.object(parsers.media, "download_hls", return_value=True) as hls, mock.patch.object(parsers, "download_file") as plain:
            self.assertEqual(parsers._download_with(fake, job), "咖啡拉花")
        self.assertEqual((hls.call_count, plain.call_count), (1, 0))

    def test_doc_co_xoay(self):
        def info(**kw):
            return parse_probe({"streams": [{"codec_type": "video", "width": 1280, "height": 720, **kw}], "format": {"duration": "9.96"}})
        self.assertFalse(info().is_portrait)
        self.assertTrue(info(tags={"rotate": "90"}).is_portrait)
        self.assertTrue(info(side_data_list=[{"rotation": -90}]).is_portrait)


class AutoTests(TmpCase):
    def test_mo_rong_tu_khoa_khi_can_nguon_roi_dung(self):
        topic, waves = self.topic(), []

        def wave(t, paths, page, max_new):
            waves.append((t.queries, page))
            n = 2 if t.queries == ("新咖啡",) and page == 1 else 0
            for i in range(n):
                open(os.path.join(t.output_dir, f"{len(waves)}_{i}.mp4"), "w").close()
            return n

        batches = iter([["新咖啡"], [], [], []])
        expander = mock.Mock(used=set(), frontier=["x"], next_batch=lambda: next(batches))
        with mock.patch("cn_video_crawler.app.auto.keep_awake"):
            report = run_until_target(topic, self.paths, AutoOptions(target=5, min_gain=1), wave, expander)
        self.assertEqual((report["total"], report["reason"]), (2, "HẾT NGUỒN"))
        self.assertEqual(waves[:2], [(("咖啡拉花",), 1), (("新咖啡",), 1)])

    def test_tu_khoa_moi_bam_theo_chu_de(self):
        answers = {"咖啡拉花": ["咖啡拉花教程", "公园遛狗视频", "咖啡拉花电影"], "咖啡拉花教程": ["咖啡拉花教程慢动作"]}
        e = KeywordExpander(self.topic(exclude_terms=["电影"]), lambda w: answers.get(w, []))
        self.assertEqual(e.next_batch(want=1), ["咖啡拉花教程"])
        self.assertEqual(e.next_batch(), ["咖啡拉花教程慢动作"])


class CliTests(TmpCase):
    def args(self, *argv) -> Namespace:
        return cli.build_parser().parse_args(["crawl", *argv])

    def test_yeu_cau_bang_dong_lenh(self):
        t = cli.topic_from_args(self.args("--query", "咖啡", "--query", "拉花", "--must-contain", "咖啡，拿铁", "--prefix", "CaPhe", "--allow-horizontal"), self.paths)
        self.assertEqual((t.queries, t.core_terms, t.prefix, t.vertical_only), (("咖啡", "拉花"), ("咖啡", "拿铁"), "CaPhe", False))
        self.assertTrue(t.output_dir.startswith(self.paths.outputs))

    def test_dong_lenh_ghi_de_file_chu_de(self):
        os.makedirs(self.paths.topics)
        with open(os.path.join(self.paths.topics, "a.json"), "w", encoding="utf-8") as f:
            f.write('{"name": "a", "queries": ["x"], "exclude_terms": ["y"]}')
        t = cli.topic_from_args(self.args("--preset", "a", "--exclude", "z", "--platforms", "douyin"), self.paths)
        self.assertEqual((t.queries, t.exclude_terms, t.platforms), (("x",), ("y", "z"), ("douyin",)))

    def test_chi_dua_link_kem_tuy_chon_khac(self):
        t = cli.topic_from_args(self.args("--urls-file", "x.txt", "--seeds-only", "--allow-horizontal"), self.paths)
        self.assertEqual((t.prefix, t.vertical_only), ("CNVideo", False))

    def test_khong_noi_muon_gi_thi_bao_loi_chu_khong_tu_chon(self):
        with self.assertRaisesRegex(ValueError, "muốn crawl gì"):
            cli.topic_from_args(self.args(), self.paths)
