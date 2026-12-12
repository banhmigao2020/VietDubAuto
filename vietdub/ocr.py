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

from .logo import cat_logo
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
        # use_cls=False: bỏ bước xoay chữ lộn ngược — phụ đề không bao giờ lộn ngược, đỡ tốn thời gian
        if self._old is not None:
            res, _ = self._old(img, use_cls=False)
            return [(b, t, float(s)) for b, t, s in (res or [])]
        out = self._new(img, use_cls=False)
        if out is None or getattr(out, "boxes", None) is None:
            return []
        return [(b.tolist() if hasattr(b, "tolist") else b, t, float(s))
                for b, t, s in zip(out.boxes, out.txts, out.scores)]

    def doc_vung(self, anh: list[np.ndarray]) -> list[tuple[str, float]] | None:
        """CHỈ ĐỌC chữ trong các ô đã biết vị trí (bỏ bước tìm chữ — bước tốn thời gian nhất).
        Trả None nếu bản RapidOCR này không làm được (khi đó cứ quét đầy đủ như cũ)."""
        try:
            if self._old is not None:
                res, _ = self._old.text_rec(anh)
                return [(str(t), float(sc)) for t, sc in res]
            out = []
            for a in anh:
                r = self._new(a, use_det=False, use_cls=False, use_rec=True)
                out.append((str(r.txts[0]), float(r.scores[0])) if r is not None and r.txts else ("", 0.0))
            return out
        except Exception as e:                      # bản thư viện khác: không dùng được cách nhanh
            log.debug("Không đọc lại tại chỗ được: %s", e)
            return None


def _loc_cat_vung(W: int, H: int, cx: int, cy: int, cw: int, ch: int) -> str:
    """Bộ lọc cắt vùng phụ đề, tính theo TỈ LỆ khung hình thật rồi đưa về đúng cw x ch.
    12/12: phim ghép nhiều tập có thể đổi cỡ hình giữa chừng (HongVu_31-43: đầu file ghi 1280x720, từ phút 28 các
    tập là 1920x1080). Cắt theo số điểm ảnh cố định thì từ chỗ đổi cỡ cắt nhầm giữa màn hình -> 22 phút không
    đọc được phụ đề nào. ffmpeg dựng lại bộ lọc khi cỡ hình đổi, nên iw/ih luôn là cỡ khung đang đọc."""
    return (f"crop=w=iw*{cw}/{W}:h=ih*{ch}/{H}:x=iw*{cx}/{W}:y=ih*{cy}/{H},"
            f"scale={cw}:{ch}:flags=bilinear")


