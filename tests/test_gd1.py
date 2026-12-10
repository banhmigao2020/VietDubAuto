"""Kiểm thử GĐ1 — đúng các kịch bản ở mục 13.1 bản mô tả (docs/GD0_mo_ta.md).

Tên test bắt đầu bằng mã kịch bản (S01..S16, P1..P7 là kịch bản phụ) để bảng kết quả dễ đối chiếu.
Mọi test chạy ứng dụng THẬT như tiến trình riêng, đường dẫn có dấu tiếng Việt và khoảng trắng.
"""
from __future__ import annotations

import socket
import time

import pytest

from conftest import LA_WINDOWS, con_song, giet_cung

CAC_BUOC = ["kiem_tra", "quet_chu", "nghe_tieng", "ho_so", "dich", "tao_giong", "tron_am", "ghep"]


def _dem(log, dong: str) -> int:
    """Đếm dòng nhật ký: khớp CHÍNH XÁC, riêng 'KHOI_DONG' thì khớp đầu dòng (sau đó có pid)."""
    if dong == "KHOI_DONG":
        return sum(1 for _, d in log if d.startswith("KHOI_DONG "))
    return sum(1 for _, d in log if d == dong)


def _moi_buoc_xong_dung_mot_lan(log) -> None:
    for b in CAC_BUOC:
        assert _dem(log, f"XONG {b}") == 1, f"bước {b} xong {_dem(log, f'XONG {b}')} lần (phải đúng 1)"
    for d in range(4):
        assert _dem(log, f"XONG quet_chu_doan_{d}") == 1, f"đoạn quét {d} bị làm lại"


# ============================== S01, S16 ==============================
def test_S01_chay_tron_mot_video_moi(mt):
    mt.mo()
    ten = "Phim thử số 1 (bản đẹp).mp4"
    mt.tha(ten, giay_moi_buoc=0.1)
    v = mt.cho_tt(ten, "xong", 30)
    assert v["loi"] == "" and v["ghi_chu"] == ""
    assert (mt.ra / "Phim thử số 1 (bản đẹp).vi.mp4").exists(), "không có video thành phẩm"
    assert not (mt.vgoc / ten).exists(), "video gốc chưa được chuyển đi"
    assert (mt.vgoc / "_da_xu_ly" / ten).exists(), "video gốc không nằm trong _da_xu_ly"
    _moi_buoc_xong_dung_mot_lan(mt.chay_log(mt.thu_muc_cua(ten)))


def test_S16_duong_dan_co_dau_va_khoang_trang(mt):
    assert "Thư mục thử có dấu" in str(mt.goc)
    mt.mo()
    ten = "Tập 01 – Quyền Thần Chấp Tâm (bản đẹp).mp4"
    mt.tha(ten, giay_moi_buoc=0.05)
    mt.cho_tt(ten, "xong", 30)
    assert (mt.ra / "Tập 01 – Quyền Thần Chấp Tâm (bản đẹp).vi.mp4").exists()
    assert (mt.vgoc / "_da_xu_ly" / ten).exists()


# ============================== S02 ==============================
def test_S02_tha_3_video_hien_ngay_va_chay_dung_thu_tu(mt):
    mt.mo()
    ten = ["Phim A.mp4", "Phim B.mp4", "Phim C.mp4"]
    for t in ten:
        mt.tha(t, giay_moi_buoc=0.3)
        mt.cho(lambda t=t: mt.v(t) is not None, 3, f"'{t}' không hiện trên bảng trong 3 giây sau khi thả")
        time.sleep(0.8)
    for t in ten:
        mt.cho_tt(t, "xong", 60)
    bd = [mt.v(t)["bat_dau_luc"] for t in ten]
    assert bd[0] < bd[1] < bd[2], f"không chạy đúng thứ tự thả: {bd}"


