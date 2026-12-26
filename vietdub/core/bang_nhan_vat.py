"""Bảng nhân vật theo bộ phim (GĐ2 phần 2.7) — sửa lỗi AI dịch sai giới tính, sai xưng hô.

- Mỗi bộ phim có MỘT bảng (_work/bang_nhan_vat/<khoa>.json): tên Trung, tên Hán-Việt, giới tính, thân phận, quan hệ,
  ai xưng gì / gọi ai là gì, thuật ngữ. Lập từ TOÀN BỘ lời thoại tập đầu; các tập sau dùng lại, chỉ bổ sung người mới.
- Fen xem / sửa / duyệt trên trang "Bảng nhân vật". Chế độ thủ công: tập đầu chờ fen duyệt rồi mới dịch.
  "Tự động trọn gói": không chờ, fen sửa sau rồi bấm "Dịch lại theo bảng mới".
- Soát từng câu AI dịch: người nghe là nữ mà gọi "anh / huynh / chàng...", người nói là nam mà xưng "muội /
  thần thiếp..."; cặp nhân vật có ghi trong bảng mà câu gọi khác bảng; cặp chưa ghi mà đổi cách gọi qua lại.
- 25/12 (chống nhầm người nói, đợt 1): mỗi nhân vật có thêm "tên gọi khác" (các cách người khác gọi họ bằng chữ Trung,
  vd 王爷, 小姐, 沈姑娘). Tên trong bảng xưng hô và tên AI ghi ở người nói / người nghe luôn được đổi về đúng tên
  Hán-Việt trong bảng (doi_ve_ten_bang); tên chữ Hán không nhận ra thì bỏ trống, không giữ nguyên.

Tên phim lấy từ tên file video: 'Thần Y - Tập 3.mp4', 'Thần Y EP03.mp4', '神医 第3集.mp4' -> cùng một phim.
"""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
from collections import Counter
from pathlib import Path

from .fileops import ghi_nguyen_tu

KHOA_GHI = threading.Lock()            # web và luồng AI cùng ghi bảng: đọc-sửa-ghi phải liền một mạch
GIOI = ("nam", "nữ", "không rõ")
TOI_DA_DONG = 500

# ---------------- tên phim ----------------
_MA = re.compile(r"\[?\bVD\d{4}\b\]?", re.IGNORECASE)
_TAP = [re.compile(p, re.IGNORECASE) for p in (
    r"(?<![^\W\d_])(tập|tap|ep|episode|phần|phan|part|e)[\s_.#:\-]*\d{1,4}(?!\d)",
    r"第\s*[\d一二三四五六七八九十百]+\s*[集话話部季]",
    r"[\(\[]\s*\d{1,4}\s*[\)\]]",
    r"(?<![\d])\d{1,4}\s*$",
)]


def bo_dau(s: str) -> str:
    s = str(s or "").replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def ten_phim(ten_file: str) -> str:
    s = unicodedata.normalize("NFC", Path(str(ten_file or "")).stem)
    s = _MA.sub(" ", s)
    for p in _TAP:
        s = p.sub(" ", s)
    s = re.sub(r"[\s_\-–—.·|]+", " ", s).strip()
    return s or Path(str(ten_file or "")).stem or "phim"


def khoa_phim(ten: str) -> str:
    k = re.sub(r"[^0-9a-z\u3400-\u9fff]+", "_", bo_dau(ten).lower()).strip("_")[:60]
    return k or "phim"


# ---------------- đọc / ghi bảng ----------------
def thu_muc(cfg: dict) -> Path:
    return Path(cfg["work_dir"]) / "bang_nhan_vat"


def _f(cfg: dict, khoa: str) -> Path:
    if not re.fullmatch(r"[0-9a-z_\u3400-\u9fff]{1,60}", khoa or ""):
        raise ValueError("Mã phim không hợp lệ")
    return thu_muc(cfg) / f"{khoa}.json"


