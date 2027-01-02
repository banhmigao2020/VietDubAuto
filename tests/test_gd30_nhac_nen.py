"""01/01/2027 — nhạc nền: chọn bài, chỉnh âm lượng (chung / riêng từng video), nghe thử, xuất lại không tạo giọng lại."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import wave
from urllib.parse import urlencode

import numpy as np
import pytest

from test_gd2_dich_ngoai import _excel_dich, _mo
from test_gd3a_sua_ban_dich import _get, _post
from vietdub.core import nhac_nen as nn
from vietdub.core.luot1 import LoiCanXem
from vietdub.core.luot2 import Luot2

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")
SR = 48000


def _nhac(p, hz=1000, giay=3.0, to=0.5):
    p.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"sine=frequency={hz}:duration={giay}:sample_rate=44100,volume={to * 8}", "-ac", "2", str(p)], check=True)


def _muc(x, hz, a, b):
    """Biên độ của đúng tần số hz trong đoạn a..b giây."""
    d = x[int(a * SR):int(b * SR), 0]
    return 2 * abs(np.mean(d * np.exp(-2j * np.pi * hz * np.arange(d.size) / SR)))


def _tron(tmp_path, nhac: dict, rieng: dict | None = None, dai=12.0):
    """Video có tiếng gốc 440 Hz; trộn với cài đặt nhạc nền đã cho."""
    video = tmp_path / "goc.wav"
    _nhac(video, 440, dai)
    tm = tmp_path / "tam"
    tm.mkdir(exist_ok=True)
    (tm / "kiem_tra.json").write_text(json.dumps({"duration": dai, "has_audio": True}), encoding="utf-8")
    if rieng is not None:
        nn.ghi_tuy_chon(tm, {"nhac": rieng})
    l2 = object.__new__(Luot2)
    l2.thu_muc, l2.video = tm, video
    l2.cfg = {"ffmpeg": {"ffmpeg": shutil.which("ffmpeg")}, "nhac_dir": tmp_path / "Nhạc nền", "nhac_nen": nhac}
    l2._tien_do = lambda *a, **k: None
    ghi_chu = l2.tron_am()
    return np.frombuffer((tm / "am_thanh_tron.pcm").read_bytes(), "<i2").astype(np.float32).reshape(-1, 2) / 32767, ghi_chu


def test_N01_nhac_lap_lai_dung_am_luong_va_nho_dan(tmp_path):
    _nhac(tmp_path / "Nhạc nền" / "Bài 1.mp3")                 # 3 giây, phim 12 giây
    khong, _ = _tron(tmp_path, {"bat": False, "file": "Bài 1.mp3", "am_luong": 50})
    assert _muc(khong, 1000, 2, 8) < 1e-3
    x, ghi_chu = _tron(tmp_path, {"bat": True, "file": "Bài 1.mp3", "am_luong": 50})
    dung = 10 ** (nn.DO_TO_CHUAN_DB / 20) * 2 ** 0.5 * 0.5
    for a in (1.5, 4.5, 7.5):                                  # vòng lặp 1, 2, 3
        d = x[int(a * SR):int((a + 1) * SR), 0]
        assert 2 ** 0.5 * np.sqrt(max(0, np.mean(d ** 2) - np.mean(khong[int(a * SR):int((a + 1) * SR), 0] ** 2))) \
            == pytest.approx(dung, rel=0.1), a
    assert _muc(x, 1000, 0, 0.1) < 0.2 * dung and _muc(x, 1000, 11.9, 12) < 0.1 * dung
    assert _muc(x, 440, 2, 8) == pytest.approx(_muc(khong, 440, 2, 8), rel=0.05), "tiếng gốc không được đổi"
    assert "Bài 1.mp3" in ghi_chu and "50%" in ghi_chu


def test_N02_bai_thu_to_hay_nho_deu_can_bang(tmp_path):
    muc = []
    for ten, to in (("to.wav", 0.8), ("nho.wav", 0.1)):
        _nhac(tmp_path / "Nhạc nền" / ten, to=to)
        x, _ = _tron(tmp_path, {"bat": True, "file": ten, "am_luong": 30})
        muc.append(np.sqrt(np.mean(x[2 * SR:3 * SR] ** 2)))
    assert muc[0] == pytest.approx(muc[1], rel=0.05)


def test_N03_rieng_tung_video_thang_cai_dat_chung(tmp_path):
    _nhac(tmp_path / "Nhạc nền" / "a.wav", 1000)
    _nhac(tmp_path / "Nhạc nền" / "b.wav", 2000)
    chung = {"bat": True, "file": "a.wav", "am_luong": 40}
    x, _ = _tron(tmp_path, chung, {"kieu": "tat"})
    assert _muc(x, 1000, 1.1, 2.9) < 1e-3
    x, _ = _tron(tmp_path, chung, {"kieu": "rieng", "file": "b.wav", "am_luong": 40})
    assert _muc(x, 2000, 1.1, 2.9) > 0.03 and _muc(x, 1000, 1.1, 2.9) < 1e-3
    x, _ = _tron(tmp_path, chung, {"kieu": "chung"})
    assert _muc(x, 1000, 1.1, 2.9) > 0.03


def test_N04_mat_file_hoac_file_hong_thi_bao_ro(tmp_path):
    (tmp_path / "Nhạc nền").mkdir()
    (tmp_path / "Nhạc nền" / "hong.mp3").write_bytes(b"khong phai nhac")
    for ten, bao in (("mat.mp3", "Không thấy bài"), ("hong.mp3", "Không đọc được")):
        with pytest.raises(LoiCanXem, match=bao):
            _tron(tmp_path, {"bat": True, "file": ten, "am_luong": 20})


def _hinh(p) -> str:
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:v", "-c", "copy", "-f", "md5", "-"],
                          capture_output=True, text=True, check=True).stdout


def _tieng(p):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True, check=True).stdout
    return np.frombuffer(r, np.float32).reshape(-1, 2)


def test_N05_giao_dien_va_xuat_lai_khong_tao_giong_lai(tao_mt):
    mt, ten, v = _mo(tao_mt)
    vid, url = v["id"], f"/api/video/{v['id']}/nhac_nen"
    _nhac(mt.goc / "Nhạc nền" / "Bài hát.mp3", 3000)
    trang = _get(mt, "/cai_dat")[1].decode("utf-8")
    assert "Lưu nhạc nền" in trang and "Nhạc nền của video này" in _get(mt, f"/video/{vid}")[1].decode("utf-8")
    d = json.loads(_get(mt, "/api/nhac_nen")[1])
    assert d["ds"] == ["Bài hát.mp3"] and d["bat"] is False and d["am_luong"] == 20
    for sai in ({"bat": True, "file": "../config.yaml", "am_luong": 20}, {"bat": True, "file": "", "am_luong": 20},
                {"bat": True, "file": "Bài hát.mp3", "am_luong": 101}, {"bat": True, "file": "Bài hát.mp3", "am_luong": "nan"}):
        assert _post(mt, "/api/nhac_nen", sai)[0] == 400, sai

    # tắt nhạc riêng cho video đang chờ bản dịch -> chỉ lưu, trạng thái giữ nguyên
    assert _post(mt, "/api/nhac_nen", {"bat": True, "file": "Bài hát.mp3", "am_luong": 60})[1]["ok"]
    ma, kq = _post(mt, url, {"kieu": "tat", "trang_thai": "cho_ban_dich"})
    assert ma == 200 and kq["xuat_lai"] is False and mt.tt(ten) == "cho_ban_dich", kq
    _excel_dich(mt, v, "ban dich.xlsx")
    mt.cho_tt(ten, "xong", 240)
    tp = mt.ra / "Tập 01 – Phim thử_VI.mp4"
    assert _muc(_tieng(tp), 3000, 2, 6) < 2e-3
    hinh, giong = _hinh(tp), {f.name: f.stat().st_mtime_ns for f in (mt.thu_muc_cua(ten) / "giong").glob("*.wav")}

    # nghe thử ở cả hai nơi
    q = urlencode({"kieu": "rieng", "file": "Bài hát.mp3", "am_luong": 60})
    for duong in (f"/api/nhac_nen/nghe_thu?{q}", f"{url}/nghe_thu?{q}"):
        ma, noi, kieu = _get(mt, duong)
        assert ma == 200 and kieu == "audio/wav"
        with wave.open(io.BytesIO(noi)) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2) / 32767
        assert _muc(x, 3000, 1, 2.5) > 0.03, duong

    # video đã xong: đổi sang theo cài đặt chung -> có nhạc, hình và giọng giữ nguyên
    ma, kq = _post(mt, url, {"kieu": "chung", "trang_thai": "xong"})
    assert ma == 200 and kq["xuat_lai"] is True, kq
    mt.cho_tt(ten, ("cho", "dang_xu_ly"), 30)
    mt.cho_tt(ten, "xong", 120)
    assert _muc(_tieng(tp), 3000, 2, 2.9) > 0.03
    assert _hinh(tp) == hinh, "chỉ đổi tiếng thì hình phải được chép nguyên"
    assert {f.name: f.stat().st_mtime_ns for f in (mt.thu_muc_cua(ten) / "giong").glob("*.wav")} == giong
    assert (mt.vgoc / "_da_xu_ly" / ten).exists() and not (mt.vgoc / ten).exists()

    # làm lại từ đầu: lựa chọn riêng của video còn nguyên; đã dọn tạm: báo rõ
    _post(mt, url, {"kieu": "tat", "trang_thai": "xong"})
    mt.cho_tt(ten, ("cho", "dang_xu_ly"), 30)
    mt.cho_tt(ten, "xong", 120)
    assert _muc(_tieng(tp), 3000, 2, 2.9) < 2e-3
    assert mt.bam(ten, "don_dep")[0] == 200
    assert _post(mt, url, {"kieu": "chung", "trang_thai": "xong"})[0] == 409


def test_N06_lam_lai_tu_dau_giu_lua_chon_rieng(tao_mt):
    mt, ten, v = _mo(tao_mt)
    _post(mt, f"/api/video/{v['id']}/nhac_nen", {"kieu": "tat"})
    _excel_dich(mt, v, "ban dich.xlsx")
    mt.cho_tt(ten, "xong", 240)
    assert mt.bam(ten, "lam_lai")[0] == 200
    assert json.loads(_get(mt, f"/api/video/{v['id']}/nhac_nen")[1])["kieu"] == "tat"


def test_N07_chi_doi_hinh_thi_ve_lai_hinh_giu_tieng(tao_mt):
    """Lệnh xuat_lai nhận bước bắt đầu: "ghep" (vd đổi logo) không trộn âm lại và không chép hình cũ."""
    from vietdub.core.csdl import Kho
    from vietdub.core.dieuphoi import BoDieuPhoi
    mt = tao_mt()
    from vietdub.config import load_config
    cfg = load_config(mt.goc / "config.yaml")
    kho = Kho(cfg["work_dir"] / "vietdub.db")
    kho.nhan_quyen_ghi()
    bo = BoDieuPhoi(cfg, kho)
    vid = kho.them("a.mp4", "xong")
    kho.cap_nhat(vid, thu_muc_tam="a_1")
    tm = cfg["work_dir"] / "a_1"
    tm.mkdir()
    (cfg["input_dir"] / "_da_xu_ly" / "a.mp4").write_bytes(b"x")
    tp = cfg["output_dir"] / "a_VI.mp4"
    tp.write_bytes(b"video")
    (tm / "ghep.json").write_text(json.dumps({"thanh_pham": str(tp)}), encoding="utf-8")
    for t in ("xong_tron_am", "xong_phu_de", "xong_ghep", "phu_de.ass"):
        (tm / t).write_text("1")
    nn.ghi_tuy_chon(tm, {"nhac": {"kieu": "tat"}})
    bo._lenh_xuat_lai(kho.lay(vid), {"tuy_chon": {"logo": {"bat": True}}, "tu_buoc": "ghep"})
    assert (tm / "xong_tron_am").exists() and not (tm / "xong_ghep").exists() and not (tm / "hinh_cu.json").exists()
    assert nn.doc_tuy_chon(tm) == {"nhac": {"kieu": "tat"}, "logo": {"bat": True}}
    assert kho.lay(vid)["trang_thai"] == "cho"