# ============================== S03, S04 ==============================
def _chay_A_roi_tam_dung(mt):
    mt.mo()
    mt.tha("Dài A.mp4", giay_moi_buoc=0.8)
    mt.cho_tt("Dài A.mp4", "dang_xu_ly", 15)
    mt.tha("Ngắn B.mp4", giay_moi_buoc=0.1)
    mt.cho_tt("Ngắn B.mp4", "cho", 10)
    thu_muc = mt.thu_muc_cua("Dài A.mp4")
    mt.cho(lambda: _dem(mt.chay_log(thu_muc), "XONG nghe_tieng") == 1, 20, "A chưa xong 3 bước đầu")
    ma, kq = mt.bam("Dài A.mp4", "tam_dung", "dang_xu_ly")
    assert ma == 200 and kq["ok"], kq
    return time.time(), thu_muc


def test_S03_tam_dung_thi_video_ke_chay_ngay(mt):
    t0, thu_muc = _chay_A_roi_tam_dung(mt)
    mt.cho_tt("Ngắn B.mp4", ("dang_xu_ly", "xong"), 10)
    assert time.time() - t0 <= 10, "video kế không chạy trong 10 giây"
    assert mt.tt("Dài A.mp4") == "tam_dung"
    assert (thu_muc / "xong_kiem_tra").exists() and (thu_muc / "xong_nghe_tieng").exists(), "mất tiến độ đã lưu"
    mt.cho_tt("Ngắn B.mp4", "xong", 20)
    time.sleep(2)
    assert mt.tt("Dài A.mp4") == "tam_dung", "video đang tạm dừng tự chạy lại (không được phép)"


def test_S04_tiep_tuc_lam_tiep_tu_diem_da_luu(mt):
    _, thu_muc = _chay_A_roi_tam_dung(mt)
    mt.cho_tt("Ngắn B.mp4", "xong", 20)
    ma, kq = mt.bam("Dài A.mp4", "tiep_tuc", "tam_dung")
    assert ma == 200, kq
    mt.cho_tt("Dài A.mp4", "xong", 40)
    log = mt.chay_log(thu_muc)
    assert _dem(log, "KHOI_DONG") == 2
    _moi_buoc_xong_dung_mot_lan(log)


# ============================== S05 ==============================
def test_S05_loai_bo_video_dang_chay(mt):
    mt.mo()
    mt.tha("Bỏ A.mp4", giay_moi_buoc=0.8)
    (mt.vgoc / "kich_ban").mkdir(exist_ok=True)
    (mt.vgoc / "kich_ban" / "Bỏ A.xlsx").write_bytes(b"bang loi")
    mt.cho_tt("Bỏ A.mp4", "dang_xu_ly", 15)
    mt.tha("Kế B.mp4", giay_moi_buoc=0.1)
    mt.cho_tt("Kế B.mp4", "cho", 10)
    thu_muc = mt.thu_muc_cua("Bỏ A.mp4")
    mt.cho(lambda: _dem(mt.chay_log(thu_muc), "XONG quet_chu") == 1, 20, "A chưa chạy được 2 bước")

    ma, kq = mt.bam("Bỏ A.mp4", "loai_bo", "dang_xu_ly")
    t0 = time.time()
    assert ma == 200, kq
    mt.cho_tt("Kế B.mp4", ("dang_xu_ly", "xong"), 10)
    assert time.time() - t0 <= 10, "video kế không chạy trong 10 giây"
    assert mt.tt("Bỏ A.mp4") == "da_loai_bo"
    assert not (mt.vgoc / "Bỏ A.mp4").exists()
    assert (mt.vgoc / "_da_loai_bo" / "Bỏ A.mp4").exists()
    assert (mt.vgoc / "_da_loai_bo" / "kich_ban" / "Bỏ A.xlsx").exists(), "bảng lời đi kèm không được cất theo"
    assert not thu_muc.exists(), "dữ liệu tạm chưa bị xóa"
    time.sleep(2)
    assert mt.tt("Bỏ A.mp4") == "da_loai_bo", "video đã loại bỏ tự chạy lại (không được phép)"

    # ↩ Đưa lại hàng chờ
    mt.cho_tt("Kế B.mp4", "xong", 20)
    ma, kq = mt.bam("Bỏ A.mp4", "dua_lai", "da_loai_bo")
    assert ma == 200, kq
    assert (mt.vgoc / "kich_ban" / "Bỏ A.xlsx").exists(), "bảng lời không được đưa về"
    mt.cho_tt("Bỏ A.mp4", "xong", 40)
    assert (mt.vgoc / "_da_xu_ly" / "Bỏ A.mp4").exists()


