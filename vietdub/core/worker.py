"""Tiến trình con xử lý MỘT video (mục 4.3 bản mô tả).

Chỉ làm 3 việc: chạy từng bước, ghi kết quả từng bước vào thư mục tạm của video, báo tiến độ vào
tien_do.json (kèm "nhịp tim" mỗi giây). Không bao giờ ghi trạng thái vào cơ sở dữ liệu.

Mã thoát: 0 = xong · 2 = lỗi tạm thời (sẽ tự thử lại) · 3 = lỗi cần người xem · 4 = chương trình chính đã tắt ·
5 = xong lượt 1, chờ bản dịch.

che_do="gia": ĐƯỜNG ỐNG GIẢ để kiểm thử hàng chờ / nút bấm / thử lại (GĐ1).
che_do="that": lượt 1 (luot1.py — quét chữ, nghe tiếng, xuất file cần dịch); đã nhận đủ bản dịch thì chạy tiếp
lượt 2 (luot2.py — tạo giọng, xếp lịch, trộn âm, phụ đề, ghép video).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

from .fileops import ghi_nguyen_tu

# Thanh tiến độ của thư viện nghe tiếng (tqdm) chỉ làm rác nhật ký: VietDub tự báo tiến độ theo đoạn
os.environ.setdefault("TQDM_DISABLE", "1")
from .luot1 import LoiCanXem, LoiTamThoi, Luot1

MA_XONG, MA_LOI_TAM, MA_LOI_CAN_XEM, MA_MAT_CHA, MA_CHO_DICH = 0, 2, 3, 4, 5

BUOC = [("kiem_tra", "Kiểm tra video"), ("quet_chu", "Quét chữ Trung"), ("nghe_tieng", "Nghe tiếng"),
        ("ho_so", "Hồ sơ phim"), ("dich", "Dịch"), ("tao_giong", "Tạo giọng"), ("tron_am", "Trộn âm"),
        ("ghep", "Ghép video")]


class TienDo:
    """Ghi tien_do.json mỗi khi đổi bước/% và ít nhất mỗi giây một lần (nhịp tim)."""

    def __init__(self, thu_muc: Path):
        self.file = thu_muc / "tien_do.json"
        self.buoc, self.phan_tram = "", 0
        self._khoa = threading.Lock()
        self._dung = threading.Event()

    def _ghi(self) -> None:
        with self._khoa:
            data = {"buoc": self.buoc, "phan_tram": self.phan_tram, "nhip_tim": time.time(), "pid": os.getpid()}
            try:
                ghi_nguyen_tu(self.file, json.dumps(data, ensure_ascii=False))
            except OSError:
                pass     # bộ điều phối đang đọc file đúng lúc này — lần ghi sau sẽ được

    def dat(self, buoc: str, phan_tram: int) -> None:
        self.buoc, self.phan_tram = buoc, int(phan_tram)
        self._ghi()

    def bat_dau(self) -> None:
        def _nhip():
            while not self._dung.wait(1.0):
                self._ghi()
        threading.Thread(target=_nhip, daemon=True).start()
        self._ghi()

    def dung(self) -> None:
        self._dung.set()


def _stdin_thanh_rong() -> int:
    """Chuyển ống nối với chương trình chính ra khỏi stdin (trả về số hiệu mới của ống, không cho con cháu
    thừa hưởng), rồi trỏ stdin vào NUL.

    Vì sao: trên Windows, khi một luồng đang chờ đọc ống stdin mà luồng khác mở chương trình con (ffprobe,
    ffmpeg...) không chỉ định stdin, chương trình con được trao đúng ống đó -> TREO (đo được trên máy Windows của
    GitHub, 08/12/2026: tiến trình xử lý đứng im ở bước đầu tiên). Trỏ stdin vào NUL thì mọi chương trình con —
    kể cả do thư viện ngoài mở — chỉ nhận NUL."""
    ong = os.dup(0)                                   # số hiệu mới, mặc định không thừa hưởng
    nul = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nul, 0)
    os.close(nul)
    if os.name == "nt":
        import ctypes
        import msvcrt
        ctypes.windll.kernel32.SetStdHandle(-10, msvcrt.get_osfhandle(0))     # STD_INPUT_HANDLE
    try:
        sys.stdin = open(0, "r", closefd=False)
    except Exception:
        pass
    return ong


def theo_doi_chuong_trinh_chinh() -> None:
    """Ống nối với chương trình chính (ban đầu là stdin) bị đóng — chương trình chính tắt, kể cả tắt ngang —
    thì tự thoát ngay, không để lại tiến trình mồ côi tiếp tục ghi file."""
    ong = _stdin_thanh_rong()

    def _doc():
        try:
            while os.read(ong, 1):
                pass
        except Exception:
            pass
        os._exit(MA_MAT_CHA)
    threading.Thread(target=_doc, daemon=True).start()


def _ghi_nhat_ky_chay(thu_muc: Path, dong: str) -> None:
    with open(thu_muc / "chay.log", "a", encoding="utf-8") as f:
        f.write(f"{time.time():.3f} {dong}\n")


def chay_duong_ong_gia(video: Path, thu_muc: Path, cfg: dict, td: TienDo) -> None:
    """Đường ống giả: nội dung file video là JSON chỉ dẫn cách giả lập, ví dụ
    {"giay_moi_buoc": 0.5, "doan_quet": 4, "hong": false,
     "loi": {"kieu": "tam_thoi"|"vinh_vien", "so_lan": 2, "o_buoc": "dich", "dem_o": "<đường dẫn>"}}"""
    try:
        chi_thi = json.loads(video.read_text(encoding="utf-8"))
        if not isinstance(chi_thi, dict):
            chi_thi = {}
    except Exception:
        chi_thi = {}
    giay = float(chi_thi.get("giay_moi_buoc", 0.2))
    so_doan = max(1, int(chi_thi.get("doan_quet", 4)))
    loi = chi_thi.get("loi") or {}

    def tiem_loi(buoc: str) -> None:
        if loi.get("o_buoc") != buoc:
            return
        dem_p = Path(loi["dem_o"]) if loi.get("dem_o") else thu_muc / "dem_loi_gia"
        dem = int(dem_p.read_text() or 0) if dem_p.exists() else 0
        if dem < int(loi.get("so_lan", 1)):
            dem_p.write_text(str(dem + 1))
            thong_bao = f"Lỗi giả lập ở bước {buoc} (lần {dem + 1})"
            if loi.get("kieu") == "vinh_vien":
                raise LoiCanXem(thong_bao)
            raise LoiTamThoi(thong_bao)

    for ma, ten in BUOC:
        moc = thu_muc / f"xong_{ma}"
        if moc.exists():
            continue                                   # bước đã xong ở lần chạy trước: không làm lại
        td.dat(ten, 0)
        _ghi_nhat_ky_chay(thu_muc, f"BAT_DAU {ma}")
        tiem_loi(ma)
        if ma == "kiem_tra" and chi_thi.get("hong"):
            raise LoiCanXem("Video hỏng hoặc không đọc được (giả lập)")
        if ma == "quet_chu":
            for d in range(so_doan):                   # lưu tiến độ theo từng đoạn (mục 6 bản mô tả)
                moc_doan = thu_muc / f"xong_quet_chu_doan_{d}"
                if moc_doan.exists():
                    continue
                time.sleep(giay / so_doan)
                ghi_nguyen_tu(moc_doan, "1")
                _ghi_nhat_ky_chay(thu_muc, f"XONG quet_chu_doan_{d}")
                td.dat(ten, int((d + 1) / so_doan * 100))
        elif ma == "ghep":
            time.sleep(giay)
            ghi_nguyen_tu(cfg["output_dir"] / f"{video.stem}.vi.mp4", f"video giả của {video.name}")
        else:
            time.sleep(giay)
        ghi_nguyen_tu(moc, "1")
        _ghi_nhat_ky_chay(thu_muc, f"XONG {ma}")
        td.dat(ten, 100)


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="vietdub.core.worker")
    ap.add_argument("--config", required=True)
    ap.add_argument("--video", required=True)
    ap.add_argument("--thu-muc-tam", required=True)
    ap.add_argument("--che-do", default="that", choices=["that", "gia"])
    ap.add_argument("--ma-phim", default="VD0000")
    a = ap.parse_args(argv)

    theo_doi_chuong_trinh_chinh()
    from ..config import load_config
    cfg = load_config(a.config)
    video, thu_muc = Path(a.video), Path(a.thu_muc_tam)
    thu_muc.mkdir(parents=True, exist_ok=True)
    _ghi_nhat_ky_chay(thu_muc, f"KHOI_DONG pid={os.getpid()}")
    print(f"[{time.strftime('%H:%M:%S')}] Bắt đầu xử lý {video.name} (chế độ {a.che_do})", flush=True)
    td = TienDo(thu_muc)
    td.bat_dau()
    ket_qua = thu_muc / "ket_qua.json"
    try:
        if a.che_do == "gia":
            chay_duong_ong_gia(video, thu_muc, cfg, td)
            ghi_nguyen_tu(ket_qua, json.dumps({"ok": True}))
            print(f"[{time.strftime('%H:%M:%S')}] Xong", flush=True)
            return MA_XONG
        chung = dict(bao_tien_do=td.dat, ghi_log=lambda d: _ghi_nhat_ky_chay(thu_muc, d),
                     in_ra=lambda d: print(d, flush=True))
        kq = Luot1(video, thu_muc, cfg, a.ma_phim, cfg["can_dich_dir"], **chung).chay()
        from .luot2 import Luot2, ban_dich_du
        if not ban_dich_du(thu_muc):
            ghi_nguyen_tu(ket_qua, json.dumps({"ok": True, "cho_dich": True, **kq}, ensure_ascii=False))
            print(f"[{time.strftime('%H:%M:%S')}] Xong lượt 1 — chờ bản dịch", flush=True)
            return MA_CHO_DICH
        kq = Luot2(video, thu_muc, cfg, a.ma_phim, cfg["can_dich_dir"], **chung).chay()
        ghi_nguyen_tu(ket_qua, json.dumps({"ok": True, **kq}, ensure_ascii=False))
        print(f"[{time.strftime('%H:%M:%S')}] Xong lượt 2 — {kq.get('thanh_pham', '')}", flush=True)
        return MA_XONG
    except LoiCanXem as e:
        ghi_nguyen_tu(ket_qua, json.dumps({"ok": False, "loi": str(e)}, ensure_ascii=False))
        print(f"LỖI CẦN XEM: {e}", flush=True)
        return MA_LOI_CAN_XEM
    except LoiTamThoi as e:
        ghi_nguyen_tu(ket_qua, json.dumps({"ok": False, "loi": str(e)}, ensure_ascii=False))
        print(f"LỖI TẠM THỜI: {e}", flush=True)
        return MA_LOI_TAM
    except Exception as e:
        traceback.print_exc()
        buoc = f"[{td.buoc}] " if td.buoc else ""
        ghi_nguyen_tu(ket_qua, json.dumps({"ok": False, "loi": f"{buoc}Lỗi không mong đợi: {type(e).__name__}: {e} → "
                                           "VietDub sẽ tự thử lại; vẫn lỗi thì gửi tui file nhat_ky.txt trong "
                                           "thư mục _work của video này."}, ensure_ascii=False))
        return MA_LOI_TAM
    finally:
        td.dung()


if __name__ == "__main__":
    ma = main()
    for s in (sys.stdout, sys.stderr):
        try:
            s.flush()
        except Exception:
            pass
    # os._exit thay vì sys.exit: luồng theo dõi stdin đang chặn trên ống đọc, thoát kiểu thường có thể
    # gây lỗi "could not acquire lock for <stdin> at interpreter shutdown" lúc Python dọn dẹp.
    os._exit(ma)
