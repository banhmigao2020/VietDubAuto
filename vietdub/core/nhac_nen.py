"""Nhạc nền (01/01/2027): lớp tiếng thứ ba khi trộn âm, bên cạnh tiếng gốc và giọng Việt.

- Fen bỏ file nhạc vào thư mục "Nhạc nền"; chọn bài + âm lượng ở trang Cài đặt (chung) hoặc trang từng video (riêng).
- Mỗi bài thu to nhỏ khác nhau, nên đưa mọi bài về cùng một độ to trước rồi mới nhân âm lượng fen chọn: 20% ở bài nào
  nghe cũng xấp xỉ nhau.
- Nhạc ngắn hơn phim tự lặp lại; to dần ở đầu, nhỏ dần ở cuối.

Tùy chọn riêng từng video nằm trong tuy_chon.json (thư mục tạm của video), mỗi chức năng một khóa.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np

from .fileops import ghi_nguyen_tu
from .xep_giong import SR

_KHONG_CUA_SO = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DUOI_NHAC = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"}
MAC_DINH = {"bat": False, "file": "", "am_luong": 20}
DO_TO_CHUAN_DB = -18.0            # âm lượng 100% = nhạc to chừng này (xấp xỉ giọng thuyết minh)
VAO_GIAY, RA_GIAY = 1.0, 3.0      # to dần đầu phim, nhỏ dần cuối phim
F_TUY_CHON = "tuy_chon.json"


class LoiNhac(Exception):
    """Không dùng được file nhạc; nội dung là câu báo cho fen."""


# ======================= tùy chọn riêng từng video =======================
def doc_tuy_chon(thu_muc: Path) -> dict:
    try:
        d = json.loads((thu_muc / F_TUY_CHON).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def ghi_tuy_chon(thu_muc: Path, doi: dict) -> None:
    """Ghi đè các khóa trong `doi`, giữ nguyên khóa khác."""
    ghi_nguyen_tu(thu_muc / F_TUY_CHON, json.dumps({**doc_tuy_chon(thu_muc), **doi}, ensure_ascii=False, indent=1))


# ======================= chọn nhạc =======================
def thu_muc_nhac(cfg: dict) -> Path:
    return Path(cfg["nhac_dir"])


def ds_nhac(cfg: dict) -> list[str]:
    try:
        return sorted((p.name for p in thu_muc_nhac(cfg).iterdir()
                       if p.is_file() and p.suffix.lower() in DUOI_NHAC and not p.name.startswith((".", "~"))),
                      key=str.lower)
    except OSError:
        return []


def cau_hinh(cfg: dict) -> dict:
    return {**MAC_DINH, **(cfg.get("nhac_nen") or {})}


def kiem_tra_chon(cfg: dict, file, am_luong, can_file: bool = True) -> tuple[str, int]:
    """Kiểm tra bài + âm lượng gửi từ giao diện. Chỉ nhận tên file đang có trong thư mục Nhạc nền."""
    try:
        al = float(am_luong)
    except (TypeError, ValueError):
        raise LoiNhac("Âm lượng phải là số từ 0 tới 100.")
    if not 0 <= al <= 100:                                  # kể cả "nan"
        raise LoiNhac("Âm lượng phải từ 0 tới 100.")
    file = str(file or "")
    if can_file and not file:
        raise LoiNhac("Chưa chọn bài nhạc.")
    if can_file and file not in ds_nhac(cfg):
        raise LoiNhac(f"Không thấy bài '{file}' trong thư mục Nhạc nền.")
    return file, int(round(al))


def chon_nhac(cfg: dict, thu_muc: Path | None = None) -> dict | None:
    """Nhạc dùng cho một video: {"file", "am_luong"}, hoặc None nếu không có nhạc."""
    rieng = (doc_tuy_chon(thu_muc).get("nhac") or {}) if thu_muc else {}
    if rieng.get("kieu") == "tat":
        return None
    c = {**MAC_DINH, **rieng, "bat": True} if rieng.get("kieu") == "rieng" else cau_hinh(cfg)
    if not c["bat"] or not c["file"] or float(c["am_luong"]) <= 0:
        return None
    return {"file": str(c["file"]), "am_luong": float(c["am_luong"])}


# ======================= đọc nhạc =======================
def _do_to(ffmpeg: str, p: Path) -> float:
    """Độ to trung bình (dB) của 10 phút đầu bài nhạc."""
    r = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-nostdin", "-t", "600", "-i", str(p), "-map", "0:a:0",
                        "-af", "volumedetect", "-f", "null", "-"], capture_output=True, stdin=subprocess.DEVNULL,
                       creationflags=_KHONG_CUA_SO)
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr.decode("utf-8", "replace"))
    if r.returncode != 0 or not m:
        raise LoiNhac(f"Không đọc được file nhạc '{p.name}' (file hỏng hoặc không phải nhạc).")
    if float(m.group(1)) < -70:
        raise LoiNhac(f"File nhạc '{p.name}' không có tiếng.")
    return float(m.group(1))


class DocNhac:
    """Đọc nhạc lần lượt từng khối (không nạp cả bài vào RAM), tự lặp lại tới hết phim."""

    def __init__(self, cfg: dict, chon: dict, tong_mau: int, mo_dan: bool = True):
        self.ten, self.n, self.mo_dan, self.i = chon["file"], tong_mau, mo_dan, 0
        p = thu_muc_nhac(cfg) / chon["file"]
        if not p.is_file():
            raise LoiNhac(f"Không thấy bài '{self.ten}' trong thư mục Nhạc nền (đã xóa hoặc đổi tên?).")
        ffmpeg = str(cfg["ffmpeg"]["ffmpeg"])
        bu = float(np.clip(DO_TO_CHUAN_DB - _do_to(ffmpeg, p), -24, 24))
        self.he_so = 10 ** (bu / 20) * float(chon["am_luong"]) / 100
        self.p = subprocess.Popen([ffmpeg, "-v", "error", "-nostdin", "-stream_loop", "-1", "-i", str(p), "-map",
                                   "0:a:0", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=_KHONG_CUA_SO)

    def doc(self, m: int) -> np.ndarray:
        raw = self.p.stdout.read(m * 8)
        if len(raw) < m * 8:
            raise LoiNhac(f"Đọc file nhạc '{self.ten}' bị ngắt giữa chừng (file hỏng?).")
        x = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2) * self.he_so
        if self.mo_dan:
            t = np.arange(self.i, self.i + m, dtype=np.float64)
            # phim rất ngắn: phần to dần / nhỏ dần không dài quá nửa phim
            vao, ra = (max(1.0, min(g * SR, self.n / 2)) for g in (VAO_GIAY, RA_GIAY))
            x = x * np.clip(np.minimum(t / vao, (self.n - t) / ra), 0, 1).astype(np.float32)[:, None]
        self.i += m
        return x

    def dong(self) -> None:
        self.p.stdout.close()
        self.p.kill()
        self.p.wait()


def chong_meo(tron: np.ndarray) -> np.ndarray:
    """Cộng nhiều lớp tiếng mà vượt ngưỡng thì nén mềm lại cho khỏi rè."""
    if tron.size and float(np.max(np.abs(tron))) > 0.97:
        return np.tanh(tron * 0.9) / np.tanh(0.9) * 0.97
    return tron


# ======================= nghe thử =======================
def _doc_doan(ffmpeg: str, p: Path, tu: float, dai: float) -> np.ndarray:
    n = int(dai * SR)
    r = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-ss", f"{tu:.3f}", "-t", f"{dai:.3f}", "-i", str(p), "-vn",
                        "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True,
                       stdin=subprocess.DEVNULL, creationflags=_KHONG_CUA_SO, timeout=90)
    x = np.frombuffer(r.stdout[:len(r.stdout) // 8 * 8], dtype=np.float32).reshape(-1, 2)[:n]
    return np.vstack([x, np.zeros((n - x.shape[0], 2), np.float32)])


def nghe_thu(cfg: dict, chon: dict | None, video: Path | None = None, thu_muc: Path | None = None,
             dai: float = 15.0) -> np.ndarray:
    """Đoạn nghe thử (n, 2). Có video: tiếng gốc + giọng Việt (nếu đã lồng) + nhạc, đúng mức sẽ xuất ra.
    Không có video: giọng mẫu của fen + nhạc."""
    ffmpeg = str(cfg["ffmpeg"]["ffmpeg"])
    tron = np.zeros((int(dai * SR), 2), dtype=np.float32)
    if video is not None and thu_muc is not None:
        def _json(ten, md):
            try:
                return json.loads((thu_muc / ten).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return md
        ranh = thu_muc / "ranh_giong.pcm"
        cau = _json("lich.json", []) if ranh.exists() else []
        moc = [float(c["bat_dau"]) for c in cau] or [float(c["start"]) for c in _json("cau.json", [])]
        tu = max(0.0, min(moc) - 2.0) if moc else 0.0        # bắt đầu 2 giây trước câu thoại đầu tiên
        if _json("kiem_tra.json", {}).get("has_audio", True):
            tron += _doc_doan(ffmpeg, video, tu, dai) * 10 ** (float((cfg.get("dub") or {}).get("goc_db", -18)) / 20)
        if ranh.exists():
            with open(ranh, "rb") as f:
                f.seek(int(tu * SR) * 2)
                v = np.frombuffer(f.read(tron.shape[0] * 2), dtype="<i2").astype(np.float32) / 32767
            tron[:v.size] += v[:, None]
    elif Path(cfg["voice_wav"]).is_file():
        tron[int(2 * SR):] += _doc_doan(ffmpeg, Path(cfg["voice_wav"]), 0.0, dai)[:tron.shape[0] - int(2 * SR)]
    if chon:
        d = DocNhac(cfg, chon, tron.shape[0], mo_dan=False)
        try:
            tron += d.doc(tron.shape[0])
        finally:
            d.dong()
    return chong_meo(tron)
