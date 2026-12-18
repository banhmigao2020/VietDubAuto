"""Phần 2.8 — theo dõi nguồn phim (YouTube, Bilibili) và tự tải video mới vào "Video gốc".

Cách chạy:
- Fen thêm một nguồn trên trang "Nguồn theo dõi": link kênh / danh sách phát / một video, hoặc tìm theo tên phim.
- Lần đầu: VietDub liệt kê các video đang có, fen tick video nào muốn làm (không tick = bỏ qua).
- Cứ `kiem_tra_moi_gio` giờ (mặc định 3): xem lại mọi nguồn; video mới -> tải về `Video gốc` (mỗi lần một video).
  Từ đó trở đi là đường đi bình thường của VietDub: bật "Tự động trọn gói" thì dịch AI + lồng tiếng tới thành
  phẩm, tắt thì dừng ở bước chờ bản dịch.
- Báo Telegram (nếu fen đã nhập mã bot): có video mới, tải xong, lỗi tải.

Tải bằng yt-dlp chạy như một chương trình riêng (`python -m yt_dlp`), không nạp vào VietDub: yt-dlp hỏng hay treo
thì VietDub vẫn chạy, và dừng được ngay khi tắt chương trình. YouTube cần thêm `deno` (cài cùng requirements.txt).

Tên file: "<tên phim> - Tập N.mp4" khi fen đặt tên phim cho nguồn (các tập dùng chung một bảng nhân vật), còn không
thì lấy tiêu đề video (kênh đăng trọn bộ phim trong một video). File tải xong ở `_work/theo_doi/dang_tai` rồi mới
chuyển vào `Video gốc`, nên VietDub không bao giờ thấy file tải dở.

Danh sách nguồn lưu ở `_work/theo_doi/nguon.json` (không đụng CSDL của bộ điều phối).
"""
from __future__ import annotations

import importlib.util
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from . import tientrinh
from .fileops import ghi_nguyen_tu

log = logging.getLogger("vietdub.theo_doi")

MAC_DINH = {
    "kiem_tra_moi_gio": 3.0,
    "chat_luong": 1080,            # chiều cao tối đa của video tải về
    "so_lan_thu_tai": 3,           # tải lỗi: thử lại tối đa bấy nhiêu lần rồi mới báo lỗi
    "thu_lai_sau_phut": 30,
    "cho_liet_ke_giay": 180,
    "cho_tai_giay": 4 * 3600,
    "so_ket_qua_tim": 8,
    "lenh_ytdlp": None,            # để trống = python -m yt_dlp (test thay bằng yt-dlp giả)
}

HOST = {"youtube": ("youtube.com", "youtu.be"), "bilibili": ("bilibili.com", "b23.tv")}
TEN_NEN_TANG = {"youtube": "YouTube", "bilibili": "Bilibili"}
TT_VIDEO = ("cho_chon", "bo_qua", "cho_tai", "dang_tai", "da_tai", "loi_tai")
KHOA = threading.Lock()            # web và luồng theo dõi cùng sửa nguon.json: đọc-sửa-ghi phải liền một mạch


class LoiNguon(Exception):
    def __init__(self, thong_bao: str):
        super().__init__(thong_bao)
        self.thong_bao = thong_bao


def cau_hinh(cfg: dict) -> dict:
    return {**MAC_DINH, **(cfg.get("theo_doi") or {})}


# ---------------- link ----------------
def nen_tang_cua(url: str) -> str | None:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return None
    for nt, ds in HOST.items():
        if any(host == h or host.endswith("." + h) for h in ds):
            return nt
    return None


def chuan_link(link: str) -> tuple[str, str]:
    """Kiểm tra link fen dán: chỉ nhận http(s) YouTube / Bilibili. Trả (link đã chuẩn, nền tảng)."""
    link = (link or "").strip()
    if not re.match(r"^https?://", link, re.IGNORECASE) or any(c.isspace() for c in link) or len(link) > 500:
        raise LoiNguon("Link phải bắt đầu bằng https:// và là link YouTube hoặc Bilibili")
    nt = nen_tang_cua(link)
    if nt is None:
        raise LoiNguon("Hiện chỉ theo dõi được YouTube và Bilibili. Douyin, Hồng Quả: fen tải tay vào Video gốc.")
    p = urlsplit(link)
    if nt == "youtube":
        duong = p.path.rstrip("/")
        # trang kênh (@ten, /channel/..., /c/..., /user/...) không kèm tab -> lấy tab Video
        if re.fullmatch(r"/(@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)", duong):
            link = f"https://www.youtube.com{duong}/videos"
    return link, nt


