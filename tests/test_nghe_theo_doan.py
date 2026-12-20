"""Kiểm thử nghe tiếng theo đoạn (09/12 — phim 711 phút trên máy fen đứng ở 'Nghe tiếng 10%' cả tiếng đồng hồ).

N01 chia đoạn đúng chỗ lặng · N02 tiến độ theo đoạn + mốc giờ cộng đúng · N03 tắt ngang nghe tiếp, không nghe lại đoạn cũ
N04 đoạn đầu ra chữ rác -> đổi cách nghe ngay · N05 nhật ký sạch mã màu, ước thời gian còn lại theo nhãn mới
N06 mốc giờ từng câu cộng đúng vị trí đoạn
"""
from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pytest
import yaml

LANG = [(11.5, 12.5), (21.0, 22.0), (31.5, 32.5)]       # các chỗ lặng trong âm thanh thử (giây)


def _wav(p: Path, giay: float = 40.0, sr: int = 16000) -> Path:
    t = np.arange(int(giay * sr)) / sr
    x = 0.3 * np.sin(2 * np.pi * 220 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    for a, b in LANG:
        x[int(a * sr):int(b * sr)] = 0
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype(np.int16).tobytes())
    return p


def _luot1(tmp_path: Path, nhan: list | None = None):
    from vietdub.config import load_config
    from vietdub.core.luot1 import Luot1
    goc = tmp_path / "goc"
    goc.mkdir()
    (goc / "config.yaml").write_text(yaml.safe_dump({"luot_1": {"doan_nghe_giay": 10}}), encoding="utf-8")
    cfg = load_config(goc / "config.yaml")
    tm = cfg["work_dir"] / "phim_1"
    tm.mkdir(parents=True)
    (tm / "kiem_tra.json").write_text(json.dumps({"has_audio": True, "duration": 40}), encoding="utf-8")
    wav = _wav(tm / "am_thanh_16k_v2.wav")
    l1 = Luot1(goc / "phim.mp4", tm, cfg, "VD0001", goc,
               bao_tien_do=(lambda b, p: nhan.append((b, p))) if nhan is not None else None)
    l1._tach_am = lambda: (wav, {"cac_luong": [{"trai": -20, "phai": -20, "gop": -20}], "cach": "gộp các kênh"})
    return l1, wav, tm


def _do_dai(p: Path) -> float:
    with wave.open(str(p), "rb") as w:
        return w.getnframes() / w.getframerate()


def test_N01_chia_doan_cat_dung_cho_lang(tmp_path):
    l1, wav, tm = _luot1(tmp_path)
    ds = l1._cac_doan_nghe(wav)
    assert len(ds) == 4 and ds[0][0] == 0 and ds[-1][1] == pytest.approx(40.0)
    for (a, b), (c, _) in zip(ds, ds[1:]):
        assert b == c
    for (_, cat), (lang_a, lang_b) in zip(ds[:-1], LANG):
        assert lang_a <= cat <= lang_b, f"chỗ cắt {cat} không nằm trong chỗ lặng {lang_a}–{lang_b}"
    assert json.loads((tm / "nghe_tieng" / "cac_doan.json").read_text()) == [list(x) for x in ds]
    # phim ngắn: một đoạn, không cắt
    l1.cfg["luot_1"]["doan_nghe_giay"] = 600
    (tm / "nghe_tieng" / "cac_doan.json").unlink()
    assert l1._cac_doan_nghe(wav) == [(0.0, pytest.approx(40.0))]


def test_N02_nghe_tung_doan_co_tien_do_va_moc_gio_dung(tmp_path, monkeypatch):
    from vietdub import asr
    nhan, goi = [], []

    def gia(w, cfg, cd=None):
        goi.append(_do_dai(Path(w)))
        return [asr.AsrSeg(1.0, 2.0, f"第{len(goi)}句话你好吗")]
    monkeypatch.setattr(asr, "_funasr", gia)
    l1, wav, tm = _luot1(tmp_path, nhan)
    kq = l1.nghe_tieng()
    assert kq.startswith("4 câu nói (bằng funasr"), kq
    ds = json.loads((tm / "nghe_tieng_chan_doan.json").read_text(encoding="utf-8"))
    assert next(v for k, v in ds.items() if k.startswith("funasr"))["so_doan"] == 4
    segs = json.loads((tm / "nghe_tieng.json").read_text(encoding="utf-8"))
    assert [s["text"] for s in segs] == [f"第{i}句话你好吗" for i in range(1, 5)]
    assert sum(goi) == pytest.approx(40.0, abs=0.01) and max(goi) <= 13, "mỗi lần chỉ nghe một đoạn (10 giây ± 3 giây tìm chỗ lặng)"
    nhan_doan = [b for b, _ in nhan if "đoạn" in b]
    assert nhan_doan[0] == "Nghe tiếng bằng funasr (Hugging Face) — đoạn 1/4" and nhan_doan[-1].endswith("đoạn 4/4")
    pct = [p for b, p in nhan if "đoạn" in b]
    assert pct == sorted(pct) and pct[0] == 10 and pct[-1] > 70
    assert not (tm / "nghe_tieng").exists(), "nghe xong thì xóa các đoạn tạm"


