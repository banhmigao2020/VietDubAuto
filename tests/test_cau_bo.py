"""Kiểm thử câu [BỎ] (09/12 — phim Vi Hảo: ~160 câu watermark 黑熊影视 + quảng cáo CapCut / Guazi bị máy đọc thành lời thoại).

K01 nhận ký hiệu [BỎ] · K02 nhận mã kiểu VD0001_ten · K03 chữ cần bỏ (watermark) lúc gộp câu
K04 phụ đề: câu bỏ không có chữ, chỉ che khi fen bật · K05 lồng tiếng thật với câu [BỎ] · K06 AI dịch ghi [BỎ]
K07 Cài đặt: chữ cần bỏ, che chữ Trung ở câu bỏ
"""
from __future__ import annotations

import json
import shutil
import unicodedata

import pytest


def test_K01_ky_hieu_bo(tmp_path):
    from vietdub.core.ban_dich import kiem_tra, la_cau_bo
    for x in ("[BỎ]", "[bỏ]", " (BỎ) ", "<bo>", "[BO QUA]", "[bỏ qua]", "[skip]", unicodedata.normalize("NFD", "[BỎ]"),
              "Bỏ", "bỏ", " BỎ ", "Bỏ qua"):              # 10/12: AI khác ghi trơn "Bỏ" cho dòng watermark
        assert la_cau_bo(x), x
    for x in ("Bỏ.", "Bỏ đi!", "Bỏ xuống", "", None, "[BỎ] Ngươi lui ra", "Ngươi [bỏ] đi"):
        assert not la_cau_bo(x), x
    cau = [{"id": 1, "zh": "陛下"}, {"id": 2, "zh": "黑熊影视"}, {"id": 3, "zh": "退下"}]
    kt = kiem_tra(cau, {1: {"vi": "Bệ hạ"}, 2: {"vi": "[BỎ]"}}, {1: 5, 2: 1, 3: 5})
    assert kt["thieu"] == [3] and kt["bo"] == [2] and not kt["du"], "câu để trống vẫn là chưa dịch"
    kt = kiem_tra(cau, {1: {"vi": "Bệ hạ"}, 2: {"vi": "[BỎ]"}, 3: {"vi": "Lui ra"}}, {1: 5, 2: 1, 3: 5})
    assert kt["du"] and kt["bo"] == [2] and not kt["canh_bao"], "[BỎ] không bị cảnh báo quá số tiếng / chữ Hán"


def test_K02_nhan_ma_dinh_dau_gach_duoi():
    from vietdub.core.ban_dich import MA_RE
    for ten, ma in (("VD0001_Vi_Hao_da_dich_phan1.xlsx", ["VD0001"]), ("Phim [VD0012].xlsx", ["VD0012"]),
                    ("ban dich VD0003 phan 2.txt", ["VD0003"]), ("vd0004-xong.xlsx", ["vd0004"]),
                    ("XVD0001.xlsx", []), ("VD00012.xlsx", []), ("abcVD0001_x", [])):
        assert MA_RE.findall(ten) == ma, ten


def test_K03_chu_can_bo_luc_gop_cau():
    from vietdub.core.bang_cau import gop_cau
    from vietdub.ocr import OcrSeg
    bb = (0.3, 0.85, 0.4, 0.05)
    ocr = [OcrSeg(1.0, 3.0, "黑熊影视", bb), OcrSeg(4.0, 6.0, "黑熊影视 你们先退下吧", bb),
           OcrSeg(7.0, 9.0, "陛下，臣有要事禀报。", bb)]
    tk: dict = {}
    lines = gop_cau(ocr, [], {"ocr": {"chu_can_bo": ["黑熊影视"]}}, tk)
    assert [l.zh for l in lines] == ["你们先退下吧", "陛下，臣有要事禀报。"]
    assert tk["bo_chu_can_bo"] == 1 and tk["cat_chu_can_bo"] == 1
    assert len(gop_cau(ocr, [], {"ocr": {}}, {})) == 3, "không khai chữ cần bỏ thì giữ nguyên như cũ"


