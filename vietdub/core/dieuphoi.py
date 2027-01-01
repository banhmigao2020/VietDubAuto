"""Bộ điều phối: hàng chờ, chạy/dừng tiến trình xử lý, thử lại khi lỗi (mục 4–5 bản mô tả).

Chạy trong MỘT luồng riêng. Đây là nơi DUY NHẤT ghi trạng thái. Giao diện web muốn làm gì
(Tạm dừng, Loại bỏ...) thì gửi lệnh qua goi() và chờ kết quả — không tự ghi trạng thái.
"""
from __future__ import annotations

import json
import logging
import queue
import sys
import threading
import time
from pathlib import Path

from ..util import slugify
from . import fileops, tientrinh
from .csdl import NHAN_TRANG_THAI, Kho

log = logging.getLogger("vietdub.dieuphoi")
CANH_BAO_BANG_TRONG = (" ⚠ Không lập được bảng nhân vật (AI trả về không đọc được) nên đã dịch không có bảng: mở "
                       "👥 Bảng nhân vật, bấm 'Lập lại bảng', xem lại rồi 'Dịch lại theo bảng mới'.")

MAC_DINH = {
    "quet_moi_giay": 5,                 # bao lâu quét thư mục Video gốc một lần
    "so_lan_on_dinh": 2,                # dung lượng không đổi qua mấy lần quét thì coi là chép xong
    "thu_lai_sau_giay": [60, 300, 900], # lỗi tạm thời: tự thử lại sau 1, 5, 15 phút (= tối đa 3 lần)
    "cong": 5000,
    "che_do": "that",                   # "gia" = đường ống giả, chỉ dùng để test
    "cho_tien_trinh_thoat_giay": 15,
    "nhip_tim_cu_giay": 3,              # tiến trình cũ im lặng quá chừng này giây thì coi là đã chết
    "thu_chuyen_file_lan": 5,           # file bị khóa: thử lại 5 lần...
    "thu_chuyen_file_cho_giay": 2,      # ...mỗi lần cách 2 giây
}
DUOI_VIDEO_MAC_DINH = [".mp4", ".mkv", ".mov", ".avi", ".flv", ".webm", ".ts"]

# Nút nào được bấm ở trạng thái nào (bảng 5.1 bản mô tả)
DUOC_PHEP = {
    "uu_tien": {"cho"},
    "tam_dung": {"dang_xu_ly"},
    "tiep_tuc": {"tam_dung"},
    "loai_bo": {"dang_chep", "cho", "dang_xu_ly", "tam_dung", "loi_thu_lai", "loi_can_xem", "cho_ban_dich",
                "dang_dich_ai"},
    "dua_lai": {"da_loai_bo"},
    "thu_ngay": {"loi_thu_lai"},
    "chay_tiep": {"loi_can_xem"},                   # 10/12: chạy lại đúng bước lỗi, GIỮ mọi bước đã xong
    "lam_lai": {"loi_can_xem", "xong"},
    "long_tieng_lai": {"xong"},
    "sua_ban_dich": {"xong", "cho_ban_dich", "dang_dich_ai"},  # màn hình sửa bản dịch (GĐ3a) — không phải nút trên bảng
    "dich_ai": {"cho_ban_dich"},                    # phần 2.5: gửi AI dịch (song song với cách dịch thủ công)
    "dich_lai_bang": {"xong", "cho_ban_dich"},      # phần 2.7: fen sửa bảng nhân vật -> AI dịch lại đúng các câu
                                                    # bị ảnh hưởng, rồi lồng tiếng lại (trang Bảng nhân vật)
    # 01/01: đổi tùy chọn riêng của video (nhạc nền...). Video đã xong: xuất lại từ bước cần, không tạo giọng lại
    "xuat_lai": {"xong", "cho", "tam_dung", "cho_ban_dich", "dang_dich_ai", "loi_thu_lai", "loi_can_xem"},
    "dung_ai": {"dang_dich_ai"},
    "don_dep": {"xong"},
    "an_khoi_ds": {"xong", "loi_can_xem", "da_loai_bo"},  # 11/12: ẩn khỏi danh sách (dọn luôn dữ liệu tạm); 18/12: + đã loại bỏ; video lỗi
                                                    # chỉ khi file gốc đã không còn trong Video gốc
    "sua_quet_chu": {"xong"},                       # 10/12: quét lại phút hỏng (logo...), giữ bản dịch + giọng cũ
}

MA_XONG, MA_LOI_TAM, MA_LOI_CAN_XEM, MA_CHO_DICH = 0, 2, 3, 5


def ma_phim(vid: int) -> str:
    """Mã phim ghi trong tên file cần dịch, để nhận ra bản dịch trả về là của video nào (mục 8.3)."""
    return f"VD{int(vid):04d}"


def cau_hinh_dieu_phoi(cfg: dict) -> dict:
    return {**MAC_DINH, **(cfg.get("dieu_phoi") or {})}


LENH_CO_DU_LIEU = {"sua_ban_dich", "xuat_lai"}
LOI_MAT_GOC = "Không còn thấy file gốc trong Video gốc"
LENH_AN = {"sua_ban_dich", "dich_lai_bang", "xuat_lai"}          # thao tác của màn hình chi tiết / trang bảng nhân vật


def nut_duoc_bam(v: dict, ca_an: bool = False) -> list[str]:
    out = [k for k, tt in DUOC_PHEP.items() if v["trang_thai"] in tt and (ca_an or k not in LENH_AN)]
    if v["trang_thai"] == "loi_can_xem" and not str(v.get("loi") or "").startswith(LOI_MAT_GOC):
        out = [k for k in out if k != "an_khoi_ds"]
    if v.get("da_don"):
        # đã dọn tạm: chỉ còn làm lại từ đầu
        out = [k for k in out if k not in ("don_dep", "long_tieng_lai", "sua_quet_chu", "xuat_lai")]
    return out


class LoiThaoTac(Exception):
    def __init__(self, thong_bao: str, ma_http: int = 409):
        super().__init__(thong_bao)
        self.thong_bao = thong_bao
        self.ma_http = ma_http


