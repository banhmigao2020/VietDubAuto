"""Chạy và tắt tiến trình con xử lý video."""
from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

log = logging.getLogger("vietdub.tientrinh")
_KHONG_CUA_SO = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def chay(lenh: list[str], file_nhat_ky: Path, thu_muc_chay: Path) -> subprocess.Popen:
    """Khởi chạy tiến trình con. stdin là một ống nối với chương trình chính: chương trình chính
    tắt (kể cả tắt ngang) thì ống bị đóng, tiến trình con thấy ngay và tự thoát — không còn tiến
    trình mồ côi tiếp tục ghi vào thư mục tạm (nguồn gốc lỗi file bị khóa)."""
    kw: dict = {}
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | _KHONG_CUA_SO
    else:
        kw["start_new_session"] = True
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    file_nhat_ky.parent.mkdir(parents=True, exist_ok=True)
    with open(file_nhat_ky, "ab") as f:
        return subprocess.Popen(lenh, stdin=subprocess.PIPE, stdout=f, stderr=subprocess.STDOUT,
                                cwd=str(thu_muc_chay), env=env, **kw)


def giet_cay(p: subprocess.Popen, cho_giay: float = 15) -> None:
    """Tắt tiến trình con và MỌI tiến trình nó sinh ra (ffmpeg...), rồi CHỜ thoát hẳn mới trả về."""
    if p.poll() is None:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True,
                               creationflags=_KHONG_CUA_SO)
            else:
                import signal
                os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, OSError):
            pass
        try:
            p.wait(timeout=cho_giay)
        except subprocess.TimeoutExpired:
            log.warning("Tiến trình %s chưa thoát sau %s giây", p.pid, cho_giay)
    dong_ong(p)


def dong_ong(p: subprocess.Popen) -> None:
    try:
        if p.stdin:
            p.stdin.close()
    except OSError:
        pass
