"""Kiểm thử chống nhầm người nói — đợt 1 (25/12).

N01: bảng nhân vật: tên gọi khác, tên chữ Hán trong bảng xưng hô đổi về Hán-Việt (chạy thẳng, không cần AI).
N02–N07: bộ máy dịch với AI giả: đổi tên về đúng bảng, hỏi lại câu thiếu người nói, lưu câu trả lời gốc, gửi mốc
thời gian + ngữ cảnh có người nói, AI sửa câu lỗi được sửa người nói thay vì sửa lời.
N08: công cụ chấm điểm (tools/cham_diem.py).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_gia import AIGia
from test_gd25_dich_ai import VI_AI, _cfg, _doc_excel

TEN = "Tập 01 – Phim thử.mp4"
FILE_AI = "Tập 01 – Phim thử [VD0001] - AI dich.xlsx"
BANG_AI = {"boi_canh": "cổ trang", "the_loai": ["ngôn tình"], "thoi_dai": "cổ đại",
           "nhan_vat": [{"ten_trung": "林婉", "ten_han_viet": "Lâm Uyển", "ten_goi_khac": ["小姐", "林姑娘"],
                         "gioi_tinh": "nữ", "than_phan": "tiểu thư"},
                        {"ten_trung": "陈风", "ten_han_viet": "Trần Phong", "ten_goi_khac": "陈侍卫",
                         "gioi_tinh": "nam", "than_phan": "thị vệ"}],
           "xung_ho": [{"nguoi_noi": "陈风", "nguoi_nghe": "林婉", "tu_xung": "ta", "goi_doi_phuong": "nàng"}],
           "thuat_ngu": []}
PHONG_UYEN = {"nguoi_noi": "Trần Phong", "nguoi_nghe": "Lâm Uyển"}


@pytest.fixture
def ai():
    a = AIGia(VI_AI, cham_giay=1.0)
    a.ho_so = json.loads(json.dumps(BANG_AI))
    yield a
    a.dong()


def _chay(cfg, tm):
    from vietdub.core.dich_ai import DichAI
    return DichAI(cfg, tm, TEN, "VD0001").chay()


def _excel(p: Path) -> dict[int, tuple[str, str, str]]:
    """{id: (tiếng Việt, người nói → người nghe, ghi chú)}"""
    import openpyxl
    ws = openpyxl.load_workbook(p)["DICH"]
    return {int(r[0]): (str(r[2] or ""), str(r[4] or ""), str(r[5] or "")) for r in ws.iter_rows(min_row=2, values_only=True)}


def test_N01_ten_goi_khac_va_ten_chu_han_trong_bang():
    from vietdub.core import bang_nhan_vat as bnv
    bang = bnv.bang_moi("Phim thử")
    bnv.tron(bang, BANG_AI, False)
    assert bang["nhan_vat"][0]["ten_goi_khac"] == "小姐, 林姑娘" and bang["nhan_vat"][1]["ten_goi_khac"] == "陈侍卫"
    assert (bang["xung_ho"][0]["nguoi_noi"], bang["xung_ho"][0]["nguoi_nghe"]) == ("Trần Phong", "Lâm Uyển")
    assert bnv.tim_nv(bang, "小姐")["ten_han_viet"] == "Lâm Uyển" and bnv.tim_nv(bang, "陈侍卫")["ten_han_viet"] == "Trần Phong"
    assert bnv.doi_ve_ten_bang(bang, "林婉") == ("Lâm Uyển", False)
    assert bnv.doi_ve_ten_bang(bang, "lâm uyển") == ("Lâm Uyển", False)
    assert bnv.doi_ve_ten_bang(bang, "王五") == ("", True), "tên chữ Hán lạ không được lọt ra cột NGUOI_NOI"
    assert bnv.doi_ve_ten_bang(bang, "Lính canh") == ("Lính canh", True), "vai phụ chữ Việt giữ nguyên"
    # tên gọi khác trùng ở 2 nhân vật thì không đoán
    bang["nhan_vat"][1]["ten_goi_khac"] = "小姐"
    assert bnv.tim_nv(bang, "小姐") is None
    # bảng cũ còn tên chữ Hán trong bảng xưng hô
    cu = {"nhan_vat": bang["nhan_vat"], "xung_ho": [{"nguoi_noi": "林婉", "nguoi_nghe": "陈风", "tu_xung": "ta",
                                                     "goi_doi_phuong": "huynh"}]}
    assert bnv.chuan_ten_xung_ho(cu) == 1 and cu["xung_ho"][0]["nguoi_noi"] == "Lâm Uyển"


def test_N02_ten_ai_ghi_doi_ve_dung_bang_va_bang_tren_dia_duoc_sua(tmp_path, ai):
    from vietdub.core import bang_nhan_vat as bnv
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "khong"})
    ai.ghi_de["dich"][1] = {"nguoi_noi": "陈风", "nguoi_nghe": "小姐"}
    ai.ghi_de["dich"][2] = {"nguoi_noi": "Trần Phong", "nguoi_nghe": "林姑娘"}
    _chay(cfg, tm)
    x = _excel(cfg["da_dich_dir"] / FILE_AI)
    assert x[1][1] == "Trần Phong → Lâm Uyển" and x[2][1] == "Trần Phong → Lâm Uyển", x
    bang = bnv.doc(cfg, "phim_thu")
    assert (bang["xung_ho"][0]["nguoi_noi"], bang["xung_ho"][0]["nguoi_nghe"]) == ("Trần Phong", "Lâm Uyển")


def test_N03_thieu_nguoi_noi_hoi_lai_mot_lan_roi_danh_dau_can_xem(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "khong"})
    ai.ghi_de["dich"][2] = [{"nguoi_noi": "王五"}, {**PHONG_UYEN}]          # tên lạ -> hỏi lại -> lần 2 có
    ai.ghi_de["dich"][3] = {"nguoi_noi": ""}                                 # hỏi lại vẫn trống
    ai.ghi_de["dich"][4] = {"nguoi_noi": "", "vi": "[BỎ]"}                   # câu bỏ: không hỏi
    kq = _chay(cfg, tm)
    assert [x["ids"] for x in ai.lan("dich")] == [[1, 2, 3, 4], [2, 3]]
    x = _excel(cfg["da_dich_dir"] / FILE_AI)
    assert x[2][1] == "Trần Phong → Lâm Uyển" and x[2][2] == ""
    assert x[3][1] == "? → Hoàng đế" and x[3][2] == "Cần xem: chưa rõ người nói" and x[4][2] == ""
    assert kq["can_xem"] == 1
    nk = (tm / "dich_ai" / "nhat_ky.txt").read_text(encoding="utf-8")
    assert "2 câu chưa có người nói — hỏi lại AI" in nk


def test_N04_ca_lo_trong_nguoi_noi_thi_luu_cau_tra_loi_goc(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "khong"})
    for i in range(1, 5):
        ai.ghi_de["dich"][i] = {"nguoi_noi": "", "nguoi_nghe": ""}
    kq = _chay(cfg, tm)
    goc = sorted((tm / "dich_ai" / "goc").glob("*.txt"))
    assert [p.name for p in goc] == ["lo_1-4_1.txt"] and '"lines"' in goc[0].read_text(encoding="utf-8")
    assert kq["can_xem"] == 4 and "abcd1234" not in goc[0].read_text(encoding="utf-8")


def test_N05_gui_moc_thoi_gian_nguon_va_nguoi_noi_cau_truoc(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "khong", "so_cau_moi_lo": 2})
    cau = json.loads((tm / "cau.json").read_text(encoding="utf-8"))
    cau[3]["src"] = "asr"
    (tm / "cau.json").write_text(json.dumps(cau, ensure_ascii=False), encoding="utf-8")
    ai.ghi_de["dich"][2] = {**PHONG_UYEN}
    _chay(cfg, tm)
    lo1, lo2 = ai.lan("dich")
    can = json.loads(lo1["nguoi"].split("CẦN DỊCH:", 1)[1])
    assert can[0] == {"id": 1, "luc": "0:00", "nguon": "chữ", "zh": "陛下，臣有要事禀报。", "so_tieng_toi_da": can[0]["so_tieng_toi_da"],
                      "nguoi_noi": "Đại thần", "nguoi_nghe": "Hoàng đế"}   # đợt 2: người nói đã chốt gửi kèm
    assert can[1]["cach_truoc"] == 0.2 and can[1]["luc"] == "0:03"
    assert "CÂU SAU" in lo1["nguoi"] and "3. [0:05] 此事关系重大" in lo1["nguoi"] and "NGỮ CẢNH" not in lo1["nguoi"]
    assert "2. [0:03] Trần Phong → Lâm Uyển: 你们先退下吧。 => Các ngươi lui ra trước đi." in lo2["nguoi"]
    assert json.loads(lo2["nguoi"].split("CẦN DỊCH:", 1)[1])[1]["nguon"] == "nghe"
    assert "cach_truoc" in lo1["he_thong"] and "ten_goi_khac" in lo1["he_thong"]


def test_N06_ai_sua_cau_loi_sua_nguoi_noi_giu_nguyen_loi(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "claude_sonnet"})
    ai.ghi_de["dich"][1] = {**PHONG_UYEN, "vi": "Nàng, ta có chuyện gấp.", "goi": "nàng"}
    ai.ghi_de["dich"][2] = {**PHONG_UYEN, "vi": "Huynh mau lui ra trước đi.", "goi": "huynh"}   # thật ra Lâm Uyển nói
    ai.ghi_de["sua"][2] = {"nguoi_noi": "林婉", "nguoi_nghe": "陈侍卫", "vi": "Huynh mau lui ra trước đi.", "goi": "huynh"}
    kq = _chay(cfg, tm)
    sua = ai.lan("sua")
    assert [x["ids"] for x in sua] == [[2]] and kq["da_sua"] == 1 and kq["can_xem"] == 0, kq
    assert "GHI NHẦM NGƯỜI NÓI" in sua[0]["he_thong"] and "(Trần Phong → Lâm Uyển)" in sua[0]["nguoi"]
    x = _excel(cfg["da_dich_dir"] / FILE_AI)
    assert x[2][:2] == ("Huynh mau lui ra trước đi.", "Lâm Uyển → Trần Phong")


def test_N07_bang_trong_khong_xoa_ten(tmp_path, ai):
    """Không có bảng nhân vật: tên AI ghi giữ nguyên (không có gì để đổi về)."""
    from vietdub.core.dich_ai import DichAI
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "khong"})
    d = DichAI(cfg, tm, TEN, "VD0001")
    x = {"nguoi_noi": "王五", "nguoi_nghe": "Lão Tam"}
    d._chuan_ten(x)
    assert x == {"nguoi_noi": "王五", "nguoi_nghe": "Lão Tam"}


def _ghi_xlsx(p: Path, dong: list[tuple]):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "DICH"
    ws.append(["ID", "TIENG_TRUNG", "TIENG_VIET", "SO_TIENG_TOI_DA", "NGUOI_NOI", "GHI_CHU"])
    for r in dong:
        ws.append(list(r))
    wb.save(p)


def test_N08_cong_cu_cham_diem(tmp_path, capsys):
    from tools import cham_diem
    ai = tmp_path / "Phim [VD0024] - AI dich.xlsx"
    da = tmp_path / "Phim da soat.xlsx"
    _ghi_xlsx(ai, [(1, "a", "Câu một.", 5, "Trần Phong → Lâm Uyển", ""),
                   (2, "b", "Câu hai.", 5, "陈风 → Lâm Uyển", ""),
                   (3, "c", "Huynh đi đi.", 5, "Trần Phong → Lâm Uyển", ""),
                   (4, "d", "Câu bốn.", 5, "? → Trần Phong", ""),
                   (5, "e", "[BỎ]", 5, "", ""),
                   (6, "f", "Câu sáu.", 5, "Trần Phong → Lâm Uyển", "")])
    _ghi_xlsx(da, [(1, "a", "Câu một.", 5, "Trần Phong → Lâm Uyển", ""),
                   (2, "b", "Câu hai.", 5, "Trần Phong → Lâm Uyển", ""),
                   (3, "c", "Chàng đi đi.", 5, "Lâm Uyển → Trần Phong", ""),
                   (4, "d", "Câu bốn.", 5, "lâm uyển → Trần Phong", ""),
                   (5, "e", "[BỎ]", 5, "", ""),
                   (6, "f", "Câu sáu.", 5, "Trần Phong → Tiểu Đào", "")])
    assert cham_diem.main([str(da), str(ai)]) == 0          # thứ tự nào cũng được: nhận bản AI theo tên file
    kq = cham_diem.cham(cham_diem.doc_bang(ai), cham_diem.doc_bang(da))
    assert (kq["so_sanh"], kq["sai_cap"], kq["sai_nguoi_noi"], kq["chi_sai_nguoi_nghe"], kq["ai_trong_dap_an_co"],
            kq["ten_chu_han"], kq["sua_loi"], kq["sua_loi_o_cau_sai_nguoi_noi"]) == (5, 4, 3, 1, 1, 1, 1, 1), kq
    out = (tmp_path / "Phim [VD0024] - AI dich - cham diem.txt").read_text(encoding="utf-8")
    assert "SAI CẶP NGƯỜI NÓI → NGƯỜI NGHE: 4" in out and "Tên chữ Hán ở cột NGUOI_NOI của bản AI: 1" in out
    assert cham_diem.cham(cham_diem.doc_bang(ai), cham_diem.doc_bang(da), {2, 3})["sai_cap"] == 2
