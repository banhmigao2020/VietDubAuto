"""KIEM_TRA.bat — kiểm tra máy fen có chạy được VietDub không, và đo tốc độ từng bước (mục 13.2 bản mô tả).

  KIEM_TRA.bat                    kiểm tra + chạy thử video mẫu 10 giây đi kèm
  KIEM_TRA.bat "D:\\phim\\tap1.mp4"  như trên + chạy LƯỢT 1 trên video của fen: quét chữ, nghe tiếng, xuất file cần
                                  dịch vào '1. Can dich', in thời gian từng bước (kéo thả video vào KIEM_TRA.bat
                                  cũng được)

Kết quả in ra màn hình và lưu vào kiem_tra_ket_qua.txt (gửi file này hoặc chụp màn hình cho tui).
Không in API key. Chỉ ghi vào '_work\\_kiem_tra' và '1. Can dich'.
"""
from __future__ import annotations

import argparse
import difflib
import importlib
import json
import platform
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

GOC = Path(__file__).resolve().parents[1]
VIDEO_MAU = GOC / "mau" / "video_mau_10s.mp4"
DAT, LOI, CB, TT = "ĐẠT", "LỖI", "CẢNH BÁO", "THÔNG TIN"


class BaoCao:
    def __init__(self):
        self.dong: list[str] = []
        self.so_loi = 0
        self.so_canh_bao = 0
        self.thu_muc_mau: Path | None = None

    def in_(self, s: str = "") -> None:
        print(s, flush=True)
        self.dong.append(s)

    def muc(self, ket_qua: str, ten: str, chi_tiet: str = "") -> None:
        if ket_qua == LOI:
            self.so_loi += 1
        elif ket_qua == CB:
            self.so_canh_bao += 1
        self.in_(f"  [{ket_qua:^9}] {ten}" + (f" — {chi_tiet}" if chi_tiet else ""))


def _phien_ban_ct(lenh: str) -> str | None:
    try:
        r = subprocess.run([lenh, "-version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=30)
        return r.stdout.splitlines()[0] if r.returncode == 0 and r.stdout else None
    except Exception:
        return None


def _thu_import(ten: str, goi: str | None = None) -> tuple[bool, str]:
    try:
        importlib.import_module(ten)
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:120]}"
    try:
        from importlib.metadata import version
        return True, version(goi or ten)
    except Exception:
        return True, ""


def _chuan(s: str) -> str:
    return re.sub(r"[\s，。！？、；：,.!?;:]+", "", s)


def kiem_moi_truong(bc: BaoCao, cfg: dict) -> None:
    from vietdub.core import PHIEN_BAN
    bc.in_(f"VietDubAuto {PHIEN_BAN} — kiểm tra lúc {time.strftime('%d/%m/%Y %H:%M:%S')}")
    bc.in_(f"Thư mục: {GOC}")
    bc.in_("")
    bc.in_("1) Môi trường")
    v = sys.version_info
    bc.muc(DAT if (v.major, v.minor) == (3, 11) else CB, "Python",
           f"{platform.python_version()} ({'đúng bản đã chốt 3.11' if (v.major, v.minor) == (3, 11) else 'đã chốt 3.11.9'})")
    for khoa in ("ffmpeg", "ffprobe"):
        lenh = str(cfg["ffmpeg"][khoa])
        pb = _phien_ban_ct(lenh)
        bc.muc(DAT if pb else LOI, khoa, pb or f"không chạy được '{lenh}' → chạy CAI_DAT.bat hoặc sửa config.yaml")
    for ten, nhan, goi in (("yaml", "pyyaml", "pyyaml"), ("flask", "flask", "flask"), ("openpyxl", "openpyxl", None),
                           ("numpy", "numpy", None), ("cv2", "opencv", "opencv-python")):
        ok, ct = _thu_import(ten, goi)
        bc.muc(DAT if ok else LOI, f"Thư viện {nhan}", ct or "có")
    ok, ct = _thu_import("rapidocr_onnxruntime", "rapidocr-onnxruntime")
    if not ok:
        ok, ct = _thu_import("rapidocr")
    bc.muc(DAT if ok else LOI, "Bộ đọc chữ (RapidOCR)", ct or "có")
    dong_co = str(cfg["asr"].get("engine", "funasr")).lower()
    if dong_co == "tat" or not cfg["asr"].get("enabled", True):
        bc.muc(TT, "Bộ nghe tiếng", "đang tắt trong config.yaml (asr)")
    else:
        ok1, ct1 = _thu_import("funasr")
        ok2, ct2 = _thu_import("faster_whisper", "faster-whisper")
        bc.muc(DAT if (ok1 or ok2) else LOI, "Bộ nghe tiếng",
               f"FunASR: {'có ' + ct1 if ok1 else 'chưa cài'} · faster-whisper: {'có ' + ct2 if ok2 else 'chưa cài'}")
    bc.in_("")
    bc.in_("2) Thư mục")
    for khoa, nhan in (("input_dir", "Video gốc"), ("work_dir", "_work"), ("can_dich_dir", "1. Can dich"),
                       ("da_dich_dir", "2. Da dich"), ("output_dir", "Video thành phẩm")):
        p = Path(cfg[khoa])
        ok = p.is_dir()
        if ok:
            try:
                t = Path(cfg["work_dir"]) / ".thu_ghi" if khoa == "work_dir" else None
                if t:
                    t.write_text("1")
                    t.unlink()
            except OSError:
                ok = False
        bc.muc(DAT if ok else LOI, nhan, str(p))
    bc.muc(TT, "Dịch", "dịch ngoài bằng ChatGPT / Claude — không cần key")