def _read_frames(ffmpeg: str, src: Path, fps: float, cx: int, cy: int, cw: int, ch: int,
                 bat_dau: float = 0.0, do_dai: float | None = None, W: int | None = None, H: int | None = None):
    """Đọc khung đã cắt vùng phụ đề. bat_dau/do_dai: chỉ đọc một đoạn phim (giây) — để lưu tiến độ theo đoạn.
    W, H: cỡ hình ghi trong file (để cắt theo tỉ lệ, xem _loc_cat_vung); không có thì cắt theo điểm ảnh như cũ."""
    vung = (["-ss", f"{bat_dau:.3f}"] if bat_dau > 0 else [])
    dai = (["-t", f"{do_dai:.3f}"] if do_dai is not None else [])
    cat = _loc_cat_vung(W, H, cx, cy, cw, ch) if W and H else f"crop={cw}:{ch}:{cx}:{cy}"
    cmd = [ffmpeg, "-v", "error", "-nostdin", *vung, "-i", str(src), *dai,
           "-vf", f"fps={fps},{cat}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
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
    out = []
    for d in _gom_dong(keep):
        out += d
    return out


def _gom_dong(keep: list[tuple]) -> list[list[tuple]]:
    """Gom các mảnh chữ thành từng DÒNG (trên xuống), mỗi dòng xếp trái sang phải."""
    dong: list[list[tuple]] = []
    for k in sorted(keep):                       # k = (y0, x0, x1, y1, text, ...)
        for d in dong:
            y0, y1 = min(m[0] for m in d), max(m[3] for m in d)
            chong = min(y1, k[3]) - max(y0, k[0])
            if chong > 0.5 * min(y1 - y0, k[3] - k[0]):
                d.append(k)
                break
        else:
            dong.append([k])
    return [sorted(d, key=lambda m: m[1]) for d in sorted(dong, key=lambda d: min(m[0] for m in d))]


def _them_vien(frame: np.ndarray, H: int, oc: dict) -> tuple[np.ndarray, int]:
    """Thêm viền quanh vùng cắt: chữ sát mép vùng cắt hay bị bộ tìm chữ bỏ sót đầu câu (thử trên video mẫu:
    không viền -> mất '陛下，' / thêm chữ lạ; có viền -> đọc đủ)."""
    pad = int(round(float(oc.get("dem_vien", 0)) * H))
    if pad <= 0:
        return frame, 0
    import cv2
    return cv2.copyMakeBorder(frame, pad, pad, pad, pad, cv2.BORDER_REPLICATE), pad


def _frame_text(engine: OcrEngine, frame: np.ndarray, off: tuple[int, int], W: int, H: int, oc: dict,
                pad: int = 0):
    """OCR một khung đã cắt (đã thêm viền `pad`); lọc watermark lệch tâm, chữ quá nhỏ/to, độ tin cậy thấp.
    Trả (text, bbox, vung, dong) hoặc None. vung = các ô chữ (x0, y0, x1, y1) tính theo điểm ảnh của khung đã thêm
    viền, xếp đúng thứ tự đọc — để khung sau chỉ cần đọc lại đúng các ô đó. dong = từng dòng chữ
    (y0, y1, x0, x1, chữ) theo tỉ lệ khung hình — để tách dòng tiêu đề khỏi phụ đề (xem _chia_cau)."""
    keep = []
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
        if oc.get("_logo"):                # cắt chữ logo / watermark dính trong mảnh chữ (xem logo.py)
            con, n = cat_logo(text, oc["_logo"])
            if n:
                if not _CJK.search(con):
                    continue
                i = text.find(con)
                if i >= 0:
                    x0, x1 = x0 + (x1 - x0) * i / len(text), x0 + (x1 - x0) * (i + len(con)) / len(text)
                text = con
        o = (int(min(p[0] for p in box)), int(min(p[1] for p in box)),
             int(max(p[0] for p in box)) + 1, int(max(p[1] for p in box)) + 1)
        keep.append((y0, x0, x1, y1, text, o))
    if not keep:
        return None
    cac_dong = _gom_dong(keep)
    keep = [k for d in cac_dong for k in d]
    text = "".join(k[4] for k in keep)
    bx0, bx1 = min(k[1] for k in keep), max(k[2] for k in keep)
    by0, by1 = min(k[0] for k in keep), max(k[3] for k in keep)
    dong = [(min(k[0] for k in d), max(k[3] for k in d), min(k[1] for k in d), max(k[2] for k in d),
             "".join(k[4] for k in d)) for d in cac_dong]
    return text, (bx0, by0, bx1 - bx0, by1 - by0), [k[5] for k in keep], dong


def _doc_lai(engine: OcrEngine, frame: np.ndarray, vung: list[tuple[int, int, int, int]], oc: dict) -> str | None:
    """Đọc lại chữ đúng tại các ô của lần quét đầy đủ trước (không tìm chữ). Trả chữ đọc được, hoặc None nếu
    ô nào đọc không rõ (độ tin cậy thấp) — khi đó phải quét đầy đủ."""
    hh, ww = frame.shape[:2]
    anh = []
    for x0, y0, x1, y1 in vung:
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(ww, x1), min(hh, y1)
        if x1 - x0 < 4 or y1 - y0 < 4:
            return None
        anh.append(np.ascontiguousarray(frame[y0:y1, x0:x1]))
    kq = engine.doc_vung(anh)
    if not kq or any(sc < oc["min_score"] or not t.strip() for t, sc in kq):
        return None
    return "".join(t for t, _ in kq)


def _so_o_chu(text: str) -> float:
    """Số "ô chữ" của một dòng: chữ Hán / dấu toàn khổ = 1 ô, chữ Latin / số = nửa ô. Độ rộng dòng chia cho số ô
    = cỡ chữ — đo ổn định hơn nhiều so với chiều cao hộp chữ (chữ Hán gần như vuông)."""
    n = sum(1.0 if (_CJK.search(c) or "\uff00" <= c <= "\uffef" or "\u3000" <= c <= "\u303f") else 0.5
            for c in text if not c.isspace())
    return max(1.0, n)


def _chia_cau(khung_kq: list[tuple[float, list | None]], fps: float, oc: dict, giu_cuoi: bool, moc_cuoi: float,
              thong_ke: dict | None = None) -> list[OcrSeg]:
    """Từ chữ đọc được ở từng khung -> các câu phụ đề (bắt đầu, kết thúc, chữ, hộp chữ).

    Mỗi DÒNG chữ được theo dõi riêng theo vị trí dọc ("làn"). Làn đổi câu nhiều nhất = làn phụ đề.
    Dòng ở làn khác:
    - cùng cỡ chữ và hiện / tắt cùng lúc với một câu phụ đề -> phụ đề dài xuống 2 dòng: GỘP vào câu đó;
    - cùng cỡ chữ, không có câu phụ đề nào đang hiện -> phụ đề đặt chỗ khác: GIỮ thành câu riêng;
    - khác cỡ chữ (lệch > 15%), hoặc hiện / tắt lệch với phụ đề -> chữ trên hình (tiêu đề...): BỎ (fen chốt 08/12,
      phương án c). Tắt bằng ocr.bo_chu_ngoai_phu_de: false.
    (Bản trước gộp mọi dòng trong vùng quét -> '王总在东山准备做团购' + '那是也不看看是谁的儿子' dính thành một câu.)"""
    tach = bool(oc.get("bo_chu_ngoai_phu_de", True))
    lan: list[dict] = []                                  # {"y": tâm dọc, "h": cao, "n": số khung có chữ}

    def lan_cua(d: tuple) -> int:
        yc, h = (d[0] + d[1]) / 2, d[1] - d[0]
        if not tach:
            return 0
        for i, l in enumerate(lan):
            if abs(yc - l["y"]) < 0.6 * max(h, l["h"]):
                l["y"] = 0.8 * l["y"] + 0.2 * yc
                return i
        lan.append({"y": yc, "h": h, "n": 0})
        return len(lan) - 1

    # 1) từng khung: gom dòng theo làn
    theo_khung: list[tuple[float, dict[int, tuple]]] = []
    for t, dong in khung_kq:
        cac: dict[int, list] = {}
        for d in dong or []:
            cac.setdefault(lan_cua(d), []).append(d)
        gop = {}
        for i, ds in cac.items():
            ds.sort(key=lambda d: d[0])
            gop[i] = (min(d[0] for d in ds), max(d[1] for d in ds), min(d[2] for d in ds), max(d[3] for d in ds),
                      "".join(d[4] for d in ds))
            if lan:
                lan[i]["n"] += 1
        theo_khung.append((t, gop))

    # 2) từng làn: chia câu như bản cũ (chữ giống nhau liền nhau = một câu; trống quá merge_gap thì đóng câu)
    cau_lan: list[dict] = []
    for i in range(max(1, len(lan))):
        cur = None
        for t, gop in theo_khung:
            d = gop.get(i)
            if d:
                same = cur is not None and difflib.SequenceMatcher(
                    None, _norm(d[4]), _norm(cur["texts"][-1])).ratio() >= oc["similarity"]
                if same:
                    cur["end"] = t + 1 / fps
                    cur["texts"].append(d[4])
                    cur["dong"].append(d)
                else:
                    if cur:
                        cau_lan.append(cur)
                    cur = {"lan": i, "start": t, "end": t + 1 / fps, "texts": [d[4]], "dong": [d]}
            elif cur is not None and t - cur["end"] >= oc["merge_gap"]:
                cau_lan.append(cur)
                cur = None
        if cur:
            cur["cuoi"] = giu_cuoi and cur["end"] >= moc_cuoi - 1.5 / fps
            cau_lan.append(cur)
    cau_lan = [c for c in cau_lan if c["end"] - c["start"] >= oc["min_duration"] or c.get("cuoi")]
    for c in cau_lan:
        c["text"] = Counter(c["texts"]).most_common(1)[0][0]
        c["co"] = float(np.median([(d[3] - d[2]) / _so_o_chu(d[4]) for d in c["dong"]]))
        c["y"] = float(np.median([(d[0] + d[1]) / 2 for d in c["dong"]]))
        c["hop"] = (float(np.median([d[2] for d in c["dong"]])), float(np.median([d[0] for d in c["dong"]])),
                    float(np.median([d[3] for d in c["dong"]])), float(np.median([d[1] for d in c["dong"]])))

    # 3) làn phụ đề + gộp / giữ / bỏ các dòng ở làn khác
    # Làn phụ đề = làn ĐỔI CÂU nhiều nhất (phụ đề đổi liên tục; tiêu đề / chữ trên hình nằm lâu, ít đổi).
    # Chọn theo số khung có chữ thì một dòng tiêu đề nằm suốt sẽ bị chọn nhầm.
    # 10/12: đếm số câu KHÁC NHAU, không đếm số lần đổi — logo trôi / nhấp nháy (黑熊影视, 熊影视, 黑熊...) đổi liên tục
    # nhưng chỉ có vài chữ; phim 1.mp4 có 5 phút bị chọn nhầm làn logo, mất trắng phụ đề thật.
    # Có gợi ý vị trí phụ đề (từ các phút đã quét trước) thì ưu tiên làn ở đúng chỗ đó.
    so_khac = {i: len({_norm(c["text"]) for c in cau_lan if c["lan"] == i}) for i in range(len(lan))}
    diem = lambda i: (so_khac[i], lan[i]["n"])            # noqa: E731
    chinh = max(range(len(lan)), key=diem) if lan else 0
    goi_y = oc.get("_goi_y")
    if lan and goi_y:
        gy, gh = goi_y
        gan = [i for i in range(len(lan)) if abs(lan[i]["y"] - gy) < 0.6 * max(gh, lan[i]["h"])]
        if gan:
            tot = max(gan, key=diem)
            if so_khac[tot] >= 0.5 * so_khac[chinh]:
                chinh = tot
    cau_chinh = [c for c in cau_lan if c["lan"] == chinh]
    co_chinh = float(np.median([c["co"] for c in cau_chinh])) if cau_chinh else 0.0
    sai = max(0.5, 2.0 / fps)
    nhom = [[c] for c in cau_chinh]
    bo = []
    for c in cau_lan:
        if c["lan"] == chinh:
            continue
        cung_co = co_chinh > 0 and abs(c["co"] - co_chinh) <= 0.15 * co_chinh
        chong = [g for g in nhom if min(g[0]["end"], c["end"]) - max(g[0]["start"], c["start"]) > 0]
        khop = [g for g in chong if abs(g[0]["start"] - c["start"]) <= sai and abs(g[0]["end"] - c["end"]) <= sai]
        if cung_co and khop:
            khop[0].append(c)
        elif cung_co and not chong:
            nhom.append([c])
        else:
            bo.append(c)
    if thong_ke is not None:
        thong_ke["so_dong_bo"] = len(bo)
        thong_ke["vi_du_bo"] = [f"{c['start']:.1f}s {c['text']}" for c in bo[:5]]
    out = []
    for g in nhom:
        g.sort(key=lambda c: c["y"])
        x0 = min(c["hop"][0] for c in g)
        y0 = min(c["hop"][1] for c in g)
        x1 = max(c["hop"][2] for c in g)
        y1 = max(c["hop"][3] for c in g)
        out.append(OcrSeg(g[0]["start"], max(c["end"] for c in g), "".join(c["text"] for c in g),
                          (x0, y0, x1 - x0, y1 - y0)))
    out.sort(key=lambda s: (s.start, s.end))
    return out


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

    khung_kq: list[tuple[float, list | None]] = []      # (thời điểm, các dòng chữ) của từng khung
    prev_mask = None
    prev_res = None
    have_prev = False
    n_ocr = 0
    n_doc_lai = 0
    doc_lai = bool(oc.get("doc_lai_tai_cho", True))
    log_p = make_progress_logger(log, "Quét chữ", "khung")

    n_khung = 0
    for i, frame in _read_frames(cfg["ffmpeg"]["ffmpeg"], src, fps, cx, cy, cw, ch, bat_dau, do_dai, W, H):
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
                khung, pad = _them_vien(frame, H, oc)
                # Nền phía sau phụ đề chuyển động (phim AI) thì khung nào cũng "khác" khung trước. Thay vì tìm chữ
                # lại từ đầu (rất tốn thời gian), đọc lại đúng các ô chữ cũ: vẫn ra đúng câu cũ thì dùng lại.
                if doc_lai and prev_res:
                    t2 = _doc_lai(engine, khung, prev_res[2], oc)
                    if t2 is not None and oc.get("_logo"):
                        t2 = cat_logo(t2, oc["_logo"])[0]
                    if t2 is not None and _norm(t2) == _norm(prev_res[0]):
                        res = prev_res
                        reuse = True
                        n_doc_lai += 1
                        prev_mask = mask
                if not reuse:
                    res = _frame_text(engine, khung, (cx, cy), W, H, oc, pad)
                    n_ocr += 1
                    prev_mask, prev_res, have_prev = mask, res, True
        khung_kq.append((t, res[3] if res else None))
        if i % 20 == 0:
            if progress:
                progress(min(99, int(i / total * 100)))
            log_p(i, total)
    tk_chia: dict = {}
    segs = _chia_cau(khung_kq, fps, oc, giu_cuoi, bat_dau + dai, tk_chia)
    log.info("OCR: %d đoạn chữ, %d lần tìm chữ, %d lần đọc lại tại chỗ, trên %d khung", len(segs), n_ocr,
             n_doc_lai, n_khung)
    if thong_ke is not None:
        thong_ke["so_khung"] = thong_ke.get("so_khung", 0) + n_khung
        thong_ke["so_lan_ocr"] = thong_ke.get("so_lan_ocr", 0) + n_ocr
        thong_ke["so_lan_doc_lai"] = thong_ke.get("so_lan_doc_lai", 0) + n_doc_lai
        thong_ke["so_dong_bo"] = thong_ke.get("so_dong_bo", 0) + tk_chia.get("so_dong_bo", 0)
        if tk_chia.get("vi_du_bo"):
            thong_ke["vi_du_bo"] = (thong_ke.get("vi_du_bo", []) + tk_chia["vi_du_bo"])[:10]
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
