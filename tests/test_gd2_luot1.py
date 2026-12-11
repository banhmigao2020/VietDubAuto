"""Kiểm thử GĐ2 phần 2.2a — lượt 1 THẬT (quét chữ thật bằng RapidOCR trên video mẫu, nghe tiếng tắt).

Chạy ứng dụng thật như tiến trình riêng, đường dẫn có dấu. Cần ffmpeg + rapidocr-onnxruntime.
"""
from __future__ import annotations

import difflib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from conftest import GOC_REPO

VIDEO_MAU = GOC_REPO / "mau" / "video_mau_10s.mp4"
CAU_MAU = [x["tieng_trung"] for x in json.loads(VIDEO_MAU.with_suffix(".json").read_text(encoding="utf-8"))]
THAT = {"dieu_phoi": {"che_do": "that"}, "asr": {"engine": "tat"}}

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


def _tha_that(mt, ten: str, nguon: Path = VIDEO_MAU) -> Path:
    ngoai = mt.goc / "_ngoai"
    ngoai.mkdir(exist_ok=True)
    f = ngoai / ten
    shutil.copyfile(nguon, f)
    dich = mt.vgoc / ten
    os.replace(f, dich)
    return dich


def _video_dai(thu_muc: Path, lap: int) -> Path:
    """Video mẫu lặp lại `lap` lần (10 giây x lap)."""
    ra = thu_muc / f"mau_{lap * 10}s.mp4"
    if not ra.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", str(lap - 1), "-i", str(VIDEO_MAU),
                        "-c", "copy", str(ra)], check=True)
    return ra


def _giong(a: str, b: str) -> float:
    bo = "，。！？ "
    return difflib.SequenceMatcher(None, "".join(c for c in a if c not in bo),
                                   "".join(c for c in b if c not in bo)).ratio()


def _dem(log, dong: str) -> int:
    if dong == "KHOI_DONG":
        return sum(1 for _, d in log if d.startswith("KHOI_DONG "))
    return sum(1 for _, d in log if d == dong)


# ============================== L01 (S01 bản nhẹ + S21) ==============================
def test_L01_luot_1_that_den_cho_ban_dich(tao_mt):
    import openpyxl
    mt = tao_mt(THAT)
    mt.mo()
    ten_a, ten_b = "Tập 01 – Phim thử (bản đẹp).mp4", "Tập 02.mp4"
    _tha_that(mt, ten_a)
    _tha_that(mt, ten_b)
    va = mt.cho_tt(ten_a, "cho_ban_dich", 180)
    vb = mt.cho_tt(ten_b, "cho_ban_dich", 180)        # A đang chờ bản dịch không chặn B (S21)
    assert va["loi"] == "" and [n["ma"] for n in va["nut"]] == ["loai_bo", "dich_ai"]
    assert "1. Can dich" in va["ghi_chu"]
    assert (mt.vgoc / ten_a).exists(), "lượt 1 không được chuyển video gốc đi (lượt 2 còn cần)"

    can_dich = mt.goc / "1. Can dich"
    xlsx = can_dich / f"Tập 01 – Phim thử (bản đẹp) [{va['ma_phim']}].xlsx"
    txt = xlsx.with_suffix(".txt")
    assert xlsx.exists() and txt.exists(), sorted(p.name for p in can_dich.iterdir())
    assert (can_dich / f"Tập 02 [{vb['ma_phim']}].xlsx").exists()
    assert va["ma_phim"] != vb["ma_phim"]

    wb = openpyxl.load_workbook(xlsx)
    assert wb.sheetnames == ["DICH", "HUONG_DAN", "THONG_TIN"]
    hang = list(wb["DICH"].iter_rows(values_only=True))
    assert list(hang[0]) == ["ID", "THOI_GIAN", "TIENG_TRUNG", "SO_TIENG_TOI_DA", "TIENG_VIET", "GHI_CHU"]
    hang = hang[1:]
    assert len(hang) == 4, hang
    assert [h[0] for h in hang] == [1, 2, 3, 4]
    dung = sum(1 for c in CAU_MAU if max(_giong(c, h[2]) for h in hang) >= 0.6)
    assert dung >= 3, f"quét chữ chỉ đúng {dung}/4: {[h[2] for h in hang]}"
    assert all(h[4] is None for h in hang), "cột TIENG_VIET phải để trống"
    assert all(isinstance(h[3], int) and h[3] >= 1 for h in hang)
    huong_dan = "\n".join(str(r[0]) for r in wb["HUONG_DAN"].iter_rows(values_only=True) if r[0])
    assert f"[{va['ma_phim']}]" in huong_dan and "Tập 01 – Phim thử (bản đẹp)" in huong_dan
    noi_dung = txt.read_text(encoding="utf-8-sig")
    assert f"[{va['ma_phim']}]" in noi_dung and "===== PHẦN 1/1" in noi_dung and "\n1 | " in noi_dung

    tm = mt.thu_muc_cua(ten_a)
    tg = json.loads((tm / "thoi_gian.json").read_text(encoding="utf-8"))
    assert list(tg) == ["kiem_tra", "quet_chu", "nghe_tieng", "gop_cau", "xuat_can_dich"]
    assert (mt.tam / "thoi_gian_cac_buoc.csv").exists()
    log = mt.chay_log(tm)
    for b in tg:
        assert _dem(log, f"XONG {b}") == 1


