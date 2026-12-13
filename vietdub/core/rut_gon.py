"""Rút gọn câu bị cắt đuôi bằng AI (13/12).

Sau khi xếp lịch giọng, câu nào dù đã đọc nhanh tối đa (x1.5) và lấn khoảng nghỉ mà vẫn tràn sang câu sau thì bị cắt
đuôi — mất chữ cuối, dễ sai ý ("không", "rồi", "chưa"...). Thay vì cắt: nhờ AI viết lại câu đó ngắn hơn, giữ đủ ý,
tạo lại giọng riêng câu đó rồi xếp lịch lại. Mỗi phim 90 phút chỉ vài câu -> gần như không tốn tiền.

Chỉ chạy khi đã cài AI dịch (Cài đặt → Dịch bằng AI). Chưa cài thì giữ cách cũ (cắt đuôi), không báo lỗi.
Kết quả lưu ở rut_gon.json ({id: {cu, moi}}): bản dịch cũ quay lại (vd Lồng tiếng lại) thì dùng lại câu đã rút gọn,
không gọi AI lần nữa; câu đã rút gọn mà vẫn tràn thì thôi, không hỏi lại.
"""
from __future__ import annotations

import json
from typing import Callable

PROMPT_RUT_GON = """Bạn là biên tập viên lồng tiếng phim Trung Quốc sang tiếng Việt.
HỒ SƠ PHIM (nếu có): {ho_so}
Các câu dưới đây đã dịch nhưng đọc lên DÀI HƠN chỗ trống trong phim, sẽ bị cắt mất phần cuối.
Viết lại từng câu NGẮN HƠN: KHÔNG vượt so_tieng_toi_da (số chữ cách nhau bởi dấu cách), giữ ĐỦ ý chính (nhất là phủ
định, câu hỏi, con số, tên gọi), giữ nguyên xưng hô và giọng văn của câu cũ, nói tự nhiên khi đọc thành tiếng.
Bỏ từ đệm, từ thừa; được đổi cách nói cho gọn. Không chữ Hán, số viết bằng chữ, không ngoặc / chú thích.
Trường truoc / sau là câu liền trước / liền sau, chỉ để hiểu ngữ cảnh, KHÔNG sửa.
Chỉ trả về JSON: {{"lines":[{{"id":"","vi":""}}]}}"""

LO = 40


def rut_gon_ai(cfg: dict, ds: list[dict], ho_so: dict | None = None,
               ghi: Callable[[str], None] | None = None) -> dict[str, str]:
    """ds: [{id, zh, vi, so_tieng_toi_da, truoc, sau}] -> {id: câu mới} (chỉ những câu AI trả về hợp lệ về hình thức;
    kiểm tra số tiếng do nơi gọi làm). Lỗi AI -> LoiAI."""
    from .dich_ai import LoiAI, MayAI, _json_tu, chon_ai
    ghi = ghi or (lambda s: None)
    c = chon_ai(cfg)
    if c["loi"]:
        raise LoiAI(c["loi"], "key")
    may = MayAI(cfg, c["tang_2"] or c["tang_1"], ghi=ghi)
    he_thong = PROMPT_RUT_GON.format(ho_so=json.dumps(ho_so or {}, ensure_ascii=False))
    out: dict[str, str] = {}
    for k in range(0, len(ds), LO):
        nhom = ds[k:k + LO]
        nguoi = "CẦN RÚT GỌN:\n" + json.dumps(
            [{"id": str(x["id"]), "zh": x["zh"], "vi": x["vi"], "so_tieng_toi_da": x["so_tieng_toi_da"],
              "truoc": x.get("truoc", ""), "sau": x.get("sau", "")} for x in nhom], ensure_ascii=False)
        text, _, _ = may.goi(he_thong, nguoi, True)
        obj = _json_tu(text) or {}
        for ln in obj.get("lines") or []:
            if isinstance(ln, dict) and str(ln.get("id", "")).strip() and str(ln.get("vi") or "").strip():
                out[str(ln["id"]).strip()] = str(ln["vi"]).strip()
        ghi(f"Rút gọn câu tràn bằng {may.ten}: {len(nhom)} câu gửi, {len(out)} câu nhận")
    return out
