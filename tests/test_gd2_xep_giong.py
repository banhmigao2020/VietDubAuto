"""Kiểm thử GĐ2 phần 2.3b — xếp lịch giọng KHÔNG chồng tiếng, dựng rãnh giọng, hiệu chuẩn giọng (mục 9.3, 10.2)."""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

from conftest import GOC_REPO

sys.path.insert(0, str(GOC_REPO))

from vietdub.core.xep_giong import (SR, ViTri, doan_co_tieng, doc_am, dung_ranh, kiem_tra_chong,  # noqa: E402
                                    xep_lich)

CFG: dict = {}
can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


def _c(i, a, b, sa=None, sb=None):
    return {"id": str(i), "start": a, "end": b, "speak_start": sa, "speak_end": sb}


# ============================== X01–X05: từng trường hợp của mục 9.3 ==============================
def test_X01_vua_cua_so_dat_dung_luc_mieng_noi():
    v, = xep_lich([_c(1, 10.0, 13.0, 10.4, 12.0)], {"1": 1.2}, 60, CFG)
    assert (v.bat_dau, v.toc_do, v.cat, v.ly_do) == (10.4, 1.0, 0.0, [])


def test_X02_muon_khoang_lang_phia_sau():
    a, b = xep_lich([_c(1, 10, 11, 10.0, 11.0), _c(2, 14, 15, 14.0, 15.0)], {"1": 2.5, "2": 1.0}, 60, CFG)
    assert (a.bat_dau, a.toc_do, a.cat) == (10.0, 1.0, 0.0)          # dài hơn mốc nói nhưng sau đó còn trống
    assert a.ket_thuc + 0.15 <= b.bat_dau


def test_X03_muon_toi_da_0_2_giay_phia_truoc():
    a, b = xep_lich([_c(1, 10, 11, 10.0, 11.0), _c(2, 11.2, 12.0, 11.2, 12.0)], {"1": 1.2, "2": 0.5}, 60, CFG)
    # cửa sổ câu 1 = 10.0 → 11.05 (1,05 giây); giọng 1,2 giây: mượn 0,15 giây phía trước, không tăng tốc
    assert a.toc_do == 1.0 and abs(a.muon_truoc - 0.15) < 1e-9 and abs(a.bat_dau - 9.85) < 1e-9
    assert a.ket_thuc <= 11.05 + 1e-9


def test_X04_tang_toc_khi_muon_khong_du():
    a, _ = xep_lich([_c(1, 10, 11, 10.0, 11.0), _c(2, 11.2, 12, 11.2, 12.0)], {"1": 1.5, "2": 0.5}, 60, CFG)
    assert a.muon_truoc == 0.2 and a.cat == 0.0
    assert abs(a.toc_do - 1.5 / 1.25) < 1e-3                         # 1,2 lần
    assert any("đọc nhanh" in l for l in a.ly_do)


def test_X05_tran_qua_thi_cat_duoi_va_can_sua():
    a, b = xep_lich([_c(1, 10, 11, 10.0, 11.0), _c(2, 11.2, 12, 11.2, 12.0)], {"1": 3.0, "2": 0.5}, 60, CFG)
    assert a.toc_do == 1.5 and a.cat > 0 and a.can_sua                # 13/12: tối đa x1.5
    assert any(l.startswith("CẦN SỬA") for l in a.ly_do) and any("lấn khoảng nghỉ" in l for l in a.ly_do)
    assert abs(a.ket_thuc + 0.03 - b.bat_dau) < 1e-9                  # lấn khoảng nghỉ, chừa đúng 0,03 giây


# ============================== X06: không bao giờ chồng (thử ngẫu nhiên) ==============================
def test_X06_ngau_nhien_khong_bao_gio_chong():
    rd = random.Random(2026)
    for _ in range(200):
        cau, t, do_dai = [], 0.0, {}
        for i in range(rd.randint(5, 60)):
            t += rd.uniform(0.0, 3.0)
            dai = rd.uniform(0.3, 4.0)
            sa = t + rd.uniform(-0.3, 0.5)
            cau.append(_c(i, t, t + dai, sa if rd.random() < 0.7 else None, sa + dai * 0.8))
            do_dai[str(i)] = rd.uniform(0.2, 6.0)
        vt = xep_lich(cau, do_dai, t + 10, CFG)
        assert kiem_tra_chong(vt, CFG) == []
        for v in vt:
            assert 1.0 <= v.toc_do <= 1.5 + 1e-9 and v.bat_dau >= 0 and v.muon_truoc <= 0.2 + 1e-9


# ============================== X07: dựng rãnh giọng thật ==============================
def _sine(p: Path, lang_dau: float, tieng: float, lang_cuoi: float, tan: int = 440) -> Path:
    loc = (f"sine=frequency={tan}:duration={tieng}:sample_rate={SR},volume=0.5,"
           f"adelay={int(lang_dau * 1000)},apad=pad_dur={lang_cuoi}")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", loc, "-ac", "1", str(p)], check=True)
    return p