# ============================== S06 ==============================
def test_S06_uu_tien_video_cuoi_hang_cho(mt):
    mt.mo()
    mt.tha("Đầu A.mp4", giay_moi_buoc=0.5)
    mt.cho_tt("Đầu A.mp4", "dang_xu_ly", 15)
    mt.tha("Giữa B.mp4", giay_moi_buoc=0.1)
    mt.cho_tt("Giữa B.mp4", "cho", 10)
    mt.tha("Cuối C.mp4", giay_moi_buoc=0.1)
    mt.cho_tt("Cuối C.mp4", "cho", 10)
    assert mt.v("Giữa B.mp4")["thu_tu"] == 1 and mt.v("Cuối C.mp4")["thu_tu"] == 2
    ma, kq = mt.bam("Cuối C.mp4", "uu_tien", "cho")
    assert ma == 200, kq
    assert mt.v("Cuối C.mp4")["thu_tu"] == 1 and mt.v("Giữa B.mp4")["thu_tu"] == 2
    assert mt.tt("Đầu A.mp4") == "dang_xu_ly", "ưu tiên không được ngắt video đang chạy"
    for t in ("Đầu A.mp4", "Giữa B.mp4", "Cuối C.mp4"):
        mt.cho_tt(t, "xong", 40)
    assert mt.v("Cuối C.mp4")["bat_dau_luc"] < mt.v("Giữa B.mp4")["bat_dau_luc"]


# ============================== S07 ==============================
def test_S07_tat_ngang_roi_mo_lai_lam_tiep(mt):
    app = mt.mo()
    mt.tha("Tắt ngang.mp4", giay_moi_buoc=0.8)
    mt.cho_tt("Tắt ngang.mp4", "dang_xu_ly", 15)
    thu_muc = mt.thu_muc_cua("Tắt ngang.mp4")
    mt.cho(lambda: _dem(mt.chay_log(thu_muc), "XONG quet_chu") == 1, 20, "chưa chạy được 2 bước")
    pid_con = mt.v("Tắt ngang.mp4")["pid"]
    assert pid_con and con_song(pid_con)

    giet_cung(app, ca_cay=False)                       # chỉ giết chương trình chính, như tắt ngang
    mt.cho(lambda: not con_song(pid_con), 8, "tiến trình xử lý mồ côi không tự thoát sau khi chương trình tắt")

    mt.mo()                                            # mở lại: không được báo lỗi khóa
    mt.cho_tt("Tắt ngang.mp4", "xong", 60)
    log = mt.chay_log(thu_muc)
    assert _dem(log, "KHOI_DONG") == 2
    _moi_buoc_xong_dung_mot_lan(log)


# ============================== S08 ==============================
def test_S08_mo_lan_hai_khong_chay_ban_thu_hai(mt):
    mt.mo()
    p2 = mt.mo(cho_san_sang=False)
    assert p2.wait(timeout=20) == 0, "bản thứ hai không tự thoát"
    log2 = (mt.goc / "ung_dung_1.log").read_text(encoding="utf-8", errors="replace")
    assert "đang chạy rồi" in log2, log2
    assert mt.ping() is not None, "bản đầu tiên bị ảnh hưởng"