def doc(cfg: dict, khoa: str) -> dict | None:
    try:
        d = json.loads(_f(cfg, khoa).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def ghi(cfg: dict, bang: dict) -> None:
    bang["cap_nhat_luc"] = time.strftime("%d/%m/%Y %H:%M")
    ghi_nguyen_tu(_f(cfg, bang["khoa"]), json.dumps(bang, ensure_ascii=False, indent=1))


def tat_ca(cfg: dict) -> list[dict]:
    out = []
    d = thu_muc(cfg)
    if d.is_dir():
        for p in sorted(d.glob("*.json")):
            b = doc(cfg, p.stem)
            if b:
                out.append(b)
    return out


def bang_moi(ten: str) -> dict:
    return {"ten_phim": ten, "khoa": khoa_phim(ten), "trang_thai": "cho_duyet", "phien_ban": 0, "da_doc": [],
            "boi_canh": "", "the_loai": [], "thoi_dai": "", "nhan_vat": [], "xung_ho": [], "thuat_ngu": []}


def ho_so(bang: dict) -> dict:
    """Phần gửi cho AI (và lưu kèm từng video để biết video đó đã dịch theo bảng nào)."""
    return {k: bang.get(k) for k in ("boi_canh", "the_loai", "thoi_dai", "nhan_vat", "xung_ho", "thuat_ngu")} | {
        "nhan_vat": [{k: v for k, v in x.items() if k != "moi"} for x in bang.get("nhan_vat") or []],
        "xung_ho": [{k: v for k, v in x.items() if k != "moi"} for x in bang.get("xung_ho") or []]}


# ---------------- chuẩn hóa dữ liệu (AI trả về / fen sửa trên giao diện) ----------------
def _chu(x, toi_da: int = 200) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(x if x is not None else ""))).strip()[:toi_da]


def chuan_gioi(x) -> str:
    t = bo_dau(_chu(x)).lower()
    if t in ("nam", "male", "m", "trai", "dan ong"):
        return "nam"
    if t in ("nu", "female", "f", "gai", "dan ba", "phu nu"):
        return "nữ"
    return "không rõ"


def chuan_hoa(d: dict) -> dict:
    """Giữ đúng các trường, cắt độ dài, bỏ dòng trống — dùng cho cả kết quả AI lẫn bảng fen gửi lên."""
    d = d if isinstance(d, dict) else {}

    def ds(k):
        v = d.get(k)
        return [x for x in v if isinstance(x, dict)][:TOI_DA_DONG] if isinstance(v, list) else []
    nv = [{"ten_trung": _chu(x.get("ten_trung"), 40), "ten_han_viet": _chu(x.get("ten_han_viet"), 60),
           "ten_goi_khac": _goi_khac_chu(x.get("ten_goi_khac")),
           "gioi_tinh": chuan_gioi(x.get("gioi_tinh")), "than_phan": _chu(x.get("than_phan")),
           "quan_he": _chu(x.get("quan_he"), 300), **({"moi": True} if x.get("moi") else {})} for x in ds("nhan_vat")]
    xh = [{"nguoi_noi": _chu(x.get("nguoi_noi"), 60), "nguoi_nghe": _chu(x.get("nguoi_nghe"), 60),
           "tu_xung": _chu(x.get("tu_xung"), 60), "goi_doi_phuong": _chu(x.get("goi_doi_phuong"), 60),
           **({"moi": True} if x.get("moi") else {})} for x in ds("xung_ho")]
    tn = [{"zh": _chu(x.get("zh"), 40), "vi": _chu(x.get("vi"), 80)} for x in ds("thuat_ngu")]
    tl = d.get("the_loai")
    return {"boi_canh": _chu(d.get("boi_canh"), 200), "thoi_dai": _chu(d.get("thoi_dai")),
            "the_loai": [_chu(x, 40) for x in tl if _chu(x)][:20] if isinstance(tl, list) else
            [x.strip() for x in _chu(tl).split(",") if x.strip()][:20],
            "nhan_vat": [x for x in nv if x["ten_trung"] or x["ten_han_viet"]],
            "xung_ho": [x for x in xh if x["nguoi_noi"] and x["nguoi_nghe"]],
            "thuat_ngu": [x for x in tn if x["zh"] and x["vi"]]}


_TACH_GOI = re.compile(r"[,，、;；/|]+")
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def _goi_khac_chu(x) -> str:
    """'tên gọi khác' -> một chuỗi 'a, b, c' (AI có thể trả danh sách hoặc chuỗi)."""
    ds = x if isinstance(x, list) else _TACH_GOI.split(str(x if x is not None else ""))
    out = []
    for t in ds:
        t = _chu(t, 30)
        if t and t not in out:
            out.append(t)
    return ", ".join(out[:12])


def ds_goi_khac(nv: dict) -> list[str]:
    return [t.strip() for t in _TACH_GOI.split(str(nv.get("ten_goi_khac") or "")) if t.strip()]


# ---------------- so tên người ----------------
def _n(s: str) -> str:
    s = unicodedata.normalize("NFC", str(s or "")).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


