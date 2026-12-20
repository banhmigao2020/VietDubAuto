"""Lượt 1 THẬT của một video (mục 8.1 bản mô tả): kiểm tra video → quét chữ → nghe tiếng → gộp câu →
xuất file cần dịch. Xong lượt 1 thì video chờ bản dịch (dịch ngoài bằng ChatGPT / Claude).

Dùng chung cho tiến trình xử lý (worker) và cho KIEM_TRA.bat.
- Mỗi bước xong thì ghi mốc `xong_<bước>` trong thư mục tạm → chạy lại (Tạm dừng / tắt ngang) không làm lại.
- Quét chữ lưu tiến độ theo từng đoạn phim (mặc định 60 giây).
- Đo thời gian từng bước: ghi vào `thoi_gian.json` của video và `_work/thoi_gian_cac_buoc.csv` (mở bằng Excel).
- Lỗi: LoiCanXem (không tự khỏi) / LoiTamThoi (sẽ tự thử lại). Thông báo: chuyện gì · ở bước nào · fen làm gì.
"""
from __future__ import annotations

import csv
import gc
import json
import math
import re
import shutil
import subprocess
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from .fileops import ghi_nguyen_tu, la_loi_khoa

_KHONG_CUA_SO = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_HAN = re.compile(r"[\u3400-\u9fff]")

BUOC_LUOT_1 = [("kiem_tra", "Kiểm tra video"), ("quet_chu", "Quét chữ Trung"), ("nghe_tieng", "Nghe tiếng"),
               ("gop_cau", "Gộp câu"), ("xuat_can_dich", "Xuất file cần dịch")]
TEN_BUOC = dict(BUOC_LUOT_1)


class LoiTamThoi(Exception):
    pass


class _NgheRac(Exception):
    """Nghe ra chữ không phải tiếng Trung ngay từ các đoạn đầu."""


class LoiCanXem(Exception):
    pass


def _bao(buoc: str, chuyen: str, cach: str) -> str:
    return f"[{TEN_BUOC.get(buoc, buoc)}] {chuyen} → {cach}"


def can_xem(buoc: str, chuyen: str, cach: str) -> LoiCanXem:
    return LoiCanXem(_bao(buoc, chuyen, cach))


def tam_thoi(buoc: str, chuyen: str, cach: str = "VietDub sẽ tự thử lại, fen không cần làm gì.") -> LoiTamThoi:
    return LoiTamThoi(_bao(buoc, chuyen, cach))


def doi_giay(g: float) -> str:
    g = int(round(g))
    return f"{g // 60} phút {g % 60} giây" if g >= 60 else f"{g} giây"


