"""Kiểm thử GĐ2 phần 2.4 — dịch ngoài (ChatGPT / Claude) khứ hồi trọn vẹn: S12, S17–S20 (mục 13.1 bản mô tả).

Chạy ứng dụng THẬT như tiến trình riêng: quét chữ thật, giọng thử (test_tone), ghép video thật bằng ffmpeg.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from conftest import GOC_REPO  # noqa: F401
from test_gd2_luot1 import _tha_that

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")
THAT = {"dieu_phoi": {"che_do": "that"}, "asr": {"engine": "tat"}, "tts": {"engine": "test_tone"}}
VI = {1: "Bệ hạ, thần có việc gấp cần bẩm báo.", 2: "Các ngươi lui xuống trước đi.",
      3: "Chuyện này hệ trọng, không được để lộ ra ngoài.", 4: "Sáng mai lên triều rồi bàn tiếp."}


def _mo(tao_mt, ten="Tập 01 – Phim thử.mp4"):
    mt = tao_mt(THAT)
    mt.mo()
    _tha_that(mt, ten)
    v = mt.cho_tt(ten, "cho_ban_dich", 180)
    return mt, ten, v


def _luu(mt, ten_file: str, noi_dung: str | bytes) -> None:
    """Lưu file vào '2. Da dich' giống fen: ghi ở ngoài rồi chuyển vào một lần."""
    ngoai = mt.goc / "_ngoai"
    ngoai.mkdir(exist_ok=True)
    f = ngoai / ten_file
    f.write_bytes(noi_dung if isinstance(noi_dung, bytes) else noi_dung.encode("utf-8"))
    os.replace(f, mt.goc / "2. Da dich" / ten_file)


def _excel_dich(mt, v, ten_moi: str, bo: set[int] = frozenset(), sua=None) -> None:
    """Giả làm AI: mở file cần dịch, điền TIENG_VIET, lưu thành tên KHÁC (AI hay đổi tên file)."""
    import openpyxl
    goc = next((mt.goc / "1. Can dich").glob(f"*[[]{v['ma_phim']}[]].xlsx"))
    wb = openpyxl.load_workbook(goc)
    ws = wb["DICH"]
    for r in range(2, ws.max_row + 1):
        i = ws.cell(r, 1).value
        if i not in bo:
            ws.cell(r, 5).value = VI[i]
        ws.cell(r, 2).value = "00:99:99"            # AI làm hỏng cột thời gian: không được ảnh hưởng
    if sua:
        sua(ws)
    tam = mt.goc / "_ngoai"
    tam.mkdir(exist_ok=True)
    wb.save(tam / ten_moi)
    os.replace(tam / ten_moi, mt.goc / "2. Da dich" / ten_moi)


def _thoi_luong(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of",
                        "json", str(p)], capture_output=True, text=True)
    d = json.loads(r.stdout)
    return float(d["format"]["duration"]), sorted(s["codec_type"] for s in d["streams"])


# ============================== S17: khứ hồi, AI đổi tên file ==============================
def test_S17_khu_hoi_tron_ven_ai_doi_ten_file(tao_mt):
    mt, ten, v = _mo(tao_mt)
    _excel_dich(mt, v, "translated (1).xlsx")                         # tên không còn mã phim, không còn tên phim
    x = mt.cho_tt(ten, "xong", 240)
    assert x["loi"] == ""
    tp = mt.ra / "Tập 01 – Phim thử_VI.mp4"
    assert tp.exists(), sorted(p.name for p in mt.ra.iterdir())
    dai, luong = _thoi_luong(tp)
    assert abs(dai - 10.0) < 0.5 and luong == ["audio", "video"]
    assert (mt.ra / "Tập 01 – Phim thử.vi.srt").exists()
    assert "Bệ hạ, thần có việc gấp" in (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert (mt.goc / "2. Da dich" / "_da_dung" / "translated (1).xlsx").exists()
    assert not (mt.goc / "2. Da dich" / "translated (1).xlsx").exists()
    assert (mt.vgoc / "_da_xu_ly" / ten).exists()
    log = [d for _, d in mt.chay_log(mt.thu_muc_cua(ten))]
    for b in ("kiem_tra", "quet_chu", "xuat_can_dich"):
        assert log.count(f"XONG {b}") == 1, f"lượt 2 không được làm lại {b}"
    for b in ("tao_giong", "xep_giong", "tron_am", "phu_de", "ghep"):
        assert log.count(f"XONG {b}") == 1


# ============================== S18: chữ (.txt), nhiều phần, lời chào của AI ==============================
def test_S18_txt_nhieu_phan_lan_loi_chao(tao_mt):
    mt, ten, v = _mo(tao_mt)
    _luu(mt, "phan 1.txt", f"Chào bạn! Đây là bản dịch phần 1:\n[{v['ma_phim']}]\n1 | {VI[1]}\n2 | {VI[2]}\n\n"
                           "Ghi chú:\n1. Tôi giữ xưng hô cổ trang.\n2. Tên riêng dịch Hán-Việt.\n")
    _luu(mt, "phan 2.txt", f"Phần 2 đây:\n| ID | Tiếng Việt |\n|---|---|\n| 3 | {VI[3]} |\n| 4 | {VI[4]} |\n"
                           "Chúc bạn làm phim vui!")
    mt.cho_tt(ten, "xong", 240)
    bd = json.loads((mt.thu_muc_cua(ten) / "ban_dich.json").read_text(encoding="utf-8"))
    assert {k: x["vi"] for k, x in bd["cau"].items()} == {str(k): x for k, x in VI.items()}, \
        "lời ghi chú đánh số của AI không được ghi đè câu 1, 2"


# ============================== S19: thiếu câu, rồi bổ sung ==============================
def test_S19_thieu_cau_roi_bo_sung(tao_mt):
    mt, ten, v = _mo(tao_mt)
    _luu(mt, "phan 1.txt", f"[{v['ma_phim']}]\n1 | {VI[1]}\n2 | {VI[2]}\n")
    x = mt.cho(lambda: (lambda y: y if "còn thiếu" in y["ghi_chu"] else None)(mt.v(ten)), 60,
               "không báo còn thiếu câu")
    assert x["trang_thai"] == "cho_ban_dich" and "Đã nhận 2/4 câu, còn thiếu ID 3–4" in x["ghi_chu"], x["ghi_chu"]
    _luu(mt, "phan 2.txt", f"[{v['ma_phim']}]\n3 | {VI[3]}\n4 | {VI[4]}\n")
    mt.cho_tt(ten, "xong", 240)
    assert sorted(p.name for p in (mt.goc / "2. Da dich" / "_da_dung").iterdir()) == ["phan 1.txt", "phan 2.txt"]


# ============================== S12: bản dịch có lỗi ==============================
def test_S12_ban_dich_loi_bao_tung_dong_chua_chay_luot_2(tao_mt):
    mt, ten, v = _mo(tao_mt)
    _luu(mt, "hong.xlsx", os.urandom(3000))                         # file hỏng
    _luu(mt, f"loi [{v['ma_phim']}].txt", f"1 | {VI[1]}\n1 | Một câu khác hẳn.\n2 | {VI[2]}\n3 | {VI[3]}\n"
                                          f"4 | {VI[4]}\n99 | Câu không có trong phim.\n")
    x = mt.cho(lambda: (lambda y: y if "lỗi" in y["ghi_chu"] else None)(mt.v(ten)), 60, "không báo lỗi bản dịch")
    assert x["trang_thai"] == "cho_ban_dich", "có lỗi nặng thì chưa được chạy lượt 2"
    bc = mt.goc / "2. Da dich" / f"Tập 01 – Phim thử [{v['ma_phim']}].kiem_tra.xlsx"
    assert bc.exists()
    import openpyxl
    noi = " ".join(str(c) for r in openpyxl.load_workbook(bc).active.iter_rows(values_only=True) for c in r if c)
    assert "ID 1 có 2 bản dịch khác nhau" in noi and "99" in noi
    van_de = (mt.goc / "2. Da dich" / "_VIETDUB_CHUA_NHAN_RA.txt").read_text(encoding="utf-8")
    assert "hong.xlsx" in van_de
    # fen sửa file rồi lưu lại -> chạy tiếp
    _luu(mt, f"loi [{v['ma_phim']}].txt", "\n".join(f"{i} | {s}" for i, s in VI.items()))
    mt.cho_tt(ten, "xong", 240)
    assert not bc.exists(), "xong rồi thì xóa báo cáo lỗi cũ"


# ============================== S20: không nhận ra / khớp 2 video ==============================
def test_S20_khong_doan_bua_khi_khop_2_video(tao_mt):
    mt = tao_mt(THAT)
    mt.mo()
    for t in ("Phim A.mp4", "Phim B.mp4"):
        _tha_that(mt, t)
    mt.cho_tt("Phim A.mp4", "cho_ban_dich", 180)
    mt.cho_tt("Phim B.mp4", "cho_ban_dich", 180)
    _luu(mt, "ban dich.txt", "\n".join(f"{i} | {s}" for i, s in VI.items()))   # không mã, không tên: khớp cả 2
    van_de = mt.goc / "2. Da dich" / "_VIETDUB_CHUA_NHAN_RA.txt"
    mt.cho(lambda: van_de.exists() and "khớp 2 video" in van_de.read_text(encoding="utf-8"), 60,
           "không báo file khớp 2 video")
    assert mt.tt("Phim A.mp4") == "cho_ban_dich" and mt.tt("Phim B.mp4") == "cho_ban_dich"
    # fen đổi tên file có tên phim -> nhận ra đúng Phim B
    os.replace(mt.goc / "2. Da dich" / "ban dich.txt", mt.goc / "2. Da dich" / "Phim B - ban dich.txt")
    mt.cho_tt("Phim B.mp4", "xong", 240)
    assert mt.tt("Phim A.mp4") == "cho_ban_dich"
    mt.cho(lambda: not van_de.exists(), 30, "hết vấn đề mà vẫn còn file báo")


def test_S22_ffmpeg_in_nhieu_dong_loi_khong_treo(tmp_path):
    """Lỗi 2.4 trên Windows của GitHub: ghép video treo ở 77% vì ffmpeg in nhiều dòng ra stderr mà không ai đọc.
    Ở đây cho ffmpeg in ~300 KB ra stderr (bộ lọc showinfo in mỗi khung một dòng — vượt cả ống 64 KB của Linux):
    phải chạy xong. Bản trước khi sửa bị treo ở test này."""
    import sys
    import threading
    sys.path.insert(0, str(GOC_REPO))
    from vietdub.ffmpeg_tools import run_ffmpeg
    kq = {}
    t = threading.Thread(target=lambda: kq.update(r=run_ffmpeg(
        "ffmpeg", ["-f", "lavfi", "-i", "testsrc=duration=40:size=160x120:rate=25", "-vf", "showinfo",
                   "-f", "null", "-"], tmp_path, 40.0)), daemon=True)
    t.start()
    t.join(60)
    assert not t.is_alive(), "ffmpeg bị treo"
    assert kq["r"][0] == 0


# ============================== S23: file dịch từ bản KIEM_TRA (mã lạ VD9000) ==============================
def test_S23_ma_la_thi_nhan_theo_ten_file(tao_mt):
    """Máy fen 08/12: dịch file Excel do KIEM_TRA xuất (mã VD9000), đặt tên '1.xlsx' cho video '1.mp4' (mã VD0001)
    -> bản 2.4 không nhận vì mã không khớp. Nay: mã không thuộc video nào thì xét tên file."""
    mt, ten, v = _mo(tao_mt, "1.mp4")

    def doi_ma(ws):
        wb = ws.parent
        for sh in wb.worksheets:
            for r in sh.iter_rows():
                for c in r:
                    if isinstance(c.value, str) and v["ma_phim"] in c.value:
                        c.value = c.value.replace(v["ma_phim"], "VD9000")
    _excel_dich(mt, v, "1.xlsx", sua=doi_ma)
    mt.cho_tt(ten, "xong", 240)


def test_S24_ma_cua_video_chua_toi_luot_thi_cho():
    """Mã phim của một video VietDub đang có (chưa tới lượt chờ bản dịch): KHÔNG gán sang video khác."""
    import sys
    sys.path.insert(0, str(GOC_REPO))
    from vietdub.core.ban_dich import DocKetQua, UngVien, nhan_ra
    doc = DocKetQua("ban dich.txt", dong=[(1, "Câu một.", ""), (2, "Câu hai.", "")], ma={"VD0002"})
    a = UngVien(1, "VD0001", "Phim A.mp4", {1: "一", 2: "二", 3: "三"})
    u, ly_do = nhan_ra(doc, [a], {"VD0001", "VD0002"})
    assert u is None and "chưa tới lượt" in ly_do
    u, ly_do = nhan_ra(doc, [a], {"VD0001"})                     # mã lạ: xét nội dung -> khớp Phim A
    assert u is a and "bỏ qua mã" in ly_do


# ============================== R01–R03: chạy lại video đã xong ==============================
def _xong(tao_mt):
    mt, ten, v = _mo(tao_mt)
    _excel_dich(mt, v, "ban dich.xlsx")
    mt.cho_tt(ten, "xong", 240)
    return mt, ten, v


def test_R01_long_tieng_lai_voi_cau_sua(tao_mt):
    """Fen sửa câu 2 -> thả file chỉ có câu 2 -> bấm 'Lồng tiếng lại': không quét chữ lại, câu khác giữ nguyên."""
    mt, ten, v = _xong(tao_mt)
    tm = mt.thu_muc_cua(ten)
    _luu(mt, "sua cau 2.txt", f"[{v['ma_phim']}]\n2 | Lui hết ra ngoài cho ta.\n")
    ma, kq = mt.bam(ten, "long_tieng_lai", "xong")
    assert ma == 200, kq
    x = mt.cho_tt(ten, "xong", 240)
    assert x["loi"] == ""
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert "Lui hết ra ngoài cho ta." in srt and "Các ngươi lui xuống" not in srt and VI[1] in srt
    log = [d for _, d in mt.chay_log(tm)]
    assert log.count("XONG quet_chu") == 1, "lồng tiếng lại không được quét chữ lại"
    assert log.count("XONG tao_giong") == 2 and log.count("XONG ghep") == 2
    assert (mt.vgoc / "_da_xu_ly" / ten).exists() and not (mt.vgoc / ten).exists()
    assert (mt.goc / "2. Da dich" / "_da_dung" / "sua cau 2.txt").exists()


def test_R02_lam_lai_tu_dau_tu_tra_ban_dich(tao_mt):
    mt, ten, v = _xong(tao_mt)
    ma, kq = mt.bam(ten, "lam_lai", "xong")
    assert ma == 200, kq
    mt.cho_tt(ten, ("cho", "dang_xu_ly", "cho_ban_dich"), 30)
    assert (mt.goc / "2. Da dich" / "ban dich.xlsx").exists() or \
        (mt.goc / "2. Da dich" / "_da_dung" / "ban dich.xlsx").exists()
    mt.cho_tt(ten, "xong", 300)                               # quét chữ lại -> tự nhận lại bản dịch -> xong
    log = [d for _, d in mt.chay_log(mt.thu_muc_cua(ten))]
    assert log.count("XONG quet_chu") == 1                    # thư mục tạm mới: chỉ có lần chạy lại
    assert (mt.goc / "2. Da dich" / "_da_dung" / "ban dich.xlsx").exists()


def test_R03_da_don_tam_thi_chi_con_lam_lai_tu_dau(tao_mt):
    mt, ten, v = _xong(tao_mt)
    assert {n["ma"] for n in mt.v(ten)["nut"]} == {"don_dep", "lam_lai", "long_tieng_lai", "sua_quet_chu",
                                                   "an_khoi_ds"}
    assert mt.bam(ten, "don_dep", "xong")[0] == 200
    assert {n["ma"] for n in mt.v(ten)["nut"]} == {"lam_lai", "an_khoi_ds"}
    ma, kq = mt.bam(ten, "long_tieng_lai", "xong")
    assert ma == 409
