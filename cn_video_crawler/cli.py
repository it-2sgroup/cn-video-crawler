"""Dòng lệnh: nhận yêu cầu crawl của người dùng và chuyển thành Topic."""
import argparse
import logging
import os
import sys
import time

from .app.auto import AutoOptions, run_until_target
from .app.crawl import CrawlRun
from .domain.topic import Topic, build_topic, find_topic_file, read_topic_file
from .settings import Paths
from .storage.lock import AlreadyRunning, RunLock

DEFAULT_PREFIX = "CNVideo"


def _read_lines(path: str) -> list[str]:
    with open(path, encoding="utf-8-sig") as f:
        return [s for s in (line.strip() for line in f) if s and not s.startswith("#")]


def _split(text: str) -> list[str]:
    return [s.strip() for s in text.replace("，", ",").split(",") if s.strip()]


def topic_from_args(args, paths: Paths) -> Topic:
    """File chủ đề làm nền; tham số dòng lệnh ghi đè (riêng --exclude thì cộng thêm)."""
    data = read_topic_file(find_topic_file(args.topic, paths.topics)) if args.topic else {}
    queries = list(args.query or []) + (_read_lines(args.keywords_file) if args.keywords_file else [])
    if queries:
        data["queries"] = queries
    if args.must_contain:
        data["must_contain_core"] = _split(args.must_contain)
    if args.exclude:
        data["exclude_terms"] = list(data.get("exclude_terms") or []) + _split(args.exclude)
    if args.platforms:
        data["platforms"] = _split(args.platforms)
    for key in ("prefix", "output_dir"):
        if getattr(args, key):
            data[key] = getattr(args, key)
    if args.allow_horizontal:
        data["vertical_only"] = False
    if not data.get("queries") and not getattr(args, "urls_file", None):
        raise ValueError("Cần cho biết muốn crawl gì: --topic <tên>, --query <từ khóa> hoặc --urls-file <file link>")
    if not args.topic:
        data.setdefault("prefix", DEFAULT_PREFIX)
    return build_topic(data, paths.outputs)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cn_video_crawler", description="Crawl video mạng xã hội Trung Quốc theo yêu cầu")
    sub = ap.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--topic", "--preset", default="", help="tên file trong <data>/topics hoặc đường dẫn JSON")
    common.add_argument("--query", action="append", help="từ khóa tiếng Trung (lặp lại được)")
    common.add_argument("--keywords-file", default="", help="file từ khóa, mỗi dòng một từ")
    common.add_argument("--must-contain", default="", help="tiêu đề phải chứa một trong các từ này, cách nhau bằng dấu phẩy")
    common.add_argument("--exclude", default="", help="bỏ video có các từ này")
    common.add_argument("--platforms", default="", help="chỉ dùng các nền tảng này, ví dụ douyin,bilibili")
    common.add_argument("--prefix", default="", help="tiền tố tên file")
    common.add_argument("--output-dir", default="", help="thư mục lưu video")
    common.add_argument("--allow-horizontal", action="store_true", help="lấy cả video ngang")
    common.add_argument("--page-start", type=int, default=1, help="trang tìm kiếm bắt đầu")
    common.add_argument("--wait", action="store_true", help="nếu có đợt khác đang chạy thì chờ")
    common.add_argument("--verbose", action="store_true", help="in cả lỗi chi tiết của từng link")

    crawl = sub.add_parser("crawl", parents=[common], help="chạy một đợt")
    crawl.add_argument("--max-new", type=int, default=200, help="số video mới tối đa")
    crawl.add_argument("--urls-file", default="", help="file link đưa thẳng, mỗi dòng một link")
    crawl.add_argument("--seeds-only", action="store_true", help="chỉ tải link trong --urls-file, không tìm thêm")

    auto = sub.add_parser("auto", parents=[common], help="chạy nhiều đợt tới khi đủ số video")
    auto.add_argument("--target", type=int, required=True, help="tổng số video muốn có trong thư mục")
    auto.add_argument("--wave-size", type=int, default=AutoOptions.wave_size)
    auto.add_argument("--min-gain", type=int, default=AutoOptions.min_gain)
    auto.add_argument("--max-pages", type=int, default=AutoOptions.max_pages)
    auto.add_argument("--max-hours", type=float, default=AutoOptions.max_hours)

    sub.add_parser("topics", help="liệt kê chủ đề đã lưu")
    return ap


def _setup_logging(paths: Paths, name: str, verbose: bool) -> None:
    os.makedirs(paths.runs, exist_ok=True)
    handlers = [logging.StreamHandler(sys.stdout),
                logging.FileHandler(os.path.join(paths.runs, f"{name}_{time.strftime('%Y%m%d-%H%M%S')}.log"), encoding="utf-8")]
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(message)s", datefmt="%H:%M:%S", handlers=handlers, force=True)
    logging.getLogger(__package__).setLevel(logging.DEBUG if verbose else logging.INFO)
    logging.getLogger("primp").setLevel(logging.ERROR)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    paths = Paths.from_env()
    if args.command == "topics":
        names = sorted(n[:-5] for n in os.listdir(paths.topics) if n.endswith(".json")) if os.path.isdir(paths.topics) else []
        print("\n".join(names) or f"Chưa có chủ đề nào trong {paths.topics}")
        return 0
    try:
        topic = topic_from_args(args, paths)
        _setup_logging(paths, topic.name, args.verbose)
        with RunLock(paths.lock, wait=args.wait):
            if args.command == "auto":
                run_until_target(topic, paths, AutoOptions(args.target, args.wave_size, args.min_gain, args.max_pages,
                                                           max_hours=args.max_hours, page_start=args.page_start))
            else:
                urls = _read_lines(args.urls_file) if args.urls_file else []
                CrawlRun(topic, paths, args.page_start).run(args.max_new, urls, search=not args.seeds_only)
    except (ValueError, FileNotFoundError, AlreadyRunning, RuntimeError) as ex:
        print(f"Lỗi: {ex}", file=sys.stderr)
        return 2
    return 0
