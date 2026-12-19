"""Kiểm thử GĐ3b — trang chính, mở thư mục, cài đặt (cai_dat.yaml), nhật ký, thời gian còn lại, đo giọng, dọn tất cả."""
from __future__ import annotations

import csv
import json
import os
import shutil
import time
from pathlib import Path

import pytest
import yaml

from test_gd3a_sua_ban_dich import _get, _post, _xong
from test_gd2_dich_ngoai import THAT

can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


def test_H01_trang_chinh_va_nut_mo_thu_muc(mt):
    mt.mo()
    ma, noi, _ = _get(mt, "/")
    trang = noi.decode("utf-8")
    from vietdub.core import PHIEN_BAN
    assert ma == 200 and PHIEN_BAN in trang and "Trang tạm" not in trang
    for chu in ("📂 Video gốc", "1. Can dich", "2. Da dich", "Video thành phẩm", 'href="/cai_dat"', 'href="/nhat_ky"'):
        assert chu in trang, chu
    for duong in ("/cai_dat", "/nhat_ky"):
        assert _get(mt, duong)[0] == 200
    for ten, thu_muc in (("video_goc", "Video gốc"), ("can_dich", "1. Can dich"), ("da_dich", "2. Da dich"),
                         ("thanh_pham", "Video thành phẩm")):
        ma, kq = _post(mt, f"/api/mo_thu_muc/{ten}", {})
        assert ma == 200 and kq["ok"] and Path(kq["duong_dan"]).name == thu_muc, kq
    import urllib.error
    import urllib.request
    with pytest.raises(urllib.error.HTTPError) as loi:
        urllib.request.urlopen(urllib.request.Request(mt._url("/api/mo_thu_muc/windows"), data=b"", method="POST"))
    assert loi.value.code == 404


def test_H02_cai_dat_luu_rieng_khong_dong_config(mt):
    cfg_goc = (mt.goc / "config.yaml").read_text(encoding="utf-8")
    mt.mo()
    d = json.loads(_get(mt, "/api/cai_dat")[1])
    gt = {m["khoa"]: m["gia_tri"] for m in d["muc"]}
    assert gt["xep_giong.tang_toc_toi_da"] == 1.5 and gt["subtitle.hop_cao_them"] == 0.10 and gt["dieu_phoi.cong"] == mt.cong
    assert gt["ocr.region_y.0"] == 0.70 and gt["ocr.doc_lai_tai_cho"] is True
    # gửi cả bảng như trang Cài đặt: chỉ mục ĐỔI mới được ghi
    gui = dict(gt, **{"xep_giong.tang_toc_toi_da": "1.4", "ocr.region_y.0": 0.6, "ocr.doc_lai_tai_cho": False})
    ma, kq = _post(mt, "/api/cai_dat", gui)
    assert ma == 200 and kq["ok"] and sorted(kq["da_doi"]) == ["ocr.doc_lai_tai_cho", "ocr.region_y.0",
                                                               "xep_giong.tang_toc_toi_da"], kq
    cd = yaml.safe_load((mt.goc / "cai_dat.yaml").read_text(encoding="utf-8"))
    assert cd == {"xep_giong": {"tang_toc_toi_da": 1.4}, "ocr": {"region_y": [0.6, 1.0], "doc_lai_tai_cho": False}}
    assert (mt.goc / "config.yaml").read_text(encoding="utf-8") == cfg_goc, "không được sửa config.yaml của fen"
    # sai -> từ chối, không ghi gì
    assert _post(mt, "/api/cai_dat", {"xep_giong.tang_toc_toi_da": 5})[0] == 400
    assert _post(mt, "/api/cai_dat", {"tts.api_key": "x"})[0] == 400
    assert _post(mt, "/api/cai_dat", {"subtitle.bo_goc": "abc"})[0] == 400
    # mở lại ứng dụng: vẫn giữ cài đặt (đọc từ cai_dat.yaml)
    mt.dong()
    mt.mo()
    gt2 = {m["khoa"]: m["gia_tri"] for m in json.loads(_get(mt, "/api/cai_dat")[1])["muc"]}
    assert gt2["xep_giong.tang_toc_toi_da"] == 1.4 and gt2["ocr.region_y.0"] == 0.6 and gt2["ocr.doc_lai_tai_cho"] is False
    from vietdub.config import load_config
    assert load_config(mt.goc / "config.yaml")["xep_giong"]["tang_toc_toi_da"] == 1.4


