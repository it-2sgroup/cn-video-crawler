"""Gác cổng: repo chỉ là khung. Chủ đề, từ khóa, đường dẫn riêng và dữ liệu phải nằm ngoài repo."""
import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HAN = re.compile(r"[\u3400-\u9fff]+")
# Chữ Hán được phép trong code: chỉ để nhận ra trang của nền tảng, không phải từ khóa chủ đề
ALLOWED_HAN = {"mainland.py": {"百度安全验证", "访问过于频繁"}, "direct.py": {"小红书"}}
ALLOWED_JSON = {"topic.example.json"}


def repo_files():
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, encoding="utf-8", check=True).stdout
    return [f for f in out.splitlines() if os.path.isfile(os.path.join(ROOT, f))]


class RepoCleanTests(unittest.TestCase):
    def package_sources(self):
        for f in repo_files():
            if f.startswith("cn_video_crawler/") and f.endswith(".py"):
                with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
                    yield f, fh.read()

    def test_khong_gan_cung_tu_khoa(self):
        for f, text in self.package_sources():
            extra = set(HAN.findall(text)) - ALLOWED_HAN.get(os.path.basename(f), set())
            self.assertFalse(extra, f"{f} chứa từ khóa gắn cứng {extra}: hãy đưa vào file chủ đề trong <data>/topics")

    def test_khong_gan_cung_duong_dan(self):
        for f, text in self.package_sources():
            if f != "cn_video_crawler/settings.py":
                self.assertIsNone(re.search(r"(?<![A-Za-z])[A-Z]:[\\/]", text), f"{f} chứa đường dẫn ổ đĩa gắn cứng")

    def test_khong_co_du_lieu_trong_repo(self):
        bad = [f for f in repo_files() if f.lower().endswith((".mp4", ".mp3", ".jpg", ".png", ".csv", ".log", ".jsonl", ".env"))
               or (f.endswith(".json") and f not in ALLOWED_JSON)]
        self.assertEqual(bad, [])

    def test_lop_trong_khong_phu_thuoc_lop_ngoai(self):
        forbidden = {
            "domain": ("sources", "downloaders", "storage", "infra", "app", "cli", "requests", "curl_cffi"),
            "infra": ("sources", "downloaders", "storage", "app", "cli"),
            "sources": ("downloaders", "storage", "app", "cli"),
            "downloaders": ("sources", "storage", "app", "cli"),
            "storage": ("sources", "downloaders", "app", "cli"),
            "app": ("cli",),
        }
        for f, text in self.package_sources():
            layer = f.split("/")[1]
            for name in forbidden.get(layer, ()):
                self.assertIsNone(re.search(rf"^\s*(from \.*{name}\b|import {name}\b|from \.+ import .*\b{name}\b)", text, re.M), f"{f} (lớp {layer}) không được dùng {name}")
