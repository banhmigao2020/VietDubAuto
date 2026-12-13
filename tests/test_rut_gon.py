"""L01–L03 (13/12) — câu vẫn bị cắt đuôi sau khi đọc x1.5 + lấn khoảng nghỉ -> AI rút gọn, tạo lại giọng, xếp lại.
Đo trên phim 90 phút fen gửi: x1.35 cắt 118 câu; x1.5 còn 38; lấn khoảng nghỉ còn 3 -> 3 câu đó nhờ AI rút gọn."""
from __future__ import annotations

import json
import shutil

import pytest
import yaml

from ai_gia import AIGia

can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")
DAI = ("Chuyện này vô cùng hệ trọng tuyệt đối không được để cho bất kỳ ai ở bên ngoài cung điện biết được dù chỉ "
       "một chút xíu nào cả nhé các ngươi nghe rõ chưa")


@pytest.fixture
def ai():
    a = AIGia({})
    yield a
    a.dong()


def _l2(tmp_path, ai, co_key=True, rut_gon=True):
    from vietdub.config import load_config
    from vietdub.core.luot2 import Luot2
    goc = tmp_path / "goc"
    goc.mkdir()
    (goc / "config.yaml").write_text(yaml.safe_dump({
        "tts": {"engine": "test_tone"}, "xep_giong": {"rut_gon_ai": rut_gon},
        "dich_ai": {"goc_rieng": ai.goc_rieng(), "cho_loi_giay": [0.1]}}), encoding="utf-8")
    (goc / "bi_mat.yaml").write_text(yaml.safe_dump({"anthropic_api_key": "dung-anthropic-abcd1234"} if co_key else {}),
                                     encoding="utf-8")
    cfg = load_config(goc / "config.yaml")
    tm = goc / "_work" / "v"
    tm.mkdir(parents=True)
    cau = [{"id": "1", "start": 1.0, "end": 3.0, "zh": "此事关系重大不可声张", "speak_start": 1.0, "speak_end": 3.0},
           {"id": "2", "start": 3.4, "end": 5.0, "zh": "退下", "speak_start": 3.4, "speak_end": 5.0}]
    (tm / "cau.json").write_text(json.dumps(cau, ensure_ascii=False), encoding="utf-8")
    (tm / "ban_dich.json").write_text(json.dumps({"du": True, "cau": {"1": {"vi": DAI}, "2": {"vi": "Lui ra."}}},
                                                 ensure_ascii=False), encoding="utf-8")
    (tm / "kiem_tra.json").write_text(json.dumps({"duration": 8.0, "width": 640, "height": 360}), encoding="utf-8")
    log: list[str] = []
    l2 = Luot2(tmp_path / "v.mp4", tm, cfg, "VD0001", goc, in_ra=log.append)
    l2.tao_giong()
    return l2, tm, log


def _lich(tm):
    return {x["id"]: x for x in json.loads((tm / "lich.json").read_text(encoding="utf-8"))}


@can_ffmpeg
def test_L01_cau_tran_duoc_ai_rut_gon_khong_con_cat(tmp_path, ai):
    l2, tm, log = _l2(tmp_path, ai)
    kq = l2.xep_giong()
    assert "AI rút gọn 1 câu" in kq, kq
    assert len(ai.lan("rut_gon")) == 1 and ai.lan("rut_gon")[0]["ids"] == ["1"]
    lich = _lich(tm)
    assert lich["1"]["cat"] == 0.0, lich["1"]
    bd = json.loads((tm / "ban_dich.json").read_text(encoding="utf-8"))["cau"]["1"]
    assert bd["vi_truoc_rut_gon"] == DAI and len(bd["vi"].split()) < len(DAI.split())
    rg = json.loads((tm / "rut_gon.json").read_text(encoding="utf-8"))
    assert rg["1"] == {"cu": DAI, "moi": bd["vi"]}
    assert json.loads((tm / "giong.json").read_text(encoding="utf-8"))["1"]["doc"].startswith("Chuyện này")
    # chạy lại bước này (vd Lồng tiếng lại): không gọi AI nữa
    l2.xep_giong()
    assert len(ai.lan("rut_gon")) == 1


@can_ffmpeg
def test_L02_ban_dich_cu_quay_lai_dung_lai_cau_da_rut_gon(tmp_path, ai):
    l2, tm, _ = _l2(tmp_path, ai)
    l2.xep_giong()
    moi = json.loads((tm / "rut_gon.json").read_text(encoding="utf-8"))["1"]["moi"]
    (tm / "ban_dich.json").write_text(json.dumps({"du": True, "cau": {"1": {"vi": DAI}, "2": {"vi": "Lui ra."}}},
                                                 ensure_ascii=False), encoding="utf-8")
    l2.tao_giong()
    l2.xep_giong()
    assert len(ai.lan("rut_gon")) == 1, "dùng lại câu đã rút gọn, không tốn tiền lần nữa"
    assert json.loads((tm / "ban_dich.json").read_text(encoding="utf-8"))["cau"]["1"]["vi"] == moi
    assert _lich(tm)["1"]["cat"] == 0.0


@can_ffmpeg
@pytest.mark.parametrize("co_key,rut_gon", [(False, True), (True, False)])
def test_L03_chua_cai_ai_hoac_tat_thi_cat_nhu_cu(tmp_path, ai, co_key, rut_gon):
    l2, tm, _ = _l2(tmp_path, ai, co_key=co_key, rut_gon=rut_gon)
    kq = l2.xep_giong()
    assert ai.lan("rut_gon") == [] and _lich(tm)["1"]["cat"] > 0
    assert ("cài AI dịch" in kq) == (not co_key and rut_gon), kq
    assert not (tm / "rut_gon.json").exists()
