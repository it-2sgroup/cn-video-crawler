"""Chạy nhiều đợt tới khi đủ số video, hết nguồn hoặc hết giờ."""
import json
import logging
import os
import time
from dataclasses import dataclass

from .. import settings
from ..domain.topic import Topic
from ..infra.system import keep_awake
from .crawl import CrawlRun
from .keywords import KeywordExpander

log = logging.getLogger(__name__)


@dataclass
class AutoOptions:
    target: int
    wave_size: int = 250
    min_gain: int = 10       # đợt thêm ít hơn số này thì coi nhóm từ khóa đó đã cạn
    max_pages: int = 6
    expand_pages: int = 3
    dead_rounds: int = 3     # dừng khi ngần ấy vòng mở rộng liên tiếp không ra video
    max_hours: float = 12.0
    page_start: int = 1


def _run_wave(topic: Topic, paths: settings.Paths, page: int, max_new: int) -> int:
    return CrawlRun(topic, paths, page).run(max_new).new


def run_until_target(topic: Topic, paths: settings.Paths, opts: AutoOptions, run_wave=_run_wave, expander=None) -> dict:
    os.makedirs(topic.output_dir, exist_ok=True)
    started, waves = time.time(), 0
    expander = expander or KeywordExpander(topic)

    def total() -> int:
        return sum(n.lower().endswith(".mp4") for n in os.listdir(topic.output_dir))

    def stop_reason() -> str:
        if total() >= opts.target:
            return "ĐỦ MỤC TIÊU"
        return "HẾT GIỜ" if time.time() - started > opts.max_hours * 3600 else ""

    def run_pages(t: Topic, first: int, last: int) -> int:
        nonlocal waves
        gained = 0
        for page in range(first, last + 1):
            if stop_reason():
                break
            waves += 1
            log.info("=== Đợt %d, trang %d: đang có %d/%d video", waves, page, total(), opts.target)
            try:
                new = run_wave(t, paths, page, min(opts.wave_size, opts.target - total()))
            except (OSError, ValueError) as ex:  # lịch sử hỏng (RuntimeError) thì phải dừng hẳn
                log.error("Đợt %d hỏng: %r", waves, ex)
                new = 0
            gained += new
            if new < opts.min_gain:
                break
        return gained

    keep_awake(True)
    try:
        run_pages(topic, opts.page_start, opts.page_start + opts.max_pages - 1)
        dead = 0
        while not stop_reason() and dead < opts.dead_rounds:
            words = expander.next_batch()
            log.info("Mở rộng: %d từ khóa mới", len(words))
            if not words and not expander.frontier:
                break
            dead = 0 if words and run_pages(topic.with_queries(words), 1, opts.expand_pages) else dead + 1
    finally:
        keep_awake(False)

    report = {"topic": topic.name, "target": opts.target, "total": total(), "reason": stop_reason() or "HẾT NGUỒN",
              "hours": round((time.time() - started) / 3600, 2), "waves": waves, "used_queries": len(expander.used)}
    os.makedirs(paths.runs, exist_ok=True)
    with open(os.path.join(paths.runs, f"{topic.name}_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    log.info("KẾT THÚC: %(total)d/%(target)d video, %(reason)s", report)
    return report