class BoDieuPhoi(threading.Thread):
    def __init__(self, cfg: dict, kho: Kho):
        super().__init__(name="vietdub-dieu-phoi", daemon=True)
        self.cfg = cfg
        self.dp = cau_hinh_dieu_phoi(cfg)
        self.kho = kho
        self.goc: Path = cfg["input_dir"]
        self.thu_muc_xong = self.goc / "_da_xu_ly"
        self._trung_ten: dict[str, tuple[int, int]] = {}   # file trùng tên video đã xong: (dung lượng, số lần đứng yên)
        self.thu_muc_loai_bo = self.goc / "_da_loai_bo"
        self.thu_muc_kich_ban: Path = cfg["script_dir"]
        self.can_dich: Path = cfg.get("can_dich_dir") or (cfg["_root"] / "1. Can dich")
        self.da_dich: Path = cfg.get("da_dich_dir") or (cfg["_root"] / "2. Da dich")
        self._bd_on_dinh: dict[str, tuple[tuple, int]] = {}     # file bản dịch -> (chữ ký, số lần quét không đổi)
        self._bd_da_doc: dict[str, tuple] = {}                  # file bản dịch -> chữ ký lúc đã đọc
        self._bd_van_de: dict[str, str] = {}                    # file không nhận ra / hỏng -> lý do
        self._bd_can_xet: set[int] = set()                      # video cần xét lại bản dịch dù không có file mới
        self._ai: dict[int, threading.Event] = {}               # video đang được AI dịch -> cờ dừng của luồng đó
        self._su_kien: queue.Queue = queue.Queue()              # tin từ các luồng dịch AI (chỉ luồng này ghi CSDL)
        self._ai_bao_cho: set[int] = set()
        self.tam: Path = cfg["work_dir"]
        self.ra: Path = cfg["output_dir"]
        self.duoi = {e.lower() for e in ((cfg.get("watch") or {}).get("extensions") or DUOI_VIDEO_MAC_DINH)}
        self._lenh: queue.Queue = queue.Queue()
        self._dung = threading.Event()
        self.san_sang = threading.Event()
        self._proc = None
        self._proc_id: int | None = None
        self._da_chet: set[int] = set()            # video mà tiến trình con đã chắc chắn thoát
        self._kich_thuoc: dict[int, tuple[int, int]] = {}
        self._quet_ke = 0.0
        self.bao = None                            # hàm báo Telegram (app.py gắn vào); None = không báo
        self._tt_cu: dict[int, str] | None = None
        self._bao_ke = 0.0
        self._lan_thu_file = int(self.dp["thu_chuyen_file_lan"])
        self._cho_thu_file = float(self.dp["thu_chuyen_file_cho_giay"])
        self._thu_muc_goi = Path(__file__).resolve().parents[2]   # thư mục chứa gói vietdub
        for d in (self.thu_muc_xong, self.thu_muc_loai_bo):
            d.mkdir(parents=True, exist_ok=True)

    # ================= giao tiếp với giao diện web =================
    def goi(self, hanh_dong: str, vid: int, trang_thai_thay: str | None = None, cho: float = 90,
            du_lieu: dict | None = None) -> dict:
        if not self.is_alive():
            raise LoiThaoTac("Bộ điều phối không chạy", 503)
        hop: dict = {"xong": threading.Event(), "du_lieu": du_lieu or {}}
        self._lenh.put((hanh_dong, vid, trang_thai_thay, hop))
        if not hop["xong"].wait(cho):
            raise LoiThaoTac("Quá thời gian chờ bộ điều phối", 504)
        if "loi" in hop:
            raise hop["loi"]
        return hop.get("kq") or {}

    def dung(self) -> None:
        self._dung.set()

    # ================= vòng lặp chính =================
    def run(self) -> None:
        self.kho.nhan_quyen_ghi()
        self._khoi_phuc()
        self.san_sang.set()
        while not self._dung.is_set():
            try:
                self._mot_vong()
            except Exception:
                log.exception("Lỗi trong vòng điều phối")
            try:
                lenh = self._lenh.get(timeout=0.2)
            except queue.Empty:
                continue
            self._thuc_hien(lenh)
            while True:                       # làm hết các lệnh đang chờ
                try:
                    self._thuc_hien(self._lenh.get_nowait())
                except queue.Empty:
                    break
        for dung in self._ai.values():                # luồng dịch AI: dừng; lần mở sau dịch tiếp từ lô đã lưu
            dung.set()
        # Tắt chương trình đúng cách: dừng video đang chạy, đưa về đầu hàng chờ để lần sau làm tiếp
        if self._proc is not None:
            vid = self._proc_id
            self._dung_tien_trinh()
            self.kho.cap_nhat(vid, trang_thai="cho", vi_tri=self._vi_tri_dau() - 1, pid=None,
                              ghi_chu="Chương trình đã tắt khi đang xử lý — sẽ làm tiếp từ điểm đã lưu")

    def _mot_vong(self) -> None:
        now = time.time()
        self._theo_doi_tien_trinh()
        self._xu_ly_su_kien_ai()
        if now >= self._quet_ke:
            self._quet()
            try:
                self._quet_ban_dich()
            except Exception:
                log.exception("Lỗi khi đọc thư mục bản dịch")
            self._quet_ke = now + float(self.dp["quet_moi_giay"])
        self._den_gio_thu_lai(now)
        self._bat_dau_tiep(now)
        self._chay_ai_dang_cho()
        if self.bao is not None and now >= self._bao_ke:
            self._bao_ke = now + 2
            try:
                self._bao_doi_trang_thai()
            except Exception:
                log.exception("Lỗi khi báo Telegram")

    def _bao_doi_trang_thai(self) -> None:
        """Báo Telegram khi một video vừa xong hoặc vừa lỗi cần xem (lần đầu chỉ ghi nhớ, không báo)."""
        moi = {}
        for v in self.kho.tat_ca_ghi():
            tt = v["trang_thai"]
            moi[v["id"]] = tt
            if self._tt_cu is None or self._tt_cu.get(v["id"]) == tt:
                continue
            if tt == "xong":
                self.bao(f"✅ Xong: {v['ten_file']}")
            elif tt == "loi_can_xem":
                self.bao(f"⚠ Lỗi cần xem: {v['ten_file']} — {str(v.get('loi') or '')[:200]}")
        self._tt_cu = moi

    # ================= khởi động lại sau khi tắt =================
    def _khoi_phuc(self) -> None:
        for v in self.kho.tat_ca_ghi():
            if v["trang_thai"] == "dang_xu_ly":
                self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_dau() - 1, pid=None,
                                  ghi_chu="Chương trình bị tắt khi đang xử lý — sẽ làm tiếp từ điểm đã lưu")
                log.info("Khôi phục: '%s' về đầu hàng chờ", v["ten_file"])

    # ================= hàng chờ =================
    def _vi_tri_dau(self) -> float:
        ds = [v["vi_tri"] for v in self.kho.tat_ca_ghi() if v["trang_thai"] == "cho" and v["vi_tri"] is not None]
        return min(ds) if ds else 0.0

    def _vi_tri_cuoi(self) -> float:
        ds = [v["vi_tri"] for v in self.kho.tat_ca_ghi() if v["vi_tri"] is not None]
        return max(ds) if ds else 0.0

    def _vi_tri_truoc_video_moi(self, vid: int) -> float:
        """19/12: video vừa nhận đủ bản dịch được lồng tiếng TRƯỚC các video chưa quét (video mới), sau các video đã
        dịch xong trước nó (ai dịch xong trước thì lồng tiếng trước). Video mới = trong hàng chờ, chưa có bản dịch
        nhận vào (không có ban_dich_nhan.json). Không có video mới thì về cuối hàng như cũ."""
        cho = sorted((v for v in self.kho.tat_ca_ghi()
                      if v["trang_thai"] == "cho" and v["vi_tri"] is not None and v["id"] != vid),
                     key=lambda v: (v["vi_tri"], v["id"]))
        for i, v in enumerate(cho):
            if not (self._thu_muc_cua(v) / "ban_dich_nhan.json").exists():
                if i == 0:
                    return v["vi_tri"] - 1
                return (cho[i - 1]["vi_tri"] + v["vi_tri"]) / 2
        return self._vi_tri_cuoi() + 1

    def _thu_muc_cua(self, v: dict) -> Path:
        return self.tam / v["thu_muc_tam"]

    # ================= quét thư mục Video gốc =================
    def _quet(self) -> None:
        try:
            files = [p for p in self.goc.iterdir()
                     if p.is_file() and p.suffix.lower() in self.duoi and not p.name.startswith(("~", "."))]
        except FileNotFoundError:
            return
        theo_ten = {v["ten_file"]: v for v in self.kho.tat_ca_ghi()}
        co_mat = set()
        for p in sorted(files, key=lambda x: (x.stat().st_mtime, x.name)):
            co_mat.add(p.name)
            try:
                size = p.stat().st_size
            except OSError:
                continue
            v = theo_ten.get(p.name)
            if v is None:
                vid = self.kho.them(p.name)
                self.kho.cap_nhat(vid, thu_muc_tam=f"{slugify(p.stem)}_{vid}")
                self._kich_thuoc[vid] = (size, 0)
                log.info("Thấy video mới: %s", p.name)
                continue
            tt = v["trang_thai"]
            if v.get("an") and tt != "xong":               # video lỗi đã ẩn mà file gốc xuất hiện lại: hiện lại
                self.kho.cap_nhat(v["id"], an=0)
            if tt == "dang_chep":
                cu, n = self._kich_thuoc.get(v["id"], (-1, 0))
                n = n + 1 if size == cu else 0
                self._kich_thuoc[v["id"]] = (size, n)
                if n >= int(self.dp["so_lan_on_dinh"]):
                    self._kich_thuoc.pop(v["id"], None)
                    self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_cuoi() + 1)
            elif tt == "xong" and v["goc_chua_chuyen"]:
                try:
                    d = fileops.chuyen_vao(p, self.thu_muc_xong, lan=1)
                    self.kho.cap_nhat(v["id"], goc_chua_chuyen=0, ghi_chu="", ten_trong_da_xu_ly=d.name)
                except OSError:
                    pass
            elif tt == "xong" and not self._la_video_cu(v, p, size):
                pass                                       # video MỚI trùng tên: đã đổi tên (hoặc chờ chép xong)
            elif tt in ("xong", "da_loai_bo"):
                # fen thả lại video đã xong / đã loại bỏ vào Video gốc -> xử lý lại
                if tt == "da_loai_bo":                 # video đã loại bỏ thì phải làm lại từ đầu
                    try:
                        fileops.xoa_thu_muc_tam(self.tam, self._thu_muc_cua(v), lan=1)
                    except OSError:
                        pass
                self._kich_thuoc[v["id"]] = (size, 0)
                self.kho.cap_nhat(v["id"], trang_thai="dang_chep", vi_tri=None, so_lan_thu=0, loi="",
                                  da_don=0, an=0, ten_trong_loai_bo="", ghi_chu="Video được thả lại — sẽ xử lý lại")
        for k in [k for k in self._trung_ten if k not in co_mat]:
            self._trung_ten.pop(k, None)
        for ten, v in theo_ten.items():
            if ten in co_mat:
                continue
            if v["trang_thai"] == "dang_chep":       # đang chép thì bị hủy / xóa
                self.kho.xoa(v["id"])
                self._kich_thuoc.pop(v["id"], None)
            elif v["trang_thai"] in ("cho", "tam_dung", "loi_thu_lai", "cho_ban_dich", "dang_dich_ai"):
                self._dung_ai(v["id"])
                self.kho.cap_nhat(v["id"], trang_thai="loi_can_xem", vi_tri=None,
                                  loi=LOI_MAT_GOC + " (bị xóa, đổi tên hoặc chuyển đi?)")

    def _la_video_cu(self, v: dict, p: Path, size: int) -> bool:
        """File p trùng tên video v đã xong: có đúng là video cũ fen thả lại không?
        11/12: fen thả một phim MỚI cũng tên 1.mp4 -> VietDub tưởng là phim cũ (11 tiếng), suýt ghi đè thành phẩm.
        Chờ chép xong (dung lượng đứng yên), rồi so dung lượng với video gốc cũ trong _da_xu_ly (không còn ở đó —
        vd fen chuyển nó ra — thì so với dung lượng ghi lúc kiểm tra video):
        - bằng nhau, hoặc không có gì để so -> video cũ, xử lý lại như trước (trả True);
        - khác -> phim mới: đổi tên thành '<tên> (2).mp4' -> lần quét sau thành video mới, mã VD mới, thành phẩm
          '<tên> (2)_VI.mp4' không đè thành phẩm cũ (trả False)."""
        cu, n = self._trung_ten.get(p.name, (None, 0))
        n = n + 1 if size == cu else 0
        self._trung_ten[p.name] = (size, n)
        if n < int(self.dp["so_lan_on_dinh"]):
            return False                                   # còn đang chép: chờ
        goc_cu = self.thu_muc_xong / (v.get("ten_trong_da_xu_ly") or v["ten_file"])
        try:
            cu = goc_cu.stat().st_size if goc_cu.exists() else None
        except OSError:
            cu = None
        if cu is None:
            cu = (self._doc_json(self._thu_muc_cua(v) / "kiem_tra.json") or {}).get("dung_luong")
        if cu is None or int(cu) == size:
            self._trung_ten.pop(p.name, None)
            return True
        ten_moi = self._ten_khong_trung(p)
        try:
            fileops.chuyen_toi(p, p.with_name(ten_moi), self._lan_thu_file, self._cho_thu_file)
        except OSError as e:
            log.warning("Video mới trùng tên '%s': chưa đổi tên được (%s) — thử lại lần quét sau", p.name, e)
            return False
        self._trung_ten.pop(p.name, None)
        log.info("Video mới trùng tên video đã xong '%s' (khác file) -> đổi tên thành '%s', xử lý như video mới",
                 p.name, ten_moi)
        return False

    def _ten_khong_trung(self, p: Path) -> str:
        da_co = {v["ten_file"] for v in self.kho.tat_ca_ghi()}
        k = 2
        while True:
            ten = f"{p.stem} ({k}){p.suffix}"
            if (ten not in da_co and not (self.goc / ten).exists() and not (self.thu_muc_xong / ten).exists()
                    and not (self.ra / f"{p.stem} ({k})_VI.mp4").exists()):
                return ten
            k += 1

    # ================= thử lại khi lỗi =================
    def _den_gio_thu_lai(self, now: float) -> None:
        for v in self.kho.tat_ca_ghi():
            if v["trang_thai"] == "loi_thu_lai" and (v["thu_lai_luc"] or 0) <= now:
                self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_cuoi() + 1, thu_lai_luc=None)

    def _loi_tam_thoi(self, v: dict, thong_bao: str) -> None:
        cho = list(self.dp["thu_lai_sau_giay"])
        n = int(v["so_lan_thu"])
        if n < len(cho):
            self.kho.cap_nhat(v["id"], trang_thai="loi_thu_lai", so_lan_thu=n + 1,
                              thu_lai_luc=time.time() + float(cho[n]), loi=thong_bao, pid=None, vi_tri=None)
            log.warning("'%s' lỗi, sẽ thử lại lần %d/%d sau %s giây: %s", v["ten_file"], n + 1, len(cho), cho[n],
                        thong_bao)
        else:
            self.kho.cap_nhat(v["id"], trang_thai="loi_can_xem", pid=None, vi_tri=None,
                              loi=f"Đã tự thử lại {len(cho)} lần vẫn lỗi. Lỗi gần nhất: {thong_bao}. Sửa xong nguyên "
                                  "nhân thì bấm '▶ Chạy tiếp' (giữ các bước đã xong).")
            log.error("'%s' lỗi, đã hết %d lần thử lại: %s", v["ten_file"], len(cho), thong_bao)

    # ================= chạy tiến trình xử lý =================
    def _doc_json(self, p: Path) -> dict:
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _bat_dau_tiep(self, now: float) -> None:
        if self._proc is not None:
            return
        cho = sorted((v for v in self.kho.tat_ca_ghi() if v["trang_thai"] == "cho"),
                     key=lambda v: (v["vi_tri"] if v["vi_tri"] is not None else 0, v["id"]))
        if not cho:
            return
        v = cho[0]
        thu_muc = self._thu_muc_cua(v)
        if v["id"] not in self._da_chet:
            td = self._doc_json(thu_muc / "tien_do.json")
            if td and now - float(td.get("nhip_tim", 0)) < float(self.dp["nhip_tim_cu_giay"]):
                return      # tiến trình của lần chạy trước có thể còn sống: chờ nó tự thoát hẳn
        src = self.goc / v["ten_file"]
        if not src.exists():
            self.kho.cap_nhat(v["id"], trang_thai="loi_can_xem", vi_tri=None,
                              loi=LOI_MAT_GOC + " (bị xóa, đổi tên hoặc chuyển đi?)")
            return
        thu_muc.mkdir(parents=True, exist_ok=True)
        (thu_muc / "ket_qua.json").unlink(missing_ok=True)
        lenh = [sys.executable, "-m", "vietdub.core.worker", "--config", str(self.cfg["_config_path"]),
                "--video", str(src), "--thu-muc-tam", str(thu_muc), "--che-do", str(self.dp["che_do"]),
                "--ma-phim", ma_phim(v["id"])]
        self._proc = tientrinh.chay(lenh, thu_muc / "nhat_ky.txt", self._thu_muc_goi)
        self._proc_id = v["id"]
        self._da_chet.discard(v["id"])
        self.kho.cap_nhat(v["id"], trang_thai="dang_xu_ly", pid=self._proc.pid, bat_dau_luc=now, buoc="",
                          phan_tram=0, loi="", ghi_chu="", vi_tri=None)
        log.info("Bắt đầu xử lý: %s", v["ten_file"])

    def _theo_doi_tien_trinh(self) -> None:
        if self._proc is None:
            return
        v = self.kho.lay(self._proc_id)
        if v is None:
            self._dung_tien_trinh()
            return
        thu_muc = self._thu_muc_cua(v)
        td = self._doc_json(thu_muc / "tien_do.json")
        if td and (td.get("buoc", v["buoc"]) != v["buoc"] or int(td.get("phan_tram", 0)) != v["phan_tram"]):
            self.kho.cap_nhat(v["id"], buoc=str(td.get("buoc", "")), phan_tram=int(td.get("phan_tram", 0)))
        ma = self._proc.poll()
        if ma is None:
            return
        tientrinh.dong_ong(self._proc)
        self._proc, self._proc_id = None, None
        self._da_chet.add(v["id"])
        kq = self._doc_json(thu_muc / "ket_qua.json")
        thong_bao = str(kq.get("loi") or "")
        if ma == MA_XONG:
            self._hoan_tat(v)
        elif ma == MA_CHO_DICH:
            ten = Path(str(kq.get("xlsx") or "")).name
            ghi_chu = (f"Đã xuất '{ten}' ({kq.get('so_cau', '?')} câu) vào thư mục '1. Can dich'. Dịch xong thì lưu "
                       "bản dịch vào '2. Da dich'.")
            tt = "cho_ban_dich"
            if self._ai_tu_dong():
                from .dich_ai import chon_ai
                c = chon_ai(self.cfg)
                if c["loi"]:
                    ghi_chu += f" (AI tự dịch đang bật nhưng chưa dùng được: {c['loi']})"
                else:
                    tt, ghi_chu = "dang_dich_ai", f"Đã xuất '{ten}'. AI tự dịch đang bật — sắp gửi AI dịch."
            from .sua_quet import dang_sua
            if dang_sua(self._thu_muc_cua(v)):
                # sửa chỗ quét sai: xét ngay bản dịch cũ (ID cũ giữ nguyên) — không có câu mới thì lồng tiếng luôn
                ghi_chu = "Sửa chỗ quét sai: gộp câu xong, đang ghép bản dịch cũ..."
                self._bd_can_xet.add(v["id"])
            self.kho.cap_nhat(v["id"], trang_thai=tt, pid=None, buoc="", phan_tram=100 if tt == "cho_ban_dich" else 0,
                              loi="", so_lan_thu=0, ghi_chu=ghi_chu)
            log.info("Xong lượt 1, %s: %s", "gửi AI dịch" if tt == "dang_dich_ai" else "chờ bản dịch", v["ten_file"])
        elif ma == MA_LOI_CAN_XEM:
            self.kho.cap_nhat(v["id"], trang_thai="loi_can_xem", pid=None, loi=thong_bao or "Lỗi không xác định")
            log.error("'%s' lỗi cần xem: %s", v["ten_file"], thong_bao)
        else:
            self._loi_tam_thoi(v, thong_bao or f"Tiến trình xử lý dừng bất thường (mã {ma})")

    def _hoan_tat(self, v: dict) -> None:
        ghi_chu, chua_chuyen = "", 0
        src = self.goc / v["ten_file"]
        ten_xong = ""
        if src.exists():
            try:
                ten_xong = fileops.chuyen_vao(src, self.thu_muc_xong, self._lan_thu_file, self._cho_thu_file).name
            except OSError as e:
                chua_chuyen = 1
                ghi_chu = ("Đã xong, nhưng chưa chuyển được video gốc sang _da_xu_ly (file đang được mở ở "
                           f"chương trình khác?) — sẽ tự thử lại. Chi tiết: {e}")
        self.kho.cap_nhat(v["id"], trang_thai="xong", pid=None, buoc="", phan_tram=100, loi="",
                          ghi_chu=ghi_chu, goc_chua_chuyen=chua_chuyen, xong_luc=time.time(), so_lan_thu=0,
                          ten_trong_da_xu_ly=ten_xong)
        log.info("Xong: %s", v["ten_file"])

    def _dung_tien_trinh(self) -> None:
        if self._proc is None:
            return
        tientrinh.giet_cay(self._proc, float(self.dp["cho_tien_trinh_thoat_giay"]))
        if self._proc_id is not None:
            self._da_chet.add(self._proc_id)
        self._proc, self._proc_id = None, None

    # ================= nhận bản dịch (mục 8.1, 8.3, 8.6) =================
    def _f_da_dung(self) -> Path:
        return self.tam / "_ban_dich_da_dung.json"

    def _quet_ban_dich(self) -> None:
        """Đọc file mới / mới sửa trong '2. Da dich', nhận ra của video nào, ghép theo ID, kiểm tra.
        Đủ câu và không có lỗi nặng -> cất file vào '_da_dung', video vào CUỐI hàng chờ (lượt 2)."""
        from . import ban_dich as bd
        from .bang_cau import so_tieng_toi_da, toc_do_giong
        from .luot2 import luu_ban_dich
        if not self.da_dich.exists():
            return
        from .dich_ai import la_file_ai
        cho = [v for v in self.kho.tat_ca_ghi() if v["trang_thai"] in ("cho_ban_dich", "dang_dich_ai")]
        ds_cho = {v["id"] for v in cho}
        if ds_cho != getattr(self, "_bd_cho_cu", None):
            # có video mới vào 'Chờ bản dịch' (hoặc rời đi): đọc lại các file trước đó chưa nhận ra
            for ten in self._bd_van_de:
                self._bd_da_doc.pop(ten, None)
            self._bd_cho_cu = ds_cho
        on_dinh = []
        dang_chep = False                                             # còn file vừa thả vào, chưa chép xong
        thay = set()
        for p in sorted(self.da_dich.iterdir(), key=lambda p: p.name):
            if not bd.la_file_nhan(p):
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            ky = (st.st_size, st.st_mtime_ns)
            cu, n = self._bd_on_dinh.get(p.name, (None, 0))
            n = n + 1 if cu == ky else 0
            self._bd_on_dinh[p.name] = (ky, n)
            if self._bd_da_doc.get(p.name) != ky:
                if n >= int(self.dp["so_lan_on_dinh"]) - 1:
                    on_dinh.append((p, ky))
                else:
                    dang_chep = True
        for ten in list(self._bd_van_de):
            if not (self.da_dich / ten).exists():
                self._bd_van_de.pop(ten)
                thay.add(None)
        if not on_dinh and (not self._bd_can_xet or dang_chep):
            if thay:
                self._ghi_van_de()
            return
        # các video đang chờ bản dịch: bảng câu của lượt 1
        uv, cau_cua = [], {}
        for v in cho:
            try:
                cau = json.loads((self._thu_muc_cua(v) / "cau.json").read_text(encoding="utf-8"))
            except Exception:
                continue
            cau_cua[v["id"]] = cau
            uv.append(bd.UngVien(v["id"], ma_phim(v["id"]), v["ten_file"], {int(c["id"]): c.get("zh", "")
                                                                             for c in cau}))
        # 'Lồng tiếng lại': chờ mọi file vừa thả vào '2. Da dich' chép xong rồi mới xét (fen thả file sửa rồi bấm nút
        # ngay — xét sớm thì lồng lại bằng bản dịch cũ, file sửa tới sau bị bỏ lỡ)
        doi_video = set() if dang_chep else {vid for vid in self._bd_can_xet if vid in cau_cua}
        self._bd_can_xet -= doi_video
        for p, ky in sorted(on_dinh, key=lambda x: x[1][1]):          # file cũ trước, file mới sau (mới thắng)
            doc = bd.doc_file(p)
            if doc.khoa:
                continue                                              # đang mở trong Excel: lần quét sau đọc lại
            self._bd_da_doc[p.name] = ky
            ma_biet = {ma_phim(x["id"]) for x in self.kho.tat_ca_ghi() if x["trang_thai"] != "da_loai_bo"}
            u, cach = bd.nhan_ra(doc, uv, ma_biet) if doc.dong else (None, "; ".join(doc.loi) or "file trống")
            if u is None:
                self._bd_van_de[p.name] = cach
                log.warning("Bản dịch '%s': chưa nhận ra của video nào — %s", p.name, cach)
                thay.add(p.name)
                continue
            self._bd_van_de.pop(p.name, None)
            thay.add(p.name)
            vu = self.kho.lay(u.vid)
            la_ai = la_file_ai(p.name)
            if vu["trang_thai"] == "dang_dich_ai" and not la_ai:
                # bản dịch của fen luôn thắng: dừng AI, dùng bản của fen (câu fen chưa dịch vẫn chờ như thường)
                self._dung_ai(u.vid)
                self.kho.cap_nhat(u.vid, trang_thai="cho_ban_dich", buoc="", phan_tram=0,
                                  ghi_chu="Đã nhận bản dịch của fen — dừng AI")
                log.info("Nhận bản dịch của fen cho '%s' — dừng AI", u.ten_video)
            tm = self._thu_muc_cua(vu)
            nhan = self._doc_json(tm / "ban_dich_nhan.json") or {"cau": {}, "file": {}}
            loi_file = list(doc.loi)
            la = {i for i, _, _ in doc.dong if i not in u.cau}
            if la:
                from .sua_quet import id_da_bo
                la -= id_da_bo(tm, u.cau)                     # dòng logo / rác đã bị 'Sửa chỗ quét sai' bỏ đi
            la = sorted(la)
            if la:
                loi_file.append(f"có {len(la)} ID không có trong phim: {bd.rut_gon_ds(la)}")
            for i, vi, _ in doc.dong:
                if i in u.cau and vi.strip():
                    cu = nhan["cau"].get(str(i))
                    if la_ai and cu and not la_file_ai(cu.get("file", "")):
                        continue                                      # câu fen đã dịch: AI không được đè
                    nhan["cau"][str(i)] = {"vi": vi.strip(), "file": p.name}
            nhan["file"][p.name] = {"loi": loi_file, "cach_nhan": cach}
            fileops.ghi_nguyen_tu(tm / "ban_dich_nhan.json", json.dumps(nhan, ensure_ascii=False))
            log.info("Bản dịch '%s' -> '%s' (nhận ra theo %s, %d dòng)", p.name, u.ten_video, cach, len(doc.dong))
            doi_video.add(u.vid)
        for vid in doi_video:
            v = self.kho.lay(vid)
            tm = self._thu_muc_cua(v)
            nhan = self._doc_json(tm / "ban_dich_nhan.json")
            cau = cau_cua[vid]
            toc = toc_do_giong(self.cfg)[0]
            toi_da = {int(c["id"]): so_tieng_toi_da(c, self.cfg, toc) for c in cau}
            kt = bd.kiem_tra(cau, {int(k): x for k, x in nhan["cau"].items()}, toi_da)
            loi = [(f, l) for f, x in nhan["file"].items() for l in x["loi"]]
            goc = Path(v["ten_file"]).stem
            bc = self.da_dich / f"{goc} [{ma_phim(vid)}].kiem_tra.xlsx"
            so = f"{len(cau) - len(kt['thieu'])}/{len(cau)} câu"
            if loi:
                try:
                    bd.bao_cao_kiem_tra(bc, ma_phim(vid), v["ten_file"], loi, kt["canh_bao"], kt["thieu"])
                except OSError:
                    pass
                self.kho.cap_nhat(vid, ghi_chu=f"Bản dịch có {len(loi)} lỗi (đã nhận {so}) — xem '{bc.name}' trong "
                                                "'2. Da dich', sửa file rồi lưu lại. Lỗi đầu: " + loi[0][1])
                continue
            from .sua_quet import dang_sua
            if kt["thieu"] and dang_sua(tm):
                xk = self._doc_json(tm / "xuat_can_dich.json") or {}
                self.kho.cap_nhat(vid, ghi_chu=f"Sửa chỗ quét sai: còn {len(kt['thieu'])} câu mới chưa dịch (ID "
                                                f"{bd.rut_gon_ds(kt['thieu'])}). Bấm '🤖 Dịch bằng AI', hoặc dịch file "
                                                f"'{Path(str(xk.get('xlsx') or '')).name}' trong '1. Can dich'.")
                continue
            if kt["thieu"]:
                self.kho.cap_nhat(vid, ghi_chu=f"Đã nhận {so}, còn thiếu ID {bd.rut_gon_ds(kt['thieu'])}. Dịch nốt "
                                                "rồi lưu vào '2. Da dich' (tên gì cũng được).")
                continue
            # ĐỦ: chốt bản dịch, cất file đã dùng, vào cuối hàng chờ
            luu_ban_dich(tm, nhan["cau"], True, kt["canh_bao"])
            da_dung = self._doc_json(self._f_da_dung()) or {}
            cat = []
            for ten in nhan["file"]:
                f = self.da_dich / ten
                if f.exists():
                    try:
                        cat.append(fileops.chuyen_vao(f, self.da_dich / "_da_dung", self._lan_thu_file,
                                                      self._cho_thu_file).name)
                    except OSError as e:
                        log.warning("Không cất được %s vào _da_dung: %s", ten, e)
                self._bd_da_doc.pop(ten, None)
            da_dung[str(vid)] = da_dung.get(str(vid), []) + cat
            fileops.ghi_nguyen_tu(self._f_da_dung(), json.dumps(da_dung, ensure_ascii=False))
            try:
                bc.unlink(missing_ok=True)
            except OSError:
                pass
            cb = f", {len(kt['canh_bao'])} cảnh báo" if kt["canh_bao"] else ""
            cb += f", bỏ {len(kt['bo'])} câu ghi [BỎ]" if kt.get("bo") else ""
            self._dung_ai(vid)
            self.kho.cap_nhat(vid, trang_thai="cho", vi_tri=self._vi_tri_truoc_video_moi(vid), so_lan_thu=0, loi="",
                              buoc="", phan_tram=0,
                              ghi_chu=f"Đã nhận đủ bản dịch ({len(cau)} câu{cb}){self._tom_tat_ai(tm, nhan)} — chờ "
                                      "lồng tiếng")
            log.info("Đã nhận đủ bản dịch: %s", v["ten_file"])
        if thay:
            self._ghi_van_de()

    def _ghi_van_de(self) -> None:
        """'2. Da dich\\_VIETDUB_CHUA_NHAN_RA.txt': file nào chưa nhận ra / hỏng và vì sao (xóa khi hết vấn đề)."""
        p = self.da_dich / "_VIETDUB_CHUA_NHAN_RA.txt"
        try:
            if not self._bd_van_de:
                p.unlink(missing_ok=True)
                return
            dong = ["Các file dưới đây VietDub CHƯA dùng được (cập nhật " + time.strftime("%d/%m %H:%M") + "):", ""]
            dong += [f"- {ten}: {ly_do}" for ten, ly_do in sorted(self._bd_van_de.items())]
            fileops.ghi_nguyen_tu(p, "\n".join(dong) + "\n")
        except OSError:
            pass

    def _tra_ban_dich_da_dung(self, vid: int) -> None:
        da_dung = self._doc_json(self._f_da_dung()) or {}
        for ten in da_dung.pop(str(vid), []):
            f = self.da_dich / "_da_dung" / ten
            if f.exists():
                try:
                    fileops.chuyen_vao(f, self.da_dich, 1, 0)
                except OSError as e:
                    log.warning("Không trả được %s về '2. Da dich': %s", ten, e)
        fileops.ghi_nguyen_tu(self._f_da_dung(), json.dumps(da_dung, ensure_ascii=False))

    # ================= thực hiện lệnh từ giao diện =================
    def _thuc_hien(self, lenh) -> None:
        hanh_dong, vid, tt_thay, hop = lenh
        try:
            v = self.kho.lay(vid)
            if v is None:
                raise LoiThaoTac("Không tìm thấy video này", 404)
            if hanh_dong not in DUOC_PHEP:
                raise LoiThaoTac(f"Thao tác không hợp lệ: {hanh_dong}", 400)
            if (tt_thay and tt_thay != v["trang_thai"]) or hanh_dong not in nut_duoc_bam(v, ca_an=True):
                raise LoiThaoTac("Trạng thái đã thay đổi (hiện là: "
                                 f"{NHAN_TRANG_THAI.get(v['trang_thai'], v['trang_thai'])}), không làm gì.", 409)
            ham = getattr(self, "_lenh_" + hanh_dong)
            hop["kq"] = (ham(v, hop["du_lieu"]) if hanh_dong in LENH_CO_DU_LIEU else ham(v)) or {}
            log.info("Đã %s: %s", hanh_dong, v["ten_file"])
        except LoiThaoTac as e:
            hop["loi"] = e
        except Exception as e:
            log.exception("Lỗi khi thực hiện %s", hanh_dong)
            hop["loi"] = LoiThaoTac(f"Lỗi khi thực hiện: {e}", 500)
        finally:
            hop["xong"].set()

    def _dung_neu_dang_chay(self, v: dict) -> bool:
        if self._proc is not None and self._proc_id == v["id"]:
            self._dung_tien_trinh()
            return True
        return False

    def _lenh_uu_tien(self, v: dict):
        self.kho.cap_nhat(v["id"], vi_tri=self._vi_tri_dau() - 1)

    def _lenh_tam_dung(self, v: dict):
        self._dung_neu_dang_chay(v)
        self.kho.cap_nhat(v["id"], trang_thai="tam_dung", pid=None, vi_tri=None,
                          ghi_chu="Đã tạm dừng — giữ nguyên tiến độ")

    def _lenh_tiep_tuc(self, v: dict):
        self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_cuoi() + 1, ghi_chu="")

    def _kich_ban_di_kem(self, ten_video: str, vid: int | None = None) -> list[tuple[Path, Path]]:
        """(nơi đang nằm, nơi cất trong _da_loai_bo) của bảng lời / từ điển / hồ sơ / file cần dịch đi kèm video."""
        goc = Path(ten_video).stem
        out = []
        if vid is not None:
            dau = f"[{ma_phim(vid)}]"
            for thu_muc in (self.can_dich, self.da_dich):
                if thu_muc.exists():
                    for f in thu_muc.iterdir():
                        if f.is_file() and dau in f.name:
                            out.append((f, self.thu_muc_loai_bo / thu_muc.name))
        for thu_muc, cat in ((self.goc, self.thu_muc_loai_bo),
                             (self.thu_muc_kich_ban, self.thu_muc_loai_bo / "kich_ban")):
            if thu_muc.exists():
                for f in thu_muc.iterdir():
                    if f.is_file() and (f.stem == goc or f.name.startswith(goc + ".")) \
                            and f.suffix.lower() in (".xlsx", ".json", ".txt", ".srt"):
                        out.append((f, cat))
        return out

    def _lenh_loai_bo(self, v: dict):
        self._dung_ai(v["id"])
        dang_chay = self._dung_neu_dang_chay(v)
        src = self.goc / v["ten_file"]
        ten_moi = ""
        if src.exists():
            try:
                ten_moi = fileops.chuyen_vao(src, self.thu_muc_loai_bo, self._lan_thu_file, self._cho_thu_file).name
            except OSError as e:
                if dang_chay:
                    self.kho.cap_nhat(v["id"], trang_thai="tam_dung", pid=None, vi_tri=None,
                                      ghi_chu="Loại bỏ không được nên đã tạm dừng")
                raise LoiThaoTac("Không chuyển được video gốc (file đang được chép hoặc đang mở ở chương trình "
                                 f"khác). Thử lại sau. Chi tiết: {e}", 409)
            for f, cat in self._kich_ban_di_kem(v["ten_file"], v["id"]):
                try:
                    fileops.chuyen_vao(f, cat, 1, 0)
                except OSError as e:
                    log.warning("Không chuyển được %s: %s", f.name, e)
        ghi_chu = "" if ten_moi else "Không thấy file gốc — chỉ xóa dữ liệu tạm"
        try:
            fileops.xoa_thu_muc_tam(self.tam, self._thu_muc_cua(v), self._lan_thu_file, self._cho_thu_file)
        except OSError as e:
            # Video đã được cất đi rồi: vẫn phải ghi nhận "Đã loại bỏ", không được để kẹt ở trạng thái cũ.
            ghi_chu = ("Đã loại bỏ, nhưng chưa xóa được dữ liệu tạm (có file đang mở ở chương trình khác?). "
                       f"Sẽ xóa lại khi bấm 'Đưa lại hàng chờ'. Chi tiết: {e}")
        self._kich_thuoc.pop(v["id"], None)
        self.kho.cap_nhat(v["id"], trang_thai="da_loai_bo", ten_trong_loai_bo=ten_moi, vi_tri=None, pid=None,
                          buoc="", phan_tram=0, so_lan_thu=0, thu_lai_luc=None, ghi_chu=ghi_chu)

    def _xoa_tam_hoac_bao(self, v: dict, viec: str) -> None:
        try:
            fileops.xoa_thu_muc_tam(self.tam, self._thu_muc_cua(v), self._lan_thu_file, self._cho_thu_file)
        except OSError as e:
            raise LoiThaoTac(f"Không {viec} được: dữ liệu tạm đang có file mở ở chương trình khác. Đóng chương "
                             f"trình đó rồi bấm lại. Chi tiết: {e}", 409)

    def _lenh_dua_lai(self, v: dict):
        src = self.thu_muc_loai_bo / (v["ten_trong_loai_bo"] or v["ten_file"])
        if not src.exists():
            raise LoiThaoTac("Không thấy video trong _da_loai_bo (đã bị xóa hoặc chuyển đi?)", 409)
        dich = self.goc / v["ten_file"]
        if dich.exists():
            raise LoiThaoTac("Trong Video gốc đã có file trùng tên", 409)
        self._xoa_tam_hoac_bao(v, "đưa lại")          # "xử lý từ đầu": không được dùng lại dữ liệu tạm cũ
        fileops.chuyen_toi(src, dich, self._lan_thu_file, self._cho_thu_file)
        goc = Path(v["ten_file"]).stem
        for thu_muc, ve in ((self.thu_muc_loai_bo, self.goc),
                            (self.thu_muc_loai_bo / "kich_ban", self.thu_muc_kich_ban)):
            if thu_muc.exists():
                for f in thu_muc.iterdir():
                    if f.is_file() and f.name.startswith(goc + ".") and f.suffix.lower() in (".xlsx", ".json",
                                                                                         ".txt", ".srt"):
                        try:
                            fileops.chuyen_toi(f, ve / f.name, 1, 0)
                        except OSError as e:
                            log.warning("Không đưa lại được %s: %s", f.name, e)
        self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_cuoi() + 1, so_lan_thu=0, loi="",
                          ghi_chu="", ten_trong_loai_bo="", da_don=0)

    def _lenh_chay_tiep(self, v: dict):
        if not self._thu_muc_cua(v).exists():
            raise LoiThaoTac("Dữ liệu tạm của video này không còn — chỉ còn 'Làm lại từ đầu'.", 409)
        self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_dau() - 1, so_lan_thu=0, loi="",
                          thu_lai_luc=None, ghi_chu="Chạy tiếp từ bước bị lỗi (giữ các bước đã xong)")

    def _lenh_thu_ngay(self, v: dict):
        self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_dau() - 1, thu_lai_luc=None)

    def _dua_goc_ve(self, v: dict) -> None:
        """Video đã xong: chuyển video gốc từ 'Video gốc\\_da_xu_ly' về 'Video gốc' (để chạy lại)."""
        dich = self.goc / v["ten_file"]
        if dich.exists():
            return                                   # chưa từng chuyển được (file bị khóa lúc xong) — đang ở sẵn
        src = self.thu_muc_xong / (v.get("ten_trong_da_xu_ly") or v["ten_file"])
        if not src.exists():
            raise LoiThaoTac("Không thấy video gốc trong 'Video gốc\\_da_xu_ly' (đã bị xóa hoặc chuyển đi?). Thả lại "
                             "video vào 'Video gốc' rồi bấm lại.", 409)
        try:
            fileops.chuyen_toi(src, dich, self._lan_thu_file, self._cho_thu_file)
        except OSError as e:
            raise LoiThaoTac(f"Không đưa được video gốc về 'Video gốc' (đang mở ở chương trình khác?): {e}", 409)

    def _chuan_bi_long_tieng_lai(self, v: dict) -> None:
        """Giữ quét chữ / nghe tiếng / bảng câu; xóa dấu xong của tạo giọng → ghép video để làm lại."""
        tm = self._thu_muc_cua(v)
        if not (tm / "xong_xuat_can_dich").exists() or not (tm / "ban_dich_nhan.json").exists():
            raise LoiThaoTac("Dữ liệu tạm của video này không còn (đã dọn?) — dùng 'Làm lại từ đầu'.", 409)
        self._dua_goc_ve(v)
        for b in ("tao_giong", "xep_giong", "tron_am", "phu_de", "ghep"):
            (tm / f"xong_{b}").unlink(missing_ok=True)   # các câu giọng đã tạo vẫn giữ (đệm từng câu)
        (tm / "ghep.json").unlink(missing_ok=True)
        try:
            bd = json.loads((tm / "ban_dich.json").read_text(encoding="utf-8"))
            bd["du"] = False
            fileops.ghi_nguyen_tu(tm / "ban_dich.json", json.dumps(bd, ensure_ascii=False))
        except (OSError, ValueError):
            pass
        for ten in [f.name for f in self.da_dich.iterdir()] if self.da_dich.exists() else []:
            self._bd_da_doc.pop(ten, None)           # đọc lại mọi file đang có trong '2. Da dich'

    def _lenh_long_tieng_lai(self, v: dict):
        """Giữ phần quét chữ / nghe tiếng / bảng câu; làm lại tạo giọng → ghép video. Bản dịch: bản đã có + file mới
        trong '2. Da dich' (file mới thắng) — để sửa vài câu chỉ cần thả file có các câu đó."""
        self._chuan_bi_long_tieng_lai(v)
        self._bd_can_xet.add(v["id"])                # xét lại dù không có file mới (dùng bản dịch đã có)
        self.kho.cap_nhat(v["id"], trang_thai="cho_ban_dich", vi_tri=None, so_lan_thu=0, loi="", buoc="",
                          phan_tram=0, ten_trong_da_xu_ly="", ghi_chu="Lồng tiếng lại: đang đọc bản dịch (bản đã có "
                                                                   "+ file mới trong '2. Da dich')...")

    def _lenh_dich_lai_bang(self, v: dict):
        """Phần 2.7: fen sửa bảng nhân vật rồi bấm 'Dịch lại theo bảng mới' — AI dịch lại đúng các câu bị ảnh hưởng
        (câu fen tự dịch giữ nguyên), xong thì tự lồng tiếng lại."""
        from .dich_ai import chon_ai
        tm = self._thu_muc_cua(v)
        if not (tm / "cau.json").exists():
            raise LoiThaoTac("Video này chưa có bảng câu (lượt 1 chưa xong).", 409)
        c = chon_ai(self.cfg)
        if c["loi"]:
            raise LoiThaoTac(c["loi"], 409)
        if v["trang_thai"] == "xong":
            self._chuan_bi_long_tieng_lai(v)
        (tm / "dich_ai").mkdir(parents=True, exist_ok=True)
        fileops.ghi_nguyen_tu(tm / "dich_ai" / "dich_lai_bang", "1")
        self.kho.cap_nhat(v["id"], trang_thai="dang_dich_ai", vi_tri=None, so_lan_thu=0, loi="", buoc="",
                          phan_tram=0, ten_trong_da_xu_ly="",
                          ghi_chu="Sắp gửi AI dịch lại các câu bị ảnh hưởng (bảng nhân vật mới / người nói fen "
                                  "chọn lại)...")

    def _lenh_sua_quet_chu(self, v: dict):
        """Quét lại các phút quét hỏng + gộp câu lại (cắt chữ logo), giữ ID / bản dịch / giọng của câu cũ, rồi lồng
        tiếng lại. Không xóa gì: kết quả cũ cất trong thư mục tạm (xem sua_quet.py)."""
        from .sua_quet import chuan_bi
        tm = self._thu_muc_cua(v)
        if not (tm / "cau.json").exists() or not (tm / "quet_chu").is_dir():
            raise LoiThaoTac("Dữ liệu tạm của video này không còn (đã dọn?) — dùng 'Làm lại từ đầu'.", 409)
        if v["trang_thai"] == "xong":
            self._dua_goc_ve(v)
        try:
            info = chuan_bi(tm, self.cfg)
        except OSError as e:
            raise LoiThaoTac(f"Không chuẩn bị được dữ liệu tạm: {e}", 409)
        n = len(info["hong"])
        phut = ", ".join(str(d + 1) for d in info["hong"][:12]) + (" ..." if n > 12 else "")
        ghi = (f"Sửa chỗ quét sai: quét lại {n} phút hỏng (phút thứ {phut})" if n
               else "Sửa chỗ quét sai: không thấy phút nào quét hỏng — chỉ lọc lại chữ logo")
        if info["logo"]:
            ghi += f"; chữ logo: {', '.join(info['logo'][:3])}"
        self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_dau() - 1, so_lan_thu=0, loi="", buoc="",
                          phan_tram=0, thu_lai_luc=None, ten_trong_da_xu_ly="",
                          ghi_chu=ghi + ". Giữ bản dịch + giọng cũ.")
        log.info("Sửa chỗ quét sai '%s': %s", v["ten_file"], ghi)
        return {"so_phut": n, "phut": [d + 1 for d in info["hong"]], "logo": info["logo"]}

    def _lenh_sua_ban_dich(self, v: dict, du_lieu: dict):
        """Màn hình sửa bản dịch: ghi các câu fen sửa (thắng mọi file), rồi
        - video Xong: lồng tiếng lại (chỉ câu đổi phải tạo giọng lại);
        - video Chờ bản dịch: xét lại ngay (đủ câu thì vào hàng chờ)."""
        tm = self._thu_muc_cua(v)
        if not (tm / "cau.json").exists():
            raise LoiThaoTac("Video này chưa có bảng câu (lượt 1 chưa xong).", 409)
        ids = {str(c["id"]) for c in json.loads((tm / "cau.json").read_text(encoding="utf-8"))}
        sua = {str(k): str(x or "").strip() for k, x in (du_lieu.get("cau") or {}).items()}
        la = sorted(k for k in sua if k not in ids)
        if la:
            raise LoiThaoTac(f"Có ID không thuộc phim: {', '.join(la[:10])}", 400)
        if not sua:
            raise LoiThaoTac("Chưa sửa câu nào.", 400)
        if v["trang_thai"] == "dang_dich_ai":           # fen tự sửa / gõ câu: dừng AI, câu fen gõ luôn thắng
            self._dung_ai(v["id"])
            self.kho.cap_nhat(v["id"], trang_thai="cho_ban_dich", buoc="", phan_tram=0, ghi_chu="Fen tự sửa — dừng AI")
            v = self.kho.lay(v["id"])
        nhan = self._doc_json(tm / "ban_dich_nhan.json") or {"cau": {}, "file": {}}
        for k, x in sua.items():
            if x:
                nhan["cau"][k] = {"vi": x, "file": "giao_dien"}
            else:
                nhan["cau"].pop(k, None)
        nhan["file"].setdefault("giao_dien", {"loi": [], "cach_nhan": "sửa trên giao diện"})
        fileops.ghi_nguyen_tu(tm / "ban_dich_nhan.json", json.dumps(nhan, ensure_ascii=False))
        if v["trang_thai"] == "xong":
            self._lenh_long_tieng_lai(v)
        else:
            self._bd_can_xet.add(v["id"])
        return {"so_cau_sua": len(sua)}

    def _lenh_xuat_lai(self, v: dict, du_lieu: dict):
        """Ghi tùy chọn riêng của video ({"tuy_chon": {khóa: giá trị}}) rồi làm lại từ `tu_buoc` ("tron_am" = đổi tiếng,
        "ghep" = chỉ đổi hình). Video chưa xong: chỉ lưu, tới bước đó sẽ dùng. Giọng và bản dịch giữ nguyên."""
        from .luot2 import F_HINH_CU
        from .nhac_nen import ghi_tuy_chon
        tu_buoc = du_lieu.get("tu_buoc", "tron_am")
        if tu_buoc not in ("tron_am", "ghep"):
            raise LoiThaoTac(f"Bước không hợp lệ: {tu_buoc}", 400)
        tm = self._thu_muc_cua(v)
        xong = v["trang_thai"] == "xong"
        if xong:
            giong = self._doc_json(tm / "giong.json")
            if not (tm / "xong_phu_de").exists() or not (tm / "phu_de.ass").exists() or (
                    giong and not (tm / "ranh_giong.pcm").exists() and not (tm / "ranh_giong.wav").exists()):
                raise LoiThaoTac("Dữ liệu tạm của video này không còn (đã dọn?) — dùng 'Làm lại từ đầu'.", 409)
            self._dua_goc_ve(v)
        tm.mkdir(parents=True, exist_ok=True)
        ghi_tuy_chon(tm, du_lieu.get("tuy_chon") or {})
        if tu_buoc == "ghep":
            (tm / F_HINH_CU).unlink(missing_ok=True)         # hình đổi: phải vẽ lại
        elif xong:
            g = self._doc_json(tm / "ghep.json")
            try:
                st = Path(g["thanh_pham"]).stat()
                if g.get("kich_thuoc", st.st_size) == st.st_size:
                    fileops.ghi_nguyen_tu(tm / F_HINH_CU, json.dumps(
                        {"file": g["thanh_pham"], "dau": [st.st_size, st.st_mtime_ns]}, ensure_ascii=False))
            except (KeyError, OSError):
                pass                                         # không còn bản cũ: ghép lại cả hình
        for b in ("tron_am", "ghep") if tu_buoc == "tron_am" else ("ghep",):
            (tm / f"xong_{b}").unlink(missing_ok=True)
        if xong:
            (tm / "ghep.json").unlink(missing_ok=True)
            self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_dau() - 1, so_lan_thu=0, loi="", buoc="",
                              phan_tram=0, thu_lai_luc=None, ten_trong_da_xu_ly="", goc_chua_chuyen=0,
                              ghi_chu="Xuất lại video (giữ bản dịch và giọng)")
        return {"xuat_lai": xong}

    def _lenh_lam_lai(self, v: dict):
        from .nhac_nen import doc_tuy_chon, ghi_tuy_chon
        rieng = doc_tuy_chon(self._thu_muc_cua(v))           # nhạc nền... fen chọn riêng cho video: giữ lại
        self._xoa_tam_hoac_bao(v, "làm lại từ đầu")
        if rieng:
            ghi_tuy_chon(self._thu_muc_cua(v), rieng)
        if v["trang_thai"] == "xong":
            try:
                self._dua_goc_ve(v)
            except LoiThaoTac:
                self.kho.cap_nhat(v["id"], da_don=1)     # dữ liệu tạm đã xóa: chỉ còn 'Làm lại từ đầu'
                raise
        self._tra_ban_dich_da_dung(v["id"])          # bản dịch đã dùng trả về '2. Da dich' để tự nhận lại
        self._da_chet.add(v["id"])
        self.kho.cap_nhat(v["id"], trang_thai="cho", vi_tri=self._vi_tri_cuoi() + 1, so_lan_thu=0, loi="",
                          ghi_chu="", buoc="", phan_tram=0, thu_lai_luc=None, da_don=0, ten_trong_da_xu_ly="")

    def _lenh_an_khoi_ds(self, v: dict):
        """Ẩn video đã xong / đã loại bỏ khỏi danh sách + dọn dữ liệu tạm. Không đụng video thành phẩm, video gốc trong
        _da_xu_ly / _da_loai_bo. Dòng vẫn giữ trong csdl (mã VD không dùng lại); thả lại video vào Video gốc thì hiện lại.
        Video lỗi: chỉ khi file gốc đã không còn trong Video gốc (vd fen đổi tên phim mới trùng tên)."""
        if v["trang_thai"] == "loi_can_xem" and (self.goc / v["ten_file"]).exists():
            raise LoiThaoTac("File gốc vẫn còn trong Video gốc — dùng 'Loại bỏ' thay vì ẩn.", 409)
        if not v["da_don"]:
            self._xoa_tam_hoac_bao(v, "ẩn khỏi danh sách")
        self.kho.cap_nhat(v["id"], da_don=1, an=1)

    def _lenh_don_dep(self, v: dict):
        self._xoa_tam_hoac_bao(v, "dọn dữ liệu tạm")
        self.kho.cap_nhat(v["id"], da_don=1)

    # ================= dịch bằng AI (phần 2.5) — song song với dịch thủ công =================
    def _ai_tu_dong(self) -> bool:
        from .dich_ai import cau_hinh
        return str(cau_hinh(self.cfg).get("che_do")) == "tu_dong"

    def _tom_tat_ai(self, tm: Path, nhan: dict) -> str:
        from .dich_ai import la_file_ai
        if not any(la_file_ai(x.get("file", "")) for x in (nhan.get("cau") or {}).values()):
            return ""
        kq = self._doc_json(tm / "dich_ai" / "ket_qua.json")
        if not kq:
            return ""
        return (f" · AI: {', '.join(kq.get('ai') or [])}, chi phí ước {kq.get('chi_phi_usd', 0):.4f} USD"
                + (CANH_BAO_BANG_TRONG if kq.get("bang_trong") else ""))

    def _dung_ai(self, vid: int) -> None:
        dung = self._ai.pop(vid, None)
        if dung is not None:
            dung.set()
        self._ai_bao_cho.discard(vid)

    def _lenh_dich_ai(self, v: dict):
        from .dich_ai import chon_ai
        if not (self._thu_muc_cua(v) / "cau.json").exists():
            raise LoiThaoTac("Video này chưa có bảng câu (lượt 1 chưa xong).", 409)
        c = chon_ai(self.cfg)
        if c["loi"]:
            raise LoiThaoTac(c["loi"], 409)
        self.kho.cap_nhat(v["id"], trang_thai="dang_dich_ai", buoc="", phan_tram=0, loi="",
                          ghi_chu="Sắp gửi AI dịch...")

    def _lenh_dung_ai(self, v: dict):
        self._dung_ai(v["id"])
        self.kho.cap_nhat(v["id"], trang_thai="cho_ban_dich", buoc="", phan_tram=0,
                          ghi_chu="Đã dừng AI — fen dịch tay như thường. Phần AI đã dịch được giữ: bấm 'Dịch bằng AI' "
                                  "để dịch tiếp, không tốn tiền dịch lại phần cũ.")

    def _chay_ai_dang_cho(self) -> None:
        dang = [v for v in self.kho.tat_ca_ghi() if v["trang_thai"] == "dang_dich_ai"]
        for vid in [k for k in self._ai if k not in {v["id"] for v in dang}]:
            self._dung_ai(vid)                       # video đã rời trạng thái này bằng đường khác
        from .dich_ai import cau_hinh
        toi_da = max(1, int(cau_hinh(self.cfg).get("so_viec_cung_luc") or 2))
        for v in sorted(dang, key=lambda x: x["id"]):
            if v["id"] in self._ai:
                continue
            if len(self._ai) >= toi_da:
                if v["id"] not in self._ai_bao_cho:
                    self._ai_bao_cho.add(v["id"])
                    self.kho.cap_nhat(v["id"], ghi_chu=f"Chờ lượt AI (đang dịch {len(self._ai)} video khác)")
                continue
            self._bat_dau_ai(v)

    def _bat_dau_ai(self, v: dict) -> None:
        from .dich_ai import DichAI, LoiAI
        vid, dung = v["id"], threading.Event()
        self._ai[vid] = dung
        self._ai_bao_cho.discard(vid)
        tm, ten, ma = self._thu_muc_cua(v), v["ten_file"], ma_phim(vid)
        from .dich_ai import cau_hinh
        # thủ công: tập đầu của phim chờ fen duyệt bảng nhân vật; Tự động trọn gói: không chờ, fen sửa bảng sau
        cho_duyet = (not self._ai_tu_dong()) and bool(cau_hinh(self.cfg).get("duyet_bang_truoc", True))
        self.kho.cap_nhat(vid, buoc="Dịch bằng AI", phan_tram=0, loi="", ghi_chu="Đang gửi AI dịch...")

        def bao(buoc: str, pct: int) -> None:
            self._su_kien.put(("tien_do", vid, dung, (buoc, pct)))

        def chay() -> None:
            try:
                kq = DichAI(self.cfg, tm, ten, ma, dung, bao,
                            lambda s: log.info("[AI %s] %s", ma, s), cho_duyet=cho_duyet).chay()
                self._su_kien.put(("xong", vid, dung, kq))
            except LoiAI as e:
                if e.loai != "dung":
                    self._su_kien.put(("loi", vid, dung, e.thong_bao))
            except Exception as e:                    # không để luồng chết im lặng
                log.exception("Lỗi khi dịch bằng AI: %s", ten)
                self._su_kien.put(("loi", vid, dung, f"lỗi không lường trước: {e}"))

        threading.Thread(target=chay, name=f"vietdub-dich-ai-{vid}", daemon=True).start()
        log.info("Bắt đầu dịch bằng AI: %s", ten)

    def _xu_ly_su_kien_ai(self) -> None:
        while True:
            try:
                loai, vid, dung, du_lieu = self._su_kien.get_nowait()
            except queue.Empty:
                return
            if self._ai.get(vid) is not dung:
                continue                             # tin của luồng đã bị dừng: bỏ qua
            v = self.kho.lay(vid)
            if v is None or v["trang_thai"] != "dang_dich_ai":
                self._dung_ai(vid)
                continue
            if loai == "tien_do":
                buoc, pct = du_lieu
                self.kho.cap_nhat(vid, buoc=buoc, phan_tram=int(pct), ghi_chu="")
                continue
            self._ai.pop(vid, None)
            if loai == "xong":
                kq = du_lieu
                if kq.get("cho_duyet_bang"):
                    self.kho.cap_nhat(vid, trang_thai="cho_ban_dich", buoc="", phan_tram=0, loi="",
                                      ghi_chu=f"Bảng nhân vật phim '{kq.get('ten_phim', '')}' đã lập — mở trang "
                                              "👥 Bảng nhân vật, xem rồi bấm Duyệt; duyệt xong VietDub tự dịch tiếp.")
                    log.info("Chờ duyệt bảng nhân vật: %s", v["ten_file"])
                    continue
                if kq.get("khong_can"):
                    gc = "Fen đã dịch đủ — không cần AI. Đang kiểm tra bản dịch..."
                else:
                    gc = (f"AI đã dịch {kq['da_dich']}/{kq['so_cau']} câu ({', '.join(kq.get('ai') or [])}, chi phí ước "
                          f"{kq.get('chi_phi_usd', 0):.4f} USD) — đang kiểm tra bản dịch...")
                    if kq.get("dich_lai_bang"):
                        gc = (f"AI đã dịch lại {kq.get('so_cau_dich_lai', 0)} câu theo bảng nhân vật mới / người nói "
                              f"fen chọn (chi phí ước "
                              f"{kq.get('chi_phi_usd', 0):.4f} USD) — đang kiểm tra bản dịch rồi lồng tiếng lại...")
                    if kq.get("thieu"):
                        gc += f" Còn {len(kq['thieu'])} câu AI không dịch được: fen dịch tay nốt (trang của video)."
                    if kq.get("can_xem"):
                        gc += (f" {kq['can_xem']} câu nghi sai xưng hô / người nói: đánh dấu 'Cần xem' trên trang "
                               "của video (nút 👥 Cần xem người nói theo đoạn).")
                    if kq.get("bang_trong"):
                        gc += CANH_BAO_BANG_TRONG
                self._bd_can_xet.add(vid)
                self.kho.cap_nhat(vid, trang_thai="cho_ban_dich", buoc="", phan_tram=0, loi="", ghi_chu=gc)
                log.info("Xong dịch bằng AI: %s", v["ten_file"])
            else:
                self.kho.cap_nhat(vid, trang_thai="cho_ban_dich", buoc="", phan_tram=0,
                                  loi=f"Dịch bằng AI dừng: {du_lieu}",
                                  ghi_chu="Fen dịch tay như thường, hoặc sửa lỗi rồi bấm 'Dịch bằng AI' để thử lại "
                                          "(phần đã dịch được giữ, không tốn tiền dịch lại).")
                log.warning("Dịch bằng AI lỗi '%s': %s", v["ten_file"], du_lieu)