def cung_nguoi(a: str, b: str) -> bool:
    """'Lý đô đốc' ~ 'Lý Đô Đốc'; 'Trường Mệnh' ~ 'Trần Trường Mệnh' (phần ngắn phải có từ 2 chữ)."""
    na, nb = _n(a), _n(b)
    if not na or not nb:
        return False
    if na == nb or bo_dau(na) == bo_dau(nb):
        return True
    ngan, dai = sorted((bo_dau(na), bo_dau(nb)), key=len)
    return len(ngan.split()) >= 2 and f" {ngan} " in f" {dai} "


def tim_nv(bang: dict, ten: str) -> dict | None:
    if not _n(ten):
        return None
    ten_s = str(ten).strip()
    ung = [x for x in bang.get("nhan_vat") or []
           if (x.get("ten_trung") and ten_s == x["ten_trung"]) or cung_nguoi(ten, x.get("ten_han_viet"))]
    if not ung:                                   # 25/12: tên gọi khác (王爷, 小姐...) chỉ dùng khi chỉ một nhân vật có
        ung = [x for x in bang.get("nhan_vat") or [] if ten_s in ds_goi_khac(x)]
        return ung[0] if len(ung) == 1 else None
    return ung[0] if len(ung) == 1 else (next((x for x in ung if _n(x.get("ten_han_viet")) == _n(ten)), None))


def doi_ve_ten_bang(bang: dict, ten: str) -> tuple[str, bool]:
    """Tên AI ghi (người nói / người nghe) -> (tên Hán-Việt đúng như bảng, nghi).
    Nhận ra nhân vật (theo tên Hán-Việt, tên Trung, tên gọi khác) -> tên Hán-Việt trong bảng.
    Tên còn chữ Hán mà không nhận ra -> ("", True): không để tên chữ Hán lọt ra cột NGUOI_NOI.
    Tên Việt không có trong bảng (vai phụ: lính canh, thái giám...) -> giữ nguyên, nghi = True."""
    ten = _chu(ten, 60)
    if not ten:
        return "", False
    if not (bang or {}).get("nhan_vat"):
        return ten, False
    nv = tim_nv(bang, ten)
    if nv and nv.get("ten_han_viet"):
        return nv["ten_han_viet"], False
    if _HAN.search(ten):
        return "", True
    return ten, True


def tim_cap(bang: dict, noi: str, nghe: str) -> dict | None:
    for x in bang.get("xung_ho") or []:
        if cung_nguoi(noi, x.get("nguoi_noi")) and cung_nguoi(nghe, x.get("nguoi_nghe")):
            return x
    return None


# ---------------- trộn phần bổ sung vào bảng ----------------
def _doi_ten_cap(bang: dict, x: dict) -> None:
    """Tên trong một cặp xưng hô ghi bằng chữ Hán / tên gọi khác -> tên Hán-Việt của nhân vật đó (nếu nhận ra)."""
    for k in ("nguoi_noi", "nguoi_nghe"):
        nv = tim_nv(bang, x.get(k) or "")
        if nv and nv.get("ten_han_viet"):
            x[k] = nv["ten_han_viet"]


def chuan_ten_xung_ho(bang: dict) -> int:
    """Đổi mọi tên chữ Hán còn sót trong bảng xưng hô về tên Hán-Việt (bảng lập từ bản cũ). Trả số chỗ đã đổi."""
    doi = 0
    for x in bang.get("xung_ho") or []:
        cu = (x.get("nguoi_noi"), x.get("nguoi_nghe"))
        _doi_ten_cap(bang, x)
        doi += cu != (x.get("nguoi_noi"), x.get("nguoi_nghe"))
    return doi


