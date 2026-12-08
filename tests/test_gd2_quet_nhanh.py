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


# ============================== L16, L17: tách dòng tiêu đề khỏi phụ đề ==============================
TIEU_DE = GOC_REPO / "mau" / "video_mau_tieu_de.mp4"


def test_L16_bo_dong_tieu_de_gop_phu_de_2_dong():
    """Như phim của fen (08/12): dòng tiêu đề chữ to nằm ngay trên phụ đề, hiện/tắt CÙNG LÚC với câu 1.
    Fen chốt phương án c: bỏ tiêu đề. Phụ đề dài xuống 2 dòng vẫn phải gộp thành 1 câu."""
    segs, tk = _quet(TIEU_DE)
    assert [s.text for s in segs] == ["那是也不看看是谁的儿子", "爹您先别骄傲", "今日能不能活着回来还不一定呢"], \
        [s.text for s in segs]
    assert tk["so_dong_bo"] == 1 and "王总在东山准备做团购" in tk["vi_du_bo"][0]
    # hộp che của câu 1 chỉ bao dòng phụ đề, không bao dòng tiêu đề (tiêu đề giữ nguyên chữ Trung)
    assert segs[0].bbox[1] > 0.84, segs[0].bbox
    gom, _ = _quet(TIEU_DE, bo_chu_ngoai_phu_de=False)       # tắt được, quay về cách cũ
    assert gom[0].text == "王总在东山准备做团购那是也不看看是谁的儿子"


def test_L17_chia_cau_cac_truong_hop_khac():
    from vietdub.config import DEFAULTS
    from vietdub.ocr import _chia_cau
    oc = DEFAULTS["ocr"]
    pd = lambda chu: (0.86, 0.92, 0.5 - 0.018 * len(chu), 0.5 + 0.018 * len(chu), chu)       # phụ đề, cỡ thường
    tren = lambda chu: (0.74, 0.80, 0.5 - 0.018 * len(chu), 0.5 + 0.018 * len(chu), chu)     # dòng trên, cùng cỡ
    cau = [(1, 2.5, "第一句"), (3, 4.5, "第二句话"), (5, 6.5, "第三句"), (7, 7.8, "第四句话呢")]
    khung = []
    for k in range(48):                                           # 12 giây, 4 khung/giây
        t, dong = k / 4, []
        if 0 <= t < 8:
            dong.append(tren("片头字幕一直在"))                     # chữ trên hình nằm suốt 8 giây, lệch giờ phụ đề
        dong += [pd(c) for a, b, c in cau if a <= t < b]
        if 9 <= t < 11:
            dong.append(tren("换个位置的字幕"))                     # cùng cỡ, chỗ khác, không có phụ đề nào: giữ
        khung.append((t, dong or None))
    tk: dict = {}
    out = _chia_cau(khung, 4.0, oc, False, 12.0, tk)
    assert [s.text for s in out] == [c for _, _, c in cau] + ["换个位置的字幕"], [s.text for s in out]
    assert tk["so_dong_bo"] == 1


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
    assert ghi_chu == ("2 câu nói (bằng whisper; funasr (Hugging Face) ra 0 câu, funasr (ModelScope) ra 0 câu)")
    assert len(json.loads((l1.thu_muc / "nghe_tieng.json").read_text(encoding="utf-8"))) == 2
    cd = json.loads((l1.thu_muc / "nghe_tieng_chan_doan.json").read_text(encoding="utf-8"))
    assert cd["funasr (Hugging Face)"]["so_cau"] == 0 and cd["funasr (Hugging Face)"]["so_muc"] == 1
    assert cd["whisper"]["so_cau"] == 2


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


# ============================== L18–L20: tách âm thanh ==============================
def _video_am(tmp_path: Path, ten: str, loc: str, them: list[str] | None = None) -> Path:
    """Video mẫu với âm thanh được biến đổi bằng bộ lọc ffmpeg `loc`."""
    import subprocess
    ra = tmp_path / ten
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(MAU), *(them or []), "-filter_complex", loc,
                    "-map", "0:v", "-map", "[a]", *(["-map", "[b]"] if "[b]" in loc else []), "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "96k", str(ra)], check=True)
    return ra


