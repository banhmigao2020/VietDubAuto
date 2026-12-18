"""Kiểm thử phần 2.8 — nguồn theo dõi (YouTube / Bilibili) + báo Telegram. Không ra mạng: yt-dlp giả (ytdlp_gia.py)
và một máy chủ Telegram giả chạy tại chỗ.

T01–T09: chạy thẳng phần lõi (không cần Flask).
T10–T12: ứng dụng chạy thật (cần Flask): thêm nguồn, tick video, tự tải vào Video gốc, video chạy tới xong, Telegram.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

from vietdub.core import telegram as tg
from vietdub.core import theo_doi as td

YTDLP_GIA = Path(__file__).with_name("ytdlp_gia.py")
TOKEN = "123456789:" + "AbCdEfGhIjKlMnOpQrStUvWxYz_-0123456"
TOKEN_SAI = "999999999:" + "A" * 35
KENH = "https://www.youtube.com/@phimthu/videos"


def _vid(i: int) -> str:
    return f"vid{i:08d}"                     # 11 ký tự như id YouTube


def _entries(*so: int) -> list[dict]:
    return [{"id": _vid(i), "title": f"生于乱世 第{i}集 #aivideo #逆袭", "duration": 600 + i,
             "url": f"https://www.youtube.com/watch?v={_vid(i)}"} for i in so]


class TelegramGia:
    def __init__(self):
        self.tin: list[dict] = []
        self.chat_moi = True
        tg_ = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                _, bot, phuong_thuc = self.path.split("/", 2)
                if bot != "bot" + TOKEN:
                    return self._tra(401, {"ok": False, "description": "Unauthorized"})
                if phuong_thuc == "getUpdates":
                    kq = [{"update_id": 1, "message": {"chat": {"id": 555, "type": "private", "first_name": "Hoàng"}}}] \
                        if tg_.chat_moi else []
                    return self._tra(200, {"ok": True, "result": kq})
                if phuong_thuc == "sendMessage":
                    if str(body.get("chat_id")) != "555":
                        return self._tra(400, {"ok": False, "description": "Bad Request: chat not found"})
                    tg_.tin.append(body)
                    return self._tra(200, {"ok": True, "result": {"message_id": len(tg_.tin)}})
                self._tra(404, {"ok": False, "description": "Not Found"})

            def _tra(self, ma, d):
                b = json.dumps(d).encode("utf-8")
                self.send_response(ma)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        self.may = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.may.server_address[1]}"
        threading.Thread(target=self.may.serve_forever, daemon=True).start()

    def chu(self) -> str:
        return "\n".join(x["text"] for x in self.tin)


@pytest.fixture
def tele():
    t = TelegramGia()
    yield t
    t.may.shutdown()


def _cfg(goc: Path, kb: Path, them: dict | None = None) -> dict:
    goc.mkdir(parents=True, exist_ok=True)
    (goc / "Video gốc").mkdir(exist_ok=True)
    return {"_root": goc, "work_dir": goc / "_work", "input_dir": goc / "Video gốc",
            "theo_doi": {"lenh_ytdlp": [sys.executable, str(YTDLP_GIA), str(kb)], "thu_lai_sau_phut": 0,
                         **(them or {})}}


def _kb(goc: Path, d: dict) -> Path:
    goc.mkdir(parents=True, exist_ok=True)
    p = goc / "kich_ban_ytdlp.json"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return p


def _bo(cfg: dict) -> tuple[td.BoTheoDoi, list[str]]:
    tin: list[str] = []
    return td.BoTheoDoi(cfg, tin.append, lambda: True), tin


def _nguon(cfg: dict, nid: str = "n1") -> dict:
    return td.tim_nguon(td.doc(cfg), nid)


# ---------------- phần lõi ----------------
def test_T01_chi_nhan_link_youtube_bilibili():
    assert td.chuan_link("https://www.youtube.com/@phimthu") == (KENH, "youtube")
    assert td.chuan_link("https://youtube.com/channel/UCabc/") == ("https://www.youtube.com/channel/UCabc/videos",
                                                                   "youtube")
    assert td.chuan_link("https://space.bilibili.com/123/video")[1] == "bilibili"
    assert td.chuan_link("https://b23.tv/abc")[1] == "bilibili"
    for sai in ("https://www.douyin.com/video/1", "javascript:alert(1)", "file:///C:/x", "youtube.com/@a",
                "https://evil-youtube.com.example.org/x", "https://www.youtube.com/@a b"):
        with pytest.raises(td.LoiNguon):
            td.chuan_link(sai)
    assert td.la_mot_video("https://www.youtube.com/watch?v=TnU3H2eTDPQ")
    assert td.la_mot_video("https://youtu.be/TnU3H2eTDPQ")
    assert not td.la_mot_video("https://www.youtube.com/watch?v=TnU3H2eTDPQ&list=PL1")
    assert not td.la_mot_video(KENH)


def test_T02_dat_ten_file(tmp_path):
    goc = tmp_path / "Video gốc"
    goc.mkdir()
    n = {"ten_phim": "Sinh ra thời loạn", "video": []}
    assert td.ten_file(n, {"tieu_de": "生于乱世 第3集 #aivideo"}, goc, set()) == "Sinh ra thời loạn - Tập 3.mp4"
    assert td.ten_file(n, {"tieu_de": "EP 12 full"}, goc, set()) == "Sinh ra thời loạn - Tập 12.mp4"
    n2 = {"ten_phim": "Phim", "video": [{"trang_thai": "da_tai"}, {"trang_thai": "da_tai"}]}
    assert td.ten_file(n2, {"tieu_de": "không có số tập"}, goc, set()) == "Phim - Tập 3.mp4"
    ten = td.ten_file({"ten_phim": ""}, {"tieu_de": "生于乱世，寻找明主不如自己当明主！ #aivideo #逆袭 <x>?"}, goc, set())
    assert ten == "生于乱世，寻找明主不如自己当明主！ x.mp4", ten
    (goc / "Phim - Tập 1.mp4").write_text("x")
    assert td.ten_file({"ten_phim": "Phim"}, {"tieu_de": "第1集"}, goc, {"Phim - Tập 1 (2).mp4"}) == \
        "Phim - Tập 1 (3).mp4"
    # tên phim từ file tải về khớp bảng nhân vật (cả bộ phim dùng chung một bảng)
    from vietdub.core import bang_nhan_vat as bnv
    assert bnv.ten_phim("Sinh ra thời loạn - Tập 3.mp4") == bnv.ten_phim("Sinh ra thời loạn - Tập 12.mp4")


def test_T03_giai_thich_loi():
    assert "chặn tải" in td.giai_thich_loi("ERROR: [youtube] x: Sign in to confirm you're not a bot.")
    assert "không còn xem được" in td.giai_thich_loi("ERROR: [youtube] x: Private video")
    assert "yt-dlp báo lỗi" in td.giai_thich_loi("ERROR: something odd")


def test_T04_them_nguon_chon_video_roi_tai(tmp_path):
    goc = tmp_path / "Cài đặt có dấu"
    kb = _kb(goc, {"nguon": {KENH: {"title": "Kênh phim thử", "entries": _entries(3, 2, 1)}}})
    cfg = _cfg(goc, kb)
    bo, tin = _bo(cfg)
    nid = bo.them("https://www.youtube.com/@phimthu", "Sinh ra thời loạn")
    with pytest.raises(td.LoiNguon):
        bo.them(KENH)                                            # trùng
    bo._doc_nguon(nid)
    n = _nguon(cfg)
    assert n["trang_thai"] == "cho_chon" and n["ten_nguon"] == "Kênh phim thử"
    assert [v["id"] for v in n["video"]] == [_vid(3), _vid(2), _vid(1)]
    assert not any(v.get("chon_san") for v in n["video"])
    assert bo.chon(nid, [_vid(1), _vid(2)]) == 2
    assert _nguon(cfg)["trang_thai"] == "theo_doi"
    while bo._tai_tiep():
        pass
    vg = sorted(p.name for p in cfg["input_dir"].iterdir())
    assert vg == ["Sinh ra thời loạn - Tập 1.mp4", "Sinh ra thời loạn - Tập 2.mp4"], vg
    tt = {v["id"]: (v["trang_thai"], v["file"]) for v in _nguon(cfg)["video"]}
    assert tt[_vid(3)] == ("bo_qua", "") and tt[_vid(1)] == ("da_tai", "Sinh ra thời loạn - Tập 1.mp4")
    assert len(tin) == 2 and "Đã tải" in tin[0] and "trọn gói đang bật" in tin[0]
    goi = [json.loads(x) for x in Path(str(kb) + ".goi").read_text(encoding="utf-8").splitlines()]
    tai = [g for g in goi if "-o" in g]
    assert tai[0][tai[0].index("--") + 1] == f"https://www.youtube.com/watch?v={_vid(1)}"   # tập cũ tải trước
    assert "--no-playlist" in tai[0] and "--ignore-config" in tai[0]
    assert not list((goc / "_work" / "theo_doi").glob("dang_tai/*.mp4"))


def test_T05_kiem_tra_dinh_ky_thay_video_moi(tmp_path):
    goc = tmp_path / "Cài đặt"
    kb = _kb(goc, {"nguon": {KENH: {"title": "Kênh", "entries": _entries(1)}}})
    cfg = _cfg(goc, kb)
    bo, tin = _bo(cfg)
    nid = bo.them(KENH, "Phim")
    bo._doc_nguon(nid)
    bo.chon(nid, [])                                            # bỏ qua video cũ
    assert not bo._tai_tiep()
    assert bo.ke_tiep() > time.time() + 2.9 * 3600 or td.doc(cfg)["kiem_tra_luc"] == 0
    _kb(goc, {"nguon": {KENH: {"title": "Kênh", "entries": _entries(3, 2, 1)}}})
    bo._kiem_tra_tat_ca()
    assert td.doc(cfg)["kiem_tra_luc"] > 0 and bo.ke_tiep() > time.time() + 2.9 * 3600
    assert any("2 video mới" in t for t in tin), tin
    while bo._tai_tiep():
        pass
    assert sorted(p.name for p in cfg["input_dir"].iterdir()) == ["Phim - Tập 2.mp4", "Phim - Tập 3.mp4"]
    bo._kiem_tra_tat_ca()                                       # không có gì mới: không báo thêm
    assert sum("video mới" in t for t in tin) == 1


def test_T06_tai_loi_thu_lai_roi_bao(tmp_path):
    goc = tmp_path / "Cài đặt"
    url1 = f"https://www.youtube.com/watch?v={_vid(1)}"
    kb = _kb(goc, {"nguon": {KENH: {"title": "Kênh", "entries": _entries(1)}},
                   "tai": {url1: {"loi": "ERROR: [youtube] x: Sign in to confirm you're not a bot", "so_lan_loi": 9}}})
    cfg = _cfg(goc, kb, {"so_lan_thu_tai": 2, "thu_lai_sau_phut": 30})
    bo, tin = _bo(cfg)
    nid = bo.them(KENH)
    bo._doc_nguon(nid)
    bo.chon(nid, [_vid(1)])
    assert bo._tai_tiep()
    v = _nguon(cfg)["video"][0]
    assert v["trang_thai"] == "cho_tai" and v["so_lan"] == 1 and v["thu_lai_luc"] > time.time() + 1700
    assert not bo._tai_tiep()                                   # chưa tới giờ thử lại
    bo._dat_video(nid, _vid(1), thu_lai_luc=0)
    assert bo._tai_tiep()
    v = _nguon(cfg)["video"][0]
    assert v["trang_thai"] == "loi_tai" and "chặn tải" in v["loi"]
    assert len(tin) == 1 and "Không tải được" in tin[0]
    # fen bấm "Tải video này": hết lỗi thì tải được
    _kb(goc, {"nguon": {KENH: {"title": "Kênh", "entries": _entries(1)}}})
    bo.tai_lai(nid, _vid(1))
    assert bo._tai_tiep() and _nguon(cfg)["video"][0]["trang_thai"] == "da_tai"


def test_T07_link_mot_video_va_loi_doc(tmp_path):
    goc = tmp_path / "Cài đặt"
    link = "https://www.youtube.com/watch?v=TnU3H2eTDPQ"
    kb = _kb(goc, {"nguon": {link: {"title": "", "entries": [{"id": "TnU3H2eTDPQ", "title": "生于乱世 #aivideo"}]}}})
    cfg = _cfg(goc, kb)
    bo, _ = _bo(cfg)
    nid = bo.them(link)
    bo._doc_nguon(nid)
    n = _nguon(cfg, nid)
    assert n["mot_lan"] and n["video"][0]["chon_san"]
    bo.chon(nid, ["TnU3H2eTDPQ"])
    assert _nguon(cfg, nid)["trang_thai"] == "xong"
    assert bo._tai_tiep() and (cfg["input_dir"] / "生于乱世.mp4").exists()
    nid2 = bo.them("https://www.bilibili.com/video/BV1xx411c7mD")   # kịch bản không có -> lỗi đọc
    bo._doc_nguon(nid2)
    assert _nguon(cfg, nid2)["trang_thai"] == "loi_doc" and _nguon(cfg, nid2)["loi"]
    bo.doc_lai(nid2)
    assert _nguon(cfg, nid2)["trang_thai"] == "dang_doc"


def test_T08_tat_giua_chung_thi_tai_lai(tmp_path):
    goc = tmp_path / "Cài đặt"
    kb = _kb(goc, {"nguon": {KENH: {"title": "Kênh", "entries": _entries(1)}}})
    cfg = _cfg(goc, kb)
    bo, _ = _bo(cfg)
    nid = bo.them(KENH)
    bo._doc_nguon(nid)
    bo.chon(nid, [_vid(1)])
    bo._dat_video(nid, _vid(1), trang_thai="dang_tai")
    with pytest.raises(td.LoiNguon):
        bo.xoa(nid)
    bo2, _ = _bo(cfg)                                           # mở lại chương trình
    assert _nguon(cfg)["video"][0]["trang_thai"] == "cho_tai"
    bo2.xoa(nid)
    assert td.doc(cfg)["nguon"] == []


def test_T09_telegram_khong_lo_ma_bot(tmp_path, tele, caplog):
    cfg = {"_root": tmp_path, "theo_doi": {"telegram_api": tele.url}}
    (tmp_path / "bi_mat.yaml").write_text(yaml.safe_dump({"groq_api_key": "gsk_giu_nguyen"}), encoding="utf-8")
    assert not tg.san_sang(cfg)
    tg.ghi(cfg, **{tg.KHOA_TOKEN: TOKEN})
    tt = tg.trang_thai(cfg)
    assert tt["token"].endswith(TOKEN[-4:]) and TOKEN not in json.dumps(tt) and not tt["san_sang"]
    assert yaml.safe_load((tmp_path / "bi_mat.yaml").read_text(encoding="utf-8"))["groq_api_key"] == "gsk_giu_nguyen"
    assert tg.tim_chat(cfg) == {"chat_id": "555", "ten": "Hoàng"}
    tg.ghi(cfg, **{tg.KHOA_CHAT: "555"})
    assert tg.san_sang(cfg)
    tg.gui(cfg, "chào")
    assert tele.tin[-1]["text"] == "chào"
    tg.ghi(cfg, **{tg.KHOA_TOKEN: TOKEN_SAI})
    with pytest.raises(tg.LoiTelegram) as e:
        tg.gui(cfg, "x")
    assert "Mã bot không đúng" in e.value.thong_bao and TOKEN_SAI not in e.value.thong_bao
    assert TOKEN_SAI not in tg._che(f"loi https://x/bot{TOKEN_SAI}/send", TOKEN_SAI)
    assert TOKEN not in tg._che(f"https://x/bot{TOKEN}/send", "")
    assert not tg.hop_le_token("abc") and tg.hop_le_token(TOKEN) and not tg.hop_le_chat("12a")
    tg.ghi(cfg, **{tg.KHOA_TOKEN: "", tg.KHOA_CHAT: ""})
    d = yaml.safe_load((tmp_path / "bi_mat.yaml").read_text(encoding="utf-8"))
    assert tg.KHOA_TOKEN not in d and tg.KHOA_CHAT not in d and d["groq_api_key"] == "gsk_giu_nguyen"


# ---------------- ứng dụng chạy thật ----------------
def _mo(tao_mt, tele, kich_ban: dict):
    pytest.importorskip("flask")
    from test_gd3a_sua_ban_dich import _get, _post
    mt = tao_mt({"theo_doi": {"telegram_api": tele.url}})
    kb = _kb(mt.goc, kich_ban)
    cfg = yaml.safe_load((mt.goc / "config.yaml").read_text(encoding="utf-8"))
    cfg["theo_doi"]["lenh_ytdlp"] = [sys.executable, str(YTDLP_GIA), str(kb)]
    (mt.goc / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    mt.mo()
    return mt, _get, _post


def _api(mt, _get) -> dict:
    ma, b, _ = _get(mt, "/api/nguon")
    assert ma == 200
    return json.loads(b.decode("utf-8"))


def test_T10_them_nguon_tai_ve_chay_toi_xong_va_bao_telegram(tao_mt, tele):
    mt, _get, _post = _mo(tao_mt, tele, {"nguon": {KENH: {"title": "Kênh phim thử", "entries": _entries(2, 1)}}})
    ma, b, _ = _get(mt, "/nguon")
    assert ma == 200 and "Nguồn theo dõi" in b.decode("utf-8")
    assert "/nguon" in _get(mt, "/")[1].decode("utf-8")
    ma, j = _post(mt, "/api/telegram", {"token": TOKEN})
    assert ma == 200 and TOKEN not in json.dumps(j)
    ma, j = _post(mt, "/api/telegram/tim_chat", {})
    assert ma == 200 and j["chat_id"] == "555", j
    ma, j = _post(mt, "/api/telegram/thu", {})
    assert ma == 200 and tele.tin, j
    d = _api(mt, _get)
    assert d["telegram"]["san_sang"] and TOKEN not in json.dumps(d) and d["co_ytdlp"] and not d["tron_goi"]
    ma, j = _post(mt, "/api/nguon/them", {"link": "https://www.youtube.com/@phimthu", "ten_phim": "Sinh ra thời loạn"})
    assert ma == 200, j
    nid = j["id"]
    mt.cho(lambda: _api(mt, _get)["nguon"][0]["trang_thai"] == "cho_chon", 30, "nguồn không chuyển sang chờ chọn")
    ma, j = _post(mt, f"/api/nguon/{nid}/chon", {"tai": [_vid(1)]})
    assert ma == 200 and j["so"] == 1, j
    ten = "Sinh ra thời loạn - Tập 1.mp4"
    mt.cho_tt(ten, "xong", 60)                    # đường ống giả chạy tới xong (không cần bản dịch)
    mt.cho(lambda: "✅ Xong: " + ten in tele.chu(), 15, "không báo Telegram khi video xong")
    assert "Đã tải \"" + ten in tele.chu()
    assert "Tập 2" not in " ".join(mt.ds())       # video không tick: không tải
    nhat_ky = mt.nhat_ky_ung_dung()
    assert TOKEN not in nhat_ky


def test_T11_kiem_tra_ngay_va_loi_can_xem(tao_mt, tele):
    mt, _get, _post = _mo(tao_mt, tele, {"nguon": {KENH: {"title": "Kênh", "entries": _entries(1)}}})
    (mt.goc / "bi_mat.yaml").write_text(yaml.safe_dump({tg.KHOA_TOKEN: TOKEN, tg.KHOA_CHAT: "555"}), encoding="utf-8")
    ma, j = _post(mt, "/api/nguon/them", {"link": KENH, "ten_phim": "Phim"})
    nid = j["id"]
    mt.cho(lambda: _api(mt, _get)["nguon"][0]["trang_thai"] == "cho_chon", 30, "nguồn không chuyển sang chờ chọn")
    _post(mt, f"/api/nguon/{nid}/chon", {"tai": []})
    url2 = f"https://www.youtube.com/watch?v={_vid(2)}"
    _kb(mt.goc, {"nguon": {KENH: {"title": "Kênh", "entries": _entries(2, 1)}},
                 "tai": {url2: {"noi_dung": json.dumps({"loi": {"kieu": "vinh_vien", "o_buoc": "dich"}})}}})
    ma, j = _post(mt, "/api/nguon_kiem_tra", {})
    assert ma == 200
    mt.cho_tt("Phim - Tập 2.mp4", "loi_can_xem", 60)
    mt.cho(lambda: "⚠ Lỗi cần xem: Phim - Tập 2.mp4" in tele.chu(), 15, "không báo Telegram khi lỗi cần xem")
    assert "1 video mới" in tele.chu()


def test_T12_chan_yeu_cau_la(tao_mt, tele):
    mt, _get, _post = _mo(tao_mt, tele, {"nguon": {}})
    import urllib.error
    import urllib.request
    for duong in ("/api/nguon/them", "/api/telegram", "/api/nguon_kiem_tra"):
        req = urllib.request.Request(mt._url(duong), data=b"link=https://www.youtube.com/@x", method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        assert e.value.code == 400
    ma, j = _post(mt, "/api/telegram", {"token": "khong hop le"})
    assert ma == 400
    ma, j = _post(mt, "/api/nguon/them", {"link": "https://www.douyin.com/video/1"})
    assert ma == 400 and "Douyin" in j["loi"]
    assert _api(mt, _get)["nguon"] == []
