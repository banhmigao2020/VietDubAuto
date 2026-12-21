"""Bảng câu (GĐ2 phần 2.3a — mục 9 và 10.2 bước 1–2 bản mô tả).

- gop_cau: ghép chữ trên hình (quét chữ) với tiếng nói (nghe tiếng) thành bảng câu SẠCH:
  * mốc NÓI của mỗi câu chỉ lấy phần tiếng nói nằm trong cửa sổ chữ của câu đó (± 0,5 giây) — một câu nói dài
    vắt qua hai dòng phụ đề không còn làm mốc nói của câu trước tràn sang câu sau;
  * câu nghe được mà trùng giờ / trùng nội dung với chữ trên hình thì KHÔNG thêm thành dòng riêng
    (nguyên nhân "lồng 2 lần một câu" của v15, mục 10.1 số 1);
  * hai câu chữ giống nhau sát nhau (chữ nhấp nháy) gộp làm một;
  * mốc chồng nhau giữa hai câu liền nhau cắt ở điểm giữa (mục 10.1 số 4).
- so_tieng_toi_da: số tiếng Việt tối đa để đọc kịp (mục 9.2).
- dem_so_tieng, chuan_hoa_loi_doc, so_thanh_chu: đếm tiếng và làm sạch lời Việt trước khi đọc (mục 10.2 bước 2).
"""
from __future__ import annotations

import difflib
import math
import re
from dataclasses import asdict

from ..asr import AsrSeg
from ..ocr import OcrSeg
from ..script_io import Line

_DAU = re.compile(r"[\s，。！？、；：,.!?;:“”\"'‘’（）()《》…—\-·~～]+")
_HAN = re.compile(r"[㐀-鿿]")
LE = 0.5            # mốc nói được phép lệch ra ngoài cửa sổ chữ tối đa chừng này giây
# 20/12: chữ trên hình NGẮN (≤ 4 chữ Hán) mà lúc đó không ai nói -> nghi watermark (vd '墨色' hiện 1 giây ngay dòng phụ
# đề, lọt bộ lọc logo). Tự ghi [BỎ] (không lồng tiếng); là thoại thật thì fen xóa [BỎ] rồi dịch.
NGHI_WM_CHU = 4
NGHI_WM_GHI_CHU = "Nghi chữ watermark (có chữ trên hình nhưng không ai nói) — đã ghi [BỎ]; là thoại thật thì xóa [BỎ] rồi dịch"
NGHI_WM_FILE = "_tu_dong_nghi_watermark"


def _chuan(t: str) -> str:
    return _DAU.sub("", t or "")