def test_N06_moc_gio_cong_dung_vi_tri_doan(tmp_path, monkeypatch):
    from vietdub import asr
    monkeypatch.setattr(asr, "_funasr", lambda w, cfg, cd=None: [asr.AsrSeg(0.5, 1.5, "你好你好你好")])
    l1, wav, tm = _luot1(tmp_path)
    ds = l1._cac_doan_nghe(wav)
    l1.nghe_tieng()
    segs = json.loads((tm / "nghe_tieng.json").read_text(encoding="utf-8"))
    assert [s["start"] for s in segs] == [pytest.approx(a + 0.5, abs=0.002) for a, _ in ds]


def test_N03_tat_ngang_nghe_tiep_khong_nghe_lai_doan_cu(tmp_path):
    from vietdub import asr
    l1, wav, tm = _luot1(tmp_path)
    goi = []

    def hong(w, cfg, cd=None):
        goi.append(1)
        if len(goi) == 3:
            raise RuntimeError("mất điện giữa chừng")
        return [asr.AsrSeg(0.0, 1.0, "你好")]
    with pytest.raises(RuntimeError):
        l1._nghe_theo_doan(hong, wav, l1.cfg, {}, "funasr_hf", "funasr")
    assert sorted(p.name for p in (tm / "nghe_tieng" / "funasr_hf").glob("doan_*.json")) == ["doan_0000.json",
                                                                                          "doan_0001.json"]
    goi2 = []
    segs = l1._nghe_theo_doan(lambda w, c, cd=None: goi2.append(1) or [asr.AsrSeg(0.0, 1.0, "你好")], wav, l1.cfg, {},
                              "funasr_hf", "funasr")
    assert len(goi2) == 2 and len(segs) == 4


def test_N04_doan_dau_ra_chu_rac_doi_cach_ngay(tmp_path, monkeypatch):
    from vietdub import asr
    goi = {"funasr": 0, "whisper": 0}

    def rac(w, cfg, cd=None):
        goi["funasr"] += 1
        return [asr.AsrSeg(0.0, 2.0, "Before nine four k twenty five and then some more words")]

    def whisper(w, cfg, cd=None):
        goi["whisper"] += 1
        return [asr.AsrSeg(0.0, 2.0, "陛下臣有要事禀报")]
    monkeypatch.setattr(asr, "_funasr", rac)
    monkeypatch.setattr(asr, "_whisper", whisper)
    l1, wav, tm = _luot1(tmp_path)
    kq = l1.nghe_tieng()
    assert goi == {"funasr": 2, "whisper": 4}, "mỗi nguồn FunASR chỉ nghe 1 đoạn rồi bỏ, không nghe hết phim"
    assert "bằng whisper" in kq and "ra chữ không phải tiếng Trung" in kq, kq
    cd = json.loads((tm / "nghe_tieng_chan_doan.json").read_text(encoding="utf-8"))
    assert cd["funasr (Hugging Face)"]["dung_som"] is True
    assert not (tm.parent / "nghe_tieng_cach_tot.json").exists(), "20/12: whisper không được nhớ là cách tốt"


def test_N05_nhat_ky_sach_va_uoc_thoi_gian_theo_nhan_moi(tmp_path):
    from vietdub.web_trang_chinh import MAC_DINH_GIAY_MOI_PHUT, sach_nhat_ky, uoc_con_lai
    tho = ("100%|\x1b[34m██████\x1b[0m| 1/1 [00:01<00:00,  1.07s/it]\x1b[A\n\n  0%|\x1b[34m   \x1b[0m| 0/1\r"
           "100%| xong\n[10:00:01] Xong Quét chữ Trung\n")
    assert sach_nhat_ky(tho) == ["100%|██████| 1/1 [00:01<00:00,  1.07s/it]", "100%| xong",
                                 "[10:00:01] Xong Quét chữ Trung"]
    tm = tmp_path / "p"
    tm.mkdir()
    (tm / "kiem_tra.json").write_text(json.dumps({"duration": 600}), encoding="utf-8")
    for b in ("kiem_tra", "quet_chu"):
        (tm / f"xong_{b}").write_text("1")
    v = {"trang_thai": "dang_xu_ly", "thu_muc_tam": "p", "buoc": "Nghe tiếng bằng funasr — đoạn 36/72",
         "phan_tram": 54}
    m = MAC_DINH_GIAY_MOI_PHUT
    assert uoc_con_lai(v, {"work_dir": tmp_path}, {}) == round(10 * (m["nghe_tieng"] * 0.46 + m["gop_cau"]
                                                                     + m["xuat_can_dich"]))


