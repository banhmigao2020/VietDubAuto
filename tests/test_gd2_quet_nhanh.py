"""Kiểm thử GĐ2 phần 2.2b — quét chữ nhanh (đọc lại tại chỗ cũ) và sửa 'nghe tiếng ra 0 câu'."""
from __future__ import annotations

import difflib
import json
import shutil
import sys
from pathlib import Path

import pytest

from conftest import GOC_REPO

sys.path.insert(0, str(GOC_REPO))
NEN_DONG = GOC_REPO / "mau" / "video_mau_nen_dong.mp4"
MAU = GOC_REPO / "mau" / "video_mau_10s.mp4"

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


def _quet(video: Path, **them):
    from vietdub import ffmpeg_tools as ff
    from vietdub.config import DEFAULTS
    from vietdub.ocr import scan_hardsubs
    cfg = {"ffmpeg": {"ffmpeg": "ffmpeg"}, "ocr": {**DEFAULTS["ocr"], **them}}
    tk: dict = {}
    segs = scan_hardsubs(video, ff.probe("ffprobe", video), cfg, thong_ke=tk)
    return segs, tk


def _dung(segs, video: Path) -> int:
    mong = [x["tieng_trung"] for x in json.loads(video.with_suffix(".json").read_text(encoding="utf-8"))]
    return sum(1 for m in mong if any(difflib.SequenceMatcher(None, m, s.text).ratio() >= 0.85 for s in segs))


# ============================== L11: quét chữ nhanh ==============================
def test_L11_nen_chuyen_dong_doc_lai_tai_cho():
    """Nền sáng chuyển động sau phụ đề (giống phim AI): bản 2.2a phải tìm chữ ở MỌI khung (80/80).
    Đọc lại tại chỗ cũ: tìm chữ ít hơn hẳn mà kết quả y hệt."""
    nhanh, tk = _quet(NEN_DONG)
    cu, tk_cu = _quet(NEN_DONG, doc_lai_tai_cho=False)
    assert tk_cu["so_lan_ocr"] == tk_cu["so_khung"], tk_cu          # tái hiện đúng tình huống trên máy fen
    assert _dung(nhanh, NEN_DONG) == 6, [s.text for s in nhanh]
    assert [(s.start, s.end, s.text) for s in nhanh] == [(s.start, s.end, s.text) for s in cu], \
        "đọc lại tại chỗ phải cho kết quả y hệt cách cũ"
    assert tk["so_lan_ocr"] <= 0.4 * tk["so_khung"], tk
    assert tk["so_lan_doc_lai"] >= 0.5 * tk["so_khung"], tk


def test_L12_doi_cau_cung_cho_van_nhan_ra():
    """Câu mới hiện đúng chỗ câu cũ (không có khoảng trống giữa hai câu): vẫn phải nhận ra câu đã đổi."""
    segs, _ = _quet(NEN_DONG)
    # trong video mẫu, câu 4 → 5 và 5 → 6 nối nhau chỉ cách 0,3–0,4 giây
    assert len(segs) == 6 and _dung(segs, NEN_DONG) == 6


# ============================== L13–L15: nghe tiếng ==============================
def _luot1(tmp_path, monkeypatch, funasr, whisper):
    import yaml
    from vietdub import asr as m_asr
    from vietdub.config import load_config
    from vietdub.core.luot1 import Luot1
    goc = tmp_path / "Thư mục có dấu"
    goc.mkdir()
    (goc / "config.yaml").write_text(yaml.safe_dump({"asr": {"engine": "funasr"}}), encoding="utf-8")
    cfg = load_config(goc / "config.yaml")
    monkeypatch.setattr(m_asr, "_funasr", funasr)
    monkeypatch.setattr(m_asr, "_whisper", whisper)
    l1 = Luot1(MAU, goc / "_work" / "v", cfg, "VD0001", goc / "1. Can dich", in_ra=lambda d: None)
    l1.thu_muc.mkdir(parents=True)
    l1.kiem_tra()
    return l1


def test_L13_funasr_ra_0_cau_thi_thu_whisper(tmp_path, monkeypatch):
    from vietdub.asr import AsrSeg

    def fun(wav, cfg, cd=None):
        if cd is not None:
            cd.update(so_muc=1, so_chu=0)
        return []

    def whi(wav, cfg, cd=None):
        return [AsrSeg(0.4, 2.6, "陛下臣有要事禀报"), AsrSeg(2.9, 4.7, "你们先退下吧")]

    l1 = _luot1(tmp_path, monkeypatch, fun, whi)
    ghi_chu = l1.nghe_tieng()
    assert "2 câu nói (bằng whisper; funasr ra 0 câu)" == ghi_chu
    assert len(json.loads((l1.thu_muc / "nghe_tieng.json").read_text(encoding="utf-8"))) == 2
    cd = json.loads((l1.thu_muc / "nghe_tieng_chan_doan.json").read_text(encoding="utf-8"))
    assert cd["funasr"]["so_cau"] == 0 and cd["funasr"]["so_muc"] == 1 and cd["whisper"]["so_cau"] == 2


def test_L14_ca_hai_ra_0_cau_thi_canh_bao(tmp_path, monkeypatch):
    l1 = _luot1(tmp_path, monkeypatch, lambda w, c, cd=None: [], lambda w, c, cd=None: [])
    ghi_chu = l1.nghe_tieng()
    assert ghi_chu.startswith("0 câu nói — CẢNH BÁO")
    assert json.loads((l1.thu_muc / "nghe_tieng.json").read_text(encoding="utf-8")) == []


def test_L15_chua_cai_bo_nghe_tieng_thi_can_xem(tmp_path, monkeypatch):
    from vietdub.core.luot1 import LoiCanXem

    def thieu(w, c, cd=None):
        raise ImportError("No module named 'funasr'")

    l1 = _luot1(tmp_path, monkeypatch, thieu, thieu)
    with pytest.raises(LoiCanXem, match="Chưa cài bộ nhận dạng giọng nói"):
        l1.nghe_tieng()
