"""Tải thẳng từ API hoặc trang của từng nền tảng, không qua bên thứ ba (trừ TikTok)."""
import functools
import html
import json
import re
import tempfile

import requests
import yt_dlp
from curl_cffi import requests as creq
from videodl.modules.sources.haokan import HaokanVideoClient
from videodl.modules.sources.weibo import WeiboVideoClient

from ..domain.models import Rejected, is_portrait
from ..infra.http import download_file
from .base import DownloadJob
from .parsers import WATERMARKED

HAOKAN_MAX_MB = 65


def _save(url: str, job: DownloadJob, headers: dict | None = None) -> None:
    if not url:
        raise Rejected("parse_failed")
    if not download_file(url, job.out_path, headers):
        raise Rejected("download_failed")


def bilibili(job: DownloadJob) -> str:
    # Không tự đặt User-Agent: lệch với trình duyệt mà curl_cffi giả lập thì API trả 412
    headers = {"Referer": "https://www.bilibili.com/"}
    session = creq.Session(impersonate="chrome")
    bvid, cid, title = job.cand.item_id, job.cand.extra.get("cid"), job.cand.title
    if not cid:
        session.get("https://www.bilibili.com/", timeout=10)  # lấy cookie, thiếu thì API chi tiết trả 412
        view = session.get("https://api.bilibili.com/x/web-interface/view", params={"bvid": bvid}, headers=headers, timeout=10).json()
        if view.get("code") != 0:
            raise Rejected("parse_failed")
        cid, title = view["data"]["cid"], view["data"].get("title") or title
        job.require_relevant(title)
        job.require_duration(view["data"].get("duration") or 0)
    play = session.get("https://api.bilibili.com/x/player/playurl", headers=headers, timeout=12, params={
        "bvid": bvid, "cid": cid, "qn": 64, "fnval": 1, "platform": "html5", "high_quality": 1}).json()
    streams = (play.get("data") or {}).get("durl") or [{}]
    _save(streams[0].get("url", ""), job, headers)
    return title


def pick_haokan_stream(meta: dict, vertical_only: bool) -> str:
    """Chọn luồng nét nhất từ curVideoMeta. vodVideoHW có dạng 'CAO$$RỘNG', nên loại được video ngang trước khi tải."""
    saw_horizontal = False
    for item in sorted(meta.get("clarityUrl") or [], key=lambda x: float(x.get("videoSize") or 0), reverse=True):
        url = str(item.get("url") or "")
        if not url.startswith("http") or float(item.get("videoSize") or 0) > HAOKAN_MAX_MB:
            continue
        shape = re.fullmatch(r"(\d+)\$\$(\d+)", str(item.get("vodVideoHW") or ""))
        if vertical_only and shape and not is_portrait(int(shape[2]), int(shape[1])):
            saw_horizontal = True
            continue
        return url
    raise Rejected("horizontal" if saw_horizontal else "parse_failed")


def haokan(job: DownloadJob) -> str:
    client = HaokanVideoClient(work_dir=job.work_dir, disable_print=True, max_retries=1)
    parsed = client.parsefromurl(job.cand.url, request_overrides={"timeout": 8})
    raw = (parsed[0].get("raw_data") if parsed else None) or {}
    meta = ((raw.get("data") or {}).get("apiData") or {}).get("curVideoMeta") or {}
    if not meta:
        raise Rejected("parse_failed")
    url = pick_haokan_stream(meta, job.topic.vertical_only)
    title = (meta.get("title") or "").strip()
    job.require_relevant(title)
    job.require_duration(float(meta.get("duration") or 0))
    _save(url, job, {"Referer": "https://haokan.baidu.com/"})
    return title


@functools.lru_cache(maxsize=1)
def _weibo_headers() -> dict:
    return dict(WeiboVideoClient(work_dir=tempfile.gettempdir(), disable_print=True).default_headers)