def test_K04_phu_de_cau_bo():
    from vietdub.script_io import Line
    from vietdub.subs import build_ass
    bb = (0.3, 0.85, 0.4, 0.05)
    a = Line(id="1", scene="", start=1.0, end=3.0, zh="陛下", vi="Bệ hạ", bbox=bb)
    b = Line(id="2", scene="", start=4.0, end=6.0, zh="黑熊影视", vi="", bbox=bb)
    ass = build_ass([a, b], 1920, 1080, {}, chi_che={"2"})
    dong = [d for d in ass.splitlines() if d.startswith("Dialogue")]
    assert len(dong) == 3 and sum("0:00:04.00" in d for d in dong) == 1, "câu bỏ: chỉ 1 dòng hộp che, không có chữ"
    assert "\\p1" in next(d for d in dong if "0:00:04.00" in d)
    dong = [d for d in build_ass([a, b], 1920, 1080, {}).splitlines() if d.startswith("Dialogue")]
    assert len(dong) == 2 and not any("0:00:04.00" in d for d in dong)


can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


@can_ffmpeg
def test_K05_long_tieng_voi_cau_bo(tao_mt):
    from test_gd2_dich_ngoai import VI, _excel_dich, _mo
    mt, ten, v = _mo(tao_mt)

    def bo_cau_2(ws):
        for r in range(2, ws.max_row + 1):
            if ws.cell(r, 1).value == 2:
                ws.cell(r, 5).value = "[BỎ]"
    _excel_dich(mt, v, "VD{:04d}_ban_dich_phan1.xlsx".format(v["id"]), sua=bo_cau_2)
    v = mt.cho_tt(ten, "xong", 240)
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert VI[1] in srt and VI[3] in srt and VI[2] not in srt and "[BỎ]" not in srt
    tm = mt.thu_muc_cua(ten)
    assert "2" not in json.loads((tm / "giong.json").read_text(encoding="utf-8")), "câu [BỎ] không được tạo giọng"
    assert "bỏ 1 câu ghi [BỎ]" in json.loads((tm / "thoi_gian.json").read_text(encoding="utf-8"))["phu_de"]["ghi_chu"]


def test_K06_ai_dich_ghi_bo_khong_bi_coi_la_loi(tmp_path):
    from ai_gia import AIGia
    from test_gd25_dich_ai import VI_AI, _cfg, _chay, _doc_excel
    ai = AIGia({**VI_AI, 2: "[BỎ]"})
    try:
        cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "claude_sonnet"})
        kq = _chay(cfg, tm)
        assert kq["da_dich"] == 4 and kq["da_sua"] == 0 and not ai.lan("sua"), "[BỎ] không phải câu lỗi cần sửa"
        assert _doc_excel(cfg["da_dich_dir"] / "Tập 01 – Phim thử [VD0001] - AI dich.xlsx")[2] == "[BỎ]"
        from vietdub.core.dich_ai import PROMPT_DICH
        from vietdub.core.xuat_can_dich import CAU_LENH_MAU
        assert "[BỎ]" in PROMPT_DICH and "[BỎ]" in CAU_LENH_MAU, "câu lệnh cho AI phải dạy ghi [BỎ]"
    finally:
        ai.dong()


def test_K07_cai_dat_chu_can_bo_va_che_cau_bo(mt):
    import yaml
    from test_gd3a_sua_ban_dich import _get, _post
    mt.mo()
    gt = {m["khoa"]: m["gia_tri"] for m in json.loads(_get(mt, "/api/cai_dat")[1])["muc"]}
    assert gt["ocr.chu_can_bo"] == [] and gt["subtitle.che_cau_bo"] is False
    ma, kq = _post(mt, "/api/cai_dat", {"ocr.chu_can_bo": "黑熊影视， 某某影视,,", "subtitle.che_cau_bo": True})
    assert ma == 200 and sorted(kq["da_doi"]) == ["ocr.chu_can_bo", "subtitle.che_cau_bo"], kq
    cd = yaml.safe_load((mt.goc / "cai_dat.yaml").read_text(encoding="utf-8"))
    assert cd["ocr"]["chu_can_bo"] == ["黑熊影视", "某某影视"] and cd["subtitle"]["che_cau_bo"] is True
    assert _post(mt, "/api/cai_dat", {"ocr.chu_can_bo": "x" * 41})[0] == 400