def chay_luot_1(bc: BaoCao, cfg: dict, video: Path, thu_muc: Path, thu_muc_xuat: Path, ma: str) -> dict | None:
    from vietdub.core.luot1 import LoiCanXem, LoiTamThoi, Luot1, doi_giay
    moc: dict = {}

    def _td(buoc: str, pct: int) -> None:
        k = (buoc, pct // 10)
        if 0 < pct < 100 and moc.get("k") != k:
            moc["k"] = k
            print(f"      {buoc}: {pct}%", flush=True)

    t0 = time.time()
    try:
        kq = Luot1(video, thu_muc, cfg, ma, thu_muc_xuat, bao_tien_do=_td, in_ra=lambda d: bc.in_("    " + d)).chay()
    except (LoiCanXem, LoiTamThoi) as e:
        bc.muc(LOI, "Chạy lượt 1", str(e))
        return None
    except Exception as e:
        bc.muc(LOI, "Chạy lượt 1", f"lỗi không mong đợi: {e}")
        bc.in_(traceback.format_exc())
        return None
    bc.in_(f"    Tổng: {doi_giay(time.time() - t0)}")
    return kq


def _bao_nghe_tieng(bc: BaoCao, thu_muc: Path, kq: dict, so_cau_mong: int | None = None) -> None:
    """Nghe ra 0 câu (hoặc quá ít so với mẫu) với video có tiếng là CẢNH BÁO, không phải ĐẠT."""
    asr = json.loads((thu_muc / "nghe_tieng.json").read_text(encoding="utf-8"))
    tg = kq.get("thoi_gian", {}).get("nghe_tieng", {})
    ghi_chu = tg.get("ghi_chu", "")
    cd = thu_muc / "nghe_tieng_chan_doan.json"
    chi_tiet = f" · chẩn đoán: {cd.read_text(encoding='utf-8').strip()}" if cd.exists() else ""
    chi_tiet = chi_tiet.replace("\n", " ")
    if "tắt" in ghi_chu or "không có tiếng" in ghi_chu:
        bc.muc(TT, "Nghe tiếng", ghi_chu)
    elif not asr:
        bc.muc(CB, "Nghe tiếng", f"video có tiếng mà nghe ra 0 câu — {ghi_chu}{chi_tiet}")
    elif so_cau_mong and len(asr) < so_cau_mong - 1:
        bc.muc(CB, "Nghe tiếng", f"chỉ nghe ra {len(asr)}/{so_cau_mong} câu mẫu (giọng máy đọc) — {ghi_chu}"
                                 f"{chi_tiet}")
    else:
        bc.muc(DAT, "Nghe tiếng", f"nghe ra {len(asr)} câu — {ghi_chu}")


def kiem_video_mau(bc: BaoCao, cfg: dict) -> None:
    bc.in_("")
    bc.in_("3) Chạy thử video mẫu 10 giây (4 câu tiếng Trung)")
    if not VIDEO_MAU.exists():
        bc.muc(LOI, "Video mẫu", f"không thấy {VIDEO_MAU}")
        return
    thu_muc = Path(cfg["work_dir"]) / "_kiem_tra" / time.strftime("mau_%Y%m%d_%H%M%S")
    kq = chay_luot_1(bc, cfg, VIDEO_MAU, thu_muc, thu_muc / "xuat", "VD9999")
    if kq is None:
        return
    bc.thu_muc_mau = thu_muc
    mong = json.loads(VIDEO_MAU.with_suffix(".json").read_text(encoding="utf-8"))
    ocr = json.loads((thu_muc / "quet_chu.json").read_text(encoding="utf-8"))
    dung = 0
    for m in mong:
        tot = max((difflib.SequenceMatcher(None, _chuan(m["tieng_trung"]), _chuan(o["text"])).ratio() for o in ocr),
                  default=0)
        dung += tot >= 0.6
    bc.muc(DAT if dung >= 3 else LOI, "Quét chữ", f"đọc ra {len(ocr)} câu, khớp {dung}/{len(mong)} câu mẫu")
    _bao_nghe_tieng(bc, thu_muc, kq, so_cau_mong=len(mong))
    bc.muc(DAT if Path(kq["xlsx"]).exists() else LOI, "Xuất file cần dịch", Path(kq["xlsx"]).name)


def kiem_video_cua_fen(bc: BaoCao, cfg: dict, video: Path) -> None:
    from vietdub.util import slugify
    bc.in_("")
    bc.in_(f"6) Chạy lượt 1 trên video của fen: {video.name}")
    if not video.is_file():
        bc.muc(LOI, "Video", f"không thấy file {video}")
        return
    from vietdub.core import PHIEN_BAN
    # mỗi phiên bản một thư mục: bản mới luôn chạy lại từ đầu, không dùng lại kết quả (có thể sai) của bản cũ
    thu_muc = Path(cfg["work_dir"]) / "_kiem_tra" / f"{slugify(video.stem)}_{video.stat().st_size}_{slugify(PHIEN_BAN)}"
    if (thu_muc / "xong_xuat_can_dich").exists():
        # lần trước đã chạy XONG video này: kéo thả lại = muốn kiểm tra lại -> chạy lại từ đầu
        import shutil
        shutil.rmtree(thu_muc, ignore_errors=True)
        bc.in_("    (video này đã chạy xong lần trước — chạy lại từ đầu)")
    bc.in_(f"    (dừng giữa chừng rồi chạy lại thì làm tiếp từ chỗ đã lưu: {thu_muc})")
    kq = chay_luot_1(bc, cfg, video, thu_muc, Path(cfg["can_dich_dir"]), "VD9000")
    if kq is None:
        return
    info = json.loads((thu_muc / "kiem_tra.json").read_text(encoding="utf-8"))
    phut = max(info["duration"] / 60, 1e-6)
    bc.in_(f"    Video dài {info['duration'] / 60:.1f} phút. Thời gian từng bước (giây xử lý cho 1 phút phim):")
    for b, x in kq["thoi_gian"].items():
        bc.in_(f"      {b:<14} {x['giay']:>8.1f} giây  ({x['giay'] / phut:6.1f} giây/phút phim)  {x['ghi_chu']}")
    _bao_nghe_tieng(bc, thu_muc, kq)
    bc.muc(DAT, "File cần dịch", f"{kq['xlsx']}  và  {Path(kq['txt']).name}")


def kiem_giong(bc: BaoCao, cfg: dict, lam_lai: bool) -> None:
    """Hiệu chuẩn giọng (mục 9.2): đo giọng mẫu đọc bao nhiêu tiếng/giây + mỗi câu tạo giọng mất bao lâu."""
    from vietdub.core.hieu_chuan import CAU_MAU, doc_ket_qua, file_ket_qua, hieu_chuan
    from vietdub.tts import TtsUnavailable, make_engine
    bc.in_("")
    bc.in_("4) Giọng mẫu và hiệu chuẩn giọng (cần cho lượt 2 — lồng tiếng)")
    if not Path(cfg["voice_wav"]).exists():
        bc.muc(CB, "Giọng mẫu", f"chưa có {cfg['voice_wav']} — đặt file giọng 3–8 giây vào đó rồi chạy lại KIEM_TRA")
        return
    cu = None if lam_lai else doc_ket_qua(cfg, str(cfg["tts"]["engine"]))
    if cu:
        bc.muc(DAT, "Hiệu chuẩn giọng", f"{cu['tieng_moi_giay']} tiếng/giây, tạo mỗi câu ~{cu['giay_tao_moi_cau']} "
                                        f"giây (đo ngày {cu['ngay']}; muốn đo lại: KIEM_TRA.bat --do-lai-giong)")
        return
    try:
        may = make_engine(cfg)
    except TtsUnavailable as e:
        bc.muc(LOI, "Bộ tạo giọng", str(e))
        return
    except Exception as e:
        bc.muc(LOI, "Bộ tạo giọng", f"không khởi động được: {type(e).__name__}: {str(e)[:200]}")
        return
    if may is None:
        bc.muc(TT, "Bộ tạo giọng", "đang tắt (tts.engine: none)")
        return
    bc.in_(f"    Đang tạo {len(CAU_MAU)} câu mẫu bằng giọng của fen (lần đầu có thể mất vài phút)...")
    t0 = time.time()
    try:
        kq = hieu_chuan(cfg, may, Path(cfg["work_dir"]) / "_kiem_tra" / "hieu_chuan_giong",
                        bao=lambda i, n: print(f"      câu {i}/{n}", flush=True))
    except Exception as e:
        bc.muc(LOI, "Hiệu chuẩn giọng", f"{type(e).__name__}: {str(e)[:300]}")
        return
    bc.muc(DAT, "Hiệu chuẩn giọng", f"{kq['tieng_moi_giay']} tiếng/giây, tạo mỗi câu ~{kq['giay_tao_moi_cau']} giây "
                                    f"(mất {time.time() - t0:.0f} giây) → lưu vào {file_ket_qua(cfg).name}")
    bc.in_(f"    Ước tính lượt 2: phim 200 câu tạo giọng mất khoảng {kq['giay_tao_moi_cau'] * 200 / 60:.0f} phút.")


BAN_DICH_MAU = {"1": "Bệ hạ, thần có việc gấp cần bẩm báo.", "2": "Các ngươi lui xuống trước đi.",
                "3": "Chuyện này hệ trọng, không được để lộ ra ngoài.", "4": "Sáng mai lên triều rồi bàn tiếp."}


def kiem_long_tieng_mau(bc: BaoCao, cfg: dict) -> None:
    """Lượt 2 trên video mẫu với bản dịch có sẵn: tạo giọng (giọng của fen) → xếp lịch → trộn âm → phụ đề → ghép."""
    from vietdub.core.luot2 import Luot2, luu_ban_dich
    bc.in_("")
    bc.in_("5) Chạy thử lồng tiếng video mẫu (giọng của fen, phụ đề che chữ Trung, ghép video)")
    thu_muc = bc.thu_muc_mau
    if thu_muc is None:
        bc.muc(TT, "Lồng tiếng thử", "bỏ qua vì phần 3 (video mẫu) chưa chạy được")
        return
    if str(cfg["tts"]["engine"]) == "vieneu" and not Path(cfg["voice_wav"]).exists():
        bc.muc(TT, "Lồng tiếng thử", "bỏ qua vì chưa có giọng mẫu")
        return
    luu_ban_dich(thu_muc, {k: {"vi": v, "file": "mau"} for k, v in BAN_DICH_MAU.items()}, True, [])
    cfg2 = {**cfg, "output_dir": thu_muc / "thanh_pham"}
    t0 = time.time()
    try:
        kq = Luot2(VIDEO_MAU, thu_muc, cfg2, "VD9999", thu_muc / "xuat",
                   in_ra=lambda d: bc.in_("    " + d)).chay()
    except Exception as e:
        bc.muc(LOI, "Lồng tiếng thử", f"{type(e).__name__}: {str(e)[:300]}")
        return
    bc.muc(DAT, "Lồng tiếng thử", f"xong trong {time.time() - t0:.0f} giây — MỞ XEM: {kq.get('thanh_pham', '')}")


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="KIEM_TRA")
    ap.add_argument("video", nargs="?", help="video của fen để chạy thử lượt 1 (không bắt buộc)")
    ap.add_argument("--config", default=str(GOC / "config.yaml"))
    ap.add_argument("--ra", default=str(GOC / "kiem_tra_ket_qua.txt"), help="nơi lưu kết quả")
    ap.add_argument("--do-lai-giong", action="store_true", help="hiệu chuẩn giọng lại từ đầu")
    a = ap.parse_args(argv)
    bc = BaoCao()
    try:
        from vietdub.config import load_config
        if not Path(a.config).exists():
            print(f"[   LỖI   ] Không thấy {a.config}. Chép config.yaml từ thư mục VietDub cũ sang đây.")
            return 1
        cfg = load_config(a.config)
        kiem_moi_truong(bc, cfg)
        kiem_video_mau(bc, cfg)
        kiem_giong(bc, cfg, a.do_lai_giong)        # trước video của fen: file cần dịch dùng tốc độ giọng vừa đo
        kiem_long_tieng_mau(bc, cfg)
        if a.video:
            kiem_video_cua_fen(bc, cfg, Path(a.video.strip('"')))
    except Exception as e:
        bc.muc(LOI, "Kiểm tra bị dừng", f"{type(e).__name__}: {e}")
        bc.in_(traceback.format_exc())
    bc.in_("")
    ket = 'ĐẠT HẾT' if bc.so_loi == 0 else f'CÓ {bc.so_loi} LỖI'
    bc.in_(f"KẾT LUẬN: {ket}" + (f" — có {bc.so_canh_bao} CẢNH BÁO, xem các dòng [CẢNH BÁO] ở trên"
                                 if bc.so_canh_bao else ""))
    try:
        Path(a.ra).write_text("\n".join(bc.dong) + "\n", encoding="utf-8-sig")
        print(f"(Đã lưu vào {a.ra})")
    except OSError:
        pass
    return 0 if bc.so_loi == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