def tron(bang: dict, moi: dict, danh_dau_moi: bool) -> int:
    """Thêm nhân vật / cặp xưng hô / thuật ngữ CHƯA có. Không bao giờ sửa mục đã có (fen có thể đã sửa tay),
    trừ việc đổi tên chữ Hán trong bảng xưng hô về tên Hán-Việt."""
    moi = chuan_hoa(moi)
    them = 0
    for k in ("boi_canh", "thoi_dai"):
        if not bang.get(k) and moi.get(k):
            bang[k] = moi[k]
    if not bang.get("the_loai") and moi.get("the_loai"):
        bang["the_loai"] = moi["the_loai"]
    for x in moi["nhan_vat"]:
        co = any((x["ten_trung"] and x["ten_trung"] == y.get("ten_trung")) or
                 (x["ten_han_viet"] and cung_nguoi(x["ten_han_viet"], y.get("ten_han_viet")))
                 for y in bang.setdefault("nhan_vat", []))
        if not co and len(bang["nhan_vat"]) < TOI_DA_DONG:
            bang["nhan_vat"].append({**x, **({"moi": True} if danh_dau_moi else {})})
            them += 1
    for x in moi["xung_ho"]:
        _doi_ten_cap(bang, x)
        if not tim_cap(bang, x["nguoi_noi"], x["nguoi_nghe"]) and len(bang.setdefault("xung_ho", [])) < TOI_DA_DONG:
            bang["xung_ho"].append({**x, **({"moi": True} if danh_dau_moi else {})})
            them += 1
    for x in moi["thuat_ngu"]:
        if not any(x["zh"] == y.get("zh") for y in bang.setdefault("thuat_ngu", [])) and \
                len(bang["thuat_ngu"]) < TOI_DA_DONG:
            bang["thuat_ngu"].append(x)
            them += 1
    chuan_ten_xung_ho(bang)
    return them


# ---------------- từ xưng hô và giới tính ----------------
GOI_NAM = {"anh", "anh trai", "huynh", "huynh trưởng", "đại ca", "ca ca", "sư huynh", "sư đệ", "đệ", "đệ đệ",
           "hiền đệ", "chàng", "công tử", "thiếu gia", "lang quân", "phu quân", "tướng công", "chú", "ông", "ông nội",
           "ông ngoại", "cha", "phụ thân", "bố", "ba", "nghĩa phụ", "vương gia", "thế tử", "thái tử", "hoàng thượng",
           "bệ hạ", "hoàng huynh", "hoàng đệ", "lão gia", "thúc", "thúc thúc", "bá bá", "a mã", "hoàng a mã",
           "phụ hoàng", "cữu cữu", "quan gia", "thiếu chủ", "lão đại"}
GOI_NU = {"chị", "chị gái", "tỷ", "tỷ tỷ", "đại tỷ", "muội", "muội muội", "hiền muội", "sư tỷ", "sư muội", "nàng",
          "cô nương", "cô", "tiểu thư", "phu nhân", "nương tử", "nương nương", "mẹ", "mẫu thân", "má", "nương", "bà",
          "bà nội", "bà ngoại", "dì", "thím", "mợ", "cô cô", "công chúa", "hoàng hậu", "thái hậu", "quận chúa",
          "vương phi", "hoàng tỷ", "hoàng muội", "em gái", "ngạch nương", "mẫu hậu", "di nương"}
XUNG_NAM = {"anh", "huynh", "đệ", "tiểu đệ", "ca", "bổn vương", "tại hạ", "lão phu", "tiểu sinh", "bần tăng",
            "nô tài", "vi phu", "bổn công tử", "bổn thiếu gia", "cha", "bố", "lão tử", "vi thần"}
XUNG_NU = {"chị", "tỷ", "muội", "tiểu muội", "thần thiếp", "thiếp", "thiếp thân", "tiểu nữ", "nô tỳ", "ai gia",
           "mẹ", "vi nương", "dân nữ", "bổn công chúa", "bổn tiểu thư", "bần ni"}
TRUNG_TINH = {"em", "cậu", "ngươi", "ngài", "bác", "con", "cháu", "mày", "bạn", "đại nhân", "điện hạ", "sư phụ",
              "các hạ", "huynh đài", "tiền bối", "ta", "tôi", "mình", "tao", "thần", "trẫm", "bổn cung", "bổn quan",
              "hạ quan", "tiểu nhân", "vãn bối", "đồ nhi", "con gái", "con trai"}
_DAI_TU = GOI_NAM | GOI_NU | XUNG_NAM | XUNG_NU | TRUNG_TINH
_SAU_LA_NGOI_3 = {"ấy", "ta", "kia", "đó", "nọ"}       # 'anh ấy', 'cô ta': ngôi thứ ba, không phải gọi người nghe


def _tu(s: str) -> str:
    return _n(s)


def gioi_cua(tu: str, vai: str) -> str | None:
    t = _tu(tu)
    nam, nu = (GOI_NAM, GOI_NU) if vai == "goi" else (XUNG_NAM, XUNG_NU)
    if t in nam and t not in nu:
        return "nam"
    if t in nu and t not in nam:
        return "nữ"
    return None


def _co_trong(tu: str, vi: str) -> bool:
    t = _tu(tu)
    return bool(t) and f" {t} " in f" {_n(vi)} "


