"""Kiểm thử phần 2.7 — bảng nhân vật theo bộ phim, soát giới tính / xưng hô, duyệt bảng, dịch lại theo bảng mới.

B01–B03: tên phim từ tên file, soát xưng hô (chạy thẳng, không cần AI).
B04–B10: bộ máy dịch với AI giả.
B11–B12: ứng dụng chạy thật: tập đầu chờ fen duyệt bảng, trang Bảng nhân vật (cần Flask + ffmpeg).
B13–B19: bảng trống khi dùng Claude Haiku: Claude nghĩ ít, câu trả lời bị cắt thì chia nhỏ, trả về hỏng thì nhờ AI
dự phòng, không lập được bảng thì báo rõ (B19: nút "Lập lại bảng" trên trang, cần Flask + ffmpeg).
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from ai_gia import AIGia
from test_gd25_dich_ai import CAU, VI_AI, _cfg, _doc_excel

TEN = "Tập 01 – Phim thử.mp4"
FILE_AI = "Tập 01 – Phim thử [VD0001] - AI dich.xlsx"
BANG_AI = {"boi_canh": "cổ trang", "the_loai": ["ngôn tình"], "thoi_dai": "cổ đại",
           "nhan_vat": [{"ten_trung": "林婉", "ten_han_viet": "Lâm Uyển", "gioi_tinh": "nữ", "than_phan": "tiểu thư"},
                        {"ten_trung": "陈风", "ten_han_viet": "Trần Phong", "gioi_tinh": "nam", "than_phan": "thị vệ"}],
           "xung_ho": [{"nguoi_noi": "Trần Phong", "nguoi_nghe": "Lâm Uyển", "tu_xung": "ta", "goi_doi_phuong": "nàng"}],
           "thuat_ngu": []}
PHONG_UYEN = {"nguoi_noi": "Trần Phong", "nguoi_nghe": "Lâm Uyển"}


@pytest.fixture
def ai():
    a = AIGia(VI_AI, cham_giay=1.0)
    a.ho_so = json.loads(json.dumps(BANG_AI))
    yield a
    a.dong()


def _chay(cfg, tm, ten=TEN, ma="VD0001", cho_duyet=False):
    from vietdub.core.dich_ai import DichAI
    return DichAI(cfg, tm, ten, ma, cho_duyet=cho_duyet).chay()


def _ghi_chu_excel(p: Path) -> dict[int, str]:
    import openpyxl
    ws = openpyxl.load_workbook(p)["DICH"]
    return {int(r[0]): str(r[5] or "") for r in ws.iter_rows(min_row=2, values_only=True)}


def test_B01_ten_phim_tu_ten_file():
    from vietdub.core.bang_nhan_vat import khoa_phim, ten_phim
    for ten, phim in (("Tập 01 – Phim thử.mp4", "Phim thử"), ("Thần Y - Tập 3.mp4", "Thần Y"),
                      ("Thần Y EP03.mkv", "Thần Y"), ("Thần Y 12.mp4", "Thần Y"), ("Thần Y [VD0003] - Tập 4.mkv", "Thần Y"),
                      ("神医 第3集.mp4", "神医"), ("Bích Lạc_tap_05.mp4", "Bích Lạc"), ("Hoa Rơi.mp4", "Hoa Rơi")):
        assert ten_phim(ten) == phim, ten
    assert khoa_phim("Thần Y") == "than_y" and khoa_phim(ten_phim("Thần Y EP03.mp4")) == khoa_phim("thần y")


def test_B02_soat_gioi_tinh_va_cap_xung_ho():
    from vietdub.core.bang_nhan_vat import kiem_xung_ho, tu_goi_trong_cau
    bang = json.loads(json.dumps(BANG_AI))
    assert tu_goi_trong_cau("Anh, mau đi đi.") == "anh" and tu_goi_trong_cau("Mau đi đi, cô nương!") == "cô nương"
    assert tu_goi_trong_cau("Được rồi, anh ấy đi rồi") == "", "'anh ấy' là ngôi thứ ba, không phải gọi người nghe"
    loi = kiem_xung_ho(bang, {
        1: {**PHONG_UYEN, "vi": "Anh mau đi đi.", "goi": "anh"},                 # nữ mà gọi 'anh'
        2: {**PHONG_UYEN, "vi": "Nàng mau đi đi.", "goi": "nàng"},               # đúng
        3: {**PHONG_UYEN, "vi": "Cô nương, mau đi đi."},                          # khác bảng ('nàng'), không sai giới
        4: {"nguoi_noi": "Lâm Uyển", "nguoi_nghe": "Trần Phong", "vi": "Thần thiếp biết rồi.", "xung": "thần thiếp"},
        5: {"nguoi_noi": "Trần Phong", "nguoi_nghe": "Lâm Uyển", "vi": "Thần thiếp xin cáo lui.", "xung": "thần thiếp"},
    })
    assert set(loi) == {1, 3, 5}, loi
    assert "Lâm Uyển là nữ" in loi[1] and "'nàng'" in loi[3] and "Trần Phong là nam" in loi[5]


def test_B03_cap_chua_ghi_ma_doi_cach_goi_qua_lai():
    from vietdub.core.bang_nhan_vat import kiem_xung_ho
    bang = {"nhan_vat": [], "xung_ho": []}
    a = {"nguoi_noi": "Tiểu Lục", "nguoi_nghe": "Lão Tam"}
    dong = {1: {**a, "vi": "Huynh, đi thôi."}, 2: {**a, "vi": "Huynh, ăn cơm."}, 3: {**a, "vi": "Huynh, nghỉ đi."},
            4: {**a, "vi": "Đệ, nghỉ đi."}}
    assert set(kiem_xung_ho(bang, dong)) == {4}


def test_B04_cau_sai_gioi_tinh_duoc_sua(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai)
    ai.ghi_de["dich"][2] = {**PHONG_UYEN, "vi": "Anh mau lui ra trước đi.", "goi": "anh"}
    ai.ghi_de["sua"][2] = {**PHONG_UYEN, "vi": "Nàng mau lui ra trước đi.", "goi": "nàng"}
    kq = _chay(cfg, tm)
    sua = ai.lan("sua")
    assert [x["ids"] for x in sua] == [[2]] and kq["da_sua"] == 1 and kq["can_xem"] == 0, kq
    assert _doc_excel(cfg["da_dich_dir"] / FILE_AI)[2] == "Nàng mau lui ra trước đi."
    assert "Soát xưng hô theo bảng nhân vật: 1 câu nghi sai" in (tm / "dich_ai" / "nhat_ky.txt").read_text(encoding="utf-8")


def test_B05_sua_van_sai_thi_danh_dau_can_xem(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai)
    ai.ghi_de["dich"][2] = {**PHONG_UYEN, "vi": "Anh mau lui ra trước đi.", "goi": "anh"}
    ai.ghi_de["sua"][2] = {**PHONG_UYEN, "vi": "Anh lui ra trước đi.", "goi": "anh"}
    kq = _chay(cfg, tm)
    assert kq["can_xem"] == 1 and kq["ten_phim"] == "Phim thử" and kq["khoa"] == "phim_thu", kq
    f = cfg["da_dich_dir"] / FILE_AI
    assert _doc_excel(f)[2] == "Anh mau lui ra trước đi.", "bản sửa vẫn sai thì giữ bản dịch tầng 1"
    gc = _ghi_chu_excel(f)
    assert gc[2].startswith("Cần xem: sai xưng hô") and "Lâm Uyển là nữ" in gc[2] and gc[1] == ""
    assert json.loads((tm / "dich_ai" / "can_xem.json").read_text(encoding="utf-8")).keys() == {"2"}


def test_B06_thu_cong_tap_dau_cho_duyet_bang_roi_dich_tiep(tmp_path, ai):
    from vietdub.core import bang_nhan_vat as bnv
    cfg, tm = _cfg(tmp_path / "goc", ai)
    kq = _chay(cfg, tm, cho_duyet=True)
    assert kq.get("cho_duyet_bang") and kq["ten_phim"] == "Phim thử" and kq["khoa"] == "phim_thu", kq
    assert [x["loai"] for x in ai.lan()] == ["ho_so"]
    assert (tm / "dich_ai" / "cho_duyet_bang").read_text(encoding="utf-8") == "phim_thu"
    assert not (cfg["da_dich_dir"] / FILE_AI).exists()
    bang = bnv.doc(cfg, "phim_thu")
    assert bang["trang_thai"] == "cho_duyet" and bang["da_doc"] == ["VD0001"] and len(bang["nhan_vat"]) == 2
    # chạy lại khi chưa duyệt: vẫn chờ, không gọi AI lập bảng lần nữa
    assert _chay(cfg, tm, cho_duyet=True).get("cho_duyet_bang") and len(ai.lan()) == 1
    # fen sửa + duyệt
    bang["nhan_vat"][1]["ten_han_viet"] = "Trần Phong Vân"
    bang["trang_thai"] = "da_duyet"
    bnv.ghi(cfg, bang)
    kq = _chay(cfg, tm, cho_duyet=True)
    assert kq["da_dich"] == 4 and [x["loai"] for x in ai.lan()] == ["ho_so", "dich"]
    assert not (tm / "dich_ai" / "cho_duyet_bang").exists()
    dung = json.loads((tm / "dich_ai" / "bang_da_dung.json").read_text(encoding="utf-8"))
    assert dung["nhan_vat"][1]["ten_han_viet"] == "Trần Phong Vân", "AI dịch theo bảng fen đã sửa"


def test_B07_tap_sau_dung_lai_bang_chi_bo_sung_nhan_vat_moi(tmp_path, ai):
    from vietdub.core import bang_nhan_vat as bnv
    cfg, tm = _cfg(tmp_path / "goc", ai)
    _chay(cfg, tm)
    bang = bnv.doc(cfg, "phim_thu")
    bang["trang_thai"] = "da_duyet"
    bnv.ghi(cfg, bang)
    tm2 = cfg["work_dir"] / "phim_2"
    tm2.mkdir()
    (tm2 / "cau.json").write_text(json.dumps(CAU, ensure_ascii=False), encoding="utf-8")
    ai.bo_sung = {"nhan_vat": [{"ten_trung": "林婉", "ten_han_viet": "Lâm Uyển", "gioi_tinh": "nam"},   # đã có: bỏ qua
                               {"ten_trung": "苏娘", "ten_han_viet": "Tô Nương", "gioi_tinh": "nữ"}],
                  "xung_ho": [], "thuat_ngu": []}
    kq = _chay(cfg, tm2, "Phim thử - Tập 2.mp4", "VD0002", cho_duyet=True)        # bảng đã duyệt: không chờ
    assert kq["da_dich"] == 4 and [x["loai"] for x in ai.lan()] == ["ho_so", "dich", "bo_sung", "dich"]
    bang = bnv.doc(cfg, "phim_thu")
    assert [x["ten_han_viet"] for x in bang["nhan_vat"]] == ["Lâm Uyển", "Trần Phong", "Tô Nương"]
    assert bang["nhan_vat"][0]["gioi_tinh"] == "nữ", "mục đã có (fen có thể đã sửa) không bao giờ bị AI đè"
    assert bang["nhan_vat"][2].get("moi") and bang["da_doc"] == ["VD0001", "VD0002"] and bang["phien_ban"] == 2


def test_B08_phim_dai_doc_het_loi_thoai_theo_tung_phan(tmp_path, ai):
    cau = [{"id": i, "start": 2.0 * i, "end": 2.0 * i + 1.8, "zh": "此事关系重大，不可声张。"} for i in range(1, 46)]
    cfg, tm = _cfg(tmp_path / "goc", ai, {"so_chu_moi_phan_bang": 500})
    (tm / "cau.json").write_text(json.dumps(cau, ensure_ascii=False), encoding="utf-8")
    _chay(cfg, tm)
    assert [x["loai"] for x in ai.lan()][:3] == ["ho_so", "bo_sung", "dich"], "540 chữ -> 2 phần, đọc cả 2"


def test_B09_dich_lai_theo_bang_moi_chi_cau_bi_anh_huong(tmp_path, ai):
    from vietdub.core import bang_nhan_vat as bnv
    from vietdub.core.dich_ai import cau_can_dich_lai
    ai.ho_so["nhan_vat"][0]["gioi_tinh"] = "nam"                      # AI đoán sai: Lâm Uyển là nam
    ai.ho_so["xung_ho"][0]["goi_doi_phuong"] = "huynh"
    ai.ghi_de["dich"][1] = [{**PHONG_UYEN, "vi": "Huynh, ta có chuyện gấp.", "goi": "huynh"},
                            {**PHONG_UYEN, "vi": "Nàng, ta có chuyện gấp.", "goi": "nàng"}]
    cfg, tm = _cfg(tmp_path / "goc", ai)
    kq = _chay(cfg, tm)
    assert kq["can_xem"] == 0 and not ai.lan("sua")
    f = cfg["da_dich_dir"] / FILE_AI
    assert _doc_excel(f)[1] == "Huynh, ta có chuyện gấp."
    bang = bnv.doc(cfg, "phim_thu")
    assert cau_can_dich_lai(tm, bang) == []
    bang["nhan_vat"][0]["gioi_tinh"] = "nữ"                            # fen sửa bảng
    bang["xung_ho"][0]["goi_doi_phuong"] = "nàng"
    bnv.ghi(cfg, bang)
    assert cau_can_dich_lai(tm, bang) == [1]
    f.unlink()
    (tm / "dich_ai" / "dich_lai_bang").write_text("1", encoding="utf-8")
    kq = _chay(cfg, tm)
    assert kq["dich_lai_bang"] and kq["so_cau_dich_lai"] == 1, kq
    assert [x["ids"] for x in ai.lan("dich")] == [[1, 2, 3, 4], [1]], "chỉ gửi lại đúng câu bị ảnh hưởng"
    vi = _doc_excel(f)
    assert vi[1] == "Nàng, ta có chuyện gấp." and vi[2] == VI_AI[2] and vi[4] == VI_AI[4]
    assert not (tm / "dich_ai" / "dich_lai_bang").exists() and cau_can_dich_lai(tm, bang) == []
    # chạy lại thường (vd lồng tiếng lại): giữ câu đã dịch lại, không gọi AI
    n = len(ai.lan())
    f.unlink()
    assert _chay(cfg, tm)["da_dich"] == 4 and len(ai.lan()) == n and _doc_excel(f)[1] == "Nàng, ta có chuyện gấp."


def test_B10_video_dich_do_tu_ban_truoc_dung_ho_so_cu(tmp_path, ai):
    from vietdub.core import bang_nhan_vat as bnv
    cfg, tm = _cfg(tmp_path / "goc", ai)
    (tm / "dich_ai").mkdir()
    (tm / "dich_ai" / "ho_so.json").write_text(json.dumps(BANG_AI, ensure_ascii=False), encoding="utf-8")
    _chay(cfg, tm)
    assert [x["loai"] for x in ai.lan()] == ["dich"], "hồ sơ đã trả tiền ở bản trước: không lập lại"
    assert len(bnv.doc(cfg, "phim_thu")["nhan_vat"]) == 2


# ======================= ứng dụng chạy thật =======================
can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


@can_ffmpeg
def test_B11_thu_cong_duyet_bang_tren_trang_roi_tu_dich_tiep(tao_mt, ai):
    import urllib.error
    import urllib.request
    from test_gd25_dich_ai import _mo_app, _post
    from test_gd3a_sua_ban_dich import _get
    mt, ten, v = _mo_app(tao_mt, ai, {"duyet_bang_truoc": True})
    assert mt.bam(ten, "dich_ai", "cho_ban_dich")[0] == 200
    v = mt.cho(lambda: (lambda x: x if x and x["trang_thai"] == "cho_ban_dich" and "Bảng nhân vật" in x["ghi_chu"]
                        else None)(mt.v(ten)), 60, "chưa dừng chờ duyệt bảng")
    assert [x["loai"] for x in ai.lan()] == ["ho_so"]
    ds = json.loads(_get(mt, "/api/bang_nhan_vat")[1])["phim"]
    assert [(p["khoa"], p["trang_thai"], p["so_cho_duyet"]) for p in ds] == [("phim_thu", "cho_duyet", 1)]
    assert "Bảng nhân vật" in _get(mt, "/bang_nhan_vat")[1].decode("utf-8")
    assert "/bang_nhan_vat" in _get(mt, "/")[1].decode("utf-8")
    b = json.loads(_get(mt, "/api/bang_nhan_vat/phim_thu")[1])["bang"]
    # trang lạ (không phải application/json) không sửa được bảng
    req = urllib.request.Request(mt._url("/api/bang_nhan_vat/phim_thu"), method="POST",
                                 headers={"Content-Type": "text/plain"}, data=b"{}")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 400
    ma, kq = _post(mt, "/api/bang_nhan_vat/phim_thu", {"hanh_dong": "luu", "bang": b, "phien_ban": 99})
    assert ma == 409, kq
    b["nhan_vat"][1]["ten_han_viet"] = "Trần Phong Vân"
    ma, kq = _post(mt, "/api/bang_nhan_vat/phim_thu", {"hanh_dong": "duyet", "bang": b, "phien_ban": b["phien_ban"]})
    assert ma == 200 and kq["ok"] and kq["trang_thai"] == "da_duyet" and kq["chay"] == [ten], kq
    mt.cho_tt(ten, "xong", 240)
    assert [x["loai"] for x in ai.lan()] == ["ho_so", "dich"]
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert VI_AI[2] in srt


@can_ffmpeg
def test_B12_tu_dong_tron_goi_sua_bang_sau_roi_dich_lai(tao_mt, ai):
    from test_gd25_dich_ai import _mo_app, _post
    from test_gd3a_sua_ban_dich import _get
    ai.ho_so["nhan_vat"][0]["gioi_tinh"] = "nam"
    ai.ho_so["xung_ho"][0]["goi_doi_phuong"] = "huynh"
    ai.ghi_de["dich"][1] = [{**PHONG_UYEN, "vi": "Huynh, ta có chuyện gấp.", "goi": "huynh"},
                            {**PHONG_UYEN, "vi": "Nàng, ta có chuyện gấp.", "goi": "nàng"}]
    mt, ten, _ = _mo_app(tao_mt, ai, {"che_do": "tu_dong", "duyet_bang_truoc": True}, cho_tt=None)
    mt.cho_tt(ten, "xong", 240)                                   # bật trọn gói: không chờ duyệt bảng
    srt = mt.ra / "Tập 01 – Phim thử.vi.srt"
    assert "Huynh, ta có chuyện gấp." in srt.read_text(encoding="utf-8")
    b = json.loads(_get(mt, "/api/bang_nhan_vat/phim_thu")[1])["bang"]
    b["nhan_vat"][0]["gioi_tinh"] = "nữ"
    b["xung_ho"][0]["goi_doi_phuong"] = "nàng"
    ma, kq = _post(mt, "/api/bang_nhan_vat/phim_thu", {"hanh_dong": "luu", "bang": b, "phien_ban": b["phien_ban"]})
    assert ma == 200, kq
    d = json.loads(_get(mt, "/api/bang_nhan_vat/phim_thu")[1])
    assert [x["so_cau_anh_huong"] for x in d["video"]] == [1]
    ma, kq = _post(mt, "/api/bang_nhan_vat/phim_thu", {"hanh_dong": "dich_lai"})
    assert ma == 200 and kq["chay"] == [ten], kq
    mt.cho(lambda: "Nàng, ta có chuyện gấp." in srt.read_text(encoding="utf-8") and mt.tt(ten) == "xong", 240,
           "chưa dịch lại + lồng tiếng lại")
    assert [x["ids"] for x in ai.lan("dich")] == [[1, 2, 3, 4], [1]]


# ======================= bảng trống khi dùng Claude Haiku =======================
CAU_DAI = [{"id": i, "start": 2.0 * i, "end": 2.0 * i + 1.8, "zh": "此事关系重大，不可声张。"} for i in range(1, 46)]


def _nhat_ky(tm: Path) -> str:
    return (tm / "nhat_ky.txt").read_text(encoding="utf-8")


def test_B13_claude_nghi_it_va_tra_loi_dai_hon(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai)
    _chay(cfg, tm)
    for x in ai.lan():
        assert x["kieu"] == "anthropic" and x["body"]["output_config"] == {"effort": "low"}, x
        assert x["body"]["max_tokens"] == 16000, x


def test_B14_bang_bi_cat_vi_qua_dai_thi_chia_doi_gui_lai(tmp_path, ai):
    from vietdub.core import bang_nhan_vat as bnv
    cfg, tm = _cfg(tmp_path / "goc", ai)
    (tm / "cau.json").write_text(json.dumps(CAU_DAI, ensure_ascii=False), encoding="utf-8")
    ai.cat_khi["ho_so"] = 400                                   # 540 chữ: bị cắt; nửa 270 chữ: trả lời được
    kq = _chay(cfg, tm)
    assert [x["loai"] for x in ai.lan()][:3] == ["ho_so", "ho_so", "bo_sung"], ai.lan()
    assert len(bnv.doc(cfg, "phim_thu")["nhan_vat"]) == 2
    nk = _nhat_ky(tm)
    assert "bị cắt vì quá dài" in nk and "chia đôi phần này" in nk
    assert kq["token"]["claude_haiku"][1] >= 16000, "câu trả lời bị cắt vẫn tính vào chi phí"


def test_B15_bang_tra_ve_hong_thi_nho_ai_du_phong(tmp_path, ai):
    from vietdub.core import bang_nhan_vat as bnv
    cfg, tm = _cfg(tmp_path / "goc", ai, {"du_phong": "gpt_luna"})
    ai.hong[("anthropic", "ho_so")] = ["rac"]
    kq = _chay(cfg, tm)
    assert [(x["kieu"], x["loai"]) for x in ai.lan()][:3] == [("anthropic", "ho_so"), ("openai", "ho_so"),
                                                              ("anthropic", "dich")], "dịch vẫn dùng AI chính"
    assert len(bnv.doc(cfg, "phim_thu")["nhan_vat"]) == 2 and kq["da_dich"] == 4 and not kq.get("bang_trong")
    nk = _nhat_ky(tm)
    assert "Claude Haiku 5.5 trả về" in nk and "không đọc được" in nk and "Nhờ ChatGPT GPT-6 Luna" in nk


def test_B16_thu_cong_khong_lap_duoc_bang_thi_bao_loi_roi_lap_lai(tmp_path, ai):
    from vietdub.core import bang_nhan_vat as bnv
    from vietdub.core.dich_ai import LoiAI
    cfg, tm = _cfg(tmp_path / "goc", ai)
    ai.hong[("anthropic", "ho_so")] = ["rac"]
    with pytest.raises(LoiAI) as e:
        _chay(cfg, tm, cho_duyet=True)
    assert e.value.loai == "bang_trong" and "Không lập được bảng nhân vật" in e.value.thong_bao
    bang = bnv.doc(cfg, "phim_thu")
    assert bang["nhan_vat"] == [] and bang["trang_thai"] == "cho_duyet", "lưu bảng trống để trang báo 'Bảng trống'"
    assert not (tm / "dich_ai" / "cho_duyet_bang").exists() and not ai.lan("dich")
    # bấm 'Dịch bằng AI' lần nữa: bảng trống được lập lại (dù tập này đã có trong da_doc)
    kq = _chay(cfg, tm, cho_duyet=True)
    assert kq.get("cho_duyet_bang") and [x["loai"] for x in ai.lan()] == ["ho_so", "ho_so"]
    bang = bnv.doc(cfg, "phim_thu")
    assert len(bang["nhan_vat"]) == 2 and bang["da_doc"] == ["VD0001"] and bang["phien_ban"] == 2


def test_B17_tron_goi_khong_lap_duoc_bang_van_dich_va_canh_bao(tmp_path, ai):
    from vietdub.core import bang_nhan_vat as bnv
    cfg, tm = _cfg(tmp_path / "goc", ai)
    ai.hong[("anthropic", "ho_so")] = ["rac"]
    kq = _chay(cfg, tm)
    assert kq["da_dich"] == 4 and kq["bang_trong"] is True
    assert "⚠ Không lập được bảng nhân vật" in _nhat_ky(tm) and bnv.doc(cfg, "phim_thu")["nhan_vat"] == []
    # bảng đã duyệt (fen chủ động duyệt bảng trống) thì để nguyên, không lập lại
    bang = bnv.doc(cfg, "phim_thu")
    bang["trang_thai"] = "da_duyet"
    bnv.ghi(cfg, bang)
    (cfg["da_dich_dir"] / FILE_AI).unlink()
    n = len(ai.lan())
    kq = _chay(cfg, tm)
    assert len(ai.lan()) == n and not kq.get("bang_trong")


@pytest.mark.parametrize("ai_chinh", ["claude_haiku", "gpt_luna"])
def test_B18_lo_dich_bi_cat_thi_chia_nho(tmp_path, ai, ai_chinh):
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_1": ai_chinh})
    ai.cat_khi["dich"] = 2
    kq = _chay(cfg, tm)
    assert kq["da_dich"] == 4 and not kq["thieu"], kq
    assert [x["ids"] for x in ai.lan("dich")] == [[1, 2, 3, 4], [1, 2], [3, 4]]
    assert "Câu trả lời bị cắt vì quá dài khi dịch câu 1–4 — chia nhỏ để dịch" in _nhat_ky(tm)


def test_B18b_lo_dich_tra_ve_hong_ghi_ly_do_roi_gui_lai(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai)
    ai.hong[("anthropic", "dich")] = ["rac"]
    kq = _chay(cfg, tm)
    assert kq["da_dich"] == 4 and [x["ids"] for x in ai.lan("dich")] == [[1, 2, 3, 4], [1, 2, 3, 4]]
    nk = _nhat_ky(tm)
    assert "Lô câu 1–4: Claude Haiku 5.5 trả về" in nk and "«Xin lỗi" in nk


@can_ffmpeg
def test_B19_trang_bao_bang_trong_va_nut_lap_lai_bang(tao_mt, ai):
    from test_gd25_dich_ai import _mo_app, _post
    from test_gd3a_sua_ban_dich import _get
    ai.hong[("anthropic", "ho_so")] = ["rac"]
    mt, ten, v = _mo_app(tao_mt, ai, {"duyet_bang_truoc": True})
    assert mt.bam(ten, "dich_ai", "cho_ban_dich")[0] == 200
    v = mt.cho(lambda: (lambda x: x if x and x["trang_thai"] == "cho_ban_dich" and "Không lập được bảng" in (x["loi"] or "")
                        else None)(mt.v(ten)), 60, "chưa báo không lập được bảng")
    ds = json.loads(_get(mt, "/api/bang_nhan_vat")[1])["phim"]
    assert [(p["khoa"], p["so_nhan_vat"]) for p in ds] == [("phim_thu", 0)]
    assert "Bảng trống" in _get(mt, "/bang_nhan_vat")[1].decode("utf-8")
    ma, kq = _post(mt, "/api/bang_nhan_vat/phim_thu", {"hanh_dong": "lap_lai"})
    assert ma == 200 and kq["ok"] and kq["chay"] == [ten], kq
    mt.cho(lambda: (lambda x: x if x and x["trang_thai"] == "cho_ban_dich" and "Bảng nhân vật" in x["ghi_chu"]
                    else None)(mt.v(ten)), 60, "chưa lập lại bảng")
    b = json.loads(_get(mt, "/api/bang_nhan_vat/phim_thu")[1])["bang"]
    assert len(b["nhan_vat"]) == 2 and b["trang_thai"] == "cho_duyet"
    assert [x["loai"] for x in ai.lan()] == ["ho_so", "ho_so"]
