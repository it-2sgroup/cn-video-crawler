"""Parallel Multi-Platform Video Discovery Engine across 9 Chinese & Global Short-Video Platforms."""
import concurrent.futures
import html
import random
import re
import time
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional

from curl_cffi import requests as creq
from ddgs import DDGS
import yt_dlp

from .config import (
    CORE_RELEVANCE_TERMS,
    CLEANING_ACTION_TERMS,
    NEGATIVE_TERMS,
    MAX_DURATION_SEC,
    MIN_DURATION_SEC,
    GLOBAL_SHORT_QUERIES,
)


@dataclass
class VideoCandidate:
    platform: str
    item_id: str
    url: str
    title: str
    snippet: str
    target_scene: str
    query: str
    duration_hint: Optional[int] = None

    def to_dict(self) -> dict:
        return asdict(self)


PLATFORM_SITE_PATTERNS = {
    "douyin": (
        "site:douyin.com/video",
        re.compile(r"https?://(?:www\.|m\.)?(?:douyin|iesdouyin)\.com/(?:share/)?video/(\d{15,21})"),
        "https://www.douyin.com/video/{id}",
    ),
    "xiaohongshu": (
        "site:xiaohongshu.com",
        re.compile(r"https?://(?:[a-z0-9-]+\.)?(?:xiaohongshu|rednote)\.com/(?:explore/|discovery/item/|search_result/|user/profile/[0-9a-f]{24}/)([0-9a-f]{24})(?:\?[^\s\"'<>]*)?"),
        None,  # Preserve xsec_token query parameters when present
    ),
    "ixigua": (
        "site:ixigua.com",
        re.compile(r"https?://(?:www\.|m\.)?ixigua\.com/(?:video/)?(\d{15,22})(?:[/?#]|$)"),
        "https://www.ixigua.com/{id}",
    ),
    "haokan": (
        "site:haokan.baidu.com/v",
        re.compile(r"https?://(?:www\.)?haokan\.baidu\.com/v(?:/|\?vid=)(\d{12,24})"),
        "https://haokan.baidu.com/v?vid={id}",
    ),
    "zhihu": (
        "site:zhihu.com/zvideo",
        re.compile(r"https?://(?:www\.)?zhihu\.com/zvideo/(\d+)"),
        "https://www.zhihu.com/zvideo/{id}",
    ),
    "acfun": (
        "site:acfun.cn/v",
        re.compile(r"https?://(?:www\.)?acfun\.cn/v/(ac\d+)"),
        "https://www.acfun.cn/v/{id}",
    ),
    "tiktok": (
        "site:tiktok.com",
        re.compile(r"https?://(?:www\.)?tiktok\.com/@[^/\s\"<>?#]+/video/(\d+)"),
        None,  # Keep full matched URL for TikTok
    ),
    "kuaishou": (
        "site:kuaishou.com/short-video",
        re.compile(r"https?://(?:www\.)?kuaishou\.com/short-video/([A-Za-z0-9_-]+)"),
        "https://www.kuaishou.com/short-video/{id}",
    ),
    "weibo": (
        "site:video.weibo.com",
        re.compile(r"(1034:\d{12,24})"),
        "https://weibo.com/tv/show/{id}",
    ),
}


def strip_html(text: str) -> str:
    if not text:
        return ""
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def parse_bili_duration(dur_str: str) -> Optional[int]:
    if not dur_str:
        return None
    parts = str(dur_str).strip().split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + int(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    except ValueError:
        return None
    return None


def is_text_relevant(title: str, snippet: str, platform: str) -> bool:
    combined = f"{title} {snippet}".strip()
    combined_low = combined.lower()
    for neg in NEGATIVE_TERMS:
        if neg.lower() in combined_low:
            return False
    if platform in ("kuaishou", "weibo", "tiktok") and len(combined) < 18:
        return True
    has_core = any(term.lower() in combined_low for term in CORE_RELEVANCE_TERMS)
    has_clean = any(term.lower() in combined_low for term in CLEANING_ACTION_TERMS)
    return has_core and has_clean


def search_yahoo_platform(
    platform: str, query: str, target_scene: str, max_results: int = 8, pages: int = 2
) -> List[VideoCandidate]:
    if platform not in PLATFORM_SITE_PATTERNS:
        return []
    site_prefix, regex, canonical_tmpl = PLATFORM_SITE_PATTERNS[platform]
    full_q = f"{site_prefix} {query}"
    out: List[VideoCandidate] = []
    seen_ids = set()
    for page in range(1, max(1, pages) + 1):
        time.sleep(random.uniform(0.18, 0.55))
        try:
            with DDGS() as ddgs:
                results = list(ddgs.text(full_q, backend="yahoo", max_results=max_results, page=page))
            if not results:
                break
            for r in results:
                href = r.get("href") or ""
                m = regex.search(href)
                if not m:
                    continue
                item_id = m.group(1)
                if item_id in seen_ids:
                    continue
                seen_ids.add(item_id)
                title = strip_html(r.get("title") or "")
                body = strip_html(r.get("body") or "")
                if not is_text_relevant(title, body, platform):
                    continue
                canon_url = canonical_tmpl.format(id=item_id) if canonical_tmpl else m.group(0)
                out.append(
                    VideoCandidate(
                        platform=platform,
                        item_id=item_id,
                        url=canon_url,
                        title=title,
                        snippet=body,
                        target_scene=target_scene,
                        query=query,
                    )
                )
        except Exception:
            break
    return out


def search_bilibili_api(query: str, target_scene: str, max_results: int = 8, page: int = 1) -> List[VideoCandidate]:
    out: List[VideoCandidate] = []
    try:
        sess = creq.Session(impersonate="chrome")
        sess.get("https://www.bilibili.com/", timeout=10)
        r = sess.get(
            "https://api.bilibili.com/x/web-interface/search/type",
            params={"search_type": "video", "keyword": query, "page": page},
            headers={"Referer": "https://search.bilibili.com/"},
            timeout=12,
        )
        if r.status_code != 200:
            return out
        items = (r.json().get("data") or {}).get("result") or []
        for it in items:
            bvid = it.get("bvid")
            if not bvid:
                continue
            dur = parse_bili_duration(it.get("duration") or "")
            if dur is not None and (dur < MIN_DURATION_SEC or dur > MAX_DURATION_SEC):
                continue
            title = strip_html(it.get("title") or "")
            desc = strip_html(it.get("description") or "")
            if not is_text_relevant(title, desc, "bilibili"):
                continue
            out.append(
                VideoCandidate(
                    platform="bilibili",
                    item_id=bvid,
                    url=f"https://www.bilibili.com/video/{bvid}/",
                    title=title,
                    snippet=desc,
                    target_scene=target_scene,
                    query=query,
                    duration_hint=dur,
                )
            )
            if len(out) >= max_results:
                break
    except Exception:
        pass
    return out


def search_youtube_shorts(query: str, target_scene: str, max_results: int = 6) -> List[VideoCandidate]:
    out: List[VideoCandidate] = []
    try:
        q_str = f"ytsearch12:{query} shorts"
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True}) as ydl:
            info = ydl.extract_info(q_str, download=False)
        for entry in (info.get("entries") or []):
            vid = entry.get("id")
            if not vid:
                continue
            dur = entry.get("duration")
            if dur is not None and (dur < MIN_DURATION_SEC or dur > 120):
                continue
            title = strip_html(entry.get("title") or "")
            desc = strip_html(entry.get("description") or "")
            if not is_text_relevant(title, desc, "youtube_shorts"):
                continue
            out.append(
                VideoCandidate(
                    platform="youtube_shorts",
                    item_id=vid,
                    url=f"https://www.youtube.com/shorts/{vid}",
                    title=title,
                    snippet=desc,
                    target_scene=target_scene,
                    query=query,
                    duration_hint=int(dur) if dur else None,
                )
            )
            if len(out) >= max_results:
                break
    except Exception:
        pass
    return out


