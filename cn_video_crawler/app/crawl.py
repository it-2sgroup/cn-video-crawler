"""Một đợt crawl: tìm link -> xếp hàng -> tải -> chống trùng -> lưu và ghi bảng kê."""
import logging
import os
import shutil
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field

from .. import settings
from ..domain.models import Candidate, Downloaded, Rejected
from ..domain.naming import build_filename, build_slug
from ..domain.topic import Topic
from ..downloaders import fetch
from ..infra import media
from ..platforms import PLATFORMS, parse_url, select
from ..sources import SearchContext, build_sources
from ..storage.history import History, file_md5
from ..storage.manifest import write_manifest
from ..storage.skip_cache import SkipCache

log = logging.getLogger(__name__)


@dataclass
class CrawlReport:
    saved: Counter = field(default_factory=Counter)
    tried: Counter = field(default_factory=Counter)
    failures: dict = field(default_factory=lambda: defaultdict(Counter))
    total_files: int = 0
    seconds: float = 0.0

    @property
    def new(self) -> int:
        return sum(self.saved.values())

    def lines(self) -> list[str]:
        out = []
        for name, tried in self.tried.most_common():
            why = ", ".join(f"{k}={v}" for k, v in self.failures[name].most_common())
            out.append(f"  - {name:12s}: thử {tried}, lưu {self.saved[name]}" + (f" | hỏng: {why}" if why else ""))
        return out


def interleave(cands: list[Candidate]) -> list[Candidate]:
    """Xếp xen kẽ theo trọng số nền tảng; nền tảng nào cũng có lượt."""
    pools = defaultdict(list)
    for c in cands:
        pools[c.platform].append(c)
    order = sorted(pools, key=lambda n: -PLATFORMS[n].weight)
    queue = []
    while any(pools.values()):
        for name in order:
            w = PLATFORMS[name].weight
            queue += pools[name][:w]
            pools[name] = pools[name][w:]
    return queue


class CrawlRun:
    def __init__(self, topic: Topic, paths: settings.Paths, page: int = 1):
        self.topic, self.paths, self.page = topic, paths, page
        self.platforms = select(topic.platforms)
        os.makedirs(topic.output_dir, exist_ok=True)
        self.history = History(paths.history, [topic.output_dir, *topic.dedup_dirs])
        self.skip = SkipCache(paths.skip_cache, topic.vertical_only, topic.filter_fingerprint)
        self.existing = [n for n in os.listdir(topic.output_dir) if n.lower().endswith(".mp4")]
        self.report = CrawlReport()

    # ---- tìm ----

    def _is_known(self, key: str) -> bool:
        return self.history.has_link(key) or self.skip.should_skip(key)

    def _reject(self, cand: Candidate, reason: str) -> None:
        self.skip.add(cand.key, reason)

    def _is_new(self, cand: Candidate) -> bool:
        if self.history.has_link(cand.key, cand.url) or any(f"_{cand.short_id}" in n for n in self.existing):
            return False
        return cand.direct or not self.skip.should_skip(cand.key)

    def discover(self) -> list[Candidate]:
        ctx = SearchContext(self.topic, self.platforms, self.page, self._is_known, self._reject)
        sources = build_sources(ctx)
        found = [c for s in sources for c in s.search()]
        return found + [c for s in sources for c in s.resume()]

    # ---- tải ----

    def run(self, max_new: int, urls=(), search: bool = True) -> CrawlReport:
        started = time.time()
        log.info("Chủ đề %s: %d từ khóa, %d video đã có trong %s", self.topic.name, len(self.topic.queries), len(self.existing), self.topic.output_dir)
        direct = []
        for url in urls:
            cand = parse_url(url)
            if cand:
                direct.append(cand)
            else:
                log.warning("Link không thuộc nền tảng nào được hỗ trợ: %s", url)
        found = self.discover() if search and self.topic.queries else []
        unique = {}
        for cand in direct + found:
            if self._is_new(cand):
                unique.setdefault(cand.key, cand)
        cands = list(unique.values())
        queue = [c for c in cands if c.direct] + interleave([c for c in cands if not c.direct])
        log.info("Link mới: %s | tải tối đa %d video", dict(Counter(c.platform for c in queue)), max_new)
        self._download_all(queue, max_new)

        self.report.total_files = write_manifest(self.topic, self.history.records)
        self.report.seconds = time.time() - started
        for line in self.report.lines():
            log.info(line)
        log.info("XONG sau %.0fs: +%d video, thư mục có %d video: %s", self.report.seconds, self.report.new, self.report.total_files, self.topic.output_dir)
        return self.report

    def _download_all(self, queue: list[Candidate], max_new: int) -> None:
        staging = os.path.join(self.paths.staging, f"{self.topic.name}_{uuid.uuid4().hex[:8]}")
        os.makedirs(staging, exist_ok=True)
        queue = list(queue)
        try:
            while queue and self.report.new < max_new:
                batch, queue = queue[:settings.BATCH_SIZE], queue[settings.BATCH_SIZE:]
                queue += self._download_batch(batch, staging, max_new)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _download_batch(self, batch: list[Candidate], staging: str, max_new: int) -> list[Candidate]:
        """Trả về những link chưa kịp bắt đầu khi hết giờ, để xếp lại hàng."""
        pool = ThreadPoolExecutor(settings.DOWNLOAD_WORKERS)
        try:
            jobs = {pool.submit(fetch, c, self.topic, staging): c for c in batch}
            done, late = wait(jobs, timeout=settings.BATCH_TIMEOUT)
            waiting = [jobs[f] for f in late if f.cancel()]
            for fut in late:
                if not fut.cancelled():
                    self._fail(jobs[fut], "timeout")
            for fut in done:
                cand = jobs[fut]
                try:
                    video = fut.result()
                except Rejected as ex:
                    self._fail(cand, ex.reason)
                    continue
                if self.report.new >= max_new:
                    media.remove(video.path)
                    continue
                self._save(video)
            return waiting
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _fail(self, cand: Candidate, reason: str) -> None:
        self.report.tried[cand.platform] += 1
        self.report.failures[cand.platform][reason] += 1
        self._reject(cand, reason)

    def _save(self, video: Downloaded) -> None:
        cand, info, topic = video.candidate, video.media, self.topic
        md5 = file_md5(video.path)
        if self.history.has_file(md5, info.douyin_vid):
            media.remove(video.path)
            self._fail(cand, "duplicate")
            return
        slug = build_slug(f"{video.title} {cand.title}", topic.slug_rules, topic.default_slug)
        display = PLATFORMS[cand.platform].display
        name = build_filename(topic.prefix, slug, display, cand.short_id, info.height > info.width)
        if os.path.exists(os.path.join(topic.output_dir, name)):
            name = f"{name[:-4]}_{uuid.uuid4().hex[:4]}.mp4"
        dest = os.path.join(topic.output_dir, name)
        shutil.move(video.path, dest)
        resolution = f"{info.width}x{info.height}"
        self.history.add({
            "topic": topic.name, "filename": name, "saved_path": dest,
            "platform": cand.platform, "platform_id": cand.key, "url": cand.url, "query": cand.query,
            "title": video.title, "duration_sec": info.duration, "resolution": resolution, "is_vertical": info.height > info.width,
            "summary_vi": f"[{resolution}, {info.duration}s] {video.title[:150]}",
            "douyin_vid": info.douyin_vid, "md5": md5,
        })
        self.report.tried[cand.platform] += 1
        self.report.saved[cand.platform] += 1
        log.info("  +%d %s (%s, %ss)", self.report.new, name, resolution, info.duration)