def la_mot_video(url: str) -> bool:
    """Link một video lẻ (không phải kênh / danh sách phát) — chỉ tải một lần, không cần theo dõi tiếp."""
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    if host.endswith("youtu.be"):
        return True
    if "youtube.com" in host:
        return (p.path.startswith(("/watch", "/shorts/")) and "list=" not in p.query)
    if "bilibili.com" in host:
        return p.path.startswith("/video/")
    return False


def link_video(nt: str, e: dict) -> str:
    url = str(e.get("webpage_url") or e.get("url") or "")
    if url.startswith("http") and nen_tang_cua(url) == nt:
        return url
    vid = str(e.get("id") or "")
    if nt == "youtube" and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        return f"https://www.youtube.com/watch?v={vid}"
    if nt == "bilibili" and re.fullmatch(r"BV[0-9A-Za-z]{10}", vid):
        return f"https://www.bilibili.com/video/{vid}"
    return ""


# ---------------- tên file ----------------
def _sach_ten(s: str, toi_da: int = 70) -> str:
    s = unicodedata.normalize("NFC", str(s or ""))
    s = re.sub(r"[#＃]\S+", " ", s)                                  # bỏ hashtag (#aivideo #逆袭)
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f【】\[\]]', " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .-_")
    if len(s) > toi_da:
        s = s[:toi_da].rstrip(" .-_，,。")
    return s


def so_tap(tieu_de: str) -> str | None:
    m = re.search(r"第\s*(\d{1,4})\s*[集话話]", tieu_de or "") or \
        re.search(r"(?:EP|Ep|ep|Tập|tập)\s*\.?\s*(\d{1,4})\b", tieu_de or "")
    return str(int(m.group(1))) if m else None


def ten_file(nguon: dict, video: dict, thu_muc_goc: Path, ten_da_dung: set[str]) -> str:
    phim = _sach_ten(nguon.get("ten_phim") or "", 50)
    if phim:
        tap = so_tap(video.get("tieu_de") or "")
        if tap is None:
            tap = str(1 + sum(1 for v in nguon.get("video") or [] if v.get("trang_thai") == "da_tai"))
        goc = f"{phim} - Tập {tap}"
    else:
        goc = _sach_ten(video.get("tieu_de") or "") or f"video {video.get('id')}"
    ten, k = f"{goc}.mp4", 2
    while (ten in ten_da_dung or (thu_muc_goc / ten).exists() or (thu_muc_goc / "_da_xu_ly" / ten).exists()):
        ten, k = f"{goc} ({k}).mp4", k + 1
    return ten


# ---------------- lưu danh sách nguồn ----------------
def f_nguon(cfg: dict) -> Path:
    return Path(cfg["work_dir"]) / "theo_doi" / "nguon.json"


def doc(cfg: dict) -> dict:
    try:
        d = json.loads(f_nguon(cfg).read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("nguon"), list):
            return d
    except (OSError, ValueError):
        pass
    return {"nguon": [], "kiem_tra_luc": 0, "so_ke_tiep": 1}


def ghi(cfg: dict, d: dict) -> None:
    ghi_nguyen_tu(f_nguon(cfg), json.dumps(d, ensure_ascii=False, indent=1))


def tim_nguon(d: dict, nid: str) -> dict:
    for n in d["nguon"]:
        if n["id"] == nid:
            return n
    raise LoiNguon("Không có nguồn này (đã xóa?)")


# ---------------- gọi yt-dlp ----------------
def co_ytdlp(cfg: dict) -> bool:
    return bool(cau_hinh(cfg)["lenh_ytdlp"]) or importlib.util.find_spec("yt_dlp") is not None


def _tim_deno() -> str | None:
    try:
        import deno  # type: ignore
        p = deno.find_deno_bin()
        if p and Path(p).exists():
            return str(p)
    except Exception:
        pass
    p = shutil.which("deno")
    if p:
        return p
    for ten in ("deno.exe", "deno"):
        q = Path(sys.executable).parent / ten
        if q.exists():
            return str(q)
    return None


def _ffmpeg(cfg: dict) -> str | None:
    f = str(((cfg.get("ffmpeg") or {}).get("ffmpeg")) or "ffmpeg")
    if Path(f).exists():
        return f
    return shutil.which(f)


