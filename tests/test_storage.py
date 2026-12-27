import csv
import os
import time
from unittest import mock

from cn_video_crawler.storage.history import History
from cn_video_crawler.storage.lock import AlreadyRunning, RunLock
from cn_video_crawler.storage.manifest import write_manifest
from cn_video_crawler.storage.skip_cache import SkipCache
from tests.helpers import TmpCase


class HistoryTests(TmpCase):
    def seed(self, n=3):
        h = History(self.paths.history)
        for i in range(n):
            h.add({"platform_id": f"douyin:{i}", "url": f"u{i}", "md5": f"m{i}"})
        return h

    def write(self, text):
        with open(self.paths.history, "w", encoding="utf-8") as f:
            f.write(text)

    def test_ghi_roi_doc_lai(self):
        self.seed()
        h = History(self.paths.history)
        self.assertTrue(h.has_link("douyin:2"))
        self.assertTrue(h.has_link("khac:9", "u1"))
        self.assertTrue(h.has_file("m0"))
        self.assertFalse(any(n.endswith(".tmp") for n in os.listdir(self.dir)))

    def test_file_hong_duoc_khoi_phuc_tu_bak(self):
        self.seed()
        History(self.paths.history)
        self.write('{"records": [{"url": "u0"')
        with self.assertLogs("cn_video_crawler", "WARNING"):
            self.assertEqual(len(History(self.paths.history).records), 3)
        self.assertEqual(len(History(self.paths.history).records), 3)
        self.assertTrue(any(".hong-" in n for n in os.listdir(self.dir)))

    def test_file_hong_khong_co_bak_thi_dung_va_giu_nguyen(self):
        self.write("{hong")
        with self.assertRaises(RuntimeError):
            History(self.paths.history)
        with open(self.paths.history, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{hong")

    def test_loi_giua_luc_ghi_khong_hong_file_chinh(self):
        h = self.seed()
        with mock.patch("cn_video_crawler.storage.history.json.dump", side_effect=OSError):
            with self.assertRaises(OSError):
                h.add({"url": "u9"})
        self.assertEqual(len(History(self.paths.history).records), 3)

    def test_doc_ma_video_tu_ten_file(self):
        folder = os.path.join(self.dir, "cu")
        os.makedirs(folder)
        open(os.path.join(folder, "Ten_Bilibili_BV1kCCBzzErR.mp4"), "w").close()
        self.assertTrue(History(self.paths.history, [folder, "Z:/khong-co"]).has_link("bilibili:BV1kCCBzzErR"))


class SkipCacheTests(TmpCase):
    def cache(self, **kw):
        return SkipCache(self.paths.skip_cache, **kw)

    def test_video_ngang_chi_bo_khi_can_doc(self):
        self.cache().add("a:1", "horizontal")
        self.assertTrue(self.cache().should_skip("a:1"))
        self.assertFalse(self.cache(vertical_only=False).should_skip("a:1"))

    def test_lac_de_theo_bo_loc(self):
        a, b = self.topic(must_contain_core=["x"]).filter_fingerprint, self.topic(must_contain_core=["y"]).filter_fingerprint
        self.cache(terms=a).add("a:1", "irrelevant")
        self.assertTrue(self.cache(terms=a).should_skip("a:1"))
        self.assertFalse(self.cache(terms=b).should_skip("a:1"))

    def test_loi_tam_thoi_duoc_thu_lai_va_het_han(self):
        c = self.cache()
        c.add("a:1", "timeout")
        self.assertFalse(c.should_skip("a:1"))
        c.add("a:1", "parse_failed")
        self.assertTrue(c.should_skip("a:1"))
        with mock.patch("cn_video_crawler.storage.skip_cache.time.time", return_value=time.time() + 8 * 86400):
            self.assertFalse(c.should_skip("a:1"))

    def test_dong_ghi_do_khong_lam_hong(self):
        self.cache().add("a:1", "image_note")
        with open(self.paths.skip_cache, "a", encoding="utf-8") as f:
            f.write('{"id": "a')
        self.assertTrue(self.cache().should_skip("a:1"))


class OtherStorageTests(TmpCase):
    def test_khong_cho_hai_dot_chay_cung_luc(self):
        with RunLock(self.paths.lock):
            with self.assertRaises(AlreadyRunning):
                RunLock(self.paths.lock).__enter__()
        with RunLock(self.paths.lock):
            pass

    def test_bang_ke_dung_nhan_chu_de(self):
        topic = self.topic(label="Video cà phê")
        os.makedirs(topic.output_dir)
        name = "ChuDe_Doc9x16_X_Douyin_1.mp4"
        open(os.path.join(topic.output_dir, name), "w").close()
        self.assertEqual(write_manifest(topic, [{"filename": name, "platform": "douyin", "url": "u", "title": "t"}]), 1)
        with open(topic.csv_path, encoding="utf-8-sig", newline="") as f:
            row = list(csv.DictReader(f))[0]
        self.assertEqual((row["Phan_Loai_Khung_Hinh"], row["Nen_Tang_TQ"], row["Link_Goc"]), ("Video cà phê (Khung dọc 9:16)", "Douyin", "u"))
