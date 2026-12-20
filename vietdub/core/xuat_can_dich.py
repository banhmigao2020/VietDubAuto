"""Xuất "file cần dịch" cho ChatGPT / Claude (mục 8.2 bản mô tả): Excel 3 sheet + bản chữ .txt chia phần.

Chỉ XUẤT. Phần nhận bản dịch trả về (thư mục `2. Da dich`) làm ở GĐ2 phần 2.4.
"""
from __future__ import annotations

import math
import os
import time
from pathlib import Path

from ..util import fmt_srt_time
from . import PHIEN_BAN
from .bang_cau import so_tieng_toi_da, toc_do_giong
from .fileops import thu_lai

CAU_LENH_MAU = """Bạn là biên dịch viên lồng tiếng phim Trung Quốc cho khán giả Việt Nam.
Mã phim: [{ma}] · Tên phim: {ten}
Tôi gửi lời thoại tiếng Trung của phim (file Excel, hoặc dán từng phần). Mỗi câu gồm: ID, lời Trung, số tiếng tối đa.

TRƯỚC KHI DỊCH (không cần in ra): đọc hết lời thoại, tự xác định thể loại, thời đại, các nhân vật và ai xưng hô với ai thế nào; giữ nhất quán suốt phim.

QUY TẮC:
1. Dịch thoát ý, nói tự nhiên khi đọc thành tiếng; hạn chế tối đa ẩn dụ, điển tích — nói thẳng ý thật.
2. Giọng văn đúng thể loại và thời đại. Phim cổ trang: không dùng từ hiện đại (thành phố, anh ấy, tôi, ok...). Phim hiện đại: không dùng từ cổ.
3. Xưng hô đúng thân phận và quan hệ người nói – người nghe, giữ nhất quán (vd vua: trẫm – khanh; quan: thần – bệ hạ).
4. Tên người, địa danh, chức tước dùng âm Hán-Việt (陈长命 → Trần Trường Mệnh, 锦衣卫 → Cẩm Y Vệ). Không dùng pinyin.
5. Mỗi câu KHÔNG vượt số tiếng tối đa (số tiếng = số chữ cách nhau bởi dấu cách). Thiếu chỗ thì bỏ từ đệm, giữ ý chính.
6. Viết để máy đọc: số viết bằng chữ (5万 → năm vạn), không ngoặc, không chú thích, không viết tắt, không ghi tên người nói, không emoji.
7. Từ lặp (好好好, 走走走) dịch một lần, trừ khi lặp có nghĩa.
8. Lời Trung do máy nhận dạng nên CÓ THỂ SAI chữ: suy theo ngữ cảnh mà dịch đúng ý (vd 既往不各 thực ra là 既往不咎).
9. Không gộp, không tách câu. Giữ nguyên ID.
10. Câu KHÔNG phải lời thoại (chữ watermark / logo kênh như 黑熊影视, quảng cáo chèn giữa phim, chữ máy đọc nhầm): ghi đúng [BỎ] thay cho bản dịch — máy sẽ không lồng tiếng câu đó. Câu lẫn chữ watermark thì bỏ phần watermark, chỉ dịch lời thoại. KHÔNG để trống câu nào: câu để trống bị coi là chưa dịch, phim sẽ chưa được lồng tiếng.

CÁCH TRẢ LỜI:
- Nếu bạn tạo được file Excel: trả lại đúng file đó, điền cột TIENG_VIET, giữ nguyên các cột khác.
- Nếu không: trả lời bằng chữ, dòng đầu ghi đúng [{ma}], sau đó mỗi dòng: ID | câu tiếng Việt
- Phim dài: dịch lần lượt từng phần {moi_phan} câu, hết mỗi phần thì dừng, chờ tôi nhắn "tiếp"."""

COT_DICH = ["ID", "THOI_GIAN", "TIENG_TRUNG", "SO_TIENG_TOI_DA", "TIENG_VIET", "GHI_CHU"]


def ten_file(ten_video: str, ma: str) -> str:
    """'Phim A.mp4', 'VD0007' -> 'Phim A [VD0007]'"""
    return f"{Path(ten_video).stem} [{ma}]"


def cau_lenh(ma: str, ten: str, moi_phan: int) -> str:
    return CAU_LENH_MAU.format(ma=ma, ten=ten, moi_phan=moi_phan)


def _luu_doi_ten(tam: Path, dich: Path, lan: int, cho: float) -> None:
    thu_lai(lambda: os.replace(tam, dich), lan, cho)


