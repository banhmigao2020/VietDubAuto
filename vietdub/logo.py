"""Chữ logo / watermark kênh (vd 黑熊影视) lẫn vào phụ đề — nhận ra cả khi máy đọc chữ đọc sai vài chữ.

Phim 1.mp4 (10/12): logo 黑熊影视 trôi gần dòng phụ đề, máy đọc ra đủ kiểu: 熊影视, 黑熊, 能影视, 黑熊影倪,
@抖音黑熊影視, 科音黑熊影优... và có khi dính liền vào câu thoại ('黑熊影视借我600贯').

- cat_logo: cắt chữ logo ra khỏi một dòng chữ (giữ phần lời thoại).
- tim_logo_tu_dong: tìm chữ logo trong một phim từ kết quả quét chữ — chữ lặp lại ở NGOÀI dòng phụ đề qua nhiều
  phút phim. Lời thoại thì nằm trên dòng phụ đề, nên câu hay lặp như '哈哈哈' không bị nhận nhầm.
"""
from __future__ import annotations

import difflib
import re
from collections import defaultdict

# các chữ máy đọc chữ hay đọc nhầm qua lại — chỉ dùng khi SO SÁNH, chữ trả ra vẫn là chữ gốc
_NHAM = str.maketrans({"能": "熊", "視": "视", "訊": "视", "讯": "视", "影": "影"})
_HAN = re.compile(r"[㐀-鿿豈-﫿]")
_TIEN_TO = set("@＠")       # '@抖音黑熊影视': tên tài khoản


def _chuan(t: str) -> str:
    return t.translate(_NHAM)


def _gon(ds: list[str] | None) -> list[str]:
    out = []
    for w in ds or []:
        w = re.sub(r"\s+", "", str(w or ""))
        if len(w) >= 2 and w not in out:
            out.append(w)
    return out


def _tim(t: str, w: str) -> tuple[int, int] | None:
    """Vị trí (đầu, cuối) của đoạn giống logo w nhất trong t, hoặc None."""
    L = len(w)
    tn, wn = _chuan(t), _chuan(w)
    tot, vt = (0, 0.0, 0), None
    for dai in (L + 1, L, L - 1):
        if dai < 3 or dai > len(tn):
            continue
        for a in range(0, len(tn) - dai + 1):
            sm = difflib.SequenceMatcher(None, tn[a:a + dai], wn)
            r = sm.ratio()
            if r < 0.70:
                continue
            # nhiều chữ khớp nhất; bằng nhau thì lấy cửa sổ dài đúng bằng logo (chữ cuối logo hay bị đọc sai thành
            # 优/倪/悦/院... — vẫn là logo, không phải lời thoại)
            khoi = [m for m in sm.get_matching_blocks() if m.size]
            thang_hang = dai == L and all(m.a == m.b for m in khoi)   # chỉ sai chữ, không lệch vị trí
            diem = (sum(m.size for m in khoi), thang_hang, r)
            if diem > tot:
                tot, vt = diem, (a, a + dai)
    if vt:
        a, b = vt
        # bỏ chữ thừa ở 2 đầu không thuộc logo (cửa sổ dài hơn logo 1 chữ)
        while b - a > L and tn[a] not in wn:
            a += 1
        while b - a > L and tn[b - 1] not in wn:
            b -= 1
        return a, b
    # đoạn 2 chữ liền nhau của logo, nằm sát đầu / cuối dòng ('黑熊', '影视')
    for k in range(0, L - 1):
        cap = wn[k:k + 2]
        if tn.startswith(cap):
            return 0, 2
        if tn.endswith(cap):
            return len(tn) - 2, len(tn)
    return None