def lenh_goc(cfg: dict) -> list[str]:
    ch = cau_hinh(cfg)
    if ch["lenh_ytdlp"]:
        lenh = [str(x) for x in ch["lenh_ytdlp"]]
    else:
        lenh = [sys.executable, "-m", "yt_dlp"]
    lenh += ["--ignore-config", "--no-colors", "--no-progress", "--socket-timeout", "30"]
    deno = None if ch["lenh_ytdlp"] else _tim_deno()
    if deno:
        lenh += ["--js-runtimes", f"deno:{deno}"]
    return lenh


def chay(cfg: dict, them: list[str], cho: float, dung: threading.Event | None = None) -> tuple[int, str, str]:
    """Chạy yt-dlp, trả (mã thoát, stdout, stderr). Quá giờ hoặc VietDub tắt -> dừng cả cây tiến trình."""
    if not co_ytdlp(cfg):
        raise LoiNguon("Chưa cài yt-dlp. Tắt VietDub, chạy lại CAI_DAT.bat một lần rồi mở lại.")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    thu_muc = Path(cfg["work_dir"]) / "theo_doi"
    thu_muc.mkdir(parents=True, exist_ok=True)
    out_f, err_f = thu_muc / "ytdlp_ra.txt", thu_muc / "ytdlp_loi.txt"
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "CREATE_NO_WINDOW", 0)} \
        if os.name == "nt" else {"start_new_session": True}
    with open(out_f, "wb") as o, open(err_f, "wb") as e:
        p = subprocess.Popen(lenh_goc(cfg) + them, stdout=o, stderr=e, stdin=subprocess.DEVNULL, env=env,
                             cwd=str(thu_muc), **kw)
        han = time.time() + cho
        while p.poll() is None:
            if time.time() > han or (dung is not None and dung.is_set()):
                tientrinh.giet_cay(p)
                if dung is not None and dung.is_set():
                    raise LoiNguon("VietDub đang tắt — dừng tải")
                raise LoiNguon(f"yt-dlp chạy quá {int(cho // 60)} phút — đã dừng")
            time.sleep(0.2)
    doc_f = (lambda f: f.read_bytes().decode("utf-8", errors="replace"))
    return p.returncode, doc_f(out_f), doc_f(err_f)


def giai_thich_loi(err: str) -> str:
    """Lỗi yt-dlp -> câu dễ hiểu cho fen (dòng ERROR cuối cùng kèm theo, cắt ngắn)."""
    dong = [x for x in err.splitlines() if "ERROR" in x] or [x for x in err.splitlines() if x.strip()]
    chi_tiet = (dong[-1] if dong else "").strip()[:300]
    t = err.lower()
    if "not a bot" in t or "sign in to confirm" in t:
        ly_do = "YouTube đang chặn tải (đòi xác nhận không phải robot). VietDub sẽ thử lại lần kiểm tra sau."
    elif "private video" in t or "video unavailable" in t or "has been removed" in t:
        ly_do = "Video không còn xem được (bị xóa hoặc để riêng tư)."
    elif "members-only" in t or "join this channel" in t or "premium" in t or "大会员" in err:
        ly_do = "Video chỉ dành cho hội viên / tài khoản trả phí — không tải được."
    elif "geo" in t and "restrict" in t or "not available in your country" in t:
        ly_do = "Video bị chặn theo khu vực."
    elif "unable to download" in t or "timed out" in t or "connection" in t:
        ly_do = "Mạng lỗi khi tải."
    elif "javascript" in t or "js runtime" in t or "n challenge" in t:
        ly_do = "yt-dlp thiếu deno để đọc YouTube — chạy lại CAI_DAT.bat."
    else:
        ly_do = "yt-dlp báo lỗi."
    return f"{ly_do} ({chi_tiet})" if chi_tiet else ly_do


def _doc_json(text: str) -> dict:
    for dong in reversed([x for x in text.splitlines() if x.strip().startswith("{")]):
        try:
            d = json.loads(dong)
            if isinstance(d, dict):
                return d
        except ValueError:
            continue
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _muc(nt: str, e: dict) -> dict | None:
    if not isinstance(e, dict):
        return None
    url = link_video(nt, e)
    vid = str(e.get("id") or "")
    if not vid or not url or "list=" in url and "watch" not in url or "/playlist" in url:
        return None
    try:
        tl = float(e.get("duration") or 0)
    except (TypeError, ValueError):
        tl = 0.0
    return {"id": vid[:40], "tieu_de": str(e.get("title") or vid)[:200], "url": url, "thoi_luong": round(tl)}


