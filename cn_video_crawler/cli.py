"""Command-Line Interface & Orchestrator for VSLG Saiza AI Video Crawler."""
import argparse
import concurrent.futures
import json
import os
import shutil
import sys
import time
from collections import defaultdict
from typing import List

# Allow running directly via `python D:\project\cn-video-crawler\cn_video_crawler\cli.py`
if __package__ is None or __package__ == "":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from cn_video_crawler import config
    from cn_video_crawler.dedup import DedupManager
    from cn_video_crawler.discovery import VideoCandidate, discover_parallel, parse_direct_url
    from cn_video_crawler.downloader import MultiPlatformDownloader
    from cn_video_crawler.analyzer import VideoSceneAnalyzer, build_scene_filename
else:
    from . import config
    from .dedup import DedupManager
    from .discovery import VideoCandidate, discover_parallel, parse_direct_url
    from .downloader import MultiPlatformDownloader
    from .analyzer import VideoSceneAnalyzer, build_scene_filename


def run_pipeline(
    output_dir: str = config.DEFAULT_OUTPUT_DIR,
    platforms: List[str] = None,
    max_per_platform: int = 8,
    max_total: int = 30,
    max_duration: int = config.MAX_DURATION_SEC,
    seed_urls: List[str] = None,
    extra_queries: List[str] = None,
    dl_workers: int = 3,
) -> dict:
    platforms = platforms or list(config.SUPPORTED_PLATFORMS)
    os.makedirs(output_dir, exist_ok=True)
    os.makedirs(config.STAGING_DIR, exist_ok=True)

    dedup = DedupManager(config.DRIVE_PROJECT_ROOT, config.HISTORY_PATH)
    print(f"[Init] Loaded {len(dedup.known_vids)} existing Drive video IDs & {len(dedup.known_urls)} history URLs.")
    print(f"[Init] Output directory (flat): {output_dir}")

    # 1. Build query map
    scene_queries = {k: list(v) for k, v in config.SCENE_QUERIES.items()}
    if extra_queries:
        scene_queries.setdefault("Canh2_CanBanThaiRa", []).extend(extra_queries)

    # 2. Parallel discovery across platforms
    candidates: List[VideoCandidate] = []
    if seed_urls:
        for u in seed_urls:
            c = parse_direct_url(u)
            if c and not dedup.is_duplicate_candidate(c.url, c.platform, c.item_id):
                candidates.append(c)

    print(f"[Discovery] Searching in parallel across: {', '.join(platforms)} ...")
    discovered = discover_parallel(scene_queries, platforms, per_query_limit=6, max_workers=4)
    seen = {f"{c.platform}:{c.item_id}" for c in candidates}
    for c in discovered:
        key = f"{c.platform}:{c.item_id}"
        if key not in seen and not dedup.is_duplicate_candidate(c.url, c.platform, c.item_id):
            seen.add(key)
            candidates.append(c)

    # Balance candidates across platforms in priority order: Douyin -> Xiaohongshu -> Kuaishou -> Bilibili -> Weibo
    by_pf = defaultdict(list)
    for c in candidates:
        by_pf[c.platform].append(c)

    for pf in platforms:
        print(f"  - Found {len(by_pf[pf])} new candidate URLs on {pf}")

    ordered_queue: List[VideoCandidate] = []
    # Interleave platforms so every platform gets fair representation
    max_len = max((len(v) for v in by_pf.values()), default=0)
    unique_pfs = list(dict.fromkeys(["tiktok"] + platforms))
    for idx in range(max_len):
        for pf in unique_pfs:
            if idx < len(by_pf[pf]):
                ordered_queue.append(by_pf[pf][idx])

    # 3. Parallel Download + AI Scene Analysis + Export
    downloader = MultiPlatformDownloader(config.STAGING_DIR)
    analyzer = VideoSceneAnalyzer(config.SHEETS_DIR)

    saved_per_pf = defaultdict(int)
    saved_records = []

    def _process_candidate(cand: VideoCandidate):
        media = downloader.download(cand)
        if not media:
            return None
        if media.duration < config.MIN_DURATION_SEC or media.duration > max_duration:
            try:
                os.remove(media.local_path)
            except OSError:
                pass
            return None
        is_dup, dup_info = dedup.is_duplicate_file(media.local_path, media.douyin_vid)
        if is_dup:
            try:
                os.remove(media.local_path)
            except OSError:
                pass
            return ("DUP", cand, dup_info)
        analysis = analyzer.analyze(media)
        return ("OK", media, analysis, dup_info)

    # Process in waves so we respect max_per_platform and max_total cleanly
    batch_size = dl_workers * 3
    cursor = 0
    while cursor < len(ordered_queue) and len(saved_records) < max_total:
        wave = []
        while cursor < len(ordered_queue) and len(wave) < batch_size:
            cand = ordered_queue[cursor]
            cursor += 1
            if saved_per_pf[cand.platform] >= max_per_platform:
                continue
            wave.append(cand)
        if not wave:
            continue

        pool = concurrent.futures.ThreadPoolExecutor(max_workers=dl_workers)
        try:
            futs = [pool.submit(_process_candidate, c) for c in wave]
            done_futs, _ = concurrent.futures.wait(futs, timeout=45)
            for fut in done_futs:
                try:
                    res = fut.result()
                except Exception:
                    continue
                if not res:
                    continue
                if res[0] == "DUP":
                    _, cand, reason = res
                    print(f"  [Skip-Dup] {cand.platform}:{cand.item_id} ({reason})")
                    continue

                _, media, analysis, md5_hash = res
                cand = media.candidate
                if not analysis.is_relevant or analysis.has_platform_watermark:
                    print(f"  [Reject-AI] {cand.platform}:{cand.item_id} (relevant={analysis.is_relevant}, wm={analysis.has_platform_watermark})")
                    try:
                        os.remove(media.local_path)
                    except OSError:
                        pass
                    continue

                if saved_per_pf[cand.platform] >= max_per_platform or len(saved_records) >= max_total:
                    try:
                        os.remove(media.local_path)
                    except OSError:
                        pass
                    continue

                fname = build_scene_filename(analysis.scenes, analysis.vn_slug, cand.platform, cand.item_id)
                dest_path = os.path.join(output_dir, fname)
                if os.path.exists(dest_path):
                    base, ext = os.path.splitext(fname)
                    dest_path = os.path.join(output_dir, f"{base}_{int(time.time())%10000}{ext}")

                if not os.path.exists(media.local_path):
                    continue
                shutil.move(media.local_path, dest_path)
                saved_per_pf[cand.platform] += 1

                rec = {
                    "filename": os.path.basename(dest_path),
                    "saved_path": dest_path,
                    "platform": cand.platform,
                    "platform_id": f"{cand.platform}:{cand.item_id}",
                    "url": cand.url,
                    "title": media.resolved_title,
                    "duration_sec": round(media.duration, 1),
                    "resolution": f"{media.width}x{media.height}",
                    "scenes": analysis.scenes,
                    "vn_slug": analysis.vn_slug,
                    "summary_vi": analysis.summary_vi,
                    "analysis_method": analysis.method,
                    "contact_sheet": analysis.contact_sheet_path,
                    "douyin_vid": media.douyin_vid,
                    "md5": md5_hash,
                }
                dedup.register(rec)
                saved_records.append(rec)
                print(f"  [Saved #{len(saved_records)}] {rec['filename']} ({rec['duration_sec']}s, {rec['resolution']})")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    manifest_path = os.path.join(config.LOCAL_WORK_DIR, "latest_run_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "output_dir": output_dir,
                "total_saved": len(saved_records),
                "by_platform": dict(saved_per_pf),
                "videos": saved_records,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    print(f"[Done] Saved {len(saved_records)} videos into {output_dir}")
    return {"total_saved": len(saved_records), "by_platform": dict(saved_per_pf), "videos": saved_records}


def main():
    parser = argparse.ArgumentParser(description="VSLG Saiza Multi-Platform Chinese Video AI Crawler")
    parser.add_argument("--output-dir", default=config.DEFAULT_OUTPUT_DIR, help="Single flat output directory")
    parser.add_argument(
        "--platforms",
        nargs="+",
        default=config.SUPPORTED_PLATFORMS,
        help="Platforms to crawl in parallel (douyin xiaohongshu kuaishou bilibili weibo)",
    )
    parser.add_argument("--max-per-platform", type=int, default=8, help="Max videos to save per platform")
    parser.add_argument("--max-total", type=int, default=30, help="Max total videos per run")
    parser.add_argument("--max-duration", type=int, default=config.MAX_DURATION_SEC, help="Max duration in seconds")
    parser.add_argument("--urls-file", help="Optional text file with direct video URLs (one per line)")
    parser.add_argument("--extra-query", action="append", help="Additional Chinese search keyword(s)")
    parser.add_argument("--workers", type=int, default=3, help="Parallel download workers")
    args = parser.parse_args()

    seed_urls = []
    if args.urls_file and os.path.exists(args.urls_file):
        with open(args.urls_file, "r", encoding="utf-8") as f:
            seed_urls = [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]

    run_pipeline(
        output_dir=args.output_dir,
        platforms=args.platforms,
        max_per_platform=args.max_per_platform,
        max_total=args.max_total,
        max_duration=args.max_duration,
        seed_urls=seed_urls,
        extra_queries=args.extra_query,
        dl_workers=args.workers,
    )


if __name__ == "__main__":
    main()
    os._exit(0)
