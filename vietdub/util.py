from __future__ import annotations
import hashlib
import logging
import re
import unicodedata
from pathlib import Path


def make_progress_logger(log: logging.Logger, label: str, unit: str = "câu", every: int = 10):
    """Trả về hàm progress(i, total) in ra CMD mỗi khi tiến độ nhảy thêm `every`% (mặc định 10%),
    kiểu "Dịch: 20/53 câu (38%)" — tránh in dồn dập từng dòng một."""
    state = {"last": -1}

    def _log(i: int, total: int):
        total = max(1, total)
        pct = max(0, min(100, int(i / total * 100)))
        if pct // every > state["last"] // every or (pct == 100 and state["last"] < 100):
            log.info("%s: %d/%d %s (%d%%)", label, i, total, unit, pct)
            state["last"] = pct

    return _log


def make_percent_logger(log: logging.Logger, label: str, every: int = 10):
    """Giống make_progress_logger nhưng chỉ có %, không có số đếm (vd tiến độ ghép video bằng FFmpeg)."""
    state = {"last": -1}

    def _log(pct: float):
        pct = max(0, min(100, int(pct)))
        if pct // every > state["last"] // every or (pct == 100 and state["last"] < 100):
            log.info("%s: %d%%", label, pct)
            state["last"] = pct

    return _log


def slugify(text: str, max_len: int = 40) -> str:
    """Tên ASCII an toàn cho thư mục làm việc (bỏ dấu tiếng Việt, tiếng Trung -> '_')."""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return (text or "video")[:max_len]


def job_id_for(video: Path) -> str:
    st = video.stat()
    key = f"{video.name}|{st.st_size}|{st.st_mtime_ns}"
    return f"{slugify(video.stem)}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:8]}"


def fmt_srt_time(t: float) -> str:
    t = max(0.0, t)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def fmt_ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6_000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"
