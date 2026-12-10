"""Sửa chỗ quét sai (10/12) — cứu video đã làm xong mà KHÔNG làm lại từ đầu.

Phim 1.mp4 (11 tiếng): logo 黑熊影视 làm máy đọc chữ chọn nhầm làn ở vài phút (mất trắng phụ đề thật), và dính
logo vào câu thoại. Nút '🔧 Sửa chỗ quét sai':
1. tìm các phút quét hỏng (phụ đề phủ quá ít so với cả phim trong khi có tiếng nói, hoặc phần lớn chữ nằm lệch
   khỏi dòng phụ đề) — chỉ quét lại các phút đó, phần còn lại dùng kết quả cũ;
2. cất kết quả cũ (không xóa): quet_chu/_truoc_sua/, cau_truoc_sua.json;
3. gộp câu lại (bỏ / cắt chữ logo), GIỮ NGUYÊN số ID của câu cũ (bản dịch cũ dùng tiếp, file dịch cũ vẫn khớp);
   câu mới đánh số tiếp sau ID lớn nhất -> chỉ cần dịch các câu mới;
4. lồng tiếng lại (giọng đã tạo của câu cũ dùng lại).
"""
from __future__ import annotations

import difflib
import json
import re
import time
from pathlib import Path

from .fileops import ghi_nguyen_tu

TEP = "sua_quet.json"
BUOC_LAM_LAI = ("quet_chu", "gop_cau", "xuat_can_dich", "tao_giong", "xep_giong", "tron_am", "phu_de", "ghep")
_DAU = re.compile(r"[\s，。、,.!?！？:：;；·\-—|｜…\"'“”‘’（）()]+")


def _doc(p: Path, mac_dinh):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return mac_dinh


def _cac_doan(tm: Path) -> dict[int, list[dict]]:
    out = {}
    for f in sorted((tm / "quet_chu").glob("doan_*.json")):
        try:
            out[int(f.stem.split("_")[1])] = _doc(f, [])
        except (IndexError, ValueError):
            continue
    return out


def _phu(ds: list[tuple[float, float]], a: float, b: float) -> float:
    """Tổng thời gian các khoảng ds phủ lên [a, b) (các khoảng có thể chồng nhau)."""
    cat = sorted((max(a, s), min(b, e)) for s, e in ds if min(b, e) > max(a, s))
    tong, cuoi = 0.0, a
    for s, e in cat:
        s = max(s, cuoi)
        if e > s:
            tong += e - s
            cuoi = e
    return tong


