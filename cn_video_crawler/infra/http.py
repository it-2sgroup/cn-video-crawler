import logging

import requests

from .. import settings

log = logging.getLogger(__name__)
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def download_file(url: str, dest: str, headers: dict | None = None, cookies: dict | None = None) -> bool:
    """Tải về `dest`. False nếu lỗi, quá lớn hoặc quá nhỏ để là video."""
    try:
        with requests.get(url, headers={"User-Agent": USER_AGENT, **(headers or {})}, cookies=cookies, stream=True, timeout=(8, 30)) as r:
            r.raise_for_status()
            total = 0
            with open(dest, "wb") as f:
                for chunk in r.iter_content(262144):
                    f.write(chunk)
                    total += len(chunk)
                    if total > settings.MAX_FILE_MB * 1048576:
                        log.debug("Bỏ file quá %s MB: %s", settings.MAX_FILE_MB, url[:120])
                        return False
        return total > settings.MIN_FILE_BYTES
    except (requests.RequestException, OSError) as ex:
        log.debug("Tải hỏng %s: %s", url[:120], ex)
        return False
