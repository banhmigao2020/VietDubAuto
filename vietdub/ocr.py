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
    """Bọc RapidOCR: chạy được cả gói cũ (rapidocr_onnxruntime) lẫn gói mới (rapidocr).

    gioi_han: cạnh DÀI nhất của ảnh đưa vào bước tìm chữ (điểm ảnh). Mặc định của RapidOCR là phóng cho cạnh
    NGẮN nhất >= 736 -> dải phụ đề 1152x216 bị phóng thành ~3900x736, tìm chữ rất chậm (~1 giây/khung) và còn
    đọc ra chữ lạ. Giới hạn cạnh dài 960: nhanh hơn ~8 lần, đọc đúng hơn (đo trên video mẫu, 08/12/2026).
    gioi_han = 0: giữ cách của bản cũ."""

    def __init__(self, gioi_han: int = 0):
        self._old = None
        self._new = None
        self.gioi_han = 0
        try:
            from rapidocr_onnxruntime import RapidOCR
            if gioi_han:
                try:
                    self._old = RapidOCR(det_limit_side_len=int(gioi_han), det_limit_type="max")
                    self.gioi_han = int(gioi_han)
                except TypeError:                 # bản rapidocr_onnxruntime quá cũ: không chỉnh được
                    self._old = None
            if self._old is None:
                self._old = RapidOCR()
        except ImportError:
            from rapidocr import RapidOCR      # type: ignore
            if gioi_han:
                try:
                    self._new = RapidOCR(params={"Det.limit_side_len": int(gioi_han), "Det.limit_type": "max"})
                    self.gioi_han = int(gioi_han)
                except Exception:
                    self._new = None
            if self._new is None:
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


