from __future__ import annotations
import json
import logging
import subprocess
from pathlib import Path
from typing import Callable

from .util import make_percent_logger

log = logging.getLogger("vietdub.ffmpeg")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def probe(ffprobe: str, path: Path) -> dict:
    out = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
        creationflags=_NO_WINDOW)
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe lỗi: {out.stderr.strip()[:300]}")
    info = json.loads(out.stdout)
    v = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
    if v is None:
        raise RuntimeError("File không có luồng hình")
    has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])
    duration = float(info["format"].get("duration") or v.get("duration") or 0)
    num, _, den = (v.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    return {"duration": duration, "width": int(v["width"]), "height": int(v["height"]),
            "fps": fps, "has_audio": has_audio}


def available_hw_encoders(ffmpeg: str) -> list[str]:
    out = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", creationflags=_NO_WINDOW).stdout
    return [e for e in ("h264_nvenc", "h264_qsv", "h264_amf") if e in out]


def encoder_args(name: str, crf: int, preset: str) -> list[str]:
    if name == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-rc", "vbr", "-cq", str(crf)]
    if name == "h264_qsv":
        return ["-c:v", "h264_qsv", "-global_quality", str(crf)]
    if name == "h264_amf":
        return ["-c:v", "h264_amf", "-rc", "cqp", "-qp_i", str(crf), "-qp_p", str(crf)]
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf)]


def run_ffmpeg(ffmpeg: str, args: list[str], cwd: Path, duration: float,
               on_progress: Callable[[float], None] | None = None,
               log_label: str | None = None) -> tuple[int, str]:
    """Chạy ffmpeg, đọc tiến độ từ -progress, trả (mã thoát, đoạn cuối stderr).
    log_label (vd "Ghép video"): nếu có, in thêm tiến độ % ra CMD mỗi khi nhảy 10%."""
    cmd = [ffmpeg, "-y", "-hide_banner", "-nostdin", "-progress", "pipe:1", "-nostats", *args]
    log.debug("ffmpeg: %s", " ".join(cmd))
    proc = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                            creationflags=_NO_WINDOW)
    # Đọc stderr ở luồng riêng: ffmpeg (bộ vẽ phụ đề libass) in nhiều dòng ra stderr; không ai đọc thì ống đầy
    # (trên Windows chỉ ~4 KB) -> ffmpeg đứng chờ -> TREO ở bước ghép video (đo trên Windows của GitHub, 08/12).
    import collections
    import threading
    duoi: collections.deque = collections.deque(maxlen=200)

    def _doc_loi():
        assert proc.stderr is not None
        for dong in proc.stderr:
            duoi.append(dong)
    t_loi = threading.Thread(target=_doc_loi, daemon=True)
    t_loi.start()
    last_pct = -1
    log_p = make_percent_logger(log, log_label) if log_label else None
    assert proc.stdout is not None
    for line in proc.stdout:
        if line.startswith("out_time_us=") and duration > 0:
            try:
                sec = int(line.split("=")[1]) / 1e6
            except ValueError:
                continue
            pct = int(min(99, sec / duration * 100))
            if pct != last_pct:
                last_pct = pct
                if on_progress:
                    on_progress(pct)
                if log_p:
                    log_p(pct)
    if log_p:
        log_p(100)
    proc.wait()
    t_loi.join(10)
    return proc.returncode, "".join(duoi)[-1500:]