def cat_logo(text: str, ds_logo: list[str] | None) -> tuple[str, int]:
    """Cắt chữ logo khỏi text. Trả (chữ còn lại, số chữ đã cắt). Không có logo thì trả nguyên."""
    ds = _gon(ds_logo)
    if not ds or not text:
        return text, 0
    t = text
    chu_logo = set(_chuan("".join(ds)))
    da_cat = 0
    for _ in range(6):                                    # một dòng có thể dính 2 lần logo
        vt = None
        for w in sorted(ds, key=len, reverse=True):
            vt = _tim(t, w)
            if vt:
                break
        if not vt:
            break
        a, b = vt
        # ≤ 3 chữ đứng TRƯỚC logo = phần còn sót của tên tài khoản ('@抖音', đọc sai thành '科音', '件百'...):
        # logo nằm bên trái dòng phụ đề nên chữ thoại không đứng trước nó
        trai = t[:a]
        if 0 < len(trai) <= 3 or (0 < len(trai) <= 5 and set(trai) & _TIEN_TO):
            a = 0
        phai = t[b:]
        if 0 < len(phai) <= 1 and _chuan(phai) in chu_logo:
            b = len(t)
        da_cat += b - a
        t = t[:a] + t[b:]
    con = t.strip()
    han = _HAN.findall(con)
    if con and len(han) <= 1 and all(c in chu_logo or c in _TIEN_TO or not _HAN.match(c) for c in _chuan(con)) \
            and da_cat:
        da_cat += len(con)                                # chỉ còn 1 chữ vụn của logo ('视', '能')
        con = ""
    return con, da_cat


def la_rac_ngoai_dai(text: str, ds_logo: list[str] | None) -> bool:
    """Dòng chữ nằm NGOÀI dòng phụ đề: là mảnh vụn của logo / tên tài khoản ('@抖音黑', '影优', '视') thì bỏ."""
    ds = _gon(ds_logo)
    if not ds:
        return False
    if la_logo(text, ds):
        return True
    t = re.sub(r"\s+", "", text)
    bo_chu = set(_chuan("".join(ds))) | _TIEN_TO
    trung = sum(c in bo_chu for c in _chuan(t))
    return trung >= 2 or (len(t) <= 2 and trung >= 1)


def la_logo(text: str, ds_logo: list[str] | None) -> bool:
    """Cả dòng chỉ là logo (cắt xong không còn chữ Hán nào)."""
    con, n = cat_logo(text, ds_logo)
    return n > 0 and not _HAN.search(con)


def dai_phu_de(segs: list) -> tuple[float, float] | None:
    """(tâm dọc, chiều cao) của dòng phụ đề trong phim = trung vị các dòng chữ đã quét."""
    ys, hs = [], []
    for s in segs:
        x, y, w, h = _bbox(s)
        if h > 0:
            ys.append(y + h / 2)
            hs.append(h)
    if len(ys) < 20:
        return None
    ys.sort()
    hs.sort()
    return ys[len(ys) // 2], hs[len(hs) // 2]


def _bbox(s) -> tuple[float, float, float, float]:
    b = s["bbox"] if isinstance(s, dict) else s.bbox
    return tuple(float(v) for v in b)


def _start(s) -> float:
    return float(s["start"] if isinstance(s, dict) else s.start)


def _text(s) -> str:
    return str(s["text"] if isinstance(s, dict) else s.text)


def tim_logo_tu_dong(segs: list, phut: float = 60.0, toi_thieu_phut: int = 5) -> list[str]:
    """Chữ nằm NGOÀI dòng phụ đề (lệch hơn 1 chiều cao chữ), dài ≥ 3 chữ, lặp lại ở ≥ toi_thieu_phut phút phim
    khác nhau -> logo / watermark. Trả danh sách xếp theo số phút xuất hiện (nhiều trước)."""
    dai = dai_phu_de(segs)
    if not dai:
        return []
    y0, h0 = dai
    o_phut: dict[str, set] = defaultdict(set)
    for s in segs:
        x, y, w, h = _bbox(s)
        t = re.sub(r"\s+", "", _text(s))
        if len(t) < 3 or len(_HAN.findall(t)) < 2 or h > 1.5 * h0:
            continue
        if abs(y + h / 2 - y0) > h0:
            o_phut[t].add(int(_start(s) // phut))
    ung = sorted((t for t, p in o_phut.items() if len(p) >= toi_thieu_phut), key=lambda t: -len(o_phut[t]))
    # bỏ bản đọc sai đã được bản chính phủ (cat_logo bản chính đã cắt hết)
    out: list[str] = []
    for t in ung:
        if out and la_logo(t, out):
            continue
        out.append(t)
    return out[:8]