def test_S08b_cong_bi_chuong_trinh_khac_chiem(tao_mt):
    m = tao_mt()
    s = socket.socket()
    s.bind(("127.0.0.1", m.cong))
    s.listen(1)
    try:
        p = m.mo(cho_san_sang=False)
        assert p.wait(timeout=30) == 2
        log = (m.goc / "ung_dung_0.log").read_text(encoding="utf-8", errors="replace")
        assert f"cổng {m.cong}" in log, log
    finally:
        s.close()


# ============================== S09 ==============================
def test_S09_video_hong_thi_can_xem_ngay_khong_thu_lai(mt):
    mt.mo()
    mt.tha("Hỏng.mp4", hong=True)
    v = mt.cho_tt("Hỏng.mp4", "loi_can_xem", 15)
    assert "hỏng" in v["loi"]
    time.sleep(4)                                       # lâu hơn mọi khoảng chờ thử lại (1, 2, 3 giây)
    assert mt.tt("Hỏng.mp4") == "loi_can_xem"
    assert _dem(mt.chay_log(mt.thu_muc_cua("Hỏng.mp4")), "KHOI_DONG") == 1, "video hỏng bị thử lại"
    nut = {n["ma"] for n in mt.v("Hỏng.mp4")["nut"]}
    assert nut == {"chay_tiep", "lam_lai", "loai_bo"}, nut


# ============================== S10 ==============================
def test_S10_loi_tam_thoi_thu_lai_3_lan_roi_dung(mt):
    mt.mo()
    ten = "Lỗi mãi.mp4"
    mt.tha(ten, giay_moi_buoc=0.05, loi={"kieu": "tam_thoi", "so_lan": 99, "o_buoc": "dich"})
    v = mt.cho_tt(ten, "loi_thu_lai", 15)
    assert "lần 1/3" in v["nhan"], v["nhan"]
    v = mt.cho_tt(ten, "loi_can_xem", 40)
    assert "Đã tự thử lại 3 lần" in v["loi"], v["loi"]
    log = mt.chay_log(mt.thu_muc_cua(ten))
    moc = [t for t, d in log if d.startswith("KHOI_DONG")]
    assert len(moc) == 4, f"chạy {len(moc)} lần (phải 1 lần đầu + 3 lần thử lại)"
    for i, cho in enumerate([1, 2, 3]):
        assert moc[i + 1] - moc[i] >= cho, f"lần thử lại {i + 1} đến sớm: cách {moc[i + 1] - moc[i]:.2f}s"
    time.sleep(4)
    assert _dem(mt.chay_log(mt.thu_muc_cua(ten)), "KHOI_DONG") == 4, "vẫn còn thử lại sau khi đã dừng hẳn"


def test_S10b_loi_tam_thoi_2_lan_roi_qua(mt):
    mt.mo()
    ten = "Lỗi 2 lần.mp4"
    mt.tha(ten, giay_moi_buoc=0.05, loi={"kieu": "tam_thoi", "so_lan": 2, "o_buoc": "tao_giong"})
    mt.cho_tt(ten, "xong", 40)
    log = mt.chay_log(mt.thu_muc_cua(ten))
    assert _dem(log, "KHOI_DONG") == 3
    _moi_buoc_xong_dung_mot_lan(log)


# ============================== S11 (chỉ Windows) ==============================
@pytest.mark.skipif(not LA_WINDOWS, reason="Khóa file kiểu Windows chỉ có trên Windows")
def test_S11a_file_goc_bi_khoa_mot_luc(mt):
    mt.mo()
    ten = "Khóa một lúc.mp4"
    p = mt.tha(ten, giay_moi_buoc=0.2)
    f = open(p, "rb")                                   # giữ file mở -> Windows không cho chuyển đi
    try:
        mt.cho(lambda: (mt.ra / "Khóa một lúc.vi.mp4").exists(), 30, "chưa ghép xong")
        time.sleep(3)
    finally:
        f.close()
    mt.cho(lambda: (mt.vgoc / "_da_xu_ly" / ten).exists(), 20, "video gốc không được chuyển sau khi hết khóa")
    v = mt.cho_tt(ten, "xong", 10)
    assert v["loi"] == "" and v["ghi_chu"] == "", v
    assert not p.exists()


