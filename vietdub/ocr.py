"""Giai đoạn 2/5: đọc phụ đề cứng (chữ Trung in sẵn trên hình) bằng RapidOCR chạy CPU.
Cho ra: lời Trung chính xác + mốc CHỮ hiện/tắt + tọa độ hộp chữ (để che đúng chỗ)."""
from __future__ import annotations
import difflib
import logging
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .util import make_progress_logger

log = logging.getLogger("vietdub.ocr")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_CJK = re.compile(r"[\u3400-\u9fff]")
_PUNCT = re.compile(r"[\s，。！？、；：,.!?;:“”\"'‘’（）()《》…—\-·]+")


@dataclass
class OcrSeg:
    start: float
    end: float
    text: str
    bbox: tuple[float, float, float, float]   # x, y, w, h (tỉ lệ khung hình)


def _norm(t: str) -> str:
    return _PUNCT.sub("", t)


class OcrEngine:
    """Bọc RapidOCR: chạy được cả gói cũ (rapidocr_onnxruntime) lẫn gói mới (rapidocr)."""

    def __init__(self):
        self._old = None
        self._new = None
        try:
            from rapidocr_onnxruntime import RapidOCR
            self._old = RapidOCR()
        except ImportError:
            from rapidocr import RapidOCR      # type: ignore
            self._new = RapidOCR()

    def run(self, img: np.ndarray) -> list[tuple[list[list[float]], str, float]]:
        if self._old is not None:
            res, _ = self._old(img)
            return [(b, t, float(s)) for b, t, s in (res or [])]
        out = self._new(img)
        if out is None or getattr(out, "boxes", None) is None:
            return []
        return [(b.tolist() if hasattr(b, "tolist") else b, t, float(s))
                for b, t, s in zip(out.boxes, out.txts, out.scores)]


def _read_frames(ffmpeg: str, src: Path, fps: float, cx: int, cy: int, cw: int, ch: int):
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-i", str(src),
           "-vf", f"fps={fps},crop={cw}:{ch}:{cx}:{cy}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    size = cw * ch * 3
    i = 0
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield i, np.frombuffer(buf, np.uint8).reshape(ch, cw, 3)
            i += 1
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()


def _frame_text(engine: OcrEngine, frame: np.ndarray, off: tuple[int, int], W: int, H: int, oc: dict):
    """OCR một khung đã cắt; lọc watermark lệch tâm, chữ quá nhỏ/to, độ tin cậy thấp. Trả (text, bbox) hoặc None."""
    keep = []
    for box, text, score in engine.run(frame):
        if score < oc["min_score"] or not text.strip():
            continue
        xs = [p[0] + off[0] for p in box]
        ys = [p[1] + off[1] for p in box]
        x0, x1, y0, y1 = min(xs) / W, max(xs) / W, min(ys) / H, max(ys) / H
        h = y1 - y0
        if not (oc["min_h_ratio"] <= h <= oc["max_h_ratio"]):
            continue
        if abs((x0 + x1) / 2 - 0.5) > oc["center_tol"]:
            continue                       # logo/watermark nằm lệch, không phải phụ đề
        if not _CJK.search(text) and len(_norm(text)) < 2:
            continue
        keep.append((y0, x0, x1, y1, text))
    if not keep:
        return None
    keep.sort()
    text = "".join(k[4] for k in keep)
    bx0, bx1 = min(k[1] for k in keep), max(k[2] for k in keep)
    by0, by1 = min(k[0] for k in keep), max(k[3] for k in keep)
    return text, (bx0, by0, bx1 - bx0, by1 - by0)


def scan_hardsubs(src: Path, info: dict, cfg: dict, progress: Callable[[int], None] | None = None) -> list[OcrSeg]:
    import cv2
    oc = cfg["ocr"]
    W, H, fps = info["width"], info["height"], float(oc["fps"])
    x0, x1 = oc["region_x"]
    y0, y1 = oc["region_y"]
    cx, cy = int(x0 * W) // 2 * 2, int(y0 * H) // 2 * 2
    cw, ch = int((x1 - x0) * W) // 2 * 2, int((y1 - y0) * H) // 2 * 2
    engine = OcrEngine()
    total = max(1, int(info["duration"] * fps))
    ms = int(oc["mask_scale"])

    segs: list[OcrSeg] = []
    cur: dict | None = None
    prev_mask = None
    prev_res = None
    have_prev = False
    n_ocr = 0
    log_p = make_progress_logger(log, "Quét chữ", "khung")

    def close(c):
        if not c:
            return
        dur = c["end"] - c["start"]
        if dur < oc["min_duration"]:
            return
        text = Counter(c["texts"]).most_common(1)[0][0]
        bb = np.median(np.array(c["boxes"]), axis=0)
        segs.append(OcrSeg(c["start"], c["end"], text, tuple(float(v) for v in bb)))

    for i, frame in _read_frames(cfg["ffmpeg"]["ffmpeg"], src, fps, cx, cy, cw, ch):
        t = i / fps
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, (max(1, cw // ms), max(1, ch // ms)), interpolation=cv2.INTER_AREA)
        mask = small >= oc["bright_threshold"]
        if int(mask.sum()) < oc["min_bright_pixels"]:
            res, have_prev, prev_mask = None, False, None        # không có chữ sáng: bỏ qua OCR
        else:
            reuse = False
            if have_prev and prev_mask is not None:
                # chỉ dùng lại kết quả khi hai khung gần như y hệt (số điểm sáng khác nhau rất ít).
                # So tuyệt đối, không so tỉ lệ: nền sáng sẽ làm tỉ lệ nhỏ và bỏ sót chữ ngắn.
                reuse = int((mask ^ prev_mask).sum()) < oc["reuse_abs"]
            if reuse:
                res = prev_res
            else:
                res = _frame_text(engine, frame, (cx, cy), W, H, oc)
                n_ocr += 1
                prev_mask, prev_res, have_prev = mask, res, True
        if res:
            text, bbox = res
            same = cur is not None and difflib.SequenceMatcher(
                None, _norm(text), _norm(cur["texts"][-1])).ratio() >= oc["similarity"]
            if same:
                cur["end"] = t + 1 / fps
                cur["texts"].append(text)
                cur["boxes"].append(bbox)
            else:
                close(cur)
                cur = {"start": t, "end": t + 1 / fps, "texts": [text], "boxes": [bbox]}
        elif cur is not None and t - cur["end"] >= oc["merge_gap"]:
            close(cur)
            cur = None
        if i % 20 == 0:
            if progress:
                progress(min(99, int(i / total * 100)))
            log_p(i, total)
    close(cur)
    log.info("OCR: %d đoạn chữ, %d lần OCR thật trên %d khung", len(segs), n_ocr, total)
    return segs
