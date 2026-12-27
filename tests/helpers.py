import logging
import tempfile
import unittest

from cn_video_crawler.domain.topic import build_topic
from cn_video_crawler.settings import Paths

logging.getLogger("cn_video_crawler").setLevel(logging.CRITICAL)  # giữ màn hình test gọn; assertLogs vẫn bắt được


class TmpCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.paths = Paths(tmp.name)

    def topic(self, **kw):
        return build_topic({"name": "chu_de", "queries": ["咖啡拉花"], **kw}, self.paths.outputs)