# ============================== L03 ==============================
def test_L03_tam_dung_giua_quet_chu_roi_lam_tiep(tao_mt):
    mt = tao_mt({**THAT, "luot_1": {"doan_quet_giay": 20}})
    mt.mo()
    ten = "Phim dài.mp4"
    goc = _tha_that(mt, ten, _video_dai(mt.goc, 12))           # 120 giây = 6 đoạn 20 giây
    mt.cho_tt(ten, "dang_xu_ly", 60)
    tm = mt.thu_muc_cua(ten)
    mt.cho(lambda: _dem(mt.chay_log(tm), "XONG quet_chu_doan_0000") == 1, 120, "chưa quét xong đoạn đầu")
    ma, _ = mt.bam(ten, "tam_dung")
    assert ma == 200
    log = mt.chay_log(tm)
    assert _dem(log, "XONG quet_chu") == 0, "quét xong hết trước khi kịp tạm dừng — tăng độ dài video"
    da_xong = {d for _, d in log if d.startswith("XONG quet_chu_doan_")}
    # Tạm dừng xong là không còn chương trình nào (ffmpeg...) giữ file gốc: đổi tên được ngay
    tam = goc.with_name("đổi tên thử.mp4")
    for i in range(5):
        try:
            os.rename(goc, tam)
            break
        except OSError:
            if i == 4:
                raise
            time.sleep(0.5)
    os.rename(tam, goc)
    mt.bam(ten, "tiep_tuc")
    mt.cho_tt(ten, "cho_ban_dich", 180)
    log = mt.chay_log(tm)
    assert _dem(log, "KHOI_DONG") == 2
    for d in da_xong:
        assert _dem(log, d) == 1, f"{d} bị quét lại sau khi tiếp tục"
    for i in range(6):
        assert _dem(log, f"XONG quet_chu_doan_{i:04d}") == 1
    cau = json.loads((tm / "quet_chu.json").read_text(encoding="utf-8"))
    assert len(cau) == 48, f"phải có 48 câu (12 lần x 4), có {len(cau)}"


# ============================== L04 ==============================
def test_L04_video_hong_that(tao_mt):
    mt = tao_mt(THAT)
    mt.mo()
    ten = "Phim hỏng.mp4"
    ngoai = mt.goc / "_ngoai"
    ngoai.mkdir(exist_ok=True)
    (ngoai / ten).write_bytes(os.urandom(50_000))
    os.replace(ngoai / ten, mt.vgoc / ten)
    v = mt.cho_tt(ten, "loi_can_xem", 60)
    assert v["loi"].startswith("[Kiểm tra video] Video hỏng"), v["loi"]
    assert "→" in v["loi"], "thông báo phải có cách xử lý"
    assert v["so_lan_thu"] == 0
    assert _dem(mt.chay_log(mt.thu_muc_cua(ten)), "KHOI_DONG") == 1


# ============================== L05, L06 ==============================
def test_L05_loai_bo_khi_cho_ban_dich(tao_mt):
    mt = tao_mt(THAT)
    mt.mo()
    ten = "Phim bỏ.mp4"
    _tha_that(mt, ten)
    v = mt.cho_tt(ten, "cho_ban_dich", 180)
    tm = mt.thu_muc_cua(ten)
    ma, kq = mt.bam(ten, "loai_bo", "cho_ban_dich")
    assert ma == 200, kq
    mt.cho_tt(ten, "da_loai_bo", 30)
    assert (mt.vgoc / "_da_loai_bo" / ten).exists()
    cat = mt.vgoc / "_da_loai_bo" / "1. Can dich"
    assert (cat / f"Phim bỏ [{v['ma_phim']}].xlsx").exists() and (cat / f"Phim bỏ [{v['ma_phim']}].txt").exists()
    assert not any(f"[{v['ma_phim']}]" in p.name for p in (mt.goc / "1. Can dich").iterdir())
    assert not tm.exists()


def test_L06_mat_video_goc_khi_cho_ban_dich(tao_mt):
    mt = tao_mt(THAT)
    mt.mo()
    ten = "Phim mất.mp4"
    goc = _tha_that(mt, ten)
    mt.cho_tt(ten, "cho_ban_dich", 180)
    os.replace(goc, mt.goc / "_ngoai" / ten)
    v = mt.cho_tt(ten, "loi_can_xem", 30)
    assert "Không còn thấy file gốc" in v["loi"]