@pytest.mark.skipif(not LA_WINDOWS, reason="Khóa file kiểu Windows chỉ có trên Windows")
def test_S11b_file_goc_bi_khoa_lau(mt):
    mt.mo()
    ten = "Khóa lâu.mp4"
    p = mt.tha(ten, giay_moi_buoc=0.1)
    f = open(p, "rb")
    try:
        v = mt.cho_tt(ten, "xong", 60)
        assert "chưa chuyển được video gốc" in v["ghi_chu"], v
        assert p.exists()
    finally:
        f.close()
    mt.cho(lambda: (mt.vgoc / "_da_xu_ly" / ten).exists(), 10, "không tự chuyển lại sau khi hết khóa")
    mt.cho(lambda: mt.v(ten)["ghi_chu"] == "", 5, "ghi chú chưa được xóa")
    assert mt.tt(ten) == "xong"


@pytest.mark.skipif(not LA_WINDOWS, reason="Khóa file kiểu Windows chỉ có trên Windows")
def test_S11c_loai_bo_khi_du_lieu_tam_co_file_dang_mo(mt):
    """Lỗi tìm ra khi tự soát code: Loại bỏ mà thư mục tạm có file đang bị mở -> trước đây kẹt ở 'Đang xử lý'."""
    mt.mo()
    ten = "Tạm bị mở.mp4"
    mt.tha(ten, giay_moi_buoc=0.8)
    mt.cho_tt(ten, "dang_xu_ly", 15)
    thu_muc = mt.thu_muc_cua(ten)
    mt.cho(lambda: _dem(mt.chay_log(thu_muc), "XONG kiem_tra") == 1, 15, "chưa chạy xong bước đầu")
    f = open(thu_muc / "chay.log", "rb")              # giả lập: file trong _work đang mở ở chương trình khác
    try:
        ma, kq = mt.bam(ten, "loai_bo", "dang_xu_ly")
        assert ma == 200, kq
        v = mt.v(ten)
        assert v["trang_thai"] == "da_loai_bo", f"bị kẹt ở trạng thái {v['trang_thai']}"
        assert "chưa xóa được dữ liệu tạm" in v["ghi_chu"], v["ghi_chu"]
        assert (mt.vgoc / "_da_loai_bo" / ten).exists()
        ma, kq = mt.bam(ten, "dua_lai", "da_loai_bo")  # vẫn còn file mở -> phải báo, không làm dở dang
        assert ma == 409 and "Đóng chương trình đó" in kq["loi"], kq
        assert (mt.vgoc / "_da_loai_bo" / ten).exists() and not (mt.vgoc / ten).exists()
    finally:
        f.close()
    ma, kq = mt.bam(ten, "dua_lai", "da_loai_bo")
    assert ma == 200, kq
    mt.cho_tt(ten, "xong", 40)
    assert _dem(mt.chay_log(mt.thu_muc_cua(ten)), "KHOI_DONG") == 1, "không xử lý lại từ đầu"


# ============================== kịch bản phụ ==============================
def test_P1_dang_chep_thi_chua_xu_ly(mt):
    mt.mo()
    ten = "Đang chép.mp4"
    p = mt.vgoc / ten
    thay = set()
    with open(p, "wb") as f:
        for _ in range(12):
            f.write(b"x" * 4096)
            f.flush()
            time.sleep(0.25)
            x = mt.v(ten)
            if x:
                thay.add(x["trang_thai"])
    assert thay == {"dang_chep"}, f"trong lúc chép thấy trạng thái: {thay}"
    mt.cho_tt(ten, "xong", 30)


