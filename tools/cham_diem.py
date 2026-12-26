"""Chấm điểm phần người nói của một bản AI dịch (25/12, chống nhầm người nói — đợt 1).

So file '... - AI dich.xlsx' với file fen đã soát (cùng ID): bao nhiêu câu sai người nói, sai người nghe, AI bỏ trống
người nói, tên chữ Hán ở cột NGUOI_NOI, đoạn nào sai gần hết, bao nhiêu câu fen phải sửa lời. Dùng để đo một bản sửa
của VietDub có làm AI đoán người nói đúng hơn không. Không sửa file nào; kết quả in ra màn hình và ghi
'<tên file AI> - cham diem.txt' cạnh file AI.

Cách chạy: kéo thả 2 file Excel (bản AI dịch + bản đã soát) vào CHAM_DIEM.bat. File có ' - AI dich' trong tên là bản AI.
Hoặc: python -m tools.cham_diem <ban_ai.xlsx> <ban_da_soat.xlsx> [--bo-qua 1451-1477] [--ket-qua ket_qua.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_MUI_TEN = re.compile(r"\s*(?:→|->|=>|⇒)\s*")
DO_DAI_DOAN = 60          # chia file thành đoạn 60 câu liên tiếp để tìm đoạn sai gần hết
SAI_GAN_HET = 0.8         # đoạn có >= 80% câu so được bị sai cặp người nói → người nghe
TOI_THIEU_DOAN = 20


def _ten(s) -> str:
    s = unicodedata.normalize("NFC", str(s or "")).replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()


def _chu(s) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(s or ""))).strip()


def tach_nguoi_noi(o) -> tuple[str, str]:
    """'A → B' -> ('A', 'B'); 'A' -> ('A', '')."""
    phan = [x.strip() for x in _MUI_TEN.split(_chu(o), maxsplit=1)]
    phan = ["" if x in ("?", "？") else x for x in phan]
    return (phan[0], phan[1] if len(phan) > 1 else "")


def doc_bang(p: Path) -> list[dict]:
    """Các dòng {id, vi, noi, nghe, ghi_chu} của sheet có cột ID và NGUOI_NOI (theo thứ tự trong file)."""
    import openpyxl
    from vietdub.core.ban_dich import TEN_COT_ID, TEN_COT_VI
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            rows = ws.iter_rows(values_only=True)
            cot = None
            for k, r in enumerate(rows):
                if k > 5:
                    break
                ten = [re.sub(r"[^A-Z_]", "", _ten(x).upper().replace(" ", "_")) for x in r]
                if any(t in TEN_COT_ID for t in ten) and "NGUOI_NOI" in ten:
                    cot = {"id": next(j for j, t in enumerate(ten) if t in TEN_COT_ID), "noi": ten.index("NGUOI_NOI"),
                           "vi": next((j for j, t in enumerate(ten) if t in TEN_COT_VI), None),
                           "gc": ten.index("GHI_CHU") if "GHI_CHU" in ten else None}
                    break
            if cot is None:
                continue
            out = []
            for r in rows:
                try:
                    i = int(str(r[cot["id"]]).strip().split(".")[0])
                except (ValueError, IndexError, TypeError):
                    continue
                noi, nghe = tach_nguoi_noi(r[cot["noi"]] if cot["noi"] < len(r) else "")
                out.append({"id": i, "noi": noi, "nghe": nghe,
                            "vi": _chu(r[cot["vi"]]) if cot["vi"] is not None and cot["vi"] < len(r) else "",
                            "gc": _chu(r[cot["gc"]]) if cot["gc"] is not None and cot["gc"] < len(r) else ""})
            return out
    finally:
        wb.close()
    raise ValueError(f"Không tìm thấy sheet có cột ID và NGUOI_NOI trong '{p.name}'")


def _bo_qua(s: str | None) -> set[int]:
    out: set[int] = set()
    for phan in re.split(r"[,\s]+", s or ""):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", phan)
        if m:
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            out |= set(range(min(a, b), max(a, b) + 1))
    return out


def cham(ai: list[dict], dap_an: list[dict], bo_qua: set[int] | None = None) -> dict:
    from vietdub.core.ban_dich import la_cau_bo
    bo_qua = bo_qua or set()
    da = {x["id"]: x for x in dap_an}
    kq = {"so_cau_ai": len(ai), "so_sanh": 0, "dap_an_trong": 0, "sai_cap": 0, "sai_nguoi_noi": 0,
          "chi_sai_nguoi_nghe": 0, "ai_trong_dap_an_co": 0, "ten_chu_han": 0, "sua_loi": 0,
          "sua_loi_o_cau_sai_nguoi_noi": 0, "doan_sai_gan_het": [], "vi_du_sai": []}
    sai: dict[int, bool] = {}
    for x in ai:
        i = x["id"]
        y = da.get(i)
        if _HAN.search(x["noi"] + x["nghe"]):
            kq["ten_chu_han"] += 1
        if y is None or i in bo_qua or la_cau_bo(y["vi"]) or la_cau_bo(x["vi"]):
            continue
        sai_noi_cau = False
        if not y["noi"]:
            kq["dap_an_trong"] += 1
        else:
            kq["so_sanh"] += 1
            sai_noi = _ten(x["noi"]) != _ten(y["noi"])
            sai_nghe = bool(y["nghe"]) and _ten(x["nghe"]) != _ten(y["nghe"])
            if not x["noi"]:
                kq["ai_trong_dap_an_co"] += 1
            if sai_noi or sai_nghe:
                kq["sai_cap"] += 1
                if sai_noi:
                    kq["sai_nguoi_noi"] += 1
                    sai_noi_cau = True
                else:
                    kq["chi_sai_nguoi_nghe"] += 1
                if len(kq["vi_du_sai"]) < 15:
                    kq["vi_du_sai"].append(f"câu {i}: AI ghi '{x['noi']} → {x['nghe']}', đáp án '{y['noi']} → {y['nghe']}'")
            sai[i] = sai_noi or sai_nghe
        if y["vi"] and _chu(y["vi"]) != _chu(x["vi"]):
            kq["sua_loi"] += 1
            kq["sua_loi_o_cau_sai_nguoi_noi"] += sai_noi_cau
    for k in range(0, len(ai), DO_DAI_DOAN):
        doan = [x["id"] for x in ai[k:k + DO_DAI_DOAN] if x["id"] in sai]
        n = sum(sai[i] for i in doan)
        if len(doan) >= TOI_THIEU_DOAN and n >= SAI_GAN_HET * len(doan):
            kq["doan_sai_gan_het"].append(f"câu {ai[k]['id']}–{ai[min(k + DO_DAI_DOAN, len(ai)) - 1]['id']}: "
                                          f"{n}/{len(doan)} câu sai")
    return kq


def bao_cao(kq: dict, ten_ai: str, ten_da: str, ket_qua: dict | None = None) -> str:
    d = [f"CHẤM ĐIỂM NGƯỜI NÓI — bản AI: {ten_ai}", f"Đáp án (bản đã soát): {ten_da}", "",
         f"Câu so được (đáp án có người nói, không tính câu [BỎ]): {kq['so_sanh']}",
         f"Đáp án để trống người nói (không tính là sai): {kq['dap_an_trong']}", "",
         f"SAI CẶP NGƯỜI NÓI → NGƯỜI NGHE: {kq['sai_cap']}",
         f"  - sai chính người nói: {kq['sai_nguoi_noi']}",
         f"  - chỉ sai người nghe: {kq['chi_sai_nguoi_nghe']}",
         f"  - AI bỏ trống người nói (đáp án có): {kq['ai_trong_dap_an_co']}",
         f"Tên chữ Hán ở cột NGUOI_NOI của bản AI: {kq['ten_chu_han']}",
         f"Câu fen sửa lời dịch: {kq['sua_loi']} (trong đó {kq['sua_loi_o_cau_sai_nguoi_noi']} câu nằm ở câu sai người nói)",
         "", "Đoạn 60 câu sai gần hết: " + ("không có" if not kq["doan_sai_gan_het"] else "")]
    d += [f"  - {x}" for x in kq["doan_sai_gan_het"]]
    if kq["vi_du_sai"]:
        d += ["", "Ví dụ câu sai:"] + [f"  - {x}" for x in kq["vi_du_sai"]]
    if ket_qua:
        tok = ket_qua.get("token") or {}
        d += ["", f"AI đã dùng: {', '.join(ket_qua.get('ai') or [])}",
              f"Token gửi / nhận: {sum(v[0] for v in tok.values()):,} / {sum(v[1] for v in tok.values()):,}",
              f"Chi phí ước: {ket_qua.get('chi_phi_usd', 0)} USD, thời gian {ket_qua.get('giay', 0)} giây"]
    return "\n".join(d) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Chấm điểm người nói của bản AI dịch so với bản đã soát")
    ap.add_argument("file", nargs=2, help="bản AI dịch và bản đã soát (thứ tự nào cũng được)")
    ap.add_argument("--bo-qua", default="", help="các câu không chấm, vd 1451-1477,1500")
    ap.add_argument("--ket-qua", default="", help="ket_qua.json của lần dịch (để báo token, chi phí)")
    a = ap.parse_args(argv)
    f = [Path(x) for x in a.file]
    la_ai = [" - ai dich" in x.name.lower() for x in f]
    if la_ai == [False, True]:
        f.reverse()
    ai, da = doc_bang(f[0]), doc_bang(f[1])
    kq_ai = None
    if a.ket_qua:
        try:
            kq_ai = json.loads(Path(a.ket_qua).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kq_ai = None
    noi = bao_cao(cham(ai, da, _bo_qua(a.bo_qua)), f[0].name, f[1].name, kq_ai)
    print(noi)
    ra = f[0].with_name(f[0].stem + " - cham diem.txt")
    try:
        ra.write_text(noi, encoding="utf-8")
        print(f"Đã ghi: {ra}")
    except OSError as e:
        print(f"Không ghi được file kết quả: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
