"""Kiểm thử logo kênh ở góc video: E01 cỡ / góc / độ mờ · E02 tải ảnh · E03 tắt thì không đổi gì, bật mà mất ảnh thì báo
· E04 ghép thật bằng ffmpeg, kể cả phim đổi cỡ hình giữa chừng."""
from __future__ import annotations

import io
import shutil
import subprocess

import pytest
from PIL import Image

from vietdub import logo_kenh as lk

can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


def _anh(w=300, h=300, mau=(255, 0, 0, 255), kieu="PNG") -> bytes:
    b = io.BytesIO()
    im = Image.new("RGBA", (w, h), mau)
    (im if kieu == "PNG" else im.convert("RGB")).save(b, kieu)
    return b.getvalue()


def _cfg(tmp_path, **logo) -> dict:
    return {"_config_path": tmp_path / "config.yaml", "logo": logo}


def test_E01_co_goc_do_mo(tmp_path):
    cfg = _cfg(tmp_path)
    ch = {**lk.MAC_DINH, "co": 0.1, "do_mo": 0.5}
    tep = lk.luu_anh(cfg, _anh())
    im = lk.ve_logo(tep, 1920, 1080, ch)
    assert im.size == (108, 108) and abs(im.getpixel((50, 50))[3] - 128) <= 1
    assert lk.ve_logo(tep, 1080, 1920, ch).size == (108, 108), "video dọc: tính theo cạnh ngắn"
    assert lk.ve_logo(lk.luu_anh(cfg, _anh(3000, 100)), 1920, 1080, {**ch, "co": 0.3}).width <= 1920 * lk.RONG_TOI_DA + 1
    assert {g: lk.vi_tri(g, 1000, 1000, 100, 50) for g in lk.GOC} == {
        "tren_trai": (30, 30), "tren_phai": (870, 30), "duoi_trai": (30, 920), "duoi_phai": (870, 920)}


def test_E02_tai_anh_len(tmp_path):
    cfg = _cfg(tmp_path)
    vien = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    vien.paste((0, 255, 0, 255), (100, 150, 300, 250))
    b = io.BytesIO()
    vien.save(b, "PNG")
    with Image.open(lk.luu_anh(cfg, b.getvalue())) as im:
        assert im.size == (200, 100), "cắt phần trong suốt thừa quanh logo"
    for hong in (b"khong phai anh", _anh(mau=(0, 0, 0, 0))):
        with pytest.raises(lk.LoiLogo):
            lk.luu_anh(cfg, hong)
    with Image.open(lk.tep_logo(cfg)) as im:
        assert im.size == (200, 100), "ảnh hỏng: giữ logo cũ"
    with Image.open(lk.luu_anh(cfg, _anh(kieu="JPEG"))) as im:
        assert im.format == "PNG"


def test_E03_bat_tat_va_gia_tri_sai(tmp_path):
    assert lk.bo_loc("ass=phu_de.ass", tmp_path, 1280, 720, _cfg(tmp_path)) == "ass=phu_de.ass", "mặc định tắt"
    bat = _cfg(tmp_path, bat=True)
    with pytest.raises(lk.LoiLogo):
        lk.bo_loc("ass=phu_de.ass", tmp_path, 1280, 720, bat)
    lk.luu_anh(bat, _anh())
    assert "overlay=W-w-22:22" in lk.bo_loc("null", tmp_path, 1280, 720, bat)
    assert "overlay=22:H-h-22" in lk.bo_loc("null", tmp_path, 1280, 720, bat, {"goc": "duoi_trai"}), "chỉnh riêng thắng"
    assert lk.bo_loc("null", tmp_path, 1280, 720, bat, {"bat": False}) == "null"
    for sai in ({"goc": "giua"}, {"co": 0.9}, {"do_mo": "x"}, {"co": float("nan")}, {"bat": "co"}, {"la": 1}):
        with pytest.raises(lk.LoiLogo):
            lk.kiem_tra(sai)
    assert lk.kiem_tra({"co": "0.2", "bat": True, "goc": "tren_trai"}) == {"co": 0.2, "bat": True, "goc": "tren_trai"}


@can_ffmpeg
def test_E04_ghep_that_ca_khi_doi_co_hinh(tmp_path):
    from vietdub.ffmpeg_tools import run_ffmpeg
    for ten, w, h in (("a", 1280, 720), ("b", 1920, 1080)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s={w}x{h}:d=2:r=10",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-f", "mpegts", str(tmp_path / f"{ten}.ts")], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"concat:{tmp_path / 'a.ts'}|{tmp_path / 'b.ts'}", "-c", "copy",
                    str(tmp_path / "ab.mp4")], check=True)
    cfg = _cfg(tmp_path, bat=True, co=0.1, do_mo=1.0)
    lk.luu_anh(cfg, _anh())
    ma, loi = run_ffmpeg("ffmpeg", ["-i", "ab.mp4", "-vf", lk.bo_loc("null", tmp_path, 1280, 720, cfg), "-c:v", "libx264",
                                    "-pix_fmt", "yuv420p", "ra.mp4"], tmp_path, 4)
    assert ma == 0, loi
    for luc in ("0.5", "1.8", "2.5", "3.8"):
        ra = subprocess.run(["ffmpeg", "-v", "error", "-ss", luc, "-i", str(tmp_path / "ra.mp4"), "-frames:v", "1",
                             "-c:v", "png", "-f", "image2pipe", "-"], capture_output=True, check=True).stdout
        im = Image.open(io.BytesIO(ra)).convert("RGB")
        do = [(x, y) for x in range(0, 1280, 2) for y in range(0, 720, 2) if im.getpixel((x, y))[0] > 200 > 100 > im.getpixel((x, y))[1]]
        assert im.size == (1280, 720) and do, luc
        (x0, y0), (x1, y1) = map(min, zip(*do)), map(max, zip(*do))
        assert abs(x0 - 1186) <= 4 and abs(y0 - 22) <= 4 and abs(x1 - 1258) <= 4 and abs(y1 - 94) <= 4, (luc, x0, y0, x1, y1)