def xuat(cau: list[dict], ten_video: str, ma: str, thu_muc_ra: Path, cfg: dict, thoi_luong: float,
         lan: int = 5, cho: float = 2.0) -> dict:
    """Ghi '<tên> [<mã>].xlsx' và '<tên> [<mã>].txt' vào thu_muc_ra. Ghi ra tên tạm rồi mới đổi tên
    (không bao giờ để lại file nửa vời). File cũ đang mở trong Excel -> thử lại, hết lượt thì ném OSError."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    moi_phan = int(cfg["luot_1"]["so_cau_moi_phan"])
    ten = Path(ten_video).stem
    goc = ten_file(ten_video, ma)
    thu_muc_ra.mkdir(parents=True, exist_ok=True)
    toc_do, nguon_toc_do = toc_do_giong(cfg)
    hang = [(int(c["id"]), fmt_srt_time(c["start"]), c["zh"], so_tieng_toi_da(c, cfg, toc_do), c.get("note") or "")
            for c in cau]
    lenh = cau_lenh(ma, ten, moi_phan)

    # ---------- Excel ----------
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "DICH"
    ws.append(COT_DICH)
    dam = Font(bold=True)
    vang = PatternFill("solid", fgColor="FFF2CC")
    for c in ws[1]:
        c.font = dam
    from .bang_cau import NGHI_WM_GHI_CHU
    for h in hang:
        ws.append([h[0], h[1], h[2], h[3], "[BỎ]" if h[4] == NGHI_WM_GHI_CHU else None, h[4] or None])
        ws.cell(ws.max_row, 5).fill = vang
    for cot, rong in zip("ABCDEF", (7, 14, 46, 10, 52, 20)):
        ws.column_dimensions[cot].width = rong
    ws.freeze_panes = "A2"

    hd = wb.create_sheet("HUONG_DAN")
    hd.column_dimensions["A"].width = 150
    buoc = [
        f"CÁCH DỊCH PHIM NÀY — mã phim [{ma}]",
        "1. Mở ChatGPT hoặc Claude, gửi file Excel này (hoặc dán từng phần trong file .txt cùng tên).",
        "2. Chép CÂU LỆNH bên dưới (từ ô A8 tới hết) dán vào khung chat cùng lúc với file / phần đầu tiên.",
        "3. Lưu bản dịch vào thư mục '2. Da dich' — tên file gì cũng được:",
        "   - AI trả file Excel: tải về, lưu vào '2. Da dich'.   - AI trả chữ: dán vào Notepad, lưu thành .txt.",
        "   Phim dài: mỗi phần một file, hoặc dán nối tiếp vào cùng một file. VietDub tự ghép theo ID.",
        "CÂU LỆNH (chép từ dòng dưới):",
    ]
    for d in buoc:
        hd.append([d])
    hd["A1"].font = Font(bold=True, size=13)
    hd["A7"].font = dam
    for d in lenh.split("\n"):
        hd.append([d])
        hd.cell(hd.max_row, 1).alignment = Alignment(wrap_text=False)

    tt = wb.create_sheet("THONG_TIN")
    for k, v in (("MA_PHIM", ma), ("TEN_VIDEO", ten_video), ("SO_CAU", len(hang)),
                 ("THOI_LUONG", fmt_srt_time(thoi_luong)), ("NGAY_XUAT", time.strftime("%d/%m/%Y %H:%M")),
                 ("PHIEN_BAN", PHIEN_BAN),
                 ("TOC_DO_GIONG", f"{toc_do:g} tiếng/giây ({nguon_toc_do})"),
                 ("GHI_CHU", "SO_TIENG_TOI_DA = thời lượng nói × tốc độ giọng × 1,1 (chưa có mốc nói thì ước theo số "
                             "chữ Hán). Lời Trung do máy nhận dạng, có thể sai chữ.")):
        tt.append([k, v])
    tt.column_dimensions["A"].width = 14
    tt.column_dimensions["B"].width = 90

    xlsx = thu_muc_ra / f"{goc}.xlsx"
    tam = thu_muc_ra / f"{goc}.xlsx.dang_ghi"
    wb.save(tam)
    _luu_doi_ten(tam, xlsx, lan, cho)

    # ---------- .txt chia phần ----------
    so_phan = max(1, math.ceil(len(hang) / moi_phan))
    dong = [f"[{ma}] {ten} — {len(hang)} câu — {so_phan} phần (mỗi phần tối đa {moi_phan} câu)",
            "Cách dùng: chép CÂU LỆNH + PHẦN 1 gửi cho ChatGPT / Claude. Dịch xong phần nào thì gửi tiếp phần sau.",
            "Bản dịch lưu vào thư mục '2. Da dich' (tên file gì cũng được).",
            "", "===== CÂU LỆNH =====", lenh]
    for k in range(so_phan):
        phan = hang[k * moi_phan:(k + 1) * moi_phan]
        dong += ["", f"===== PHẦN {k + 1}/{so_phan} (câu {phan[0][0]}–{phan[-1][0]}) =====",
                 "ID | TIẾNG TRUNG | SỐ TIẾNG TỐI ĐA"]
        dong += [f"{h[0]} | {h[2]} | {h[3]}" + (" | NGHI WATERMARK — không phải lời thoại thì ghi [BỎ]"
                                               if h[4] == NGHI_WM_GHI_CHU else "") for h in phan]
    txt = thu_muc_ra / f"{goc}.txt"
    tam = thu_muc_ra / f"{goc}.txt.dang_ghi"
    tam.write_text("\n".join(dong) + "\n", encoding="utf-8-sig")
    _luu_doi_ten(tam, txt, lan, cho)
    return {"xlsx": str(xlsx), "txt": str(txt), "so_cau": len(hang), "so_phan": so_phan}
