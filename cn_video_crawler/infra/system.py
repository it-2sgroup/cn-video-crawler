import os


def keep_awake(on: bool = True) -> None:
    """Xin Windows đừng ngủ khi tiến trình này còn chạy."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)
