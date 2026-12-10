"""Kiểm thử phim rất dài (10/12 — phim 711 phút: 'Xếp lịch giọng' MemoryError, cần 7,63 GB cho một mảng).

P01 dựng rãnh giọng ghi từng câu ra file, RAM nhỏ dù phim dài · P02 chồng tiếng vẫn bị bắt, .pcm = .wav
P03 trung bình trượt nhanh = np.convolve · P04 WAV quá 4 GB thì từ chối ngay (không ghi hỏng)
P05 nút "▶ Chạy tiếp": chạy lại đúng bước lỗi, không làm lại các bước đã xong
"""
from __future__ import annotations

import shutil
import tracemalloc
import wave

import numpy as np
import pytest
import yaml

from vietdub.core.xep_giong import SR, ViTri, doan_co_tieng, doc_am, dung_ranh

can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


def _clip(tmp_path, ten, tan):
    from test_gd2_xep_giong import _sine
    f = _sine(tmp_path / ten, 0.1, 1.0, 0.1, tan)
    a, b = doan_co_tieng(doc_am("ffmpeg", f), {})
    return f, a, b


@can_ffmpeg
def test_P01_ranh_giong_phim_dai_ram_nho(tmp_path):
    clip = {"1": _clip(tmp_path, "a.wav", 440), "2": _clip(tmp_path, "b.wav", 660), "3": _clip(tmp_path, "c.wav", 880)}
    tong = 2 * 3600.0                                         # phim 2 tiếng: bản cũ cần ~2,7 GB RAM cho rãnh này
    vt = [ViTri(k, t, clip[k][2] - clip[k][1], 1.0, clip[k][2] - clip[k][1])
          for k, t in (("1", 10.0), ("2", 3600.0), ("3", 7100.0))]
    ra = tmp_path / "ranh_giong.pcm"
    tracemalloc.start()
    kq = dung_ranh(vt, clip, tong, "ffmpeg", ra, {})
    _, dinh = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert kq == {"chong": [], "so_cau": 3}
    assert dinh < 50 * 2 ** 20, f"dùng {dinh / 2 ** 20:.0f} MB RAM"
    n = int(np.ceil((tong + 1.0) * SR))
    assert ra.stat().st_size == n * 2
    x = np.memmap(ra, dtype="<i2", mode="r")
    for t in (10.0, 3600.0, 7100.0):
        i = int(t * SR)
        assert np.abs(x[i + SR // 10:i + SR // 2]).max() > 1000, f"thiếu tiếng câu ở {t}s"
        assert np.abs(x[i - SR:i - SR // 10]).max() == 0, f"trước câu ở {t}s phải im lặng"
    del x


@can_ffmpeg
def test_P02_chong_tieng_van_bi_bat_va_pcm_giong_wav(tmp_path):
    clip = {"1": _clip(tmp_path, "a.wav", 440), "2": _clip(tmp_path, "b.wav", 660)}
    d = {k: v[2] - v[1] for k, v in clip.items()}
    vt = [ViTri("1", 1.0, d["1"], 1.0, d["1"]), ViTri("2", 3.0, d["2"], 1.0, d["2"])]
    dung_ranh(vt, clip, 6.0, "ffmpeg", tmp_path / "r.pcm", {})
    dung_ranh(vt, clip, 6.0, "ffmpeg", tmp_path / "r.wav", {})
    with wave.open(str(tmp_path / "r.wav")) as w:
        assert w.readframes(w.getnframes()) == (tmp_path / "r.pcm").read_bytes()
    chong = [ViTri("1", 1.0, d["1"], 1.0, d["1"]), ViTri("2", 1.5, d["2"], 1.0, d["2"])]
    kq = dung_ranh(chong, clip, 6.0, "ffmpeg", tmp_path / "c.pcm", {})
    assert len(kq["chong"]) == 1 and "câu 2" in kq["chong"][0]
    x = np.frombuffer((tmp_path / "c.pcm").read_bytes(), dtype="<i2")
    assert x.size == int(np.ceil(7.0 * SR))


def test_P03_trung_binh_truot_bang_convolve():
    from vietdub.core.luot2 import _trung_binh_truot
    rng = np.random.default_rng(1)
    for n, k in ((50_000, 4800), (10_001, 7), (4800, 4800)):
        x = (rng.random(n) > 0.5).astype(np.float32)
        assert np.max(np.abs(_trung_binh_truot(x, k) - np.convolve(x, np.ones(k, np.float32) / k, mode="same"))) < 1e-5


def test_P04_wav_qua_4gb_tu_choi_ngay(tmp_path):
    from vietdub.core.xep_giong import _GhiAm
    with pytest.raises(ValueError, match="quá dài cho định dạng WAV"):
        _GhiAm(tmp_path / "x.wav", 2, int(711 * 60 * SR), True)          # phim 711 phút, 2 kênh = 8 GB
    assert not (tmp_path / "x.wav").exists()
    w = _GhiAm(tmp_path / "x.pcm", 2, int(711 * 60 * SR), False)        # PCM thô: không giới hạn
    w.dong()


@can_ffmpeg
def test_P05_chay_tiep_giu_cac_buoc_da_xong(tao_mt):
    from test_gd1 import _dem
    from test_gd2_dich_ngoai import THAT, VI, _excel_dich
    from test_gd2_luot1 import _tha_that
    mt = tao_mt({**THAT, "tts": {"engine": "khong_co"}})               # bộ tạo giọng hỏng -> lỗi cần xem ở lượt 2
    mt.mo()
    ten = "Tập 01 – Phim thử.mp4"
    _tha_that(mt, ten)
    v = mt.cho_tt(ten, "cho_ban_dich", 180)
    _excel_dich(mt, v, "ban dich.xlsx")
    v = mt.cho_tt(ten, "loi_can_xem", 120)
    assert "khong_co" in v["loi"] and "Chạy tiếp" in v["loi"] and "chay_tiep" in [n["ma"] for n in v["nut"]], v
    tm = mt.thu_muc_cua(ten)
    # fen sửa nguyên nhân (ở đây: cấu hình giọng) rồi bấm Chạy tiếp
    p = mt.goc / "config.yaml"
    cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
    cfg["tts"]["engine"] = "test_tone"
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    ma, kq = mt.bam(ten, "chay_tiep", "loi_can_xem")
    assert ma == 200, kq
    mt.cho_tt(ten, "xong", 240)
    log = mt.chay_log(tm)
    for b in ("kiem_tra", "quet_chu", "gop_cau", "xuat_can_dich"):
        assert _dem(log, f"BAT_DAU {b}") == 1, f"bước {b} bị làm lại"
    assert _dem(log, "BAT_DAU tao_giong") == 2
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert all(x in srt for x in VI.values())
    assert (tm / "am_thanh_tron.pcm").exists() and not (tm / "am_thanh_tron.wav").exists()
