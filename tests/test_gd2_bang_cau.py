"""Kiểm thử GĐ2 phần 2.3a — bảng câu sạch, số tiếng tối đa, chuẩn hóa lời đọc (mục 9, 10.1, 10.2 bản mô tả)."""
from __future__ import annotations

import sys

from conftest import GOC_REPO

sys.path.insert(0, str(GOC_REPO))

from vietdub.asr import AsrSeg  # noqa: E402
from vietdub.config import DEFAULTS  # noqa: E402
from vietdub.core.bang_cau import (chuan_hoa_loi_doc, dem_so_tieng, gop_cau, so_thanh_chu,  # noqa: E402
                                   so_tieng_toi_da)
from vietdub.ocr import OcrSeg  # noqa: E402

CFG = {"luot_1": DEFAULTS["luot_1"], "voice_wav": ""}
B = (0.3, 0.85, 0.4, 0.06)


def _o(a, b, t):
    return OcrSeg(a, b, t, B)


# ============================== B01–B04: bảng câu ==============================
def test_B01_cau_nghe_duoc_trung_chu_khong_them_dong_rieng():
    """Nguyên nhân 1 của v15: câu nghe được hơi lệch giờ với chữ trên hình bị thêm thành dòng riêng
    -> một câu lồng 2 lần ('được được')."""
    ocr = [_o(10.0, 11.5, "好"), _o(12.0, 14.0, "你先回去吧")]
    asr = [AsrSeg(11.55, 11.9, "好"),                       # lệch sau chữ 0,05 giây, cùng nội dung
           AsrSeg(12.1, 13.6, "你先回去吧"),
           AsrSeg(13.7, 14.6, "你先回去吧")]                # đọc lặp do bộ nghe tách đôi câu
    lines = gop_cau(ocr, asr, CFG)
    assert [l.zh for l in lines] == ["好", "你先回去吧"], [(l.zh, l.src) for l in lines]


def test_B02_cau_chi_nghe_duoc_that_su_van_giu():
    ocr = [_o(1.0, 2.5, "陛下"), _o(20.0, 22.0, "退下吧")]
    asr = [AsrSeg(1.1, 2.3, "陛下"), AsrSeg(8.0, 10.0, "臣有要事禀报"), AsrSeg(15.0, 15.2, "嗯")]
    lines = gop_cau(ocr, asr, CFG)
    assert [(l.zh, l.src) for l in lines] == [("陛下", "ocr"), ("臣有要事禀报", "asr"), ("退下吧", "ocr")]
    assert "Chỉ nghe được" in lines[1].note and lines[1].cover is False


def test_B03_moc_noi_khong_tran_sang_cau_sau():
    """Một câu nói dài vắt qua 2 dòng phụ đề: v15 gán cả câu nói cho dòng đầu -> mốc nói tràn, chồng câu sau."""
    ocr = [_o(5.0, 7.0, "这次算躲过去了"), _o(7.0, 9.0, "下次呢")]
    asr = [AsrSeg(5.1, 8.8, "这次算躲过去了下次呢")]
    a, b = gop_cau(ocr, asr, CFG)
    assert a.speak_start >= 4.5 and a.speak_end <= b.speak_start, (a.speak_start, a.speak_end, b.speak_start)
    assert b.speak_end <= 9.5


def test_B04_moc_chong_nhau_cat_o_diem_giua_va_chu_nhap_nhay_gop():
    ocr = [_o(1.0, 3.2, "第一句"), _o(3.0, 5.0, "第二句"),
           _o(6.0, 7.0, "闪烁的字"), _o(7.3, 8.0, "闪烁的字")]        # chữ tắt 0,3 giây rồi hiện lại
    lines = gop_cau(ocr, [], CFG)
    assert [l.zh for l in lines] == ["第一句", "第二句", "闪烁的字"]
    assert lines[0].end == lines[1].start == 3.1
    assert (lines[2].start, lines[2].end) == (6.0, 8.0)
    for x, y in zip(lines, lines[1:]):
        assert x.end <= y.start


# ============================== B05–B06: số tiếng tối đa ==============================
def test_B05_so_tieng_toi_da_khong_con_qua_rong():
    """Bản 2.2a: '不能去' (3 chữ Hán, chữ hiện 1,75 giây, không có mốc nói) -> 9 tiếng. Nay ước theo số chữ Hán."""
    c = {"start": 41.75, "end": 43.5, "zh": "不能去"}
    assert so_tieng_toi_da(c, CFG) <= 5
    co_moc = {**c, "speak_start": 41.8, "speak_end": 42.6}             # có mốc nói 0,8 giây
    assert so_tieng_toi_da(co_moc, CFG) == 4                          # 0,8 x 5 x 1,1 = 4,4
    dai = {"start": 0.0, "end": 1.0, "zh": "此事关系重大不可声张明日早朝再议"}
    assert so_tieng_toi_da(dai, CFG) == 5                             # không vượt cửa sổ chữ (1 giây)


def test_B06_dem_so_tieng():
    assert dem_so_tieng("Bệ hạ, thần có việc gấp!") == 6
    assert dem_so_tieng("  nghiêng  ") == 1                          # 7 ký tự nhưng 1 tiếng
    assert dem_so_tieng("...") == 0


# ============================== B07–B08: chuẩn hóa lời đọc ==============================
def test_B07_so_thanh_chu():
    cac = {0: "không", 5: "năm", 15: "mười lăm", 21: "hai mươi mốt", 24: "hai mươi tư", 105: "một trăm linh năm",
           1005: "một nghìn không trăm linh năm", 2024: "hai nghìn không trăm hai mươi tư",
           300000: "ba trăm nghìn", 1200000: "một triệu hai trăm nghìn", 2500000000: "hai tỷ năm trăm triệu"}
    for n, chu in cac.items():
        assert so_thanh_chu(n) == chu, n


def test_B08_chuan_hoa_loi_doc():
    assert chuan_hoa_loi_doc("Được được, ta đi.", "好")[0] == "Được, ta đi."          # ví dụ của fen
    assert chuan_hoa_loi_doc("Được được.", "好好")[0] == "Được được."                  # tiếng Trung cũng lặp
    assert chuan_hoa_loi_doc("Được được được.", "好")[0] == "Được."
    assert chuan_hoa_loi_doc("Từ từ thôi.", "慢点")[0] == "Từ từ thôi."                # từ láy có nghĩa
    assert chuan_hoa_loi_doc("Mau đi đi!", "快走")[0] == "Mau đi đi!"
    s, doi = chuan_hoa_loi_doc("(cười) Vương Gia: Ta có 300 lượng 😀", "我有三百两")
    assert s == "Ta có ba trăm lượng"
    assert set(doi) == {"bỏ phần trong ngoặc", "bỏ emoji", "bỏ tên người nói đầu câu", "đổi số thành chữ"}
    assert chuan_hoa_loi_doc("Giá tăng 3,5%, còn 1.500 thạch.")[0] == \
        "Giá tăng ba phẩy năm phần trăm, còn một nghìn năm trăm thạch."
    assert chuan_hoa_loi_doc("Chú ý: mai đi.")[0] == "Chú ý: mai đi."                  # không phải tên người nói
