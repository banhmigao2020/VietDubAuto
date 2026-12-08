"""Giai đoạn 2: hợp nhất OCR (lời Trung + mốc CHỮ + tọa độ) với ASR (mốc NÓI) thành bảng câu."""
from __future__ import annotations
import difflib
import re
from .asr import AsrSeg
from .ocr import OcrSeg
from .script_io import Line


_P = re.compile(r"[\s，。！？、；：,.!?;:“”\"'‘’（）()《》…—\-·]+")


def _sim(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _P.sub("", a), _P.sub("", b)).ratio()


def _overlap(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def merge_sources(ocr: list[OcrSeg], asr: list[AsrSeg], cfg: dict) -> list[Line]:
    tol = float(cfg["match"]["overlap_tol"])
    lines: list[Line] = []
    for o in ocr:
        lines.append(Line(id="", scene="", start=o.start, end=o.end, zh=o.text, vi="",
                          bbox=o.bbox, src="ocr", cover=True))
    matched: dict[int, list[AsrSeg]] = {}
    orphans: list[AsrSeg] = []
    for a in asr:
        best, best_score = None, 0.0
        for idx, ln in enumerate(lines):
            if ln.src != "ocr":
                continue
            ov = _overlap(a.start, a.end, ln.start, ln.end)
            if ov > best_score:
                best, best_score = idx, ov
        if best is None:    # không chồng thời gian: chỉ nhận nếu ở gần VÀ nội dung giống nhau
            cands = [(min(abs(a.start - ln.end), abs(a.end - ln.start)), idx)
                     for idx, ln in enumerate(lines) if ln.src == "ocr"
                     if min(abs(a.start - ln.end), abs(a.end - ln.start)) <= 2 * tol and _sim(a.text, ln.zh) >= 0.4]
            if cands:
                best = min(cands)[1]
        if best is None:
            orphans.append(a)
        else:
            matched.setdefault(best, []).append(a)
    for idx, segs in matched.items():
        lines[idx].speak_start = min(s.start for s in segs)
        lines[idx].speak_end = max(s.end for s in segs)
    # lời nói không có chữ trên hình: thêm câu từ ASR, không cần hộp che
    for a in orphans:
        lines.append(Line(id="", scene="", start=a.start, end=a.end, zh=a.text, vi="",
                          speak_start=a.start, speak_end=a.end, bbox=None, src="asr", cover=False))
    lines.sort(key=lambda l: (l.start, l.end))
    for i, ln in enumerate(lines, start=1):
        ln.id = str(i)
    return lines