def _dau_cum(cum: str) -> str:
    """Từ xưng hô dài nhất ở đầu cụm chữ (nếu có)."""
    w = _n(cum).split()
    for k in (3, 2, 1):
        t = " ".join(w[:k])
        if len(w) >= k and t in _DAI_TU:
            if len(w) > k and w[k] in _SAU_LA_NGOI_3:
                return ""
            return t
    return ""


def tu_goi_trong_cau(vi: str) -> str:
    """Đoán từ gọi người nghe khi AI không ghi: cụm ngắn đứng đầu câu trước dấu phẩy ('Cô nương, ...') hoặc cuối câu
    sau dấu phẩy ('..., huynh!')."""
    s = unicodedata.normalize("NFC", str(vi or "")).strip()
    phan = [p for p in re.split(r"[,;]", s)]
    if len(phan) >= 2:
        dau = phan[0]
        if len(_n(dau).split()) <= 4:
            t = _dau_cum(dau)
            if t:
                return t
        cuoi = re.sub(r"[.!?…~\s]+$", "", phan[-1])
        if len(_n(cuoi).split()) <= 3:
            t = _dau_cum(cuoi)
            if t:
                return t
    return ""


def _lua_chon(s: str) -> list[str]:
    return [_tu(x) for x in re.split(r"[/,;|]| hoặc ", str(s or "")) if _tu(x)]


def _khop(tu: str, chon: list[str]) -> bool:
    t = _tu(tu)
    return any(t == c or c.startswith(t + " ") or t.startswith(c + " ") for c in chon)


def kiem_xung_ho(bang: dict, dong: dict[int, dict]) -> dict[int, str]:
    """dong: {id: {vi, nguoi_noi, nguoi_nghe, xung, goi}} -> {id: lỗi xưng hô} (chỉ câu có lỗi)."""
    from .ban_dich import la_cau_bo
    loi: dict[int, str] = {}
    goi_cua: dict[int, str] = {}
    cap_dem: dict[tuple, Counter] = {}
    for i, x in dong.items():
        vi = str(x.get("vi") or "")
        if not vi or la_cau_bo(vi):
            continue
        goi = str(x.get("goi") or "")
        goi = _tu(goi) if goi and _co_trong(goi, vi) else tu_goi_trong_cau(vi)
        goi_cua[i] = goi
        noi, nghe = str(x.get("nguoi_noi") or ""), str(x.get("nguoi_nghe") or "")
        if goi and goi in _DAI_TU and _n(noi) and _n(nghe) and not tim_cap(bang, noi, nghe):
            nv1, nv2 = tim_nv(bang, noi), tim_nv(bang, nghe)
            khoa = ((nv1 or {}).get("ten_han_viet") or _n(noi), (nv2 or {}).get("ten_han_viet") or _n(nghe))
            cap_dem.setdefault(khoa, Counter())[goi] += 1
    for i, x in dong.items():
        if i not in goi_cua:
            continue
        vi = str(x.get("vi") or "")
        noi, nghe, goi = str(x.get("nguoi_noi") or ""), str(x.get("nguoi_nghe") or ""), goi_cua[i]
        xung = _tu(x.get("xung")) if x.get("xung") and _co_trong(str(x.get("xung")), vi) else ""
        nv_noi, nv_nghe = tim_nv(bang, noi), tim_nv(bang, nghe)
        ds = []
        g = gioi_cua(goi, "goi") if goi else None
        if nv_nghe and g and nv_nghe.get("gioi_tinh") in ("nam", "nữ") and g != nv_nghe["gioi_tinh"]:
            ds.append(f"người nghe {nv_nghe.get('ten_han_viet') or nv_nghe.get('ten_trung')} là "
                      f"{nv_nghe['gioi_tinh']} nhưng câu gọi '{goi}'")
        g = gioi_cua(xung, "xung") if xung else None
        if nv_noi and g and nv_noi.get("gioi_tinh") in ("nam", "nữ") and g != nv_noi["gioi_tinh"]:
            ds.append(f"người nói {nv_noi.get('ten_han_viet') or nv_noi.get('ten_trung')} là "
                      f"{nv_noi['gioi_tinh']} nhưng tự xưng '{xung}'")
        cap = tim_cap(bang, noi, nghe) if _n(noi) and _n(nghe) else None
        if cap:
            chon = _lua_chon(cap.get("goi_doi_phuong"))
            if goi and goi in _DAI_TU and chon and not _khop(goi, chon):
                ds.append(f"bảng ghi {cap['nguoi_noi']} gọi {cap['nguoi_nghe']} là '{cap['goi_doi_phuong']}', "
                          f"câu này gọi '{goi}'")
            chon = _lua_chon(cap.get("tu_xung"))
            if xung and xung in _DAI_TU and chon and not _khop(xung, chon):
                ds.append(f"bảng ghi {cap['nguoi_noi']} xưng '{cap['tu_xung']}' với {cap['nguoi_nghe']}, "
                          f"câu này xưng '{xung}'")
        elif goi and goi in _DAI_TU and _n(noi) and _n(nghe):
            khoa = ((nv_noi or {}).get("ten_han_viet") or _n(noi), (nv_nghe or {}).get("ten_han_viet") or _n(nghe))
            dem = cap_dem.get(khoa) or Counter()
            tong = sum(dem.values())
            if tong >= 3:
                nhieu, so = dem.most_common(1)[0]
                if so / tong >= 0.7 and goi != nhieu:
                    ds.append(f"{khoa[0]} thường gọi {khoa[1]} là '{nhieu}', câu này gọi '{goi}' (đổi cách gọi)")
        if ds:
            loi[i] = "sai xưng hô: " + "; ".join(ds)
    return loi


