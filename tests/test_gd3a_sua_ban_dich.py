"""Kiểm thử GĐ3a — màn hình sửa bản dịch / nghe thử / dán bản dịch (qua API, ứng dụng chạy thật)."""
from __future__ import annotations

import io
import json
import shutil
import urllib.error
import urllib.request

import pytest

from test_gd2_dich_ngoai import VI, _excel_dich, _mo

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


def _get(mt, duong: str) -> tuple[int, bytes, str]:
    try:
        with urllib.request.urlopen(mt._url(duong), timeout=60) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), ""


def _post(mt, duong: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(mt._url(duong), data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def _xong(tao_mt):
    mt, ten, v = _mo(tao_mt)
    _excel_dich(mt, v, "ban dich.xlsx")
    mt.cho_tt(ten, "xong", 240)
    return mt, ten, v


def test_G01_bang_cau_nghe_thu_thanh_pham_excel(tao_mt):
    mt, ten, v = _xong(tao_mt)
    vid = v["id"]
    ma, noi, _ = _get(mt, f"/video/{vid}")
    trang = noi.decode("utf-8")
    assert ma == 200 and "Lưu và lồng tiếng lại" in trang
    assert f"const VID={vid};" in trang and "/api/video/${VID}/cau" in trang, "mã video thay sai chỗ trong trang"
    ma, noi, _ = _get(mt, f"/api/video/{vid}/cau")
    d = json.loads(noi)
    assert d["ok"] and [c["vi"] for c in d["cau"]] == [VI[i] for i in (1, 2, 3, 4)]
    assert all(c["co_giong"] and c["toi_da"] >= 2 and c["so_tieng"] > 0 for c in d["cau"])
    for loai in ("goc", "long"):
        ma, noi, kieu = _get(mt, f"/api/video/{vid}/am/2/{loai}")
        assert ma == 200 and noi[:4] == b"RIFF" and len(noi) > 10_000, (loai, ma, len(noi))
    ma, noi, kieu = _get(mt, f"/api/video/{vid}/thanh_pham")
    assert ma == 200 and kieu.startswith("video/mp4") and len(noi) > 50_000
    ma, noi, _ = _get(mt, f"/api/video/{vid}/excel")
    import openpyxl
    hang = list(openpyxl.load_workbook(io.BytesIO(noi))["DICH"].iter_rows(values_only=True))
    assert hang[2][4] == VI[2]


def test_G02_sua_cau_tren_giao_dien_roi_long_tieng_lai(tao_mt):
    mt, ten, v = _xong(tao_mt)
    vid = v["id"]
    tm = mt.thu_muc_cua(ten)
    so_giong = len(list((tm / "giong").glob("*.wav")))
    ma, kq = _post(mt, f"/api/video/{vid}/sua_ban_dich", {"trang_thai": "xong", "cau": {"2": "Lui hết ra ngoài."}})
    assert ma == 200 and kq["so_cau_sua"] == 1, kq
    mt.cho_tt(ten, ("cho_ban_dich", "cho", "dang_xu_ly"), 30)
    mt.cho_tt(ten, "xong", 240)
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert "Lui hết ra ngoài." in srt and VI[2] not in srt and VI[1] in srt
    assert len(list((tm / "giong").glob("*.wav"))) == so_giong + 1, "chỉ được tạo giọng lại câu đã sửa"
    d = json.loads(_get(mt, f"/api/video/{vid}/cau")[1])
    assert d["cau"][1]["vi"] == "Lui hết ra ngoài."


def test_G03_dan_ban_dich_tu_chatgpt(tao_mt):
    mt, ten, v = _mo(tao_mt)
    vid = v["id"]
    ma, kq = _post(mt, f"/api/video/{vid}/dan_ban_dich", {"noi_dung": "Xin chào, đây là phần dịch:"})
    assert ma == 400
    dan = "Dưới đây là bản dịch:\n\n" + "\n".join(f"{i} | {s}" for i, s in VI.items()) + "\n\nChúc bạn vui!"
    ma, kq = _post(mt, f"/api/video/{vid}/dan_ban_dich", {"noi_dung": dan})
    assert ma == 200 and kq["so_dong"] == 4, kq
    mt.cho_tt(ten, "xong", 240)
    assert (mt.ra / "Tập 01 – Phim thử_VI.mp4").exists()


def test_G04_sua_tay_cau_con_thieu_khi_cho_ban_dich(tao_mt):
    """Bản dịch thiếu câu 4 -> gõ câu 4 ngay trên giao diện -> đủ -> lồng tiếng."""
    mt, ten, v = _mo(tao_mt)
    vid = v["id"]
    _post(mt, f"/api/video/{vid}/dan_ban_dich", {"noi_dung": "\n".join(f"{i} | {VI[i]}" for i in (1, 2, 3))})
    mt.cho(lambda: "còn thiếu" in mt.v(ten)["ghi_chu"], 60, "không báo thiếu câu 4")
    ma, kq = _post(mt, f"/api/video/{vid}/sua_ban_dich", {"trang_thai": "cho_ban_dich", "cau": {"4": VI[4]}})
    assert ma == 200, kq
    mt.cho_tt(ten, "xong", 240)


def test_G05_khong_sua_duoc_khi_dang_xu_ly(tao_mt):
    mt, ten, v = _mo(tao_mt)
    ma, kq = _post(mt, f"/api/video/{v['id']}/sua_ban_dich", {"trang_thai": "dang_xu_ly", "cau": {"1": "x"}})
    assert ma == 409
    ma, kq = _post(mt, f"/api/video/{v['id']}/sua_ban_dich", {"trang_thai": "cho_ban_dich", "cau": {"99": "x"}})
    assert ma == 400 and "99" in kq["loi"]