def _giong(a: str, b: str) -> float:
    a, b = _chuan(a), _chuan(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _chong(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def ds_logo(ocr: list, cfg: dict, tk: dict | None = None) -> list[str]:
    """Chữ logo cần bỏ của phim này: fen khai (ocr.chu_can_bo) + tự tìm (ocr.tu_tim_logo, mặc định bật)."""
    from ..logo import tim_logo_tu_dong
    oc = cfg.get("ocr") or {}
    ds = [str(x).strip() for x in (oc.get("chu_can_bo") or []) if str(x).strip()]
    if oc.get("tu_tim_logo", True):
        for w in tim_logo_tu_dong(ocr):
            if w not in ds:
                ds.append(w)
                if tk is not None:
                    tk.setdefault("logo_tu_tim", []).append(w)
    return ds


def loc_logo(ocr: list, cfg: dict, tk: dict) -> list:
    from ..logo import cat_logo, dai_phu_de, la_rac_ngoai_dai
    ds = ds_logo(ocr, cfg, tk)
    if not ds:
        return ocr
    dai = dai_phu_de(ocr)
    con = []
    for s in ocr:
        x, y, w, h = s.bbox
        if dai and abs(y + h / 2 - dai[0]) > dai[1] and h <= 1.5 * dai[1] and la_rac_ngoai_dai(s.text, ds):
            tk["bo_chu_can_bo"] = tk.get("bo_chu_can_bo", 0) + 1
            continue
        t, n = cat_logo(s.text, ds)
        if n:
            t = t.strip(" \t，。、,.!?！？:：;；·-—|｜")
            if not _HAN.search(t):
                tk["bo_chu_can_bo"] = tk.get("bo_chu_can_bo", 0) + 1
                continue
            tk["cat_chu_can_bo"] = tk.get("cat_chu_can_bo", 0) + 1
            bbox = s.bbox
            if dai and h > 1.5 * dai[1]:                   # logo nằm hàng trên, phụ đề hàng dưới
                bbox = (x, y + h - dai[1], w, dai[1])
            s = OcrSeg(s.start, s.end, t, bbox)
        con.append(s)
    return con


_DAU_NGAT = re.compile(r"[，。！？；、,.!?;…]")
NGHE_TOI_DA_GIAY = 5.0
NGHE_TOI_DA_CHU = 20


def chia_cau_nghe(a: AsrSeg, giay: float = NGHE_TOI_DA_GIAY, chu: int = NGHE_TOI_DA_CHU) -> list[AsrSeg]:
    """Câu chỉ nghe được (không có chữ trên hình) mà dài quá -> cắt thành câu ngắn ≤ `giay` giây / ≤ `chu` chữ.
    12/12: HongVu_31-43 có câu nghe tiếng dài 20–50 giây (130 chữ, nhiều người nói) -> phụ đề Việt dồn thành
    một cục 5 dòng. Cắt ưu tiên ở dấu câu gần điểm chia đều nhất; không có dấu thì chia đều theo số chữ.
    Thời gian chia theo tỉ lệ số chữ (máy nghe không cho mốc từng chữ đáng tin)."""
    text = a.text.strip()
    n_han = len(_HAN.findall(text))
    dai = a.end - a.start
    so = max(math.ceil(dai / (giay * 0.9) - 1e-9), math.ceil(n_han / chu - 1e-9), 1)   # 0,9: chừa lệch do làm tròn
    if so <= 1 or len(text) < 4:
        return [a]
    so = min(so, max(1, len(text) // 2))
    cat = [0]
    for k in range(1, so):
        dich = round(len(text) * k / so)
        tot = dich
        for d in range(0, max(2, len(text) // (so * 3)) + 1):       # tìm dấu câu gần điểm chia
            for vt in (dich + d, dich - d):
                if cat[-1] + 2 <= vt <= len(text) - 2 and _DAU_NGAT.match(text[vt - 1]):
                    tot = vt
                    break
            else:
                continue
            break
        if tot > cat[-1] + 1:
            cat.append(tot)
    cat.append(len(text))
    out = []
    for u, v in zip(cat, cat[1:]):
        manh = text[u:v].strip(" ，,、")
        if not manh:
            continue
        out.append(AsrSeg(a.start + dai * u / len(text), a.start + dai * v / len(text), manh))
    return out or [a]


def gop_cau(ocr: list[OcrSeg], asr: list[AsrSeg], cfg: dict, thong_ke: dict | None = None) -> list[Line]:
    tk = thong_ke if thong_ke is not None else {}
    ocr = sorted(ocr, key=lambda s: (s.start, s.end))

    # 0) chữ logo / watermark: chữ fen khai trong Cài đặt + chữ tự tìm thấy (lặp lại ngoài dòng phụ đề qua nhiều
    #    phút phim). Cắt khỏi câu (đọc sai vài chữ vẫn nhận ra); câu không còn lời thoại thì bỏ hẳn. Dòng nằm ngoài
    #    dòng phụ đề mà chỉ là mảnh vụn logo cũng bỏ. Dòng bị gộp 2 hàng (logo + phụ đề) thì hộp che chỉ lấy hàng dưới.
    ocr = loc_logo(ocr, cfg, tk)

    # 1) gộp chữ nhấp nháy: hai câu chữ giống nhau, cách nhau < 0,5 giây
    chu: list[OcrSeg] = []
    for s in ocr:
        if chu and s.start - chu[-1].end < 0.5 and _giong(s.text, chu[-1].text) >= 0.8:
            p = chu[-1]
            chu[-1] = OcrSeg(p.start, max(p.end, s.end), p.text if p.end - p.start >= s.end - s.start else s.text,
                             p.bbox)
            tk["gop_chu_nhap_nhay"] = tk.get("gop_chu_nhap_nhay", 0) + 1
            continue
        chu.append(s)

    lines = [Line(id="", scene="", start=s.start, end=s.end, zh=s.text, vi="", bbox=s.bbox, src="ocr", cover=True)
             for s in chu]

    # 2) mốc nói: phần tiếng nói chồng lên cửa sổ chữ (± LE), kẹp trong cửa sổ đó
    da_dung = [False] * len(asr)
    for ln in lines:
        w0, w1 = ln.start - LE, ln.end + LE
        cac = [(k, a) for k, a in enumerate(asr) if _chong(a.start, a.end, ln.start, ln.end) >= 0.15
               or (_chong(a.start, a.end, w0, w1) > 0 and _giong(a.text, ln.zh) >= 0.4)]
        if not cac:
            continue
        for k, _ in cac:
            da_dung[k] = True
        ln.speak_start = max(min(a.start for _, a in cac), w0)
        ln.speak_end = min(max(a.end for _, a in cac), w1)
        if ln.speak_end - ln.speak_start < 0.2:
            ln.speak_start = ln.speak_end = None

    # 2b) nghi watermark: chữ ngắn trên hình mà không ai nói. Chỉ xét khi bước nghe tiếng có chạy (≥ 5 câu nghe được),
    #     không thì câu nào cũng "không ai nói".
    if len(asr) >= 5:
        for ln in lines:
            if ln.speak_start is None and 1 <= len(_HAN.findall(ln.zh)) <= NGHI_WM_CHU:
                ln.note = NGHI_WM_GHI_CHU
                tk["nghi_watermark"] = tk.get("nghi_watermark", 0) + 1

    # 3) câu chỉ nghe được (không có chữ trên hình): chỉ thêm khi KHÔNG trùng giờ / nội dung với câu chữ nào
    them = 0
    for k, a in enumerate(asr):
        if da_dung[k]:
            continue
        han = len(_HAN.findall(a.text))
        if a.end - a.start < 0.4 or han < 2:
            tk["bo_nghe_ngan"] = tk.get("bo_nghe_ngan", 0) + 1
            continue
        trung = any(_chong(a.start, a.end, ln.start - LE, ln.end + LE) > 0.25 * (a.end - a.start)
                    or (abs(a.start - ln.start) < 3 and _giong(a.text, ln.zh) >= 0.5) for ln in lines if ln.src == "ocr")
        if trung:
            tk["bo_nghe_trung"] = tk.get("bo_nghe_trung", 0) + 1
            continue
        manh = chia_cau_nghe(a)
        if len(manh) > 1:
            tk["chia_cau_nghe_dai"] = tk.get("chia_cau_nghe_dai", 0) + 1
        for m in manh:
            lines.append(Line(id="", scene="", start=m.start, end=m.end, zh=m.text, vi="", speak_start=m.start,
                              speak_end=m.end, bbox=None, src="asr", cover=False,
                              note="Chỉ nghe được (không có chữ trên hình) — lời Trung có thể sai"))
            them += 1
    tk["them_chi_nghe"] = them

    # 4) sắp xếp, cắt mốc chồng nhau ở điểm giữa, đánh số lại
    lines.sort(key=lambda l: (l.start, l.end))
    for a, b in zip(lines, lines[1:]):
        if a.end > b.start:
            m = (max(a.start, b.start) + min(a.end, b.end)) / 2
            a.end, b.start = max(a.start + 0.1, m), min(b.end - 0.1, m)
            tk["cat_moc_chu"] = tk.get("cat_moc_chu", 0) + 1
    noi = [l for l in lines if l.speak_start is not None]
    for a, b in zip(noi, noi[1:]):
        if a.speak_end > b.speak_start:
            m = (max(a.speak_start, b.speak_start) + min(a.speak_end, b.speak_end)) / 2
            a.speak_end, b.speak_start = max(a.speak_start + 0.1, m), min(b.speak_end - 0.1, m)
            tk["cat_moc_noi"] = tk.get("cat_moc_noi", 0) + 1
    for i, ln in enumerate(lines, start=1):
        ln.id = str(i)
    return lines


# ======================= số tiếng =======================
def toc_do_giong(cfg: dict) -> tuple[float, str]:
    """(số tiếng/giây, nguồn). Có kết quả hiệu chuẩn giọng còn khớp file giọng mẫu (phần 2.3b) thì dùng,
    chưa có thì dùng số tạm."""
    if cfg.get("voice_wav"):
        from .hieu_chuan import doc_ket_qua
        d = doc_ket_qua(cfg)
        if d:
            return float(d["tieng_moi_giay"]), f"đo giọng mẫu ngày {d.get('ngay', '?')}"
    return float(cfg["luot_1"]["toc_do_giong_tam"]), "tạm — chưa hiệu chuẩn giọng"


def so_tieng_toi_da(cau: dict, cfg: dict, toc_do: float | None = None) -> int:
    """làm tròn xuống(thời lượng nói × tốc độ giọng × 1,1) — mục 9.2.
    Thời lượng nói = số LỚN HƠN giữa mốc NÓI (nghe tiếng) và thời gian ƯỚC theo số chữ Hán (lời thoại phim Trung
    ~4 chữ/giây). 20/12: máy nghe nhiều khi chỉ bắt được mẩu 0,3 giây -> câu 8 chữ Trung chỉ được 2 tiếng, AI dịch
    cụt nghĩa ('今夜就搬去庄子上' -> 'Dọn trang'). Không lấy cả lúc chữ hiện trên hình (bản 2.2a làm vậy: '不能去'
    3 chữ mà cho 9 tiếng). Luôn kẹp trong cửa sổ chữ: không bao giờ dài hơn lúc chữ hiện."""
    l1 = cfg["luot_1"]
    toc_do = toc_do or toc_do_giong(cfg)[0]
    cua_so = max(0.3, cau["end"] - cau["start"])
    han = len(_HAN.findall(cau.get("zh") or "")) or len(_chuan(cau.get("zh") or ""))
    dai = han / float(l1.get("toc_do_tieng_trung", 4.0))
    if cau.get("speak_start") is not None and cau.get("speak_end") is not None:
        dai = max(dai, cau["speak_end"] - cau["speak_start"])
    dai = min(max(dai, 0.3), cua_so)
    return max(2, math.floor(dai * toc_do * float(l1["he_so_so_tieng"])))


def dem_so_tieng(vi: str) -> int:
    """Số tiếng = số chữ cách nhau bởi dấu cách (mục 9.1); dấu câu không tính."""
    return sum(1 for w in re.split(r"\s+", vi or "") if re.search(r"\w", w))


# ======================= số -> chữ =======================
_SO = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def _ba_so(n: int, day_du: bool) -> str:
    """0..999. day_du=True: nhóm đứng sau nhóm khác (đọc 'không trăm', 'linh')."""
    tr, ch, dv = n // 100, n // 10 % 10, n % 10
    out = []
    if tr or day_du:
        out += [_SO[tr], "trăm"]
    if ch == 0:
        if dv and (tr or day_du):
            out.append("linh")
    elif ch == 1:
        out.append("mười")
    else:
        out += [_SO[ch], "mươi"]
    if dv:
        if dv == 1 and ch >= 2:
            out.append("mốt")
        elif dv == 5 and ch >= 1:
            out.append("lăm")
        elif dv == 4 and ch >= 2:
            out.append("tư")
        else:
            out.append(_SO[dv])
    return " ".join(out)


def so_thanh_chu(n: int) -> str:
    if n == 0:
        return "không"
    if n < 0:
        return "âm " + so_thanh_chu(-n)
    don_vi = ["", "nghìn", "triệu", "tỷ"]
    nhom = []
    while n:
        nhom.append(n % 1000)
        n //= 1000
    if len(nhom) > 4:                                    # quá nghìn tỷ: đọc từng chữ số
        return " ".join(_SO[int(c)] for c in str(sum(g * 1000 ** i for i, g in enumerate(nhom))))
    out = []
    for i in range(len(nhom) - 1, -1, -1):
        g = nhom[i]
        if g == 0:
            continue
        out.append(_ba_so(g, day_du=i < len(nhom) - 1))
        if don_vi[i]:
            out.append(don_vi[i])
    return " ".join(out)


def _doi_so(m: re.Match) -> str:
    s = m.group(0)
    phan = re.fullmatch(r"(\d{1,3}(?:[.\s]\d{3})+|\d+)(?:,(\d+))?(%?)", s)
    if not phan:
        return s
    nguyen = int(re.sub(r"[.\s]", "", phan.group(1)))
    out = so_thanh_chu(nguyen)
    if phan.group(2):
        out += " phẩy " + " ".join(_SO[int(c)] for c in phan.group(2))
    if phan.group(3):
        out += " phần trăm"
    return out


# ======================= chuẩn hóa lời đọc =======================
_NGOAC = re.compile(r"[\(\[（【][^\)\]）】]*[\)\]）】]")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️]")
_LA = re.compile(r"[^\w\s.,!?…\-–'\"“”:;]")


# Từ láy / lặp có nghĩa trong tiếng Việt: KHÔNG bao giờ bỏ bớt
TU_LAP_CO_NGHIA = {"từ", "dần", "mãi", "đời", "ngày", "đêm", "người", "nhà", "lâu", "thường", "đâu", "ai", "xa",
                   "đi", "năm", "tháng", "chút"}
# Không có trong danh sách (vd "được được", "đúng đúng", "vâng vâng"): chỉ giữ khi tiếng Trung cũng lặp (好好, 对对)


def _tieng_trung_co_lap(zh: str) -> bool:
    z = _chuan(zh)
    return bool(re.search(r"(.)\1", z)) or bool(re.search(r"(..)\1", z))


def chuan_hoa_loi_doc(vi: str, zh: str = "") -> tuple[str, list[str]]:
    """Lời Việt -> câu để máy đọc (mục 8.5, 10.2 bước 2). Trả (câu đã sửa, danh sách thay đổi đã làm).
    - bỏ phần trong ngoặc ('(cười)'), emoji, ký tự lạ, 'A:' tên người nói đầu câu;
    - số -> chữ ('300 lượng' -> 'ba trăm lượng', '3,5' -> 'ba phẩy năm', '50%' -> 'năm mươi phần trăm');
    - từ lặp liền nhau ('được được') chỉ giữ một, TRỪ KHI tiếng Trung cũng lặp (好好好)."""
    goc = vi or ""
    s, doi = goc, []
    s2 = _NGOAC.sub(" ", s)
    if s2 != s:
        doi.append("bỏ phần trong ngoặc")
        s = s2
    s2 = _EMOJI.sub("", s)
    if s2 != s:
        doi.append("bỏ emoji")
        s = s2
    m = re.match(r"^\s*([^:：]{1,30}?)\s*[:：]\s+", s)
    s2 = s[m.end():] if m and 1 <= len(m.group(1).split()) <= 3 and all(w[:1].isupper() for w in m.group(1).split()) \
        else s
    if s2 != s:
        doi.append("bỏ tên người nói đầu câu")
        s = s2
    s2 = re.sub(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?%?|\d+(?:,\d+)?%?", _doi_so, s)
    if s2 != s:
        doi.append("đổi số thành chữ")
        s = s2
    s2 = _LA.sub(" ", s)
    if s2 != s:
        doi.append("bỏ ký tự lạ")
        s = s2
    if not _tieng_trung_co_lap(zh):
        tu = s.split()

        def _goc(w: str) -> str:
            return re.sub(r"\W", "", w).lower()

        # bỏ từ thứ hai khi: giống hệt từ trước, có chữ, và lặp 3 lần trở lên ("được được được") hoặc là từ không
        # nằm trong danh sách từ láy có nghĩa ("đi đi", "từ từ", "được được" khi trả lời... giữ nguyên khi lặp 2)
        moi = []
        for i, w in enumerate(tu):
            if moi and _goc(w) and _goc(w) == _goc(moi[-1]):
                lap3 = len(moi) >= 2 and _goc(moi[-2]) == _goc(w)
                if lap3 or _goc(w) not in TU_LAP_CO_NGHIA:
                    duoi = re.sub(r"^[\w]+", "", w)            # giữ dấu câu cuối của từ bị bỏ ("được." -> ".")
                    if duoi and not re.search(r"\W$", moi[-1]):
                        moi[-1] += duoi
                    continue
            moi.append(w)
        if len(moi) != len(tu):
            doi.append("bỏ từ lặp liền nhau")
            s = " ".join(moi)
    s = re.sub(r"\s+([,.!?…])", r"\1", re.sub(r"\s+", " ", s)).strip()
    return s, doi


def luu(lines: list[Line]) -> list[dict]:
    return [asdict(l) for l in lines]
