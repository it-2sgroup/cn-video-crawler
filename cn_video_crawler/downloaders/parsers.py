"""Tải qua các bộ phân giải của gói videofetch (Kedou đọc được hầu hết nền tảng)."""
from videodl.modules.common import CommonVideoClientBuilder
from videodl.modules.sources.acfun import AcFunVideoClient

from ..domain.models import Rejected
from ..infra import media
from ..infra.http import download_file
from .base import DownloadJob

IMAGE_HOSTS = ("ci.xiaohongshu.com", "sns-webpic", "sns-img")
WATERMARKED = ("/stream/1/10/19/", "_19.mp4")  # luồng Xiaohongshu có đóng logo
XHS_MAIN_HOST, XHS_MIRRORS = "sns-video-v6.xhscdn.com", ("sns-video-bd.xhscdn.com", "sns-video-qc.xhscdn.com")
REFERERS = {"weibo": "https://weibo.com/", "kuaishou": "https://www.kuaishou.com/"}


def _download_with(client_class, job: DownloadJob) -> str:
    client = client_class(work_dir=job.work_dir, disable_print=True, max_retries=1)
    parsed = client.parsefromurl(job.cand.url, request_overrides={"timeout": 10})
    info = parsed[0] if parsed else {}
    url = info.get("download_url") or ""
    if info.get("err_msg") or not url:
        raise Rejected("parse_failed")
    if job.cand.platform == "xiaohongshu":
        if any(host in url for host in IMAGE_HOSTS):
            raise Rejected("image_note")
        if any(mark in url for mark in WATERMARKED):
            raise Rejected("watermark")
    title = (info.get("title") or job.cand.title or "").strip()
    job.require_relevant(title)

    headers = dict(info.get("default_download_headers") or {})
    if job.cand.platform in REFERERS:
        headers.setdefault("Referer", REFERERS[job.cand.platform])
    urls = [url] + [url.replace(XHS_MAIN_HOST, m) for m in XHS_MIRRORS if XHS_MAIN_HOST in url]
    if ".m3u8" in url:
        saved = media.download_hls(url, job.out_path, headers)
    else:
        saved = any(download_file(u, job.out_path, headers, info.get("default_download_cookies")) for u in urls)
    if not saved:
        raise Rejected("download_failed")
    _add_missing_audio(info, job.out_path)
    return title


def _add_missing_audio(info: dict, path: str) -> None:
    audio_url = info.get("audio_download_url")
    probed = media.probe(path) if audio_url else None
    if not probed or probed.has_audio:
        return
    audio = path + ".audio"
    if download_file(audio_url, audio, info.get("default_audio_download_headers"), info.get("default_audio_download_cookies")):
        media.mux_audio(path, audio)
    media.remove(audio)


def kedou(job: DownloadJob) -> str:
    return _download_with(CommonVideoClientBuilder.REGISTERED_MODULES["KedouVideoClient"], job)


def acfun(job: DownloadJob) -> str:
    return _download_with(AcFunVideoClient, job)