# ---------------- 'Dịch lại theo bảng mới': câu nào bị ảnh hưởng ----------------
def _khoa_nv(x: dict) -> str:
    return x.get("ten_trung") or _n(x.get("ten_han_viet"))


def cau_bi_anh_huong(cu: dict, moi: dict, dong: dict[int, dict], zh: dict[int, str]) -> list[int]:
    """cu = bảng lúc video được dịch, moi = bảng hiện tại. dong: {id: {vi, nguoi_noi, nguoi_nghe}}.
    Câu bị ảnh hưởng: người nói / người nghe là nhân vật đổi tên hoặc giới tính, cặp đổi cách xưng hô, hoặc câu có
    tên / thuật ngữ vừa đổi."""
    nv_cu = {_khoa_nv(x): x for x in cu.get("nhan_vat") or []}
    nv_moi = {_khoa_nv(x): x for x in moi.get("nhan_vat") or []}
    ten_doi: set[str] = set()
    zh_doi: set[str] = set()
    for k in set(nv_cu) | set(nv_moi):
        a, b = nv_cu.get(k) or {}, nv_moi.get(k) or {}
        if _n(a.get("ten_han_viet")) != _n(b.get("ten_han_viet")) or a.get("gioi_tinh") != b.get("gioi_tinh"):
            for x in (a, b):
                if x.get("ten_han_viet"):
                    ten_doi.add(x["ten_han_viet"])
                if x.get("ten_trung"):
                    zh_doi.add(x["ten_trung"])
                    ten_doi.add(x["ten_trung"])
    cap_doi = []
    xh_cu = {(_n(x["nguoi_noi"]), _n(x["nguoi_nghe"])): x for x in cu.get("xung_ho") or []}
    xh_moi = {(_n(x["nguoi_noi"]), _n(x["nguoi_nghe"])): x for x in moi.get("xung_ho") or []}
    for k in set(xh_cu) | set(xh_moi):
        a, b = xh_cu.get(k) or {}, xh_moi.get(k) or {}
        if _n(a.get("tu_xung")) != _n(b.get("tu_xung")) or _n(a.get("goi_doi_phuong")) != _n(b.get("goi_doi_phuong")):
            cap_doi.append(a or b)
    tn_cu = {x["zh"]: _n(x["vi"]) for x in cu.get("thuat_ngu") or []}
    tn_moi = {x["zh"]: _n(x["vi"]) for x in moi.get("thuat_ngu") or []}
    zh_doi |= {k for k in set(tn_cu) | set(tn_moi) if tn_cu.get(k) != tn_moi.get(k)}
    out = []
    for i, x in dong.items():
        noi, nghe = str(x.get("nguoi_noi") or ""), str(x.get("nguoi_nghe") or "")
        if any(cung_nguoi(noi, t) or cung_nguoi(nghe, t) or noi == t or nghe == t for t in ten_doi) or \
                any(cung_nguoi(noi, c["nguoi_noi"]) and cung_nguoi(nghe, c["nguoi_nghe"]) for c in cap_doi) or \
                any(z and z in (zh.get(i) or "") for z in zh_doi) or \
                any(len(_n(t).split()) >= 2 and _co_trong(t, x.get("vi") or "") for t in ten_doi):
            out.append(int(i))
    return sorted(out)
