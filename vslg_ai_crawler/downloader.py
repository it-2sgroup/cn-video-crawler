"""Thread-Safe Multi-Engine No-Watermark Video Downloader across 9 Platforms."""
import glob
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Optional

from curl_cffi import requests as creq
import html
import requests
import yt_dlp
from videodl.modules.common import CommonVideoClientBuilder
from videodl.modules.sources.weibo import WeiboVideoClient
from videodl.modules.sources.zhihu import ZhihuVideoClient
from videodl.modules.sources.acfun import AcFunVideoClient
from videodl.modules.sources.haokan import HaokanVideoClient

from .config import CORE_RELEVANCE_TERMS, CLEANING_ACTION_TERMS, NEGATIVE_TERMS
from .discovery import VideoCandidate

VID_TAG_RE = re.compile(r"vid:(v[0-9a-z]{4}f[0-9a-z]{18,34})", re.I)


@dataclass
class DownloadedMedia:
    candidate: VideoCandidate
    local_path: str
    resolved_title: str
    duration: float
    width: int
    height: int
    douyin_vid: str = ""


def is_resolved_title_relevant(title: str, fallback_text: str = "") -> bool:
    combined = f"{title} {fallback_text}".strip()
    if not combined:
        return False
    combined_low = combined.lower()
    for neg in NEGATIVE_TERMS:
        if neg.lower() in combined_low:
            return False
    has_core = any(term.lower() in combined_low for term in CORE_RELEVANCE_TERMS)
    has_clean = any(term.lower() in combined_low for term in CLEANING_ACTION_TERMS)
    return has_core and has_clean


def probe_video(filepath: str) -> Optional[dict]:
    if not os.path.exists(filepath) or os.path.getsize(filepath) < 60_000:
        return None
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                filepath,
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            return None
        info = json.loads(proc.stdout)
        streams = info.get("streams", [])
        vstreams = [s for s in streams if s.get("codec_type") == "video"]
        astreams = [s for s in streams if s.get("codec_type") == "audio"]
        if not vstreams:
            return None
        vs = vstreams[0]
        fmt = info.get("format", {})
        dur = float(fmt.get("duration") or vs.get("duration") or 0.0)
        width = int(vs.get("width") or 0)
        height = int(vs.get("height") or 0)
        comment = ((fmt.get("tags") or {}).get("comment") or "")
        m_vid = VID_TAG_RE.search(comment)
        douyin_vid = m_vid.group(1).lower() if m_vid else ""
        return {
            "duration": dur,
            "width": width,
            "height": height,
            "has_audio": len(astreams) > 0,
            "douyin_vid": douyin_vid,
        }
    except Exception:
        return None


def stream_download_file(url: str, dest_path: str, headers: dict = None, cookies: dict = None) -> bool:
    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    }
    if headers:
        hdrs.update(headers)
    try:
        with requests.get(url, headers=hdrs, cookies=cookies, stream=True, timeout=(8, 30), allow_redirects=True) as r:
            r.raise_for_status()
            total = 0
            with open(dest_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=262144):
                    if chunk:
                        f.write(chunk)
                        total += len(chunk)
                        if total > 95 * 1024 * 1024:
                            return False
            return total > 60_000
    except Exception:
        return False


