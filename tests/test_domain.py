import json
import os
import unittest

from cn_video_crawler.domain.naming import build_filename, build_slug, csv_label
from cn_video_crawler.domain.relevance import is_relevant, matches_query
from cn_video_crawler.domain.topic import build_topic, find_topic_file, read_topic_file
from cn_video_crawler.platforms import PLATFORMS, parse_url, select
from tests.helpers import TmpCase

EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "topic.example.json")


class TopicTests(TmpCase):
    def test_file_mau_nap_duoc(self):
        topic = build_topic(read_topic_file(EXAMPLE), self.paths.outputs)
        self.assertEqual(topic.output_dir, os.path.join(self.paths.outputs, "ten_chu_de"))
        self.assertTrue(topic.vertical_only)

    def test_go_sai_ten_truong_thi_bao(self):
        with self.assertRaisesRegex(ValueError, "must_contains"):
            self.topic(must_contains=["x"])

    def test_tim_file_theo_ten_hoac_duong_dan(self):
        os.makedirs(self.paths.topics)
        path = os.path.join(self.paths.topics, "a.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"name": "a"}, f)
        self.assertEqual(find_topic_file("a", self.paths.topics), path)
        self.assertEqual(find_topic_file(path, self.paths.topics), path)
        with self.assertRaises(FileNotFoundError):
            find_topic_file("khong_co", self.paths.topics)


class RelevanceTests(TmpCase):
    def test_loc_theo_tu_bat_buoc(self):
        t = self.topic(must_contain_core=["咖啡"], must_contain_action=["拉花"], exclude_terms=["电影"])
        self.assertTrue(is_relevant(t, "手冲咖啡拉花教程"))
        self.assertFalse(is_relevant(t, "手冲咖啡"))
        self.assertFalse(is_relevant(t, "电影里的咖啡拉花"))

    def test_khong_khai_bao_bo_loc_thi_so_voi_tu_khoa(self):
        t = self.topic()
        self.assertTrue(is_relevant(t, "新手也能学会的拿铁咖啡 拉花技巧", query="咖啡拉花教程"))
        self.assertFalse(is_relevant(t, "今天去公园遛狗", query="咖啡拉花教程"))
        self.assertTrue(matches_query("DIY latte art at home", "latte art"))

    def test_tieu_de_qua_ngan(self):
        t = self.topic(must_contain_core=["咖啡"])
        self.assertTrue(is_relevant(t, "", short_text_ok=True))
        self.assertFalse(is_relevant(t, ""))


class NamingTests(unittest.TestCase):
    RULES = [[{"any": ["滴滤", "手冲"], "tag": "PhaTay"}, {"any": ["咖啡"], "tag": "CaPhe"}], [{"any": ["教程"], "tag": "HuongDan"}]]

    def test_moi_nhom_lay_luat_dau_tien(self):
        self.assertEqual(build_slug("手冲咖啡教程", self.RULES, "X"), "PhaTay_HuongDan")
        self.assertEqual(build_slug("茶", self.RULES, "MacDinh"), "MacDinh")
        self.assertEqual(build_slug("茶", (), "MacDinh"), "MacDinh")

    def test_ten_file_va_nhan(self):
        name = build_filename("CaPhe", "PhaTay", "Douyin", "123", False)
        self.assertEqual(name, "CaPhe_Ngang_PhaTay_Douyin_123.mp4")
        self.assertEqual(csv_label("Video cà phê", name), "Video cà phê (Khung ngang)")


class PlatformTests(unittest.TestCase):
    def test_nhan_link_dua_thang(self):
        cases = {
            "https://www.douyin.com/video/7722453066619850022?x=1": "douyin:7722453066619850022",
            "https://www.bilibili.com/video/BV1kCCBzzErR/?spm=1": "bilibili:BV1kCCBzzErR",
            "https://www.xiaohongshu.com/explore/69855ac2000000001a0214ef?xsec_token=abc": "xiaohongshu:69855ac2000000001a0214ef",
            "https://www.kuaishou.com/short-video/3xabcdefghij": "kuaishou:3xabcdefghij",
            "https://haokan.baidu.com/v?pd=wise&vid=12991614239013780754": "haokan:12991614239013780754",
            "https://weibo.com/tv/show/1034:5374437370036268": "weibo:1034:5374437370036268",
        }
        for url, key in cases.items():
            with self.subTest(key):
                cand = parse_url(url)
                self.assertEqual((cand.key, cand.direct, cand.raw_url), (key, True, url))
        self.assertEqual(parse_url("https://www.tiktok.com/@a/video/123?x=1").url, "https://www.tiktok.com/@a/video/123")
        self.assertIsNone(parse_url("https://www.youtube.com/shorts/abcdefghijk"))

    def test_chon_nen_tang(self):
        self.assertEqual([p.name for p in select(["bilibili", "douyin"])], ["douyin", "bilibili"])
        self.assertNotIn(PLATFORMS["tiktok"], select(()))
        with self.assertRaises(ValueError):
            select(["youtube"])