def parse_direct_url(url: str, target_scene: str = "General_VSLG") -> Optional[VideoCandidate]:
    url = url.strip()
    if not url:
        return None
    for platform, (_, regex, canonical_tmpl) in PLATFORM_SITE_PATTERNS.items():
        m = regex.search(url)
        if m:
            iid = m.group(1)
            canon_url = canonical_tmpl.format(id=iid) if canonical_tmpl else m.group(0)
            return VideoCandidate(
                platform=platform,
                item_id=iid,
                url=canon_url,
                title="",
                snippet="",
                target_scene=target_scene,
                query="direct_url",
            )
    if "tiktok.com" in url:
        tid = re.sub(r"\W+", "_", url)[-20:]
        return VideoCandidate(
            platform="tiktok",
            item_id=tid,
            url=url,
            title="",
            snippet="",
            target_scene=target_scene,
            query="direct_url",
        )
    m_bili = re.search(r"bilibili\.com/(?:[a-zA-Z-]+/)?video/(BV[0-9A-Za-z]{10})", url)
    if m_bili:
        bvid = m_bili.group(1)
        return VideoCandidate(
            platform="bilibili",
            item_id=bvid,
            url=f"https://www.bilibili.com/video/{bvid}/",
            title="",
            snippet="",
            target_scene=target_scene,
            query="direct_url",
        )
    m_yt = re.search(r"(?:youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})", url)
    if m_yt:
        vid = m_yt.group(1)
        return VideoCandidate(
            platform="youtube_shorts",
            item_id=vid,
            url=f"https://www.youtube.com/shorts/{vid}",
            title="",
            snippet="",
            target_scene=target_scene,
            query="direct_url",
        )
    return None


def discover_parallel(
    scene_queries: Dict[str, List[str]],
    platforms: List[str],
    per_query_limit: int = 8,
    max_workers: int = 5,
) -> List[VideoCandidate]:
    tasks = []
    cn_platforms = [p for p in platforms if p not in ("tiktok", "youtube_shorts")]
    for scene_name, queries in scene_queries.items():
        for idx, q in enumerate(queries):
            for pf in cn_platforms:
                # Sample top 20 queries for secondary portals when running many platforms at once
                if len(cn_platforms) > 4 and pf in ("zhihu", "acfun", "ixigua", "weibo", "haokan", "kuaishou") and idx >= 20:
                    continue
                tasks.append((pf, q, scene_name))

    # Multi-language queries for TikTok & YouTube Shorts
    if "tiktok" in platforms:
        for q in GLOBAL_SHORT_QUERIES:
            tasks.append(("tiktok", q, "General_VSLG"))
    if "youtube_shorts" in platforms:
        for q in GLOBAL_SHORT_QUERIES:
            tasks.append(("youtube_shorts", q, "General_VSLG"))

    seen_keys = set()
    candidates: List[VideoCandidate] = []

    def _worker(task):
        pf, q, sc = task
        if pf == "bilibili":
            return search_bilibili_api(q, sc, max_results=per_query_limit)
        if pf == "youtube_shorts":
            return search_youtube_shorts(q, sc, max_results=per_query_limit)
        return search_yahoo_platform(pf, q, sc, max_results=per_query_limit)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_worker, t) for t in tasks]
        for fut in concurrent.futures.as_completed(futures):
            try:
                res_list = fut.result()
                for c in res_list:
                    key = f"{c.platform}:{c.item_id}"
                    if key not in seen_keys:
                        seen_keys.add(key)
                        candidates.append(c)
            except Exception:
                pass

    return candidates
