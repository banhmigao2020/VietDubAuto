"""Kiểm thử chống nhầm người nói — đợt 3 (25/12): AI sửa câu lỗi (tầng 2) xem lại cả cảnh quanh câu nghi người nói,
có trần số câu; fen chọn người nói cho đoạn "Cần xem" rồi AI chỉ dịch lại đúng đoạn đó.

D01–D06: bộ máy dịch với AI giả. D07: trang video (cần Flask + ffmpeg).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_gia import AIGia

from test_gd25_dich_ai import VI_AI, _cfg, can_ffmpeg
from test_gd29b_chot_nguoi_noi import BANG_AI, PHONG_UYEN, cau_dai

TEN = "Tập 01 – Phim thử.mp4"
FILE_AI = "Tập 01 – Phim thử [VD0001] - AI dich.xlsx"
UYEN_PHONG = {"nguoi_noi": "Lâm Uyển", "nguoi_nghe": "Trần Phong"}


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


def _mt(tmp_path, ai, them: dict | None = None, n: int = 150):
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "claude_sonnet", **(them or {})})
    (tm / "cau.json").write_text(json.dumps(cau_dai(n), ensure_ascii=False), encoding="utf-8")
    return cfg, tm


def test_D01_cau_nghi_duoc_xem_lai_ca_canh_roi_bo_dau_nghi(tmp_path, ai):
    cfg, tm = _mt(tmp_path, ai)
    ai.ghi_de["nguoi_noi"][20] = {**PHONG_UYEN, "chac": "thấp"}
    ai.ghi_de["nguoi_noi"][25] = {**PHONG_UYEN, "chac": "thấp"}
    ai.ghi_de["nguoi_noi"][100] = {**PHONG_UYEN, "chac": "thấp"}
    kq = _chay(cfg, tm)
    xl = ai.lan("xem_lai")
    assert [x["ids"] for x in xl] == [[20, 25], [100]], "câu gần nhau gửi chung một cảnh"
    assert xl[0]["model"] == "claude-sonnet-5-5" and "CẢNH:" in xl[0]["nguoi"]
    assert "12. [" in xl[0]["nguoi"] and "33. [" in xl[0]["nguoi"] and "34. [" not in xl[0]["nguoi"], "±8 câu quanh câu nghi"
    assert kq["da_xem_lai"] == 3 and kq["can_xem"] == 0
    x = _excel(cfg["da_dich_dir"] / FILE_AI)
    assert x[20][2] == "" and x[20][1] == "Trần Phong → Lâm Uyển"
    (cfg["da_dich_dir"] / FILE_AI).unlink()
    _chay(cfg, tm)
    assert len(ai.lan("xem_lai")) == 2, "đã xem lại thì chạy lại không gửi nữa"


def test_D02_xem_lai_doi_nguoi_noi_va_loi(tmp_path, ai):
    cfg, tm = _mt(tmp_path, ai)
    ai.ghi_de["nguoi_noi"][20] = {**PHONG_UYEN, "chac": "thấp"}
    ai.ghi_de["xem_lai"][20] = {"nguoi_noi": "林婉", "nguoi_nghe": "陈风", "vi": "Huynh đi trước đi.", "goi": "huynh"}
    _chay(cfg, tm)
    x = _excel(cfg["da_dich_dir"] / FILE_AI)
    assert x[20] == ("Huynh đi trước đi.", "Lâm Uyển → Trần Phong", "")
    from vietdub.core.dich_ai import nap_ket_qua_ai
    assert nap_ket_qua_ai(tm / "dich_ai")[20]["nguoi_noi"] == "Lâm Uyển", "trang video đọc lại cũng thấy bản đã xem lại"


def test_D03_xem_lai_van_sai_thi_can_xem(tmp_path, ai):
    cfg, tm = _mt(tmp_path, ai)
    ai.ghi_de["nguoi_noi"][20] = {**PHONG_UYEN, "chac": "thấp"}
    ai.ghi_de["xem_lai"][20] = {**PHONG_UYEN, "vi": "Huynh đi trước đi.", "goi": "huynh"}   # gọi nữ là huynh
    kq = _chay(cfg, tm)
    x = _excel(cfg["da_dich_dir"] / FILE_AI)
    assert x[20][2] == "Cần xem: nghi người nói (AI không chắc người nói), xem lại vẫn chưa ổn" and kq["can_xem"] == 1
    assert x[20][0] == VI_AI.get(20, "Câu số 20 đã dịch xong"), "giữ bản cũ"


def test_D04_qua_tran_thi_can_xem(tmp_path, ai):
    cfg, tm = _mt(tmp_path, ai, {"tran_xem_lai": 1})
    ai.ghi_de["nguoi_noi"][20] = {**PHONG_UYEN, "chac": "thấp"}
    ai.ghi_de["nguoi_noi"][100] = {**PHONG_UYEN, "chac": "thấp"}
    kq = _chay(cfg, tm)
    assert [x["ids"] for x in ai.lan("xem_lai")] == [[20]]
    x = _excel(cfg["da_dich_dir"] / FILE_AI)
    assert x[100][2].startswith("Cần xem: nghi người nói") and "quá 1 câu" in x[100][2] and kq["can_xem"] == 1


def test_D05_khong_co_ai_sua_cau_loi_thi_khong_xem_lai(tmp_path, ai):
    cfg, tm = _mt(tmp_path, ai, {"tang_2": "khong"})
    ai.ghi_de["nguoi_noi"][20] = {**PHONG_UYEN, "chac": "thấp"}
    kq = _chay(cfg, tm)
    assert not ai.lan("xem_lai") and kq["can_xem"] == 0
    assert _excel(cfg["da_dich_dir"] / FILE_AI)[20][2] == "Nghi người nói: AI không chắc người nói"


def test_D06_fen_chon_nguoi_noi_ai_chi_dich_lai_doan_do(tmp_path, ai):
    from vietdub.core.dich_ai import cau_can_dich_lai, ghi_nguoi_noi_fen_chon, nap_ket_qua_ai
    from vietdub.core import bang_nhan_vat as bnv
    cfg, tm = _mt(tmp_path, ai, {"tang_2": "khong"})
    ai.ghi_de["nguoi_noi"][20] = {**PHONG_UYEN, "chac": "thấp"}
    _chay(cfg, tm)
    n_dich = len(ai.lan("dich"))
    assert ghi_nguoi_noi_fen_chon(tm, {20: UYEN_PHONG, 21: {"nguoi_noi": ""}}) == 1, "bỏ qua câu không chọn người nói"
    assert cau_can_dich_lai(tm, bnv.doc(cfg, "phim_thu")) == [20]
    (tm / "dich_ai" / "dich_lai_bang").write_text("1", encoding="utf-8")       # như bộ điều phối làm
    kq = _chay(cfg, tm)
    moi = ai.lan("dich")[n_dich:]
    assert [x["ids"] for x in moi] == [[20]] and kq["so_cau_dich_lai"] == 1
    can = json.loads(moi[0]["nguoi"].split("CẦN DỊCH:", 1)[1])[0]
    assert (can["nguoi_noi"], can["nguoi_nghe"]) == ("Lâm Uyển", "Trần Phong")
    x = nap_ket_qua_ai(tm / "dich_ai")[20]
    assert (x["nguoi_noi"], x["nguoi_nghe"], x.get("nghi_noi")) == ("Lâm Uyển", "Trần Phong", "")
    assert not (tm / "dich_ai" / "dich_lai_doan.json").exists()
    assert json.loads((tm / "dich_ai" / "nguoi_noi.json").read_text(encoding="utf-8"))["20"]["fen"] is True
    assert _excel(cfg["da_dich_dir"] / FILE_AI)[20][1] == "Lâm Uyển → Trần Phong"


@can_ffmpeg
def test_D07_trang_video_can_xem_theo_doan_va_dich_lai(tao_mt, ai):
    from test_gd25_dich_ai import _mo_app, _post
    from test_gd3a_sua_ban_dich import _get
    ai.ghi_de["nguoi_noi"][2] = {"nguoi_noi": "Đại thần", "nguoi_nghe": "Hoàng đế", "chac": "thấp"}
    mt, ten, _ = _mo_app(tao_mt, ai, {"che_do": "tu_dong", "tang_2": "khong"}, cho_tt=None)
    v = mt.cho_tt(ten, "xong", 240)
    ma, noi, _ = _get(mt, f"/api/video/{v['id']}/doan_can_xem")
    j = json.loads(noi)
    assert ma == 200 and j["ok"] and len(j["doan"]) == 1, j
    hang = {c["id"]: c for c in j["doan"][0]["cau"]}
    assert hang[2]["nghi"] and hang[2]["ly_do"] == "AI không chắc người nói" and not hang[1]["nghi"]
    assert "Cần xem người nói theo đoạn" in _get(mt, f"/video/{v['id']}")[1].decode("utf-8")
    n = len(ai.lan("dich"))
    ma, kq = _post(mt, f"/api/video/{v['id']}/dich_lai_doan", {"chon": {"2": {"nguoi_noi": "Hoàng đế",
                                                                                "nguoi_nghe": "Đại thần"}}})
    assert ma == 200 and kq["ok"] and kq["so_cau"] == 1, kq
    mt.cho(lambda: len(ai.lan("dich")) > n, 120, "AI chưa dịch lại")
    mt.cho_tt(ten, "xong", 240)
    assert [x["ids"] for x in ai.lan("dich")[n:]] == [[2]]
    j = json.loads(_get(mt, f"/api/video/{v['id']}/doan_can_xem")[1])
    assert not j["doan"], j
