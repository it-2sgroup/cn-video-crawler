import json
import os
import re
import subprocess

from .. import settings
from ..domain.models import MediaInfo
from .http import USER_AGENT

_VID_TAG = re.compile(r"vid:(v[0-9a-z]{4}f[0-9a-z]{18,34})", re.I)  # mã video Douyin ghi trong metadata


def _rotation(stream: dict) -> int:
    values = [(stream.get("tags") or {}).get("rotate")] + [sd.get("rotation") for sd in stream.get("side_data_list") or []]
    for value in reversed([v for v in values if v is not None]):
        try:
            return abs(int(float(value))) % 360
        except (TypeError, ValueError):
            continue
    return 0


def parse_probe(info: dict) -> MediaInfo | None:
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        return None
    w, h = int(video.get("width") or 0), int(video.get("height") or 0)
    if _rotation(video) in (90, 270):
        w, h = h, w
    fmt = info.get("format", {})
    vid = _VID_TAG.search((fmt.get("tags") or {}).get("comment") or "")
    return MediaInfo(
        width=w, height=h,
        duration=round(float(fmt.get("duration") or video.get("duration") or 0), 1),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
        douyin_vid=vid.group(1).lower() if vid else "",
    )


def probe(path: str) -> MediaInfo | None:
    """Thông số video sau khi tính cờ xoay; None nếu file hỏng."""
    if not os.path.exists(path) or os.path.getsize(path) < settings.MIN_FILE_BYTES:
        return None
    try:
        proc = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", path],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=15)
        return parse_probe(json.loads(proc.stdout)) if proc.returncode == 0 else None
    except (subprocess.TimeoutExpired, ValueError):
        return None


def download_hls(url: str, dest: str, headers: dict | None = None) -> bool:
    """Tải luồng .m3u8 và gộp thành MP4 (không nén lại)."""
    limit = settings.MAX_FILE_MB * 1048576
    header_text = "".join(f"{k}: {v}\r\n" for k, v in {"User-Agent": USER_AGENT, **(headers or {})}.items())
    try:
        proc = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-headers", header_text, "-i", url,
                               "-c", "copy", "-fs", str(limit), "-f", "mp4", dest],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=settings.BATCH_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False
    # chạm giới hạn -fs nghĩa là video bị cắt cụt
    return proc.returncode == 0 and settings.MIN_FILE_BYTES < os.path.getsize(dest) < limit * 0.99


def mux_audio(video: str, audio: str) -> None:
    """Ghép tiếng vào video (không nén lại hình). Hỏng thì giữ nguyên video."""
    out = video + ".mux.mp4"
    try:
        subprocess.run(["ffmpeg", "-y", "-i", video, "-i", audio, "-c:v", "copy", "-c:a", "aac", "-shortest", out],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        if os.path.exists(out) and os.path.getsize(out) > settings.MIN_FILE_BYTES:
            os.replace(out, video)
    except subprocess.TimeoutExpired:
        pass
    finally:
        remove(out)


def remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass
