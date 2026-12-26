"""Kiểm thử chống nhầm người nói — đợt 2 (25/12): chia đoạn theo khoảng lặng, lượt riêng chốt ai nói với ai rồi
mới dịch (AI giả, không cần key thật).

C01: chia đoạn cắt ở chỗ im lặng lâu nhất.
C02–C07: bộ máy dịch: lượt chốt người nói theo đoạn có chồng 20 câu, lưu từng đoạn, dịch theo đúng đoạn, giữ người nói
đã chốt, đánh dấu nghi, AI nghĩ kỹ hơn ở lượt chốt, video dịch dở theo cách cũ chạy nốt cách cũ, hồ sơ gửi gọn.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_gia import AIGia
from test_gd25_dich_ai import VI_AI, _cfg

TEN = "Tập 01 – Phim thử.mp4"
FILE_AI = "Tập 01 – Phim thử [VD0001] - AI dich.xlsx"
BANG_AI = {"boi_canh": "cổ trang", "the_loai": ["ngôn tình"], "thoi_dai": "cổ đại",
           "nhan_vat": [{"ten_trung": "林婉", "ten_han_viet": "Lâm Uyển", "gioi_tinh": "nữ", "than_phan": "tiểu thư"},
                        {"ten_trung": "陈风", "ten_han_viet": "Trần Phong", "gioi_tinh": "nam", "than_phan": "thị vệ"},
                        {"ten_trung": "赵三", "ten_han_viet": "Triệu Tam", "gioi_tinh": "nam", "than_phan": "quản gia"}],
           "xung_ho": [{"nguoi_noi": "Trần Phong", "nguoi_nghe": "Lâm Uyển", "tu_xung": "ta", "goi_doi_phuong": "nàng"},
                       {"nguoi_noi": "Triệu Tam", "nguoi_nghe": "Lâm Uyển", "tu_xung": "lão nô",
                        "goi_doi_phuong": "tiểu thư"}],
           "thuat_ngu": []}
PHONG_UYEN = {"nguoi_noi": "Trần Phong", "nguoi_nghe": "Lâm Uyển"}


def cau_dai(n: int = 150, lang: tuple = (50, 110)) -> list[dict]:
    """n câu, mỗi câu 1,5 giây, cách nhau 0,3 giây; trước các câu ở vị trí `lang` im lặng 8 giây (đổi cảnh)."""
    out, t = [], 0.0
    for k in range(n):
        t += 8.0 if k in lang else 0.3
        out.append({"id": k + 1, "start": round(t, 2), "end": round(t + 1.5, 2), "zh": f"第{k + 1}句话。"})
        t += 1.5
    return out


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
    import openpyxl
    ws = openpyxl.load_workbook(p)["DICH"]
    return {int(r[0]): (str(r[2] or ""), str(r[4] or ""), str(r[5] or "")) for r in ws.iter_rows(min_row=2, values_only=True)}


def _cfg_dai(tmp_path, ai, them: dict | None = None, n: int = 150):
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "khong", **(them or {})})
    (tm / "cau.json").write_text(json.dumps(cau_dai(n), ensure_ascii=False), encoding="utf-8")
    return cfg, tm


def test_C01_chia_doan_cat_o_cho_im_lang_lau_nhat():
    from vietdub.core.canh import chia_doan
    assert chia_doan(cau_dai()) == [(0, 50), (50, 110), (110, 150)]
    assert chia_doan(cau_dai(30)) == [(0, 30)]
    d = chia_doan(cau_dai(1000, ()))                     # không có chỗ lặng dài: đoạn 40–80 câu, gần 60
    assert all(40 <= b - a <= 80 for a, b in d) and d[0] == (0, 60) and d[-1][1] == 1000
    assert chia_doan(cau_dai(90, ())) == [(0, 50), (50, 90)], "phần còn lại không dưới 40 câu"


def test_C02_chot_nguoi_noi_theo_doan_co_chong_roi_dich_theo_doan(tmp_path, ai):
    cfg, tm = _cfg_dai(tmp_path, ai)
    kq = _chay(cfg, tm)
    noi = [x["ids"] for x in ai.lan("nguoi_noi")]
    assert noi == [list(range(1, 51)), list(range(31, 111)), list(range(91, 151))], "đoạn sau hỏi lại 20 câu cuối đoạn trước"
    assert "NGỮ CẢNH TRƯỚC" in ai.lan("nguoi_noi")[1]["nguoi"] and "30. [" in ai.lan("nguoi_noi")[1]["nguoi"]
    assert [x["ids"] for x in ai.lan("dich")] == [list(range(1, 51)), list(range(51, 111)), list(range(111, 151))]
    assert kq["da_dich"] == 150
    assert json.loads((tm / "dich_ai" / "cach_chia.json").read_text(encoding="utf-8"))["cach"] == "doan"
    assert len(json.loads((tm / "dich_ai" / "nguoi_noi.json").read_text(encoding="utf-8"))) == 150
    # chạy lại: không hỏi lại người nói, không dịch lại
    (cfg["da_dich_dir"] / FILE_AI).unlink()
    _chay(cfg, tm)
    assert len(ai.lan("nguoi_noi")) == 3 and len(ai.lan("dich")) == 3
    # tắt ngang giữa lượt chốt: đoạn đã xong không hỏi lại
    cfg2, tm2 = _cfg_dai(tmp_path / "hai", ai)
    d = tm2 / "dich_ai"
    d.mkdir(parents=True, exist_ok=True)
    (d / "cach_chia.json").write_text('{"cach": "doan"}', encoding="utf-8")
    (d / "nguoi_noi_000.json").write_text(json.dumps({"ids": list(range(1, 51)), "ket_qua": {
        str(i): {**PHONG_UYEN, "chac": "cao"} for i in range(1, 51)}}, ensure_ascii=False), encoding="utf-8")
    truoc = len(ai.lan("nguoi_noi"))
    _chay(cfg2, tm2)
    assert [x["ids"][0] for x in ai.lan("nguoi_noi")[truoc:]] == [31, 91]
    assert _excel(cfg2["da_dich_dir"] / FILE_AI)[10][1] == "Trần Phong → Lâm Uyển"


def test_C03_hai_lan_khac_nhau_hoac_khong_chac_thi_ghi_nghi(tmp_path, ai):
    cfg, tm = _cfg_dai(tmp_path, ai)
    ai.ghi_de["nguoi_noi"][40] = [{**PHONG_UYEN}, {"nguoi_noi": "Triệu Tam", "nguoi_nghe": "Lâm Uyển"}]
    ai.ghi_de["nguoi_noi"][41] = [{**PHONG_UYEN}, {**PHONG_UYEN}]
    ai.ghi_de["nguoi_noi"][60] = {**PHONG_UYEN, "chac": "thấp"}
    ai.ghi_de["nguoi_noi"][70] = {"nguoi_noi": "王五", "nguoi_nghe": "林婉"}
    _chay(cfg, tm)
    x = _excel(cfg["da_dich_dir"] / FILE_AI)
    assert x[40][2] == "Nghi người nói: hai lần xác định người nói khác nhau"
    assert x[41][2] == "" and x[41][1] == "Trần Phong → Lâm Uyển"
    assert x[60][2] == "Nghi người nói: AI không chắc người nói"
    assert x[70][1] == "Đại thần → Hoàng đế", "tên lạ không chốt: lượt dịch tự xác định như cũ"
    nk = (tm / "dich_ai" / "nhat_ky.txt").read_text(encoding="utf-8")
    assert "Xác định người nói: 150 câu, 3 câu còn nghi" in nk


def test_C04_luot_dich_giu_nguoi_noi_da_chot(tmp_path, ai):
    cfg, tm = _cfg_dai(tmp_path, ai)
    ai.ghi_de["nguoi_noi"][5] = {**PHONG_UYEN}
    ai.ghi_de["nguoi_noi"][6] = {**PHONG_UYEN}
    ai.ghi_de["dich"][5] = {"nguoi_noi": "Triệu Tam", "nguoi_nghe": "Lâm Uyển"}
    _chay(cfg, tm)
    lo = ai.lan("dich")[0]
    can = {x["id"]: x for x in json.loads(lo["nguoi"].split("CẦN DỊCH:", 1)[1])}
    assert (can[5]["nguoi_noi"], can[5]["nguoi_nghe"]) == ("Trần Phong", "Lâm Uyển")
    assert "DÙNG ĐÚNG như vậy" in lo["he_thong"]
    x = _excel(cfg["da_dich_dir"] / FILE_AI)
    assert x[5][1] == "Trần Phong → Lâm Uyển" and x[5][2] == "Nghi người nói: AI dịch cho là Triệu Tam nói"
    assert x[6][1] == "Trần Phong → Lâm Uyển" and x[6][2] == ""


def test_C05_luot_chot_cho_ai_nghi_ky_hon(tmp_path, ai):
    cfg, tm = _cfg_dai(tmp_path, ai, n=30)
    _chay(cfg, tm)
    assert ai.lan("nguoi_noi")[0]["body"]["output_config"]["effort"] == "medium"
    assert ai.lan("dich")[0]["body"]["output_config"]["effort"] == "low"
    from vietdub.core.dich_ai import MAU_AI
    assert MAU_AI["claude_haiku"]["them"]["output_config"]["effort"] == "low", "không được sửa nhầm mẫu dùng chung"


def test_C06_video_dich_do_theo_cach_cu_chay_not_cach_cu(tmp_path, ai):
    cfg, tm = _cfg_dai(tmp_path, ai)
    d = tm / "dich_ai"
    d.mkdir(parents=True, exist_ok=True)
    (d / "lo_000.json").write_text(json.dumps({"ids": list(range(1, 61)), "ai": "claude_haiku", "ket_qua": {
        str(i): {"vi": f"Câu cũ {i}.", "nguoi_noi": "Trần Phong", "nguoi_nghe": "Lâm Uyển"} for i in range(1, 61)}},
        ensure_ascii=False), encoding="utf-8")
    (d / "ho_so.json").write_text(json.dumps(BANG_AI, ensure_ascii=False), encoding="utf-8")
    kq = _chay(cfg, tm)
    assert not ai.lan("nguoi_noi") and [x["ids"] for x in ai.lan("dich")] == [list(range(61, 121)), list(range(121, 151))]
    assert kq["da_dich"] == 150 and not (d / "cach_chia.json").exists()


def test_C07_ho_so_gui_kem_chi_cap_xung_ho_trong_lo(tmp_path, ai):
    cfg, tm = _cfg_dai(tmp_path, ai, n=30)
    for i in range(1, 31):
        ai.ghi_de["nguoi_noi"][i] = {**PHONG_UYEN}
    _chay(cfg, tm)
    he = ai.lan("dich")[0]["he_thong"]
    assert "Trần Phong" in he and '"tu_xung": "lão nô"' not in he, "cặp Triệu Tam không có mặt trong lô: không gửi"
    tat = AIGia(VI_AI)
    try:
        tat.ho_so = json.loads(json.dumps(BANG_AI))
        cfg2, tm2 = _cfg_dai(tmp_path / "tat", tat, {"chot_nguoi_noi": False}, n=30)
        _chay(cfg2, tm2)
        assert not tat.lan("nguoi_noi") and '"tu_xung": "lão nô"' in tat.lan("dich")[0]["he_thong"]
    finally:
        tat.dong()