def _do_db(wav: Path) -> float:
    import wave

    import numpy as np
    with wave.open(str(wav)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32767
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)


def _luot1_video(tmp_path, monkeypatch, video: Path, nghe=None):
    l1 = _luot1(tmp_path, monkeypatch, nghe or (lambda w, c, cd=None: []), lambda w, c, cd=None: [])
    l1.video = video
    (l1.thu_muc / "xong_kiem_tra").unlink(missing_ok=True)
    l1.kiem_tra()
    return l1


@pytest.mark.parametrize("ten,loc,cach", [
    ("dao_pha.mp4", "[0:a]pan=stereo|c0=c0|c1=-1*c0[a]", "chỉ lấy kênh trái"),       # lỗi phim 大唐 (08/12)
    ("binh_thuong.mp4", "[0:a]pan=stereo|c0=c0|c1=c0[a]", "gộp các kênh"),
    ("hai_luong.mp4", "[0:a]volume=0[a];[0:a]acopy[b]", "gộp các kênh"),              # luồng 1 câm, luồng 2 có tiếng
])
def test_L18_tach_am_thanh_khong_bi_cam(tmp_path, monkeypatch, ten, loc, cach):
    video = _video_am(tmp_path, ten, loc)
    nghe_duoc = {}

    def fun(wav, cfg, cd=None):
        nghe_duoc["db"] = _do_db(Path(wav))
        return []

    l1 = _luot1_video(tmp_path, monkeypatch, video, fun)
    l1.nghe_tieng()
    assert nghe_duoc["db"] > -35, f"bộ nghe tiếng nhận âm thanh gần như câm ({nghe_duoc['db']:.1f} dB)"
    import json as _j
    info = _j.loads((l1.thu_muc / "am_thanh_cach_tach.json").read_text(encoding="utf-8"))
    assert info["cach"].startswith(cach), info
    if ten == "hai_luong.mp4":
        assert info["luong_chon"] == 1


def test_L19_am_thanh_im_lang_bao_ro(tmp_path, monkeypatch):
    video = _video_am(tmp_path, "cam.mp4", "[0:a]volume=0[a]")

    def khong_duoc_goi(w, c, cd=None):
        raise AssertionError("âm thanh im lặng thì không cần chạy bộ nghe tiếng")

    l1 = _luot1_video(tmp_path, monkeypatch, video, khong_duoc_goi)
    assert "âm thanh của video gần như im lặng" in l1.nghe_tieng()


def test_L20_funasr_ra_chu_rac_thi_thu_nguon_khac_va_nho(tmp_path, monkeypatch):
    """Máy fen 08/12: FunASR tải từ Hugging Face nghe giọng Trung ra 'Before nine four k can do...'.
    Phải coi là hỏng, thử nguồn ModelScope; nguồn nào đúng thì lần sau thử nó trước."""
    from vietdub.asr import AsrSeg
    goi = []

    def fun(wav, cfg, cd=None):
        goi.append(cfg["asr"]["hub"])
        if cfg["asr"]["hub"] == "hf":
            return [AsrSeg(0.4, 9.5, " Before nine four k can do our three free ir, four child in")]
        return [AsrSeg(0.4, 2.6, "陛下臣有要事禀报"), AsrSeg(2.9, 4.7, "你们先退下吧")]

    l1 = _luot1(tmp_path, monkeypatch, fun, lambda w, c, cd=None: [])
    ghi_chu = l1.nghe_tieng()
    assert ghi_chu.startswith("2 câu nói (bằng funasr (ModelScope); funasr (Hugging Face) ra chữ không phải tiếng"), \
        ghi_chu
    assert goi == ["hf", "ms"]
    tot = json.loads((l1.cfg["work_dir"] / "nghe_tieng_cach_tot.json").read_text(encoding="utf-8"))
    assert tot["dong_co"] == "funasr" and tot["hub"] == "ms"
    goi.clear()
    (l1.thu_muc / "nghe_tieng.json").unlink()
    l1.nghe_tieng()                                   # video sau: thử ngay nguồn đã đúng
    assert goi == ["ms"]