def weibo(job: DownloadJob) -> str:
    oid = job.cand.item_id
    r = requests.post("https://h5.video.weibo.com/api/component", params={"page": f"/show/{oid}"},
                      data={"data": json.dumps({"Component_Play_Playinfo": {"oid": oid}})},
                      headers={**_weibo_headers(), "Referer": job.cand.url}, timeout=8)
    info = ((r.json().get("data") or {}).get("Component_Play_Playinfo") or {}) if r.status_code == 200 else {}
    if not info:
        raise Rejected("parse_failed")
    title = html.unescape(re.sub(r"<[^>]+>", "", info.get("title") or job.cand.title)).strip()
    job.require_relevant(title)
    job.require_duration(float(info.get("duration") or 0))
    url = next((u for u in (info.get("urls") or {}).values() if u), info.get("stream_url") or "")
    _save(f"https:{url}" if url.startswith("//") else url, job, {"Referer": "https://weibo.com/"})
    return title


def xiaohongshu(job: DownloadJob) -> str:
    """Chỉ dùng được khi link có xsec_token (lấy từ trình duyệt đã đăng nhập)."""
    if "xsec_token=" not in job.cand.raw_url:
        raise Rejected("no_token")
    r = creq.get(job.cand.raw_url, impersonate="chrome", timeout=12)
    text = r.text.replace("\\u002F", "/").replace("\\/", "/") if r.status_code == 200 else ""
    title = job.cand.title
    page_title = re.search(r"<title>([^<]+)</title>", text)
    if page_title:
        title = re.sub(r"( - )?(小红书|rednote)$", "", html.unescape(page_title[1]).strip()).strip() or title
    desc = re.search(r'"desc"\s*:\s*"([^"]{2,300})"', text)
    if desc and desc[1] not in title:
        title = f"{title} {desc[1]}".replace("\\n", " ").strip()
    streams = re.findall(r'https?://sns-[A-Za-z0-9.-]+(?:xhscdn|rednotecdn)\.com/stream/[^\s"\'<>]+\.mp4(?:\?[^\s"\'<>]+)?', text)
    streams = [u for u in streams if not any(mark in u for mark in WATERMARKED)]
    streams += [f"https://sns-video-bd.xhscdn.com/{key}" for key in re.findall(r'"originVideoKey"\s*:\s*"([^"]+)"', text)]
    if not streams:
        raise Rejected("parse_failed")
    job.require_relevant(title)
    if not any(download_file(u, job.out_path) for u in dict.fromkeys(streams)):
        raise Rejected("download_failed")
    return title


def ytdlp(job: DownloadJob) -> str:
    options = {"outtmpl": job.out_path, "format": "best[ext=mp4][height<=1920]/best", "quiet": True, "no_warnings": True,
               "noprogress": True, "noplaylist": True, "socket_timeout": 12}
    with yt_dlp.YoutubeDL(options) as ydl:
        try:
            info = ydl.extract_info(job.cand.url, download=False)
            title = (info.get("title") or job.cand.title).strip()
            job.require_relevant(title)
            job.require_duration(float(info.get("duration") or 0))
            w, h = int(info.get("width") or 0), int(info.get("height") or 0)
            if job.topic.vertical_only and w and h and not is_portrait(w, h):
                raise Rejected("horizontal")
            ydl.download([job.cand.url])
        except yt_dlp.utils.DownloadError as ex:
            raise Rejected("download_failed") from ex
    return title


def tiktok(job: DownloadJob) -> str:
    """Qua dịch vụ tikwm.com để lấy bản không logo."""
    body = requests.post("https://www.tikwm.com/api/", data={"url": job.cand.url, "hd": 1}, timeout=15).json()
    data = body.get("data") or {}
    title = (data.get("title") or job.cand.title).strip()
    if data:
        job.require_relevant(title)
    _save(data.get("hdplay") or data.get("play") or "", job)
    return title