def test_P2_bam_khi_trang_thai_da_doi(mt):
    mt.mo()
    ten = "Đã xong.mp4"
    mt.tha(ten, giay_moi_buoc=0.05)
    mt.cho_tt(ten, "xong", 30)
    ma, kq = mt.bam(ten, "tiep_tuc")
    assert ma == 409 and "Trạng thái đã thay đổi" in kq["loi"], kq
    ma, kq = mt.bam(ten, "don_dep", "cho")              # giao diện còn tưởng là đang chờ
    assert ma == 409, kq
    assert (mt.thu_muc_cua(ten)).exists(), "không được làm gì khi trạng thái đã đổi"


def test_P3_thu_ngay(tao_mt):
    m = tao_mt({"dieu_phoi": {"thu_lai_sau_giay": [60, 60, 60]}})
    m.mo()
    ten = "Thử ngay.mp4"
    m.tha(ten, giay_moi_buoc=0.05, loi={"kieu": "tam_thoi", "so_lan": 1, "o_buoc": "dich"})
    m.cho_tt(ten, "loi_thu_lai", 15)
    ma, kq = m.bam(ten, "thu_ngay", "loi_thu_lai")
    assert ma == 200, kq
    m.cho_tt(ten, "xong", 15)
    assert _dem(m.chay_log(m.thu_muc_cua(ten)), "KHOI_DONG") == 2


def test_P4_lam_lai_tu_dau(mt):
    mt.mo()
    ten = "Làm lại.mp4"
    mt.tha(ten, giay_moi_buoc=0.05,
           loi={"kieu": "vinh_vien", "so_lan": 1, "o_buoc": "dich", "dem_o": str(mt.goc / "dem_loi.txt")})
    mt.cho_tt(ten, "loi_can_xem", 15)
    ma, kq = mt.bam(ten, "lam_lai", "loi_can_xem")
    assert ma == 200, kq
    mt.cho_tt(ten, "xong", 20)
    log = mt.chay_log(mt.thu_muc_cua(ten))
    assert _dem(log, "KHOI_DONG") == 1, "dữ liệu tạm cũ không bị xóa khi làm lại từ đầu"
    _moi_buoc_xong_dung_mot_lan(log)


def test_P5_don_du_lieu_tam(mt):
    mt.mo()
    ten = "Dọn dẹp.mp4"
    mt.tha(ten, giay_moi_buoc=0.05)
    mt.cho_tt(ten, "xong", 30)
    thu_muc = mt.thu_muc_cua(ten)
    assert thu_muc.exists()
    ma, kq = mt.bam(ten, "don_dep", "xong")
    assert ma == 200, kq
    assert not thu_muc.exists()
    assert (mt.ra / "Dọn dẹp.vi.mp4").exists(), "video thành phẩm bị ảnh hưởng"
    assert "don_dep" not in {n["ma"] for n in mt.v(ten)["nut"]}
    ma, _ = mt.bam(ten, "don_dep")
    assert ma == 409


def test_P6_tha_lai_video_da_xong(mt):
    mt.mo()
    ten = "Thả lại.mp4"
    mt.tha(ten, giay_moi_buoc=0.05)
    mt.cho_tt(ten, "xong", 30)
    (mt.vgoc / "_da_xu_ly" / ten).replace(mt.vgoc / ten)
    mt.cho_tt(ten, ("dang_chep", "cho", "dang_xu_ly"), 10)
    mt.cho_tt(ten, "xong", 30)
    assert (mt.vgoc / "_da_xu_ly" / ten).exists() and not (mt.vgoc / ten).exists()


def test_P7_xoa_file_goc_khi_dang_cho(mt):
    mt.mo()
    mt.tha("Đang chạy.mp4", giay_moi_buoc=0.6)
    mt.cho_tt("Đang chạy.mp4", "dang_xu_ly", 15)
    p = mt.tha("Bị xóa.mp4", giay_moi_buoc=0.05)
    mt.cho_tt("Bị xóa.mp4", "cho", 10)
    p.unlink()
    v = mt.cho_tt("Bị xóa.mp4", "loi_can_xem", 10)
    assert "Không còn thấy file gốc" in v["loi"]
    mt.cho_tt("Đang chạy.mp4", "xong", 30)
