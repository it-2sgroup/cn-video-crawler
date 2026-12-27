"""Khóa để hai đợt crawl không chạy cùng lúc và ghi đè lịch sử của nhau. Hệ điều hành tự nhả khi tiến trình chết."""
import logging
import os
import time

log = logging.getLogger(__name__)


class AlreadyRunning(RuntimeError):
    pass


class RunLock:
    def __init__(self, path: str, wait: bool = False, poll: float = 30):
        self.path, self.wait, self.poll = path, wait, poll
        self._fh = None

    def _try(self) -> bool:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fh = open(self.path, "a+")
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        return True

    def __enter__(self):
        while not self._try():
            if not self.wait:
                raise AlreadyRunning(f"Đang có một đợt crawl khác chạy (khóa {self.path}).")
            log.info("Đang có một đợt crawl khác chạy, chờ...")
            time.sleep(self.poll)
        return self

    def __exit__(self, *exc):
        self._fh.close()