def test_H03_nhat_ky_chung(mt):
    mt.mo()
    d = json.loads(_get(mt, "/api/nhat_ky?dong=50")[1])
    assert any("đang chạy ở http://127.0.0.1" in x for x in d["dong"]), d


def test_H04_uoc_thoi_gian_con_lai(tmp_path):
    from vietdub.web_trang_chinh import MAC_DINH_GIAY_MOI_PHUT, doc_lich_su, uoc_con_lai
    cfg = {"work_dir": tmp_path}
    tm = tmp_path / "phim_1"
    tm.mkdir()
    (tm / "kiem_tra.json").write_text(json.dumps({"duration": 600}), encoding="utf-8")     # 10 phút
    (tm / "xong_kiem_tra").write_text("1")
    v = {"trang_thai": "dang_xu_ly", "thu_muc_tam": "phim_1", "buoc": "Quét chữ Trung", "phan_tram": 50}
    # chưa có lịch sử: dùng số mặc định
    k = uoc_con_lai(v, cfg, doc_lich_su(cfg))
    m = MAC_DINH_GIAY_MOI_PHUT
    assert k == round(10 * (m["quet_chu"] * 0.5 + m["nghe_tieng"] + m["gop_cau"] + m["xuat_can_dich"]))
    # có lịch sử trên máy: dùng trung bình (bỏ video mẫu ngắn)
    with open(tmp_path / "thoi_gian_cac_buoc.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["NGAY", "VIDEO", "THOI_LUONG_PHIM_GIAY", "BUOC", "GIAY", "GIAY_CHO_MOI_PHUT_PHIM", "GHI_CHU"])
        w.writerow(["", "a.mp4", 1200, "Quét chữ Trung", 0, 20, ""])
        w.writerow(["", "b.mp4", 1200, "Quét chữ Trung", 0, 40, ""])
        w.writerow(["", "mau.mp4", 10, "Quét chữ Trung", 0, 999, ""])
        w.writerow(["", "a.mp4", 1200, "Nghe tiếng", 0, 6, ""])
    ls = doc_lich_su(cfg)
    assert ls == {"quet_chu": 30, "nghe_tieng": 6}
    assert uoc_con_lai(v, cfg, ls) == round(10 * (30 * 0.5 + 6 + m["gop_cau"] + m["xuat_can_dich"]))
    # lượt 2: chỉ tính các bước lượt 2
    (tm / "ban_dich.json").write_text(json.dumps({"du": True}), encoding="utf-8")
    v2 = dict(v, buoc="Tạo giọng", phan_tram=0)
    assert uoc_con_lai(v2, cfg, ls) == round(10 * sum(m[b] for b in ("tao_giong", "xep_giong", "tron_am", "phu_de",
                                                                     "ghep")))
    assert uoc_con_lai(dict(v, trang_thai="cho"), cfg, ls) is None


@can_ffmpeg
def test_H05_chi_tiet_cac_buoc_va_don_tat_ca(tao_mt):
    mt, ten, v = _xong(tao_mt)
    vid = v["id"]
    d = json.loads(_get(mt, f"/api/video/{vid}/chi_tiet")[1])
    assert [b["khoa"] for b in d["buoc"]][:2] == ["kiem_tra", "quet_chu"] and len(d["buoc"]) == 10
    assert all(b["xong"] and b["giay"] is not None for b in d["buoc"]), d["buoc"]
    assert d["nhat_ky"], "trang chi tiết phải có nhật ký của video"
    trang = _get(mt, f"/video/{vid}")[1].decode("utf-8")
    assert "Các bước xử lý và nhật ký" in trang and "/api/video/${VID}/chi_tiet" in trang
    tm = mt.thu_muc_cua(ten)
    assert tm.exists()
    ma, kq = _post(mt, "/api/don_tam_tat_ca", {})
    assert ma == 200 and kq["ok"] and kq["da_don"] == 1, kq
    mt.cho(lambda: not tm.exists(), 30, "dọn tạm không xóa thư mục tạm")
    assert (mt.ra / "Tập 01 – Phim thử_VI.mp4").exists(), "dọn tạm không được đụng thành phẩm"
    assert [n["ma"] for n in mt.v(ten)["nut"]] == ["lam_lai", "an_khoi_ds"]


def test_H07_an_video_da_xong_khoi_danh_sach(tao_mt):
    """Fen hỏi 11/12: xóa video đã xong khỏi danh sách. Nút ẩn từng video + nút ẩn tất cả; không đụng thành phẩm,
    video gốc trong _da_xu_ly; thả lại video vào Video gốc thì hiện lại."""
    mt, ten, v = _xong(tao_mt)
    vid = v["id"]
    tm = mt.thu_muc_cua(ten)
    assert "an_khoi_ds" in [n["ma"] for n in mt.v(ten)["nut"]]
    # ẩn tất cả
    ma, kq = _post(mt, "/api/an_tat_ca_xong", {})
    assert ma == 200 and kq["ok"] and kq["da_an"] == 1, kq
    ds = json.loads(_get(mt, "/api/video")[1])
    assert ds["so_an"] == 1 and all(x["id"] != vid for x in ds["danh_sach"])
    mt.cho(lambda: not tm.exists(), 30, "ẩn khỏi danh sách phải dọn dữ liệu tạm")
    goc_xong = mt.vgoc / "_da_xu_ly" / ten
    assert (mt.ra / "Tập 01 – Phim thử_VI.mp4").exists() and goc_xong.exists(), "không đụng thành phẩm / video gốc"
    assert _post(mt, "/api/an_tat_ca_xong", {})[1]["da_an"] == 0, "đã ẩn rồi thì thôi"
    # bấm từng video (gọi thẳng API) cho video đã ẩn: vẫn trả ok (trạng thái xong)
    ma, kq = _post(mt, f"/api/video/{vid}/an_khoi_ds", {"trang_thai": "xong"})
    assert ma == 200, kq
    # thả lại video vào Video gốc -> hiện lại, xử lý lại
    shutil.copy(goc_xong, mt.vgoc / ten)
    mt.cho(lambda: mt.v(ten) is not None, 30, "thả lại video phải hiện lại trong danh sách")
    assert "thả lại" in mt.v(ten)["ghi_chu"]
    assert json.loads(_get(mt, "/api/video")[1])["so_an"] == 0
    trang = _get(mt, "/")[1].decode("utf-8")
    assert "Ẩn mọi video đã xong" in trang and "an_khoi_ds:" in trang


@can_ffmpeg
def test_H06_do_giong_tren_trang_cai_dat(tao_mt):
    mt = tao_mt(THAT)
    giong = mt.goc / "Giong mau" / "giong.wav"
    giong.parent.mkdir(parents=True)
    giong.write_bytes(b"RIFF giong gia")                 # giọng thử test_tone không đọc file này
    mt.mo()
    assert json.loads(_get(mt, "/api/cai_dat")[1])["hieu_chuan"] is None
    ma, kq = _post(mt, "/api/hieu_chuan", {})
    assert ma == 200 and kq["ok"], kq
    ma2, kq2 = _post(mt, "/api/hieu_chuan", {})
    tt = json.loads(_get(mt, "/api/hieu_chuan")[1])["trang_thai"]
    assert ma2 == 409 or tt == "xong", (ma2, kq2, tt)        # đang đo thì không cho bấm lần 2
    het = time.time() + 180
    while time.time() < het:
        d = json.loads(_get(mt, "/api/hieu_chuan")[1])
        if d["trang_thai"] in ("xong", "loi"):
            break
        time.sleep(1)
    assert d["trang_thai"] == "xong", d
    assert d["ket_qua"]["tieng_moi_giay"] > 0
    hc = json.loads(_get(mt, "/api/cai_dat")[1])["hieu_chuan"]
    assert hc and hc["tieng_moi_giay"] == d["ket_qua"]["tieng_moi_giay"]
    assert giong.with_suffix(".toc_do.json").exists()


def test_H08_phim_moi_trung_ten_phim_da_xong(tao_mt):
    """Fen gặp 11/12: thả phim MỚI cũng tên 1.mp4 -> VietDub tưởng là phim cũ 11 tiếng thả lại, suýt ghi đè thành
    phẩm. Nay: khác file -> đổi tên '<tên> (2).mp4', xử lý như video mới; đúng file cũ -> xử lý lại như trước.
    Video lỗi vì mất file gốc thì ẩn được; file gốc xuất hiện lại thì hiện lại."""
    mt, ten, v = _xong(tao_mt)
    p = Path(ten)
    goc_cu = mt.vgoc / "_da_xu_ly" / ten
    tp = mt.ra / "Tập 01 – Phim thử_VI.mp4"
    tp_luc = tp.stat().st_mtime
    # 1) phim mới, cùng tên, khác file
    (mt.vgoc / ten).write_bytes(goc_cu.read_bytes() + b"\0" * 4096)
    ten2 = f"{p.stem} (2){p.suffix}"
    mt.cho(lambda: mt.v(ten2) is not None, 30, "phim mới trùng tên phải thành video mới '(2)'")
    assert mt.v(ten2)["ma_phim"] != v["ma_phim"]
    assert mt.tt(ten) == "xong" and not (mt.vgoc / ten).exists()
    assert tp.exists() and tp.stat().st_mtime == tp_luc, "thành phẩm cũ không được đụng"
    # 2) đúng file cũ thả lại -> xử lý lại như trước
    shutil.copy(goc_cu, mt.vgoc / ten)
    mt.cho(lambda: "thả lại" in (mt.v(ten) or {}).get("ghi_chu", ""), 30, "file cũ thả lại phải xử lý lại")
    assert mt.v(f"{p.stem} (3){p.suffix}") is None
    # 3) xóa file gốc khi đang chờ -> lỗi mất file gốc -> ẩn được
    mt.bam(ten2, "loai_bo")                                  # bỏ video mới để video cũ không phải chờ lâu
    mt.cho(lambda: mt.tt(ten) in ("cho", "dang_xu_ly"), 30, "file cũ thả lại phải vào hàng chờ")
    if mt.tt(ten) == "dang_xu_ly":
        assert mt.bam(ten, "tam_dung", "dang_xu_ly")[0] == 200
        mt.cho(lambda: mt.tt(ten) == "tam_dung", 30, "tạm dừng")
    (mt.vgoc / ten).unlink()
    mt.cho(lambda: mt.tt(ten) == "loi_can_xem", 30, "mất file gốc phải báo lỗi")
    assert "an_khoi_ds" in [n["ma"] for n in mt.v(ten)["nut"]]
    assert mt.bam(ten, "an_khoi_ds", "loi_can_xem")[0] == 200
    assert mt.v(ten) is None
    # file gốc xuất hiện lại -> hiện lại
    shutil.copy(goc_cu, mt.vgoc / ten)
    mt.cho(lambda: mt.v(ten) is not None, 30, "video lỗi đã ẩn phải hiện lại khi file gốc quay lại")
    assert tp.stat().st_mtime == tp_luc


def test_H09_video_loi_khac_khong_an_duoc():
    from vietdub.core.dieuphoi import LOI_MAT_GOC, nut_duoc_bam
    v = {"trang_thai": "loi_can_xem", "loi": "Đã tự thử lại 3 lần vẫn lỗi", "da_don": 0}
    assert "an_khoi_ds" not in nut_duoc_bam(v)
    assert "an_khoi_ds" in nut_duoc_bam({**v, "loi": LOI_MAT_GOC + " (bị xóa...)"})


def test_H10_phim_moi_trung_ten_khi_goc_cu_da_bi_chuyen_di(tao_mt):
    """Video gốc cũ không còn trong _da_xu_ly (fen chuyển đi): so với dung lượng ghi lúc kiểm tra video."""
    mt, ten, v = _xong(tao_mt)
    p = Path(ten)
    goc_cu = mt.vgoc / "_da_xu_ly" / ten
    cat = mt.goc / "cat_rieng.mp4"
    goc_cu.replace(cat)
    assert json.loads((mt.thu_muc_cua(ten) / "kiem_tra.json").read_text(encoding="utf-8"))["dung_luong"] > 0
    (mt.vgoc / ten).write_bytes(cat.read_bytes() + b"\0" * 4096)
    ten2 = f"{p.stem} (2){p.suffix}"
    mt.cho(lambda: mt.v(ten2) is not None, 30, "phim mới trùng tên phải thành video mới '(2)'")
    assert mt.tt(ten) == "xong"


def test_H08_an_video_da_loai_bo_khoi_danh_sach(mt):
    """Fen hỏi 18/12: xóa video "Đã loại bỏ" khỏi danh sách. Nút ẩn từng video + nút ẩn hàng loạt cũng ẩn video đã
    loại bỏ; video gốc trong _da_loai_bo giữ nguyên; kéo video về Video gốc thì hiện lại và làm lại từ đầu."""
    mt.mo()
    mt.tha("Đang chạy.mp4", giay_moi_buoc=3)          # giữ hàng chờ để hai video sau còn ở "cho"
    mt.cho_tt("Đang chạy.mp4", "dang_xu_ly", 15)
    for ten in ("Bỏ một.mp4", "Bỏ hai.mp4"):
        mt.tha(ten, giay_moi_buoc=0.1)
        mt.cho_tt(ten, "cho", 10)
        ma, kq = mt.bam(ten, "loai_bo", "cho")
        assert ma == 200, kq
        mt.cho_tt(ten, "da_loai_bo", 10)
    assert [n["ma"] for n in mt.v("Bỏ một.mp4")["nut"]] == ["dua_lai", "an_khoi_ds"]
    # ẩn từng video
    ma, kq = mt.bam("Bỏ một.mp4", "an_khoi_ds", "da_loai_bo")
    assert ma == 200, kq
    assert mt.v("Bỏ một.mp4") is None and mt.v("Bỏ hai.mp4") is not None
    assert json.loads(_get(mt, "/api/video")[1])["so_an"] == 1
    # ẩn hàng loạt: chỉ còn video đã loại bỏ chưa ẩn; video đang chạy không bị đụng
    ma, kq = _post(mt, "/api/an_tat_ca_xong", {})
    assert ma == 200 and kq["ok"] and kq["da_an"] == 1, kq
    assert mt.v("Bỏ hai.mp4") is None and mt.v("Đang chạy.mp4") is not None
    assert json.loads(_get(mt, "/api/video")[1])["so_an"] == 2
    cat = mt.vgoc / "_da_loai_bo"
    assert (cat / "Bỏ một.mp4").exists() and (cat / "Bỏ hai.mp4").exists(), "không được đụng video gốc đã cất"
    # kéo về Video gốc -> hiện lại, chạy lại từ đầu tới xong
    os.replace(cat / "Bỏ một.mp4", mt.vgoc / "Bỏ một.mp4")
    mt.cho(lambda: mt.v("Bỏ một.mp4") is not None, 30, "kéo video về Video gốc phải hiện lại")
    assert "thả lại" in mt.v("Bỏ một.mp4")["ghi_chu"]
    mt.cho_tt("Bỏ một.mp4", "xong", 120)
    assert json.loads(_get(mt, "/api/video")[1])["so_an"] == 1
    trang = _get(mt, "/")[1].decode("utf-8")
    assert "Ẩn mọi video đã xong / đã loại bỏ" in trang and "an_loai_bo:" in trang