class Luot1:
    def __init__(self, video: Path, thu_muc: Path, cfg: dict, ma_phim: str, thu_muc_xuat: Path,
                 bao_tien_do: Callable[[str, int], None] | None = None,
                 ghi_log: Callable[[str], None] | None = None, in_ra: Callable[[str], None] = print):
        self.video, self.thu_muc, self.cfg, self.ma = video, thu_muc, cfg, ma_phim
        self.thu_muc_xuat = thu_muc_xuat
        self._bao_tien_do = bao_tien_do or (lambda b, p: None)
        self._ghi_log = ghi_log or (lambda d: None)
        self.in_ra = in_ra
        self.ffmpeg = str(cfg["ffmpeg"]["ffmpeg"])
        self.ffprobe = str(cfg["ffmpeg"]["ffprobe"])
        self.f_thoi_gian = thu_muc / "thoi_gian.json"
        self.thoi_gian: dict = self._doc(self.f_thoi_gian, {})

    # ---------------- tiện ích ----------------
    @staticmethod
    def _doc(p: Path, mac_dinh):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return mac_dinh

    def _ghi(self, ten: str, data) -> None:
        ghi_nguyen_tu(self.thu_muc / ten, json.dumps(data, ensure_ascii=False, indent=1))

    def _xong(self, buoc: str) -> bool:
        return (self.thu_muc / f"xong_{buoc}").exists()

    def _tien_do(self, buoc: str, pct: int) -> None:
        self._bao_tien_do(TEN_BUOC[buoc], int(pct))

    def _ghi_thoi_gian(self, buoc: str, giay: float, ghi_chu: str = "") -> None:
        info = self._doc(self.thu_muc / "kiem_tra.json", {})
        dai = float(info.get("duration") or 0)
        self.thoi_gian[buoc] = {"giay": round(giay, 1), "ghi_chu": ghi_chu}
        ghi_nguyen_tu(self.f_thoi_gian, json.dumps(self.thoi_gian, ensure_ascii=False, indent=1))
        # Bảng chung mọi video: so được tốc độ từng bước trên máy fen. File đang mở trong Excel thì bỏ qua lần này.
        p = self.cfg["work_dir"] / "thoi_gian_cac_buoc.csv"
        try:
            moi = not p.exists()
            with open(p, "a", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                if moi:
                    w.writerow(["NGAY", "VIDEO", "THOI_LUONG_PHIM_GIAY", "BUOC", "GIAY", "GIAY_CHO_MOI_PHUT_PHIM",
                                "GHI_CHU"])
                w.writerow([time.strftime("%Y-%m-%d %H:%M"), self.video.name, round(dai, 1), TEN_BUOC[buoc],
                            round(giay, 1), round(giay / (dai / 60), 1) if dai > 0 else "", ghi_chu])
        except OSError:
            pass

    def _chay_buoc(self, buoc: str, viec: Callable[[], str]) -> None:
        if self._xong(buoc):
            return
        self._tien_do(buoc, 0)
        self._ghi_log(f"BAT_DAU {buoc}")
        t0 = time.time()
        ghi_chu = viec() or ""
        giay = time.time() - t0
        self._ghi_thoi_gian(buoc, giay, ghi_chu)
        ghi_nguyen_tu(self.thu_muc / f"xong_{buoc}", "1")
        self._ghi_log(f"XONG {buoc}")
        self._tien_do(buoc, 100)
        self.in_ra(f"[{time.strftime('%H:%M:%S')}] Xong {TEN_BUOC[buoc]} ({doi_giay(giay)})"
                   + (f" — {ghi_chu}" if ghi_chu else ""))

    # ---------------- chạy cả lượt ----------------
    def chay(self) -> dict:
        self.thu_muc.mkdir(parents=True, exist_ok=True)
        self._chay_buoc("kiem_tra", self.kiem_tra)
        self._chay_buoc("quet_chu", self.quet_chu)
        self._chay_buoc("nghe_tieng", self.nghe_tieng)
        self._chay_buoc("gop_cau", self.gop_cau)
        self._chay_buoc("xuat_can_dich", self.xuat_can_dich)
        kq = self._doc(self.thu_muc / "xuat_can_dich.json", {})
        return {**kq, "thoi_gian": self.thoi_gian}

    # ---------------- 1. kiểm tra video ----------------
    def _tim(self, chuong_trinh: str) -> str | None:
        p = Path(chuong_trinh)
        if p.is_file():
            return str(p)
        return shutil.which(chuong_trinh)

    def kiem_tra(self) -> str:
        if not self._tim(self.ffmpeg) or not self._tim(self.ffprobe):
            raise can_xem("kiem_tra", f"Không tìm thấy ffmpeg / ffprobe ('{self.ffmpeg}', '{self.ffprobe}').",
                          "Cài FFmpeg (chạy CAI_DAT.bat) hoặc sửa đường dẫn mục ffmpeg trong config.yaml, rồi bấm "
                          "'▶ Chạy tiếp'.")
        if not self.video.exists():
            raise can_xem("kiem_tra", "Không còn thấy file video.", "Thả lại video vào Video gốc.")
        from ..ffmpeg_tools import probe
        try:
            info = probe(self.ffprobe, self.video)
        except Exception as e:
            if isinstance(e, OSError) and la_loi_khoa(e):
                raise tam_thoi("kiem_tra", f"File video đang bị chương trình khác giữ ({e}).")
            raise can_xem("kiem_tra", f"Video hỏng hoặc không đọc được ({str(e)[:200]}).",
                          "Mở thử video bằng trình xem phim; tải lại / chép lại video rồi thả vào Video gốc.")
        if info["duration"] < 1 or info["width"] < 16 or info["height"] < 16:
            raise can_xem("kiem_tra", f"Video quá ngắn hoặc không có hình (dài {info['duration']:.1f} giây).",
                          "Kiểm tra lại file video.")
        try:
            info["dung_luong"] = self.video.stat().st_size   # 11/12: để nhận ra phim mới trùng tên phim đã xong
        except OSError:
            pass
        self._ghi("kiem_tra.json", info)
        return (f"{info['width']}x{info['height']}, dài {doi_giay(info['duration'])}"
                + ("" if info["has_audio"] else ", KHÔNG có tiếng"))

    def _info(self) -> dict:
        return self._doc(self.thu_muc / "kiem_tra.json", {})

    # ---------------- 2. quét chữ (lưu theo đoạn) ----------------
    def quet_chu(self) -> str:
        from .. import ocr as m_ocr
        info = self._info()
        if not self.cfg["ocr"].get("enabled", True):
            self._ghi("quet_chu.json", [])
            return "đang tắt quét chữ (ocr.enabled: false)"
        try:
            engine = m_ocr.OcrEngine(int(self.cfg["ocr"].get("gioi_han_tim_chu", 0)))
        except ImportError:
            raise can_xem("quet_chu", "Chưa cài bộ đọc chữ RapidOCR.", "Chạy CAI_DAT.bat rồi bấm '▶ Chạy tiếp'.")
        thu_muc_doan = self.thu_muc / "quet_chu"
        thu_muc_doan.mkdir(exist_ok=True)
        dai = float(info["duration"])
        moi = float(self.cfg["luot_1"]["doan_quet_giay"])
        so_doan = max(1, math.ceil((dai - 1.0) / moi))     # phần lẻ dưới 1 giây gộp vào đoạn cuối
        cac_doan, tk = [], self._doc(thu_muc_doan / "thong_ke.json", {})
        for d in range(so_doan):
            f = thu_muc_doan / f"doan_{d:04d}.json"
            if f.exists():
                cac_doan.append([m_ocr.OcrSeg(**{**x, "bbox": tuple(x["bbox"])}) for x in self._doc(f, [])])
                continue
            bd = d * moi
            dd = moi if d < so_doan - 1 else None             # đoạn cuối: quét tới hết phim
            kt = dai if dd is None else bd + moi

            def _pct(p: int, bd=bd, kt=kt) -> None:
                self._tien_do("quet_chu", min(99, int((bd + p / 100 * (kt - bd)) / dai * 100)))

            try:
                segs = m_ocr.scan_hardsubs(self.video, info, self._cfg_quet(cac_doan), _pct, bat_dau=bd, do_dai=dd,
                                           engine=engine, giu_cuoi=True, thong_ke=tk)
            except MemoryError:
                raise tam_thoi("quet_chu", "Máy hết bộ nhớ (RAM) khi quét chữ.",
                               "Đóng bớt chương trình đang mở; VietDub sẽ tự thử lại và làm tiếp từ đoạn đang dở.")
            ghi_nguyen_tu(f, json.dumps([asdict(s) for s in segs], ensure_ascii=False))
            ghi_nguyen_tu(thu_muc_doan / "thong_ke.json", json.dumps(tk))
            self._ghi_log(f"XONG quet_chu_doan_{d:04d}")
            self._tien_do("quet_chu", min(99, int(kt / dai * 100)))
            cac_doan.append(segs)
        segs = m_ocr.noi_doan(cac_doan, self.cfg)
        self._ghi("quet_chu.json", [asdict(s) for s in segs])
        engine_gh = engine.gioi_han or "mặc định"
        del engine
        gc.collect()
        bo = ""
        if tk.get("so_dong_bo"):
            bo = f"; bỏ {tk['so_dong_bo']} dòng chữ ngoài phụ đề (vd: {' | '.join(tk.get('vi_du_bo', [])[:3])})"
        return (f"{len(segs)} câu chữ; {tk.get('so_khung', 0)} khung: tìm chữ {tk.get('so_lan_ocr', 0)} lần, "
                f"đọc lại tại chỗ {tk.get('so_lan_doc_lai', 0)} lần ({so_doan} đoạn, giới hạn tìm chữ {engine_gh})"
                + bo)

    def _cfg_quet(self, cac_doan: list) -> dict:
        """Cấu hình quét một đoạn, thêm điều học được từ các đoạn đã quét của chính phim này:
        - _goi_y: vị trí dòng phụ đề (để không chọn nhầm làn logo);
        - _logo: chữ logo cần cắt (fen khai + tự tìm, xem logo.py)."""
        from ..logo import dai_phu_de
        from .bang_cau import ds_logo
        da = [s for d in cac_doan for s in d]
        oc = dict(self.cfg["ocr"])
        oc["_goi_y"] = dai_phu_de(da) if len(da) >= 50 else None
        oc["_logo"] = ds_logo(da, self.cfg)
        return {**self.cfg, "ocr": oc}

    # ---------------- 3. nghe tiếng ----------------
    def _do_am(self, luong: int, so_kenh: int, giay: float = 600.0) -> dict:
        """Đo độ to (dB) của từng kênh và của bản gộp các kênh, trên tối đa `giay` giây đầu của một luồng âm thanh."""
        import numpy as np
        r = subprocess.run([self.ffmpeg, "-v", "error", "-nostdin", "-i", str(self.video), "-map", f"0:a:{luong}",
                            "-t", f"{giay:.0f}", "-ac", str(min(max(so_kenh, 1), 2)), "-ar", "8000", "-f", "f32le", "-"],
                           capture_output=True, stdin=subprocess.DEVNULL, creationflags=_KHONG_CUA_SO)
        x = np.frombuffer(r.stdout, dtype=np.float32)
        if r.returncode != 0 or x.size == 0:
            return {"loi": r.stderr.decode("utf-8", "replace")[-200:]}
        db = lambda v: round(float(20 * np.log10(np.sqrt(np.mean(v.astype(np.float64) ** 2)) + 1e-9)), 1)  # noqa
        if so_kenh >= 2:
            x = x[: x.size // 2 * 2].reshape(-1, 2)
            return {"trai": db(x[:, 0]), "phai": db(x[:, 1]), "gop": db(x.mean(axis=1))}
        return {"gop": db(x)}

    def _tach_am(self) -> tuple[Path, dict]:
        """Tách âm thanh 16 kHz một kênh để nghe tiếng. KHÔNG gộp mù các kênh:
        - video có nhiều luồng âm thanh -> lấy luồng to nhất;
        - phim re-up hay ĐẢO SÓNG ÂM một kênh (né quét bản quyền): nghe bằng loa vẫn bình thường, nhưng gộp hai kênh
          thì triệt tiêu thành IM LẶNG (lỗi trên máy fen 08/12: phim 大唐 ra file câm, cả FunASR lẫn whisper 0 câu;
          bản v15 cũng gộp như vậy) -> bản gộp nhỏ hơn hẳn từng kênh thì chỉ lấy kênh to hơn."""
        wav = self.thu_muc / "am_thanh_16k_v2.wav"
        f_cach = self.thu_muc / "am_thanh_cach_tach.json"
        if wav.exists() and wav.stat().st_size > 1000 and f_cach.exists():
            return wav, self._doc(f_cach, {})
        import json as _json
        r = subprocess.run([self.ffprobe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=channels",
                            "-of", "json", str(self.video)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, creationflags=_KHONG_CUA_SO)
        try:
            kenh = [int(st.get("channels") or 1) for st in _json.loads(r.stdout or "{}").get("streams", [])]
        except Exception:
            kenh = []
        if not kenh:
            raise can_xem("nghe_tieng", "Không đọc được luồng âm thanh của video.",
                          "Kiểm tra video có tiếng không; tải lại video rồi thả lại.")
        do = [{"luong": i, "so_kenh": k, **self._do_am(i, k)} for i, k in enumerate(kenh[:6])]
        tot = max(do, key=lambda d: max(d.get("trai", -200), d.get("phai", -200), d.get("gop", -200)))
        loc, cach = ["-ac", "1"], "gộp các kênh"
        if tot["so_kenh"] >= 2 and "trai" in tot:
            to_nhat = max(tot["trai"], tot["phai"])
            if to_nhat > -50 and tot["gop"] < to_nhat - 10:          # gộp mà nhỏ đi > 10 dB = hai kênh triệt tiêu
                k = 0 if tot["trai"] >= tot["phai"] else 1
                loc = ["-af", f"pan=mono|c0=c{k}"]
                cach = f"chỉ lấy kênh {'trái' if k == 0 else 'phải'} (gộp hai kênh bị triệt tiêu: " \
                       f"{tot['gop']} dB so với {to_nhat} dB)"
        tam = self.thu_muc / "am_thanh_16k.dang_ghi.wav"
        r = subprocess.run([self.ffmpeg, "-y", "-v", "error", "-nostdin", "-i", str(self.video), "-map",
                            f"0:a:{tot['luong']}", "-vn", *loc, "-ar", "16000", str(tam)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                           creationflags=_KHONG_CUA_SO)
        if r.returncode != 0:
            raise can_xem("nghe_tieng", f"Không tách được âm thanh khỏi video ({r.stderr.strip()[-200:]}).",
                          "Kiểm tra video có tiếng không; tải lại video rồi thả lại.")
        tam.replace(wav)
        info = {"cac_luong": do, "luong_chon": tot["luong"], "cach": cach}
        self._ghi("am_thanh_cach_tach.json", info)
        self._ghi_log(f"TACH_AM {_json.dumps(info, ensure_ascii=False)}")
        return wav, info

    def nghe_tieng(self) -> str:
        from .. import asr as m_asr
        a = self.cfg["asr"]
        info = self._info()
        dong_co = str(a.get("engine", "funasr")).lower()
        if not a.get("enabled", True) or dong_co == "tat":
            self._ghi("nghe_tieng.json", [])
            return "đang tắt nghe tiếng (asr)"
        if not info.get("has_audio", True):
            self._ghi("nghe_tieng.json", [])
            return "video không có tiếng — bỏ qua"
        wav, am = self._tach_am()
        self._tien_do("nghe_tieng", 10)
        to = max(max(d.get("trai", -200), d.get("phai", -200), d.get("gop", -200)) for d in am.get("cac_luong", []))
        if to < -55:
            self._ghi("nghe_tieng.json", [])
            self._ghi("nghe_tieng_chan_doan.json", {"am_thanh": am})
            return f"0 câu nói — CẢNH BÁO: âm thanh của video gần như im lặng ({to} dB), không có gì để nghe"
        if am.get("cach", "").startswith("chỉ lấy"):
            self.in_ra(f"    Âm thanh: {am['cach']}")
        # Các cách nghe, theo thứ tự: FunASR trước (nhanh hơn), whisper chỉ dự phòng cho video mà FunASR hỏng.
        # Nguồn tải FunASR đã nghe ĐÚNG lần trước (ra chữ Hán) được thử đầu tiên. 20/12: không còn nhớ whisper là
        # "cách tốt" — trước đây FunASR lỗi một lần (torch 18/12) là mọi video sau đều nghe bằng whisper trước.
        hub = str(a.get("hub", "hf"))
        f_tot = self.cfg["work_dir"] / "nghe_tieng_cach_tot.json"
        tot = self._doc(f_tot, {})
        if tot.get("dong_co") == "funasr" and tot.get("hub") in ("hf", "ms"):
            hub = tot["hub"]
        cach_cac = [("funasr", hub), ("funasr", "ms" if hub != "ms" else "hf"), ("whisper", "")]
        if dong_co == "whisper":                       # fen tự chọn whisper ở Cài đặt
            cach_cac = [cach_cac[2], cach_cac[0], cach_cac[1]]
        thieu, loi, rong, rac, chan_doan = [], [], [], [], {}
        for e, h in cach_cac:
            ten = f"{e}" + (f" ({'Hugging Face' if h == 'hf' else 'ModelScope'})" if e == "funasr" else "")
            if e == "funasr" and any(t.startswith("funasr:") for t in thieu):
                continue                                   # chưa cài FunASR: khỏi thử nguồn tải khác
            ham = m_asr._funasr if e == "funasr" else m_asr._whisper
            cfg_thu = {**self.cfg, "asr": {**a, "hub": h}} if e == "funasr" else self.cfg
            cd: dict = {}
            t0 = time.time()
            m_asr.bo_mo_hinh()                          # đổi cách nghe: trả RAM của mô hình cũ
            try:
                segs = self._nghe_theo_doan(ham, wav, cfg_thu, cd, f"{e}_{h}" if h else e, ten)
            except _NgheRac as ex:
                # đoạn đầu đã ra chữ không phải tiếng Trung: đổi cách ngay, không chờ nghe hết phim
                rac.append(ten)
                cd["chu_dau"] = str(ex)
                chan_doan[ten] = {**cd, "giay": round(time.time() - t0, 1), "dung_som": True}
                self._ghi("nghe_tieng_chan_doan.json", chan_doan)
                self.in_ra(f"    {ten} nghe ra chữ không phải tiếng Trung ('{ex}') — thử cách khác")
                self._tien_do("nghe_tieng", 10)
                continue
            except ImportError as ex:
                thieu.append(f"{e}: {ex}")
                self._bao_loi_cach_nghe(ten, ex, t0, chan_doan, am)
                continue
            except MemoryError:
                raise tam_thoi("nghe_tieng", "Máy hết bộ nhớ (RAM) khi nghe tiếng.",
                               "Đóng bớt chương trình đang mở; VietDub sẽ tự thử lại.")
            except Exception as ex:                   # tải mô hình lần đầu bị đứt mạng, lỗi đọc file...
                loi.append(f"{ten}: {str(ex)[:200]}")
                self._bao_loi_cach_nghe(ten, ex, t0, chan_doan, am)
                continue
            chu = "".join(x.text for x in segs)
            han = len(_HAN.findall(chu))
            co_chu = len([c for c in chu if c.isalnum()])
            chan_doan[ten] = {**cd, "so_cau": len(segs), "so_chu_han": han, "giay": round(time.time() - t0, 1)}
            chan_doan["am_thanh"] = am
            self._ghi("nghe_tieng_chan_doan.json", chan_doan)
            self._ghi_log(f"NGHE_TIENG {ten} {json.dumps(chan_doan[ten], ensure_ascii=False)}")
            if not segs:
                # Video có tiếng mà ra 0 câu: thử cách khác (bản v15 cũng làm vậy — 08/12 bản mới quên bước này)
                rong.append(ten)
                self.in_ra(f"    {ten} nghe ra 0 câu — thử cách khác")
                self._tien_do("nghe_tieng", 50)
                continue
            if han < 0.5 * co_chu:
                # Nghe tiếng Trung mà ra chữ Latin ('Before nine four k...'): mô hình tải về bị lệch bộ từ vựng
                # (máy fen 08/12, FunASR tải từ Hugging Face) -> coi như hỏng, thử cách khác
                rac.append(ten)
                self.in_ra(f"    {ten} nghe ra chữ không phải tiếng Trung ('{chu[:40]}') — thử cách khác")
                self._tien_do("nghe_tieng", 50)
                continue
            if e == "funasr":                          # chỉ nhớ nguồn tải FunASR đúng; whisper không được nhớ
                try:
                    ghi_nguyen_tu(f_tot, json.dumps({"dong_co": e, "hub": h, "luc": time.strftime("%d/%m/%Y %H:%M")}))
                except OSError:
                    pass
            m_asr.bo_mo_hinh()
            shutil.rmtree(self.thu_muc / "nghe_tieng", ignore_errors=True)   # các đoạn tạm: đã gộp vào nghe_tieng.json
            e = ten
            self._ghi("nghe_tieng.json", [asdict(s) for s in segs])
            hong = [f"{x} ra 0 câu" for x in rong] + [f"{x} ra chữ không phải tiếng Trung" for x in rac] + \
                   [f"{x.split(':', 1)[0]} lỗi" for x in loi + thieu]
            them = f"; {', '.join(hong)}" if hong else ""
            kenh = f"; âm thanh: {am['cach']}" if am.get("cach", "").startswith("chỉ lấy") else ""
            return f"{len(segs)} câu nói (bằng {e}{them}){kenh}"
        if (rong or rac) and not loi:
            # Mọi cách đều chạy được nhưng không nghe ra câu tiếng Trung nào: vẫn đi tiếp bằng chữ trên hình.
            self._ghi("nghe_tieng.json", [])
            return (f"0 câu nói — CẢNH BÁO: không cách nào nghe ra tiếng Trung ({', '.join(rong + [x + ' ra chữ rác' for x in rac])})")
        if thieu and not loi:
            raise can_xem("nghe_tieng", "Chưa cài bộ nhận dạng giọng nói (FunASR / faster-whisper).",
                          "Chạy CAI_DAT.bat rồi bấm '▶ Chạy tiếp'. Chi tiết: " + " | ".join(thieu))
        raise tam_thoi("nghe_tieng", "Nhận dạng giọng nói bị lỗi: " + " | ".join(loi + thieu),
                       "VietDub sẽ tự thử lại. Nếu vẫn lỗi: kiểm tra mạng (lần đầu phải tải mô hình) rồi bấm "
                       "'▶ Chạy tiếp'.")

    # --- nghe theo đoạn: phim dài có tiến độ thật, tắt ngang thì nghe tiếp, chữ rác thì đổi cách sớm ---
    def _bao_loi_cach_nghe(self, ten: str, ex: BaseException, t0: float, chan_doan: dict, am: dict) -> None:
        """Một cách nghe bị lỗi: ghi lý do vào Nhật ký, nhật ký của video và nghe_tieng_chan_doan.json,
        rồi mới đổi sang cách khác (trước 2.7b lỗi bị nuốt im lặng: fen chỉ thấy app chuyển sang whisper)."""
        day_du = f"{type(ex).__name__}: {str(ex).strip()}"
        ly_do = day_du[:300]
        goi_y = ""
        if "torch.jit" in day_du or "not registered" in day_du:
            # máy fen 18/12: torch 2.16 bỏ torch.jit.script -> FunASR không nạp được mô hình paraformer
            goi_y = " (thường do bản torch quá mới: chạy lại CAI_DAT.bat để cài bản torch hợp)"
        self.in_ra(f"    {ten} lỗi: {ly_do}{goi_y} — thử cách khác")
        chan_doan[ten] = {"loi": ly_do, "giay": round(time.time() - t0, 1)}
        chan_doan["am_thanh"] = am
        try:
            self._ghi("nghe_tieng_chan_doan.json", chan_doan)
            self._ghi_log(f"NGHE_TIENG_LOI {ten} {ly_do}")
        except Exception:
            pass

    def _cac_doan_nghe(self, wav: Path) -> list[tuple[float, float]]:
        """Chia âm thanh thành các đoạn ~doan_nghe_giay; mỗi chỗ cắt chọn chỗ lặng nhất trong ±20 giây quanh mốc
        để không cắt ngang câu nói. Lưu lại để nghe tiếp (kể cả bằng cách khác) dùng đúng các đoạn cũ."""
        import wave

        import numpy as np
        f = self.thu_muc / "nghe_tieng" / "cac_doan.json"
        cu = self._doc(f, None)
        if cu:
            return [(float(a), float(b)) for a, b in cu]
        doan = float(self.cfg["luot_1"].get("doan_nghe_giay", 600))
        ngan, tim = min(60.0, doan * 0.5), min(20.0, doan * 0.3)    # đoạn ngắn nhất · khoảng tìm chỗ lặng
        with wave.open(str(wav), "rb") as w:
            sr, n = w.getframerate(), w.getnframes()
            tong = n / sr
            if w.getsampwidth() != 2 or w.getnchannels() != 1 or tong <= doan + ngan:
                return [(0.0, tong)]
            moc, t = [0.0], doan
            while tong - t > ngan:                       # đoạn cuối quá ngắn thì gộp vào đoạn trước
                a, b = max(moc[-1] + ngan, t - tim), min(tong, t + tim)
                w.setpos(int(a * sr))
                x = np.frombuffer(w.readframes(int((b - a) * sr)), dtype=np.int16).astype(np.float32)
                khung = int(0.1 * sr)
                m = len(x) // khung
                cat = t
                if m >= 5:
                    nl = (x[:m * khung].reshape(m, khung) ** 2).mean(axis=1)
                    cua_so = np.convolve(nl, np.ones(5), mode="valid")        # cửa sổ 0,5 giây
                    cat = a + (int(np.argmin(cua_so)) + 2.5) * 0.1
                moc.append(round(cat, 2))
                t = cat + doan
            moc.append(tong)
        ds = list(zip(moc[:-1], moc[1:]))
        f.parent.mkdir(parents=True, exist_ok=True)
        ghi_nguyen_tu(f, json.dumps(ds))
        return ds

    def _nghe_theo_doan(self, ham, wav: Path, cfg_thu: dict, cd: dict, khoa: str, ten: str) -> list:
        from ..asr import AsrSeg
        ds = self._cac_doan_nghe(wav)
        if len(ds) == 1:
            self._bao_tien_do(f"Nghe tiếng bằng {ten}", 10)
            return ham(wav, cfg_thu, cd)
        import wave
        thu = self.thu_muc / "nghe_tieng" / khoa
        thu.mkdir(parents=True, exist_ok=True)
        segs: list = []
        chu = ""
        for k, (a, b) in enumerate(ds):
            f = thu / f"doan_{k:04d}.json"
            cu = self._doc(f, None)
            if cu is None:
                self._bao_tien_do(f"Nghe tiếng bằng {ten} — đoạn {k + 1}/{len(ds)}", 10 + int(88 * k / len(ds)))
                tam = thu / "_doan_dang_nghe.wav"
                with wave.open(str(wav), "rb") as w:
                    sr = w.getframerate()
                    w.setpos(int(a * sr))
                    du_lieu = w.readframes(int((b - a) * sr))
                    with wave.open(str(tam), "wb") as o:
                        o.setparams(w.getparams())
                        o.writeframes(du_lieu)
                cd_doan: dict = {}
                kq = ham(tam, cfg_thu, cd_doan)
                if k == 0:
                    cd.update(cd_doan)
                cu = [{"start": round(x.start + a, 3), "end": round(x.end + a, 3), "text": x.text} for x in kq]
                ghi_nguyen_tu(f, json.dumps(cu, ensure_ascii=False))
                tam.unlink(missing_ok=True)
            segs += [AsrSeg(float(x["start"]), float(x["end"]), str(x["text"])) for x in cu]
            chu += "".join(str(x["text"]) for x in cu)
            co_chu = len([c for c in chu if c.isalnum()])
            if co_chu >= 30 and len(_HAN.findall(chu)) < 0.5 * co_chu:
                raise _NgheRac(chu[:40])
        cd["so_doan"] = len(ds)
        return segs

    # ---------------- 4. gộp câu ----------------
    def gop_cau(self) -> str:
        from ..asr import AsrSeg
        from ..ocr import OcrSeg
        from .bang_cau import gop_cau
        ocr = [OcrSeg(**{**x, "bbox": tuple(x["bbox"])}) for x in self._doc(self.thu_muc / "quet_chu.json", [])]
        asr = [AsrSeg(**x) for x in self._doc(self.thu_muc / "nghe_tieng.json", [])]
        tk: dict = {}
        lines = gop_cau(ocr, asr, self.cfg, tk)
        if not lines:
            raise can_xem("gop_cau", "Không lấy được câu thoại nào (không thấy chữ trên hình, không nghe ra tiếng).",
                          "Kiểm tra vùng quét chữ (ocr.region_y trong config.yaml) có đúng chỗ phụ đề không, "
                          "rồi bấm 'Làm lại từ đầu'.")
        sua = ""
        from .sua_quet import dang_sua, giu_id_cu
        if dang_sua(self.thu_muc):                       # 'Sửa chỗ quét sai': câu cũ giữ ID cũ (giữ bản dịch)
            from .bang_cau import ds_logo
            kq_id = giu_id_cu(lines, self.thu_muc, ds_logo(ocr, self.cfg))
            self._ghi("sua_quet_id.json", kq_id)
            sua = (f"; sửa chỗ quét sai: giữ {kq_id['giu']} câu cũ (giữ bản dịch), {kq_id['moi']} câu mới"
                   + (f" (ID từ {kq_id['id_moi_tu']})" if kq_id["moi"] else "") + f", bỏ {kq_id['bo']} câu cũ")
        self._ghi("cau.json", [asdict(l) for l in lines])
        co_moc_noi = sum(1 for l in lines if l.speak_start is not None)
        logo = f"; chữ logo tự tìm thấy: {', '.join(tk['logo_tu_tim'])}" if tk.get("logo_tu_tim") else ""
        bo_sua = [f"{v} {k}" for k, v in (("câu chỉ có chữ cần bỏ (watermark)", tk.get("bo_chu_can_bo")),
                                       ("câu nghi watermark (chữ ngắn, không ai nói — đã ghi [BỎ])",
                                        tk.get("nghi_watermark")),
                                       ("câu đã cắt chữ cần bỏ", tk.get("cat_chu_can_bo")),
                                       ("câu nghe được trùng chữ trên hình (không thêm)", tk.get("bo_nghe_trung")),
                                       ("lần gộp chữ nhấp nháy", tk.get("gop_chu_nhap_nhay")),
                                       ("chỗ mốc chồng nhau đã cắt", (tk.get("cat_moc_chu") or 0)
                                        + (tk.get("cat_moc_noi") or 0))) if v]
        return (f"{len(lines)} câu ({sum(1 for l in lines if l.src == 'ocr')} từ chữ trên hình, "
                f"{sum(1 for l in lines if l.src == 'asr')} chỉ nghe được); {co_moc_noi} câu có mốc nói"
                + (f"; bỏ/sửa: {', '.join(bo_sua)}" if bo_sua else "") + logo + sua)

    # ---------------- 5. xuất file cần dịch ----------------
    def xuat_can_dich(self) -> str:
        from .xuat_can_dich import xuat
        cau = self._doc(self.thu_muc / "cau.json", [])
        from .sua_quet import dang_sua
        if dang_sua(self.thu_muc):                       # sửa chỗ quét sai: file cần dịch chỉ có câu chưa có bản dịch
            da = (self._doc(self.thu_muc / "ban_dich_nhan.json", {}) or {}).get("cau") or {}
            cau = [c for c in cau if not str((da.get(str(c["id"])) or {}).get("vi", "")).strip()]
            if not cau:
                self._ghi("xuat_can_dich.json", {"so_cau": 0, "xlsx": ""})
                return "không có câu mới cần dịch — dùng lại bản dịch cũ"
        try:
            kq = xuat(cau, self.video.name, self.ma, self.thu_muc_xuat, self.cfg, float(self._info()["duration"]))
        except OSError as e:
            if la_loi_khoa(e):
                raise tam_thoi("xuat_can_dich", f"File cần dịch cũ đang mở ở chương trình khác (Excel?) ({e}).",
                               "Đóng file đó trong Excel; VietDub sẽ tự thử lại sau 1 phút.")
            raise can_xem("xuat_can_dich", f"Không ghi được file vào '{self.thu_muc_xuat}' ({e}).",
                          "Kiểm tra ổ đĩa còn chỗ trống và thư mục không bị khóa.")
        self._ghi("xuat_can_dich.json", kq)
        nghi = self._ghi_bo_nghi_watermark(cau)
        return f"{kq['so_cau']} câu → {Path(kq['xlsx']).name}" + (f"; {nghi} câu nghi watermark đã ghi [BỎ]" if nghi else "")

    def _ghi_bo_nghi_watermark(self, cau: list[dict]) -> int:
        """20/12: câu nghi watermark được ghi sẵn [BỎ] vào bản dịch đã nhận (AI không dịch lại, không lồng tiếng). Câu đã
        có bản dịch thì giữ nguyên. Fen xóa [BỎ] ở trang sửa bản dịch (hoặc dịch câu đó trong file Excel) là dùng lại."""
        from .bang_cau import NGHI_WM_FILE, NGHI_WM_GHI_CHU
        ids = [str(c["id"]) for c in cau if c.get("note") == NGHI_WM_GHI_CHU]
        if not ids:
            return 0
        f = self.thu_muc / "ban_dich_nhan.json"
        nhan = self._doc(f, {}) or {}
        nhan.setdefault("cau", {})
        nhan.setdefault("file", {})
        n = 0
        for i in ids:
            if not str((nhan["cau"].get(i) or {}).get("vi", "")).strip():
                nhan["cau"][i] = {"vi": "[BỎ]", "file": NGHI_WM_FILE}
                n += 1
        if n:
            ghi_nguyen_tu(f, json.dumps(nhan, ensure_ascii=False))
        return n