def test_N07_funasr_loi_thi_ghi_ly_do_vao_nhat_ky(tmp_path, monkeypatch):
    """18/12: torch 2.16 làm FunASR lỗi, app im lặng chuyển sang whisper — fen không biết vì sao chậm."""
    from vietdub import asr
    from vietdub.core.luot1 import Luot1

    def hong(w, cfg, cd=None):
        raise AttributeError("module 'torch.jit' has no attribute 'script'")
    monkeypatch.setattr(asr, "_funasr", hong)
    monkeypatch.setattr(asr, "_whisper", lambda w, cfg, cd=None: [asr.AsrSeg(0.0, 2.0, "陛下臣有要事禀报")])
    l1, wav, tm = _luot1(tmp_path)
    dong, log = [], []
    l1.in_ra = dong.append
    l1._ghi_log = log.append
    kq = l1.nghe_tieng()
    loi = [d for d in dong if " lỗi: " in d]
    assert len(loi) == 2, dong                                  # cả hai nguồn FunASR (HF và ModelScope)
    assert "torch.jit" in loi[0] and "CAI_DAT.bat" in loi[0] and "thử cách khác" in loi[0]
    assert any(x.startswith("NGHE_TIENG_LOI funasr") for x in log)
    cd = json.loads((tm / "nghe_tieng_chan_doan.json").read_text(encoding="utf-8"))
    assert "torch.jit" in cd["funasr (Hugging Face)"]["loi"]
    assert "bằng whisper" in kq and "funasr (Hugging Face) lỗi" in kq, kq   # ghi chú của video nói rõ
    assert isinstance(l1, Luot1)


def test_N08_uoc_thoi_gian_khi_nghe_bang_whisper(tmp_path):
    from vietdub.web_trang_chinh import GIAY_MOI_PHUT_WHISPER, MAC_DINH_GIAY_MOI_PHUT, uoc_con_lai
    tm = tmp_path / "p"
    tm.mkdir()
    (tm / "kiem_tra.json").write_text(json.dumps({"duration": 1331}), encoding="utf-8")   # tập 90-100: 22 phút 11
    for b in ("kiem_tra", "quet_chu"):
        (tm / f"xong_{b}").write_text("1")
    m = MAC_DINH_GIAY_MOI_PHUT
    v = {"trang_thai": "dang_xu_ly", "thu_muc_tam": "p", "buoc": "Nghe tiếng bằng whisper — đoạn 1/3",
         "phan_tram": 10}
    dai = 1331 / 60
    con = uoc_con_lai(v, {"work_dir": tmp_path}, {"nghe_tieng": 5})
    assert con == round(dai * (GIAY_MOI_PHUT_WHISPER * 0.9 + m["gop_cau"] + m["xuat_can_dich"]))
    assert con > 20 * 60, "whisper trên CPU: còn hơn 20 phút, không phải ~2 phút"


def test_N09_lich_su_toc_do_bo_qua_lan_nghe_bang_whisper(tmp_path):
    import csv
    from vietdub.web_trang_chinh import doc_lich_su
    p = tmp_path / "thoi_gian_cac_buoc.csv"
    with open(p, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["NGAY", "VIDEO", "THOI_LUONG_PHIM_GIAY", "BUOC", "GIAY", "GIAY_CHO_MOI_PHUT_PHIM", "GHI_CHU"])
        w.writerow(["2026-12-18 10:00", "a.mp4", 600, "Nghe tiếng", 60, 6, "200 câu nói (bằng funasr (ModelScope))"])
        w.writerow(["2026-12-18 20:40", "b.mp4", 1331, "Nghe tiếng", 1460, 66, "300 câu nói (bằng whisper; ...)"])
    assert doc_lich_su({"work_dir": tmp_path})["nghe_tieng"] == 6


def test_N06_luon_thu_funasr_truoc_du_lan_truoc_nghe_bang_whisper(tmp_path, monkeypatch):
    """Fen hỏi 20/12: sao nghe bằng whisper? Máy fen còn file nhớ whisper từ lần FunASR lỗi torch 18/12, nên mọi video
    sau đều nghe whisper trước. Từ nay FunASR luôn được thử trước; file nhớ cũ ghi whisper thì bỏ qua."""
    from vietdub import asr
    goi = []

    def fun(w, cfg, cd=None):
        goi.append("funasr_" + cfg["asr"]["hub"])
        return [asr.AsrSeg(0.0, 2.0, "陛下臣有要事禀报")]

    def whisper(w, cfg, cd=None):
        goi.append("whisper")
        return [asr.AsrSeg(0.0, 2.0, "陛下臣有要事禀报")]
    monkeypatch.setattr(asr, "_funasr", fun)
    monkeypatch.setattr(asr, "_whisper", whisper)
    l1, wav, tm = _luot1(tmp_path)
    (tm.parent / "nghe_tieng_cach_tot.json").write_text(json.dumps({"dong_co": "whisper", "hub": ""}), encoding="utf-8")
    kq = l1.nghe_tieng()
    assert "bằng funasr" in kq and "whisper" not in goi, (kq, goi)
    assert json.loads((tm.parent / "nghe_tieng_cach_tot.json").read_text())["dong_co"] == "funasr"