def phan_tich(tm: Path, cfg: dict) -> dict:
    """Tìm các phút (đoạn quét) hỏng. Trả {"hong": [số đoạn], "ly_do": {đoạn: lý do}, "so_doan", "logo"}."""
    from ..logo import dai_phu_de, la_logo
    from .bang_cau import ds_logo
    doan = _cac_doan(tm)
    tat_ca = [s for d in doan.values() for s in d]
    dai = dai_phu_de(tat_ca)
    logo = ds_logo(tat_ca, cfg)
    if not doan or not dai:
        return {"hong": [], "ly_do": {}, "so_doan": len(doan), "logo": logo}
    y0, h0 = dai
    moi = float(cfg["luot_1"]["doan_quet_giay"])
    tong = float((_doc(tm / "kiem_tra.json", {}) or {}).get("duration") or (max(doan) + 1) * moi)
    asr = [(float(a["start"]), float(a["end"])) for a in _doc(tm / "nghe_tieng.json", []) or []]
    phu, noi, lech = {}, {}, {}
    for d in range(max(doan) + 1):
        a, b = d * moi, min(tong, (d + 1) * moi) if d < max(doan) else tong
        if b - a < 5:
            continue
        segs = doan.get(d, [])
        trong = [(s["start"], s["end"]) for s in segs
                 if abs(s["bbox"][1] + s["bbox"][3] / 2 - y0) <= h0 and not la_logo(s["text"], logo)]
        phu[d] = _phu(trong, a, b) / (b - a)
        noi[d] = _phu(asr, a, b) / (b - a) if asr else None
        ngoai = [s for s in segs if abs(s["bbox"][1] + s["bbox"][3] / 2 - y0) > h0]
        lech[d] = len(ngoai) / len(segs) if len(segs) >= 3 else 0.0
    if not phu:
        return {"hong": [], "ly_do": {}, "so_doan": len(doan), "logo": logo}
    gt = sorted(phu.values())
    tv_phu = gt[len(gt) // 2]
    gn = sorted(x for x in noi.values() if x is not None)
    tv_noi = gn[len(gn) // 2] if gn else None
    hong, ly_do = [], {}
    for d in sorted(phu):
        if lech[d] >= 0.5:
            hong.append(d)
            ly_do[d] = f"{lech[d]:.0%} chữ nằm lệch khỏi dòng phụ đề (logo?)"
        elif phu[d] < 0.5 * tv_phu and (noi[d] is None or tv_noi is None or noi[d] >= 0.5 * tv_noi):
            hong.append(d)
            ly_do[d] = (f"phụ đề chỉ phủ {phu[d]:.0%} (cả phim thường {tv_phu:.0%})"
                        + (f", có tiếng nói {noi[d]:.0%}" if noi[d] is not None else ""))
    return {"hong": hong, "ly_do": ly_do, "so_doan": len(doan), "logo": logo}


def chuan_bi(tm: Path, cfg: dict) -> dict:
    """Cất kết quả cũ, bỏ các đoạn quét hỏng, xóa mốc các bước phải làm lại. Không xóa dữ liệu nào: đoạn quét hỏng
    chuyển vào quet_chu/_truoc_sua/, bảng câu cũ chép sang cau_truoc_sua.json."""
    pt = phan_tich(tm, cfg)
    cau = tm / "cau.json"
    if not cau.exists():
        raise FileNotFoundError("cau.json")
    goc = tm / "cau_goc_truoc_sua.json"                  # bảng câu ĐẦU TIÊN (trước mọi lần sửa) — giữ mãi
    if not goc.exists():
        ghi_nguyen_tu(goc, cau.read_text(encoding="utf-8"))
    ghi_nguyen_tu(tm / "cau_truoc_sua.json", cau.read_text(encoding="utf-8"))
    nhan = tm / "ban_dich_nhan.json"
    if nhan.exists() and not (tm / "ban_dich_nhan_truoc_sua.json").exists():
        ghi_nguyen_tu(tm / "ban_dich_nhan_truoc_sua.json", nhan.read_text(encoding="utf-8"))
    cat = tm / "quet_chu" / "_truoc_sua"
    cat.mkdir(parents=True, exist_ok=True)
    for d in pt["hong"]:
        f = tm / "quet_chu" / f"doan_{d:04d}.json"
        if f.exists():
            dich = cat / f.name
            k = 1
            while dich.exists():
                dich = cat / f"{f.stem}.{k}.json"
                k += 1
            f.replace(dich)
    for b in BUOC_LAM_LAI:
        (tm / f"xong_{b}").unlink(missing_ok=True)
    for ten in ("ghep.json", "quet_chu.json"):
        (tm / ten).unlink(missing_ok=True)
    bd = _doc(tm / "ban_dich.json", None)
    if isinstance(bd, dict):
        bd["du"] = False
        ghi_nguyen_tu(tm / "ban_dich.json", json.dumps(bd, ensure_ascii=False))
    info = {"luc": time.strftime("%Y-%m-%d %H:%M:%S"), "hong": pt["hong"],
            "ly_do": {str(k): v for k, v in pt["ly_do"].items()}, "logo": pt["logo"], "so_doan": pt["so_doan"]}
    ghi_nguyen_tu(tm / TEP, json.dumps(info, ensure_ascii=False))
    return info


def dang_sua(tm: Path) -> bool:
    return (tm / TEP).exists() and (tm / "cau_truoc_sua.json").exists()


def id_da_bo(tm: Path, con: set[int] | dict) -> set[int]:
    """ID của các câu đã bị 'Sửa chỗ quét sai' bỏ đi (dòng logo, chữ rác): có trong bảng câu trước khi sửa, không còn
    trong bảng câu hiện tại. File dịch cũ của fen còn các dòng này — bỏ qua lặng lẽ, không tính là lỗi."""
    out: set[int] = set()
    for ten in ("cau_goc_truoc_sua.json", "cau_truoc_sua.json"):
        for c in _doc(tm / ten, []) or []:
            try:
                i = int(c["id"])
            except (KeyError, TypeError, ValueError):
                continue
            if i not in con:
                out.add(i)
    return out


def _khoa(zh: str, logo: list[str]) -> str:
    from ..logo import cat_logo
    return _DAU.sub("", cat_logo(zh or "", logo)[0])


def giu_id_cu(lines: list, tm: Path, logo: list[str]) -> dict:
    """Đánh ID cho bảng câu mới: câu trùng câu cũ (cùng chữ Trung sau khi cắt logo, cùng lúc) giữ ID cũ; câu mới
    đánh tiếp sau ID lớn nhất. lines: các Line đã xếp theo thời gian (ghi đè ln.id)."""
    cu = _doc(tm / "cau_truoc_sua.json", []) or []
    theo_khoa: dict[str, list[dict]] = {}
    for c in cu:
        theo_khoa.setdefault(_khoa(c.get("zh", ""), logo), []).append(c)
    da_dung: set[str] = set()
    giu = moi = 0
    id_max = max((int(c["id"]) for c in cu), default=0)
    cho_so: list = []

    def chong(c, ln) -> float:
        return min(float(c["end"]), ln.end) - max(float(c["start"]), ln.start)

    for ln in lines:
        k = _khoa(ln.zh, logo)
        ung = [c for c in theo_khoa.get(k, []) if str(c["id"]) not in da_dung
               and (abs(float(c["start"]) - ln.start) <= 1.5 or chong(c, ln) > 0)] if k else []
        if not ung and k:          # đọc lại hơi khác (quét lại đoạn hỏng): giống ≥ 85% và trùng phần lớn thời gian
            ung = [c for c in cu if str(c["id"]) not in da_dung and chong(c, ln) > 0.5 * (ln.end - ln.start)
                   and difflib.SequenceMatcher(None, _khoa(c.get("zh", ""), logo), k).ratio() >= 0.85]
        if ung:
            c = min(ung, key=lambda c: abs(float(c["start"]) - ln.start))
            ln.id = str(c["id"])
            da_dung.add(ln.id)
            giu += 1
        else:
            cho_so.append(ln)
    for ln in cho_so:
        id_max += 1
        ln.id = str(id_max)
        moi += 1
    return {"giu": giu, "moi": moi, "bo": len(cu) - len(da_dung), "id_moi_tu": id_max - moi + 1 if moi else None}