class MultiPlatformDownloader:
    def __init__(self, staging_dir: str):
        self.staging_dir = staging_dir
        os.makedirs(self.staging_dir, exist_ok=True)

    def download(self, cand: VideoCandidate) -> Optional[DownloadedMedia]:
        job_dir = os.path.join(self.staging_dir, f"{cand.platform}_{uuid.uuid4().hex[:8]}")
        os.makedirs(job_dir, exist_ok=True)
        try:
            out_file, title = None, cand.title
            if cand.platform == "bilibili":
                out_file, title = self._download_bilibili(cand.item_id, job_dir)
                if not out_file:
                    out_file, title = self._download_via_parse(cand, job_dir, ["KedouVideoClient"])
            elif cand.platform == "xiaohongshu":
                out_file, title = self._download_xiaohongshu_token(cand, job_dir)
                if not out_file:
                    bare_cand = VideoCandidate(
                        platform="xiaohongshu",
                        item_id=cand.item_id,
                        url=f"https://www.xiaohongshu.com/explore/{cand.item_id}",
                        title=cand.title,
                        snippet=cand.snippet,
                        target_scene=cand.target_scene,
                        query=cand.query,
                    )
                    out_file, title = self._download_via_parse(bare_cand, job_dir, ["KedouVideoClient"])
            elif cand.platform in ("douyin", "kuaishou", "ixigua"):
                out_file, title = self._download_via_parse(cand, job_dir, ["KedouVideoClient"])
            elif cand.platform == "weibo":
                out_file, title = self._download_via_parse(cand, job_dir, ["WeiboVideoClient", "KedouVideoClient"])
            elif cand.platform == "haokan":
                out_file, title = self._download_via_parse(cand, job_dir, ["HaokanVideoClient", "KedouVideoClient"])
            elif cand.platform == "zhihu":
                out_file, title = self._download_via_ytdlp(cand, job_dir)
                if not out_file:
                    out_file, title = self._download_via_parse(cand, job_dir, ["ZhihuVideoClient"])
            elif cand.platform == "acfun":
                out_file, title = self._download_via_parse(cand, job_dir, ["KedouVideoClient"])
                if not out_file:
                    out_file, title = self._download_via_ytdlp(cand, job_dir)
            elif cand.platform == "tiktok":
                out_file, title = self._download_tiktok(cand, job_dir)
            elif cand.platform == "youtube_shorts":
                out_file, title = self._download_via_ytdlp(cand, job_dir)
            else:
                out_file, title = self._download_via_parse(cand, job_dir, ["KedouVideoClient"])

            if not out_file or not os.path.exists(out_file):
                shutil.rmtree(job_dir, ignore_errors=True)
                return None

            meta = probe_video(out_file)
            if not meta or meta["duration"] <= 0 or meta["width"] <= 0:
                shutil.rmtree(job_dir, ignore_errors=True)
                return None

            safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", cand.item_id)
            clean_dest = os.path.join(self.staging_dir, f"{cand.platform}_{safe_id}_{uuid.uuid4().hex[:6]}.mp4")
            shutil.move(out_file, clean_dest)
            shutil.rmtree(job_dir, ignore_errors=True)

            final_title = (title or cand.title or "").strip()
            return DownloadedMedia(
                candidate=cand,
                local_path=clean_dest,
                resolved_title=final_title,
                duration=meta["duration"],
                width=meta["width"],
                height=meta["height"],
                douyin_vid=meta["douyin_vid"],
            )
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)
            return None

    def _download_xiaohongshu_token(self, cand: VideoCandidate, job_dir: str) -> tuple[Optional[str], str]:
        if "xsec_token=" not in cand.url:
            return None, ""
        try:
            r = creq.get(cand.url, impersonate="chrome", timeout=12)
            if r.status_code != 200:
                return None, ""
            txt = r.text.replace("\\u002F", "/").replace("\\/", "/")
            tm = re.search(r"<title>([^<]+)</title>", txt)
            title = cand.title or ""
            if tm:
                tc = html.unescape(tm.group(1)).replace(" - 小红书", "").replace(" - rednote", "").strip()
                if tc and tc not in ("小红书", "rednote"):
                    title = tc
            streams = []
            for mu in re.findall(r'https?://sns-[A-Za-z0-9.-]+(?:xhscdn|rednotecdn)\.com/stream/[^\s"\'<>]+\.mp4(?:\?[^\s"\'<>]+)?', txt):
                if "/1/10/19/" not in mu and "_19.mp4" not in mu and mu not in streams:
                    streams.append(mu)
            for ok in re.findall(r'"originVideoKey"\s*:\s*"([^"]+)"', txt):
                ou = f"https://sns-video-bd.xhscdn.com/{ok}"
                if ou not in streams:
                    streams.append(ou)
            out_path = os.path.join(job_dir, "xhs_direct.mp4")
            for su in streams:
                if stream_download_file(su, out_path):
                    return out_path, title
            return None, title
        except Exception:
            return None, ""

    def _download_bilibili(self, bvid: str, job_dir: str) -> tuple[Optional[str], str]:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com/",
        }
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        opener.addheaders = list(headers.items())
        try:
            with opener.open("https://www.bilibili.com/", timeout=10) as r:
                r.read(512)
            with opener.open(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}", timeout=12) as r:
                vdata = json.loads(r.read().decode("utf-8"))
            if vdata.get("code") != 0:
                return None, ""
            cid = vdata["data"]["cid"]
            title = vdata["data"].get("title") or ""
            if not is_resolved_title_relevant(title):
                return None, title
            play_api = (
                f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={cid}"
                "&qn=64&fnval=1&platform=html5&high_quality=1"
            )
            with opener.open(play_api, timeout=12) as r:
                pdata = json.loads(r.read().decode("utf-8"))
            durl = (pdata.get("data") or {}).get("durl") or []
            if not durl:
                return None, title
            mp4_url = durl[0]["url"]
            out_path = os.path.join(job_dir, f"{bvid}.mp4")
            req = urllib.request.Request(mp4_url, headers=headers)
            with opener.open(req, timeout=40) as resp, open(out_path, "wb") as f:
                while chunk := resp.read(262144):
                    f.write(chunk)
            return out_path, title
        except Exception:
            return None, ""

    def _download_tiktok(self, cand: VideoCandidate, job_dir: str) -> tuple[Optional[str], str]:
        try:
            r = requests.post("https://www.tikwm.com/api/", data={"url": cand.url, "hd": 1}, timeout=15).json()
            if r.get("code") != 0 or not r.get("data"):
                return None, ""
            d = r["data"]
            title = (d.get("title") or cand.title or "").strip()
            if cand.query != "direct_url" and not is_resolved_title_relevant(title, cand.snippet):
                return None, title
            vurl = d.get("hdplay") or d.get("play")
            if not vurl:
                return None, title
            out_path = os.path.join(job_dir, "tiktok.mp4")
            if stream_download_file(vurl, out_path):
                return out_path, title
            return None, title
        except Exception:
            return None, ""

    def _download_via_ytdlp(self, cand: VideoCandidate, job_dir: str) -> tuple[Optional[str], str]:
        try:
            out_tmpl = os.path.join(job_dir, "ytdlp_%(id)s.%(ext)s")
            ydl_opts = {
                "outtmpl": out_tmpl,
                "format": "best[ext=mp4][height<=1080]/bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[height<=1080]/best",
                "merge_output_format": "mp4",
                "noplaylist": True,
                "quiet": True,
                "no_warnings": True,
                "socket_timeout": 15,
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(cand.url, download=False)
                title = (info.get("title") or cand.title or "").strip()
                dur = info.get("duration") or 0
                if dur and (dur < 5 or dur > 220):
                    return None, title
                if cand.query != "direct_url" and not is_resolved_title_relevant(title, cand.snippet):
                    return None, title
                ydl.download([cand.url])

            files = []
            for ext in ("*.mp4", "*.mkv", "*.webm", "*.mov"):
                files.extend(glob.glob(os.path.join(job_dir, ext)))
            files = [p for p in files if os.path.getsize(p) > 60_000]
            if not files:
                return None, title
            best = max(files, key=os.path.getsize)
            if not best.endswith(".mp4"):
                conv = os.path.join(job_dir, "converted.mp4")
                subprocess.run(
                    ["ffmpeg", "-y", "-i", best, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-c:a", "aac", conv],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=45,
                )
                if os.path.exists(conv) and os.path.getsize(conv) > 60_000:
                    return conv, title
            return best, title
        except Exception:
            return None, ""

    def _download_via_parse(
        self, cand: VideoCandidate, job_dir: str, client_names: list[str]
    ) -> tuple[Optional[str], str]:
        source_map = {
            "WeiboVideoClient": WeiboVideoClient,
            "ZhihuVideoClient": ZhihuVideoClient,
            "AcFunVideoClient": AcFunVideoClient,
            "HaokanVideoClient": HaokanVideoClient,
        }
        for cname in client_names:
            try:
                cls = source_map.get(cname) or CommonVideoClientBuilder.REGISTERED_MODULES.get(cname)
                if not cls:
                    continue
                client = cls(work_dir=job_dir, disable_print=True, max_retries=1)
                parsed = client.parsefromurl(cand.url, request_overrides={"timeout": 10})
                if not parsed:
                    continue
                vinfo = parsed[0]
                if vinfo.get("err_msg") or not vinfo.get("download_url"):
                    continue
                title = (vinfo.get("title") or cand.title or "").strip()
                if cand.query != "direct_url" and not is_resolved_title_relevant(title, cand.snippet):
                    return None, title

                dl_url = vinfo["download_url"]
                # Skip Xiaohongshu static image-carousel notes immediately before downloading
                if cand.platform == "xiaohongshu" and any(
                    img_host in dl_url for img_host in ("ci.xiaohongshu.com", "sns-webpic", "sns-img")
                ):
                    return None, title
                dl_headers = dict(vinfo.get("default_download_headers") or {})
                if cand.platform == "weibo" and "Referer" not in dl_headers:
                    dl_headers["Referer"] = "https://weibo.com/"
                dl_cookies = vinfo.get("default_download_cookies") or None
                raw_vid = os.path.join(job_dir, "video_raw.mp4")
                if not stream_download_file(dl_url, raw_vid, headers=dl_headers, cookies=dl_cookies):
                    continue

                meta = probe_video(raw_vid)
                audio_url = vinfo.get("audio_download_url")
                if meta and not meta.get("has_audio") and audio_url:
                    raw_aud = os.path.join(job_dir, "audio_raw.mp3")
                    if stream_download_file(
                        audio_url,
                        raw_aud,
                        headers=dict(vinfo.get("default_audio_download_headers") or {}),
                        cookies=vinfo.get("default_audio_download_cookies") or None,
                    ):
                        muxed = os.path.join(job_dir, "video_muxed.mp4")
                        subprocess.run(
                            ["ffmpeg", "-y", "-i", raw_vid, "-i", raw_aud, "-c:v", "copy", "-c:a", "aac", "-shortest", muxed],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=30,
                        )
                        if os.path.exists(muxed) and os.path.getsize(muxed) > 60_000:
                            return muxed, title
                return raw_vid, title
            except Exception:
                continue
        return None, ""