@can_ffmpeg
def test_X07_dung_ranh_cat_lang_cat_duoi_giam_dan(tmp_path):
    f1 = _sine(tmp_path / "c1.wav", 0.3, 3.0, 0.4, 440)            # câu 1: 3 giây có tiếng, lặng 0,3 + 0,4
    f2 = _sine(tmp_path / "c2.wav", 0.2, 0.8, 0.2, 660)
    clip = {}
    for cid, f in (("1", f1), ("2", f2)):
        a, b = doan_co_tieng(doc_am("ffmpeg", f), CFG)
        clip[cid] = (f, a, b)
    assert abs((clip["1"][2] - clip["1"][1]) - 3.1) < 0.05            # 3 giây + 0,05 chừa mỗi đầu
    do_dai = {k: v[2] - v[1] for k, v in clip.items()}
    vt = xep_lich([_c(1, 1.0, 2.5, 1.0, 2.5), _c(2, 2.8, 3.8, 2.8, 3.8)], do_dai, 6.0, CFG)
    a, b = vt
    assert a.can_sua and a.cat > 0
    kq = dung_ranh(vt, clip, 6.0, "ffmpeg", tmp_path / "giong.wav", CFG)
    assert kq["chong"] == []
    with wave.open(str(tmp_path / "giong.wav")) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32767
    i_het = int(a.ket_thuc * SR)
    giua = x[i_het + int(0.005 * SR): int(b.bat_dau * SR) - int(0.005 * SR)]
    assert giua.size > 0 and np.abs(giua).max() < 1e-3, "khoảng giữa hai câu phải im lặng"
    cuoi = x[i_het - int(0.15 * SR): i_het]
    dau, sau = np.abs(cuoi[: cuoi.size // 4]).max(), np.abs(cuoi[-cuoi.size // 4:]).max()
    assert sau < 0.5 * dau, "đuôi bị cắt phải giảm dần âm lượng"


def test_X05b_lan_khoang_nghi_thay_vi_cat():
    """13/12: tràn ít (≤ 0,12 giây ở x1.5) -> lấn khoảng nghỉ, KHÔNG cắt; câu sau không bị đẩy lùi."""
    # cửa sổ câu 1: 9,8 -> 11,05 = 1,25 giây; giọng 1,95 giây: x1.5 = 1,30 giây -> tràn 0,05 giây
    a, b = xep_lich([_c(1, 10, 11, 10.0, 11.0), _c(2, 11.2, 12, 11.2, 12.0)], {"1": 1.95, "2": 0.5}, 60, CFG)
    assert a.cat == 0.0 and not a.can_sua and a.toc_do == 1.5
    assert any("lấn khoảng nghỉ" in l for l in a.ly_do)
    assert b.bat_dau == 11.2 and a.ket_thuc + 0.03 <= b.bat_dau + 1e-9
    assert kiem_tra_chong([a, b], CFG) == []
    # câu cuối phim không có câu sau: không lấn, như cũ
    c, = xep_lich([_c(1, 10, 11, 10.0, 11.0)], {"1": 3.0}, 11.0, CFG)
    assert c.cat > 0 and not any("lấn" in l for l in c.ly_do)


def test_X08_kiem_tra_chong_bat_duoc_loi():
    vt = [ViTri("1", 0.0, 2.0, 1.0, 2.0), ViTri("2", 1.9, 1.0, 1.0, 1.0)]
    assert len(kiem_tra_chong(vt, CFG)) == 1


# ============================== X09: hiệu chuẩn giọng ==============================
@can_ffmpeg
def test_X09_hieu_chuan_giong_va_dung_cho_so_tieng(tmp_path):
    import yaml
    from vietdub.config import load_config
    from vietdub.core.bang_cau import so_tieng_toi_da, toc_do_giong
    from vietdub.core.hieu_chuan import doc_ket_qua, hieu_chuan
    from vietdub.tts import make_engine
    goc = tmp_path / "Thư mục có dấu"
    (goc / "Giong mau").mkdir(parents=True)
    _sine(goc / "Giong mau" / "giong.wav", 0.0, 3.0, 0.0)
    (goc / "config.yaml").write_text(yaml.safe_dump({"tts": {"engine": "test_tone"}}), encoding="utf-8")
    cfg = load_config(goc / "config.yaml")
    assert toc_do_giong(cfg)[1].startswith("tạm")
    kq = hieu_chuan(cfg, make_engine(cfg), goc / "_work" / "hc")
    assert 3 < kq["tieng_moi_giay"] < 20 and kq["so_cau"] == 20
    assert json.loads((goc / "Giong mau" / "giong.toc_do.json").read_text(encoding="utf-8"))["ma_giong"]
    toc, nguon = toc_do_giong(cfg)
    assert toc == kq["tieng_moi_giay"] and nguon.startswith("đo giọng mẫu")
    c = {"start": 0, "end": 5, "zh": "不能去", "speak_start": 0.0, "speak_end": 1.0}
    assert so_tieng_toi_da(c, cfg) == int(1.0 * toc * 1.1)
    _sine(goc / "Giong mau" / "giong.wav", 0.0, 4.0, 0.0, 550)     # fen đổi giọng mẫu -> phải đo lại
    assert doc_ket_qua(cfg) is None and toc_do_giong(cfg)[1].startswith("tạm")