def liet_ke(cfg: dict, url: str, nt: str, dung: threading.Event | None = None) -> tuple[str, list[dict]]:
    """Liệt kê video của một nguồn (không tải). Trả (tên nguồn, [video mới nhất trước])."""
    ma, ra, loi = chay(cfg, ["--flat-playlist", "-J", "--", url], float(cau_hinh(cfg)["cho_liet_ke_giay"]), dung)
    d = _doc_json(ra)
    if ma != 0 and not d:
        raise LoiNguon(giai_thich_loi(loi))
    if d.get("_type") in ("playlist", "multi_video"):
        ds, ten = d.get("entries") or [], d.get("channel") or d.get("uploader") or d.get("title") or ""
    else:
        ds, ten = [d], d.get("channel") or d.get("uploader") or ""
    out, thay = [], set()
    for e in ds:
        m = _muc(nt, e)
        if m and m["id"] not in thay:
            thay.add(m["id"])
            out.append(m)
    if not out:
        raise LoiNguon("Không thấy video nào ở link này" + (f" — {giai_thich_loi(loi)}" if loi.strip() else ""))
    return str(ten)[:120], out


def tim(cfg: dict, ten: str) -> dict:
    """Tìm theo tên phim trên YouTube và Bilibili. Trả {'ket_qua': [...], 'loi': [...]}."""
    ten = re.sub(r"\s+", " ", (ten or "").strip())[:100]
    if not ten:
        raise LoiNguon("Gõ tên phim cần tìm")
    n = int(cau_hinh(cfg)["so_ket_qua_tim"])
    kq, loi = [], []
    for nt, tien_to in (("youtube", "ytsearch"), ("bilibili", "bilisearch")):
        try:
            ma, ra, err = chay(cfg, ["--flat-playlist", "-J", "--", f"{tien_to}{n}:{ten}"],
                               float(cau_hinh(cfg)["cho_liet_ke_giay"]))
            d = _doc_json(ra)
            if ma != 0 and not d:
                raise LoiNguon(giai_thich_loi(err))
            for e in d.get("entries") or []:
                m = _muc(nt, e)
                if not m:
                    continue
                kenh_url = str(e.get("channel_url") or e.get("uploader_url") or "")
                if kenh_url.startswith("//"):
                    kenh_url = "https:" + kenh_url
                if kenh_url and nen_tang_cua(kenh_url) != nt:
                    kenh_url = ""
                kq.append({**m, "nen_tang": nt, "kenh": str(e.get("channel") or e.get("uploader") or "")[:80],
                           "kenh_url": kenh_url})
        except LoiNguon as e:
            loi.append(f"{TEN_NEN_TANG[nt]}: {e.thong_bao}")
    return {"ket_qua": kq, "loi": loi}


def tai(cfg: dict, url: str, dung: threading.Event | None = None) -> Path:
    """Tải một video vào _work/theo_doi/dang_tai. Trả đường dẫn file .mp4 (hoặc đuôi khác nếu không ghép được)."""
    ch = cau_hinh(cfg)
    tm = Path(cfg["work_dir"]) / "theo_doi" / "dang_tai"
    if tm.exists():
        shutil.rmtree(tm, ignore_errors=True)
    tm.mkdir(parents=True, exist_ok=True)
    q = int(ch["chat_luong"])
    them = ["-f", f"bv*[height<={q}]+ba/b[height<={q}]/bv*+ba/b", "--merge-output-format", "mp4",
            "--no-playlist", "--no-mtime", "-o", str(tm / "video.%(ext)s")]
    ff = _ffmpeg(cfg)
    if ff:
        them += ["--ffmpeg-location", ff]
    ma, _, loi = chay(cfg, them + ["--", url], float(ch["cho_tai_giay"]), dung)
    ds = [p for p in tm.iterdir() if p.is_file() and p.stem == "video" and p.suffix.lower() not in
          (".part", ".ytdl", ".json", ".temp")]
    if ma != 0 or not ds:
        raise LoiNguon(giai_thich_loi(loi))
    return max(ds, key=lambda p: p.stat().st_size)