def _read_frames(ffmpeg: str, src: Path, fps: float, cx: int, cy: int, cw: int, ch: int,
                 bat_dau: float = 0.0, do_dai: float | None = None):
    """Đọc khung đã cắt vùng phụ đề. bat_dau/do_dai: chỉ đọc một đoạn phim (giây) — để lưu tiến độ theo đoạn."""
    vung = (["-ss", f"{bat_dau:.3f}"] if bat_dau > 0 else [])
    dai = (["-t", f"{do_dai:.3f}"] if do_dai is not None else [])
    cmd = [ffmpeg, "-v", "error", "-nostdin", *vung, "-i", str(src), *dai,
           "-vf", f"fps={fps},crop={cw}:{ch}:{cx}:{cy}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=_NO_WINDOW)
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


def _xep_thu_tu(keep: list[tuple]) -> list[tuple]:
    """Xếp các mảnh chữ: trên xuống theo DÒNG, trong một dòng thì trái sang phải.
    (Bản cũ xếp theo mép trên của từng mảnh -> hai mảnh cùng dòng lệch nhau 1-2 điểm ảnh bị đảo thứ tự,
    vd '臣有要事报。陛下，'.)"""
    dong: list[list[tuple]] = []
    for k in sorted(keep):                       # k = (y0, x0, x1, y1, text)
        for d in dong:
            y0, y1 = min(m[0] for m in d), max(m[3] for m in d)
            chong = min(y1, k[3]) - max(y0, k[0])
            if chong > 0.5 * min(y1 - y0, k[3] - k[0]):
                d.append(k)
                break
        else:
            dong.append([k])
    out = []
    for d in sorted(dong, key=lambda d: min(m[0] for m in d)):
        out += sorted(d, key=lambda m: m[1])
    return out


def _frame_text(engine: OcrEngine, frame: np.ndarray, off: tuple[int, int], W: int, H: int, oc: dict):
    """OCR một khung đã cắt; lọc watermark lệch tâm, chữ quá nhỏ/to, độ tin cậy thấp. Trả (text, bbox) hoặc None."""
    keep = []
    pad = int(round(float(oc.get("dem_vien", 0)) * H))
    if pad > 0:
        # Thêm viền quanh vùng cắt: chữ sát mép vùng cắt hay bị bộ tìm chữ bỏ sót đầu câu (thử trên video mẫu:
        # không viền -> mất '陛下，' / thêm chữ lạ; có viền -> đọc đủ).
        import cv2
        frame = cv2.copyMakeBorder(frame, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        off = (off[0] - pad, off[1] - pad)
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
    keep = _xep_thu_tu(keep)
    text = "".join(k[4] for k in keep)
    bx0, bx1 = min(k[1] for k in keep), max(k[2] for k in keep)
    by0, by1 = min(k[0] for k in keep), max(k[3] for k in keep)
    return text, (bx0, by0, bx1 - bx0, by1 - by0)


def scan_hardsubs(src: Path, info: dict, cfg: dict, progress: Callable[[int], None] | None = None,
                  bat_dau: float = 0.0, do_dai: float | None = None, engine: OcrEngine | None = None,
                  giu_cuoi: bool = False, thong_ke: dict | None = None) -> list[OcrSeg]:
    """Quét chữ cả phim (mặc định) hoặc một đoạn [bat_dau, bat_dau + do_dai).
    giu_cuoi=True: câu đang hiện dở ở cuối đoạn được giữ dù ngắn (đoạn sau sẽ nối tiếp, xem noi_doan)."""
    import cv2
    oc = cfg["ocr"]
    W, H, fps = info["width"], info["height"], float(oc["fps"])
    x0, x1 = oc["region_x"]
    y0, y1 = oc["region_y"]
    cx, cy = int(x0 * W) // 2 * 2, int(y0 * H) // 2 * 2
    cw, ch = int((x1 - x0) * W) // 2 * 2, int((y1 - y0) * H) // 2 * 2
    engine = engine or OcrEngine(int(oc.get("gioi_han_tim_chu", 0)))
    dai = info["duration"] - bat_dau if do_dai is None else min(do_dai, info["duration"] - bat_dau)
    total = max(1, int(dai * fps))
    ms = int(oc["mask_scale"])

    segs: list[OcrSeg] = []
    cur: dict | None = None
    prev_mask = None
    prev_res = None
    have_prev = False
    n_ocr = 0
    log_p = make_progress_logger(log, "Quét chữ", "khung")

    def close(c, cuoi: bool = False):
        if not c:
            return
        dur = c["end"] - c["start"]
        if dur < oc["min_duration"] and not cuoi:
            return
        text = Counter(c["texts"]).most_common(1)[0][0]
        bb = np.median(np.array(c["boxes"]), axis=0)
        segs.append(OcrSeg(c["start"], c["end"], text, tuple(float(v) for v in bb)))

    n_khung = 0
    for i, frame in _read_frames(cfg["ffmpeg"]["ffmpeg"], src, fps, cx, cy, cw, ch, bat_dau, do_dai):
        t = bat_dau + i / fps
        n_khung += 1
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
    close(cur, cuoi=giu_cuoi and cur is not None and cur["end"] >= bat_dau + dai - 1.5 / fps)
    log.info("OCR: %d đoạn chữ, %d lần OCR thật trên %d khung", len(segs), n_ocr, n_khung)
    if thong_ke is not None:
        thong_ke["so_khung"] = thong_ke.get("so_khung", 0) + n_khung
        thong_ke["so_lan_ocr"] = thong_ke.get("so_lan_ocr", 0) + n_ocr
    return segs


def noi_doan(cac_doan: list[list[OcrSeg]], cfg: dict) -> list[OcrSeg]:
    """Nối kết quả quét của các đoạn 60 giây liên tiếp: câu nằm vắt qua ranh giới hai đoạn (hai mảnh cùng chữ,
    sát nhau) được gộp lại thành một. Sau cùng mới bỏ các câu quá ngắn."""
    oc = cfg["ocr"]
    out: list[OcrSeg] = []
    for doan in cac_doan:
        for s in doan:
            if out:
                p = out[-1]
                gan = s.start - p.end <= float(oc["merge_gap"])
                giong = difflib.SequenceMatcher(None, _norm(s.text), _norm(p.text)).ratio() >= oc["similarity"]
                if gan and giong:
                    text = p.text if (p.end - p.start) >= (s.end - s.start) else s.text
                    out[-1] = OcrSeg(p.start, max(p.end, s.end), text, p.bbox)
                    continue
            out.append(s)
    return [s for s in out if s.end - s.start >= float(oc["min_duration"])]