def test_E05_trang_cai_dat(mt):
    import base64
    import json

    import yaml

    from test_gd3a_sua_ban_dich import _get, _post
    mt.mo()
    assert "Logo kênh ở góc video" in _get(mt, "/cai_dat")[1].decode("utf-8")
    d = json.loads(_get(mt, "/api/logo")[1])
    assert d["bat"] is False and d["co_anh"] is False and len(d["cac_goc"]) == 4
    assert _post(mt, "/api/logo", {"bat": True})[0] == 400, "chưa có ảnh thì không bật được"
    assert _get(mt, "/api/logo/xem_thu")[0] == 404
    assert _post(mt, "/api/logo/anh", {"anh": "data:image/png;base64,AAAA"})[0] == 400
    anh = "data:image/png;base64," + base64.b64encode(_anh()).decode()
    assert _post(mt, "/api/logo/anh", {"anh": anh})[0] == 200
    ma, noi, kieu = _get(mt, "/api/logo/xem_thu?goc=duoi_trai&co=0.2&do_mo=1")
    im = Image.open(io.BytesIO(noi)).convert("RGB")
    assert ma == 200 and kieu == "image/jpeg" and im.getpixel((60, im.height - 60))[0] > 200
    assert _get(mt, "/api/logo/xem_thu?co=5")[0] == 400
    assert _post(mt, "/api/logo", {"goc": "giua"})[0] == 400
    assert _post(mt, "/api/logo", {"bat": True, "goc": "tren_trai", "co": 0.15, "do_mo": 0.7})[1]["ok"]
    assert yaml.safe_load((mt.goc / "cai_dat.yaml").read_text(encoding="utf-8")) == {
        "logo": {"bat": True, "goc": "tren_trai", "co": 0.15, "do_mo": 0.7}}


@can_ffmpeg
def test_E06_chinh_rieng_tung_video(tao_mt):
    """Chạy thật: logo theo cài đặt chung, xem thử trên phim thật, đổi riêng rồi xuất lại, và đổi nhạc sau khi đổi logo."""
    import base64
    import json

    from test_gd2_dich_ngoai import _excel_dich, _mo as mo_video
    from test_gd3a_sua_ban_dich import _get, _post

    def la_do(tp, goc: str) -> bool:
        ra = subprocess.run(["ffmpeg", "-v", "error", "-ss", "2", "-i", str(tp), "-frames:v", "1", "-c:v", "png", "-f",
                             "image2pipe", "-"], capture_output=True, check=True).stdout
        im = Image.open(io.BytesIO(ra)).convert("RGB")
        x, y = lk.vi_tri(goc, *im.size, 40, 40)
        r, g, _ = im.getpixel((x + 20, y + 20))
        return r > 180 and g < 90

    def cho_xong():
        mt.cho_tt(ten, ("cho", "dang_xu_ly"), 30)
        mt.cho_tt(ten, "xong", 120)

    mt, ten, v = mo_video(tao_mt)
    url = f"/api/video/{v['id']}/logo"
    assert "Logo kênh của video này" in _get(mt, f"/video/{v['id']}")[1].decode("utf-8")
    assert _post(mt, url, {"kieu": "rieng", "goc": "tren_trai"})[0] == 400, "chưa có ảnh logo"
    assert _post(mt, "/api/logo/anh", {"anh": base64.b64encode(_anh()).decode()})[1]["ok"]
    assert _post(mt, "/api/logo", {"bat": True, "goc": "tren_phai", "do_mo": 1})[1]["ok"]
    ma, noi, _ = _get(mt, f"/api/logo/xem_thu?vid={v['id']}")
    assert ma == 200 and Image.open(io.BytesIO(noi)).getpixel((5, 5)) != (88, 96, 108), "xem thử trên hình của phim"
    _excel_dich(mt, v, "ban dich.xlsx")
    mt.cho_tt(ten, "xong", 240)
    tp = mt.ra / "Tập 01 – Phim thử_VI.mp4"
    assert la_do(tp, "tren_phai") and not la_do(tp, "tren_trai")
    am = (mt.thu_muc_cua(ten) / "am_thanh_tron.pcm").stat().st_mtime_ns

    ma, kq = _post(mt, url, {"kieu": "rieng", "goc": "tren_trai", "trang_thai": "xong"})
    assert ma == 200 and kq["xuat_lai"], kq
    cho_xong()
    assert la_do(tp, "tren_trai") and not la_do(tp, "tren_phai")
    assert (mt.thu_muc_cua(ten) / "am_thanh_tron.pcm").stat().st_mtime_ns == am, "chỉ ghép lại hình, không trộn lại tiếng"
    assert json.loads(_get(mt, url)[1])["kieu"] == "rieng"

    assert _post(mt, url, {"kieu": "chung", "trang_thai": "xong"})[0] == 200
    cho_xong()
    # đổi logo chung rồi chỉ trộn lại nhạc: không được chép hình cũ còn logo ở góc cũ
    assert _post(mt, "/api/logo", {"goc": "duoi_trai"})[1]["ok"]
    assert _post(mt, f"/api/video/{v['id']}/nhac_nen", {"kieu": "tat", "trang_thai": "xong"})[0] == 200
    cho_xong()
    assert la_do(tp, "duoi_trai") and not la_do(tp, "tren_phai")
    assert _post(mt, url, {"kieu": "tat", "trang_thai": "xong"})[0] == 200
    cho_xong()
    assert not any(la_do(tp, g) for g in lk.GOC)