# ---------------- luồng theo dõi ----------------
class BoTheoDoi(threading.Thread):
    def __init__(self, cfg: dict, bao=None, tron_goi=None):
        super().__init__(name="vietdub-theo-doi", daemon=True)
        self.cfg = cfg
        self.bao = bao or (lambda text: None)
        self.tron_goi = tron_goi or (lambda: False)
        self._dung = threading.Event()
        self._co_viec = threading.Event()
        self._can_doc: list[str] = []
        self._kiem_tra_ngay = False
        self.dang_lam = ""                 # mô tả việc đang làm (hiện trên trang)
        self._khoi_phuc()

    # ----- gọi từ giao diện web -----
    def dung(self) -> None:
        self._dung.set()
        self._co_viec.set()

    def them(self, link: str, ten_phim: str = "", mot_lan: bool = False, chon_san: str = "") -> str:
        url, nt = chuan_link(link)
        ten_phim = _sach_ten(ten_phim, 50)
        mot_lan = bool(mot_lan) or la_mot_video(url)
        with KHOA:
            d = doc(self.cfg)
            for n in d["nguon"]:
                if n["link"] == url:
                    raise LoiNguon("Nguồn này đã có trong danh sách")
            nid = f"n{int(d.get('so_ke_tiep') or 1)}"
            d["so_ke_tiep"] = int(d.get("so_ke_tiep") or 1) + 1
            d["nguon"].append({"id": nid, "link": url, "nen_tang": nt, "ten_phim": ten_phim, "ten_nguon": "",
                               "mot_lan": bool(mot_lan), "chon_san": str(chon_san or "")[:40],
                               "trang_thai": "dang_doc", "loi": "", "them_luc": time.time(), "kiem_tra_luc": 0,
                               "video": []})
            ghi(self.cfg, d)
        self._can_doc.append(nid)
        self._co_viec.set()
        return nid

    def chon(self, nid: str, tai: list[str]) -> int:
        tai = {str(x) for x in tai}
        with KHOA:
            d = doc(self.cfg)
            n = tim_nguon(d, nid)
            if n["trang_thai"] != "cho_chon":
                raise LoiNguon("Nguồn này không còn chờ chọn video")
            so = 0
            for v in n["video"]:
                if v["trang_thai"] == "cho_chon":
                    v["trang_thai"] = "cho_tai" if v["id"] in tai else "bo_qua"
                    so += v["id"] in tai
            n["trang_thai"] = "xong" if n.get("mot_lan") else "theo_doi"
            n["kiem_tra_luc"] = time.time()
            ghi(self.cfg, d)
        self._co_viec.set()
        return so

    def sua(self, nid: str, ten_phim: str) -> None:
        with KHOA:
            d = doc(self.cfg)
            tim_nguon(d, nid)["ten_phim"] = _sach_ten(ten_phim, 50)
            ghi(self.cfg, d)

    def xoa(self, nid: str) -> None:
        with KHOA:
            d = doc(self.cfg)
            n = tim_nguon(d, nid)
            if any(v["trang_thai"] == "dang_tai" for v in n["video"]):
                raise LoiNguon("Nguồn này đang tải một video — đợi tải xong rồi xóa")
            d["nguon"] = [x for x in d["nguon"] if x["id"] != nid]
            ghi(self.cfg, d)

    def tai_lai(self, nid: str, video_id: str) -> None:
        with KHOA:
            d = doc(self.cfg)
            for v in tim_nguon(d, nid)["video"]:
                if v["id"] == video_id and v["trang_thai"] in ("loi_tai", "bo_qua"):
                    v.update(trang_thai="cho_tai", loi="", so_lan=0, thu_lai_luc=0)
                    ghi(self.cfg, d)
                    self._co_viec.set()
                    return
        raise LoiNguon("Video này không ở trạng thái tải lại được")

    def doc_lai(self, nid: str) -> None:
        """Nguồn đọc lỗi lần đầu: đọc lại danh sách video."""
        with KHOA:
            d = doc(self.cfg)
            n = tim_nguon(d, nid)
            if n["trang_thai"] != "loi_doc":
                raise LoiNguon("Nguồn này không bị lỗi đọc")
            n.update(trang_thai="dang_doc", loi="")
            ghi(self.cfg, d)
        self._can_doc.append(nid)
        self._co_viec.set()

    def kiem_tra_ngay(self) -> None:
        self._kiem_tra_ngay = True
        self._co_viec.set()

    def ke_tiep(self) -> float:
        d = doc(self.cfg)
        return float(d.get("kiem_tra_luc") or 0) + float(cau_hinh(self.cfg)["kiem_tra_moi_gio"]) * 3600

    # ----- vòng lặp -----
    def _khoi_phuc(self) -> None:
        with KHOA:
            d = doc(self.cfg)
            doi = False
            for n in d["nguon"]:
                if n["trang_thai"] == "dang_doc":
                    self._can_doc.append(n["id"])
                for v in n["video"]:
                    if v["trang_thai"] == "dang_tai":          # tắt máy giữa lúc tải: tải lại từ đầu
                        v["trang_thai"], doi = "cho_tai", True
            if doi:
                ghi(self.cfg, d)

    def run(self) -> None:
        while not self._dung.is_set():
            self._co_viec.wait(5)
            self._co_viec.clear()
            if self._dung.is_set():
                break
            try:
                while self._can_doc and not self._dung.is_set():
                    self._doc_nguon(self._can_doc.pop(0))
                if self._kiem_tra_ngay or time.time() >= self.ke_tiep():
                    self._kiem_tra_ngay = False
                    self._kiem_tra_tat_ca()
                while not self._dung.is_set() and not self._can_doc and self._tai_tiep():
                    pass
            except Exception:
                log.exception("Lỗi trong luồng theo dõi nguồn")
            finally:
                self.dang_lam = ""

    def _ten(self, n: dict) -> str:
        return n.get("ten_phim") or n.get("ten_nguon") or n["link"]

    def _doc_nguon(self, nid: str) -> None:
        """Lần đầu thêm nguồn: liệt kê video, chờ fen tick."""
        with KHOA:
            try:
                n = dict(tim_nguon(doc(self.cfg), nid))
            except LoiNguon:
                return
        self.dang_lam = f"Đang đọc danh sách video: {self._ten(n)}"
        try:
            ten, ds = liet_ke(self.cfg, n["link"], n["nen_tang"], self._dung)
            loi = ""
        except LoiNguon as e:
            ten, ds, loi = "", [], e.thong_bao
        if self._dung.is_set():
            return
        with KHOA:
            d = doc(self.cfg)
            try:
                n = tim_nguon(d, nid)
            except LoiNguon:
                return
            if loi:
                n.update(trang_thai="loi_doc", loi=loi)
            else:
                bay_gio = time.time()
                n.update(trang_thai="cho_chon", loi="", ten_nguon=ten)
                n["video"] = [{**v, "trang_thai": "cho_chon", "thay_luc": bay_gio, "file": "", "loi": "",
                               "so_lan": 0} for v in ds]
                for v in n["video"]:                       # link một video / "Chỉ tải video này": tick sẵn
                    if v["id"] == n.get("chon_san") or len(n["video"]) == 1:
                        v["chon_san"] = True
            ghi(self.cfg, d)

    def _kiem_tra_tat_ca(self) -> None:
        with KHOA:
            d = doc(self.cfg)
            d["kiem_tra_luc"] = time.time()
            ghi(self.cfg, d)
            ds = [dict(n) for n in d["nguon"] if n["trang_thai"] in ("theo_doi", "loi_kiem_tra")]
        for n0 in ds:
            if self._dung.is_set():
                return
            self.dang_lam = f"Đang kiểm tra video mới: {self._ten(n0)}"
            try:
                _, moi = liet_ke(self.cfg, n0["link"], n0["nen_tang"], self._dung)
                loi = ""
            except LoiNguon as e:
                moi, loi = [], e.thong_bao
            if self._dung.is_set():
                return
            with KHOA:
                d = doc(self.cfg)
                try:
                    n = tim_nguon(d, n0["id"])
                except LoiNguon:
                    continue
                n["kiem_tra_luc"] = time.time()
                if loi:
                    if n.get("loi") != loi:
                        self.bao(f"⚠ Không kiểm tra được nguồn \"{self._ten(n)}\": {loi}")
                    n.update(trang_thai="loi_kiem_tra", loi=loi)
                    ghi(self.cfg, d)
                    continue
                n.update(trang_thai="theo_doi", loi="")
                da_co = {v["id"] for v in n["video"]}
                vua_thay = [{**v, "trang_thai": "cho_tai", "thay_luc": time.time(), "file": "", "loi": "",
                             "so_lan": 0} for v in moi if v["id"] not in da_co]
                n["video"] = vua_thay + n["video"]
                ghi(self.cfg, d)
            if vua_thay:
                ds_ten = "\n".join(f"• {v['tieu_de']}" for v in vua_thay[:10])
                self.bao(f"📡 {len(vua_thay)} video mới ở \"{self._ten(n)}\" — đang tải về Video gốc:\n{ds_ten}")

    def _tai_tiep(self) -> bool:
        """Tải MỘT video đang chờ (cũ nhất trước). Trả False khi không còn gì để tải lúc này."""
        bay_gio = time.time()
        with KHOA:
            d = doc(self.cfg)
            chon = None
            for n in d["nguon"]:
                for v in reversed(n["video"]):
                    if v["trang_thai"] == "cho_tai" and float(v.get("thu_lai_luc") or 0) <= bay_gio:
                        chon = (n, v)
                        break
                if chon:
                    break
            if not chon:
                return False
            n, v = chon
            v["trang_thai"] = "dang_tai"
            ghi(self.cfg, d)
            nid, n_ban, v_ban = n["id"], dict(n), dict(v)
        self.dang_lam = f"Đang tải: {v_ban['tieu_de']}"
        log.info("Tải video từ nguồn '%s': %s", self._ten(n_ban), v_ban["url"])
        try:
            f = tai(self.cfg, v_ban["url"], self._dung)
            loi = ""
        except LoiNguon as e:
            f, loi = None, e.thong_bao
        if self._dung.is_set() and f is None:
            self._dat_video(nid, v_ban["id"], trang_thai="cho_tai")
            return False
        if f is not None:
            try:
                ten = self._chuyen_vao_goc(n_ban, v_ban, f)
            except OSError as e:
                f, loi = None, f"Tải xong nhưng không chuyển được vào Video gốc: {e}"
        if f is None:
            ch = cau_hinh(self.cfg)
            so_lan = int(v_ban.get("so_lan") or 0) + 1
            if so_lan < int(ch["so_lan_thu_tai"]):
                self._dat_video(nid, v_ban["id"], trang_thai="cho_tai", so_lan=so_lan, loi=loi,
                                thu_lai_luc=time.time() + float(ch["thu_lai_sau_phut"]) * 60)
                log.warning("Tải lỗi (lần %d), sẽ thử lại: %s", so_lan, loi)
            else:
                self._dat_video(nid, v_ban["id"], trang_thai="loi_tai", so_lan=so_lan, loi=loi)
                self.bao(f"⚠ Không tải được \"{v_ban['tieu_de']}\" sau {so_lan} lần: {loi}")
            return True
        self._dat_video(nid, v_ban["id"], trang_thai="da_tai", file=ten, loi="", tai_xong_luc=time.time())
        tiep = ("Tự động trọn gói đang bật: VietDub tự dịch AI và lồng tiếng." if self.tron_goi()
                else "Tự động trọn gói đang tắt: video chờ bản dịch như thường.")
        self.bao(f"⬇ Đã tải \"{ten}\" vào Video gốc. {tiep}")
        log.info("Đã tải vào Video gốc: %s", ten)
        return True

    def _chuyen_vao_goc(self, n: dict, v: dict, f: Path) -> str:
        goc = Path(self.cfg["input_dir"])
        goc.mkdir(parents=True, exist_ok=True)
        with KHOA:
            d = doc(self.cfg)
            try:
                n_moi = tim_nguon(d, n["id"])
            except LoiNguon:
                n_moi = n
            da_dung = {x.get("file") for m in d["nguon"] for x in m["video"] if x.get("file")}
            ten = ten_file(n_moi, v, goc, da_dung)
            if f.suffix.lower() != ".mp4":
                ten = ten[:-4] + f.suffix.lower()
        tam = goc / f".dang_chuyen_{v['id']}{f.suffix.lower()}"   # tên bắt đầu bằng '.': bộ điều phối bỏ qua
        shutil.move(str(f), str(tam))
        os.replace(tam, goc / ten)
        return ten

    def _dat_video(self, nid: str, video_id: str, **gia_tri) -> None:
        with KHOA:
            d = doc(self.cfg)
            try:
                n = tim_nguon(d, nid)
            except LoiNguon:
                return
            for v in n["video"]:
                if v["id"] == video_id:
                    v.update(gia_tri)
            ghi(self.cfg, d)