# ============================== L07, L08 (hàm riêng) ==============================
def test_L07_noi_doan_cau_vat_qua_ranh_gioi():
    sys.path.insert(0, str(GOC_REPO))
    from vietdub.config import DEFAULTS
    from vietdub.ocr import OcrSeg, noi_doan
    cfg = {"ocr": DEFAULTS["ocr"]}
    b = (0.3, 0.85, 0.4, 0.08)
    d0 = [OcrSeg(10.0, 12.0, "你们先退下吧。", b), OcrSeg(59.0, 60.0, "此事关系重大，", b)]
    d1 = [OcrSeg(60.0, 61.5, "此事关系重大，", b), OcrSeg(63.0, 64.0, "明日早朝再议。", b)]
    d2 = [OcrSeg(119.9, 120.0, "一", b)]                  # mảnh quá ngắn ở cuối: bỏ sau khi nối
    out = noi_doan([d0, d1, d2], cfg)
    assert [(s.start, s.end, s.text) for s in out] == [
        (10.0, 12.0, "你们先退下吧。"), (59.0, 61.5, "此事关系重大，"), (63.0, 64.0, "明日早朝再议。")]


def test_L08_xep_manh_chu_cung_dong_trai_sang_phai():
    sys.path.insert(0, str(GOC_REPO))
    from vietdub.ocr import _xep_thu_tu
    # (y0, x0, x1, y1, chữ): mảnh bên phải nằm cao hơn 1 điểm ảnh — bản cũ đảo thành '臣有要事报。陛下，'
    keep = [(0.851, 0.30, 0.40, 0.92, "陛下，"), (0.850, 0.39, 0.62, 0.92, "臣有要事报。"),
            (0.70, 0.35, 0.60, 0.77, "第一行")]
    assert "".join(k[4] for k in _xep_thu_tu(keep)) == "第一行陛下，臣有要事报。"


# ============================== L09 ==============================
def test_L09_kiem_tra_bat(tmp_path):
    import yaml
    goc = tmp_path / "Thư mục kiểm tra"
    goc.mkdir()
    (goc / "config.yaml").write_text(yaml.safe_dump({"asr": {"engine": "tat"}}, allow_unicode=True),
                                     encoding="utf-8")
    ra = goc / "kq.txt"
    video = _video_dai(goc, 3)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-m", "tools.kiem_tra", "--config", str(goc / "config.yaml"), "--ra", str(ra),
                        str(video)], cwd=str(GOC_REPO), env=env, capture_output=True, timeout=600)
    out = r.stdout.decode("utf-8", "replace")
    assert r.returncode == 0, out + r.stderr.decode("utf-8", "replace")
    kq = ra.read_text(encoding="utf-8-sig")
    assert "KẾT LUẬN: ĐẠT HẾT" in kq
    assert "khớp 4/4" in kq or "khớp 3/4" in kq
    assert "giây/phút phim" in kq
    assert (goc / "1. Can dich" / "mau_30s [VD9000].xlsx").exists()


@pytest.mark.skipif(os.name != "nt", reason="chỉ chạy trên Windows")
def test_L10_chay_that_file_KIEM_TRA_bat(tmp_path):
    """Chạy đúng KIEM_TRA.bat như fen (cmd, chcp 65001), kéo thả video tên có dấu vào."""
    goc = tmp_path / "Thư mục thử có dấu"
    goc.mkdir()
    for ten in ("vietdub", "tools", "mau"):
        shutil.copytree(GOC_REPO / ten, goc / ten, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(GOC_REPO / "KIEM_TRA.bat", goc / "KIEM_TRA.bat")
    shutil.copy(GOC_REPO / "TIM_PYTHON.bat", goc / "TIM_PYTHON.bat")
    import yaml
    (goc / "config.yaml").write_text(yaml.safe_dump({"asr": {"engine": "tat"}}, allow_unicode=True),
                                     encoding="utf-8")
    video = goc / "Tập 01 – Quyền Thần.mp4"
    shutil.copyfile(VIDEO_MAU, video)
    env = dict(os.environ, VIETDUB_PY=sys.executable)
    env.pop("PYTHONPATH", None)
    # Giống Explorer khi kéo thả: đường dẫn .bat và video đều có dấu + khoảng trắng, mỗi cái trong ngoặc kép
    r = subprocess.run(f'cmd /s /c ""{goc / "KIEM_TRA.bat"}" "{video}""', cwd=str(goc), env=env,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    kq = goc / "kiem_tra_ket_qua.txt"
    assert kq.exists(), out
    noi_dung = kq.read_text(encoding="utf-8-sig")
    assert "KẾT LUẬN: ĐẠT HẾT" in noi_dung, noi_dung + "\n" + out
    assert (goc / "1. Can dich" / "Tập 01 – Quyền Thần [VD9000].xlsx").exists(), noi_dung
