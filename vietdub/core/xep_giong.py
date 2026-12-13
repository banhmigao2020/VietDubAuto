"""Xếp lịch giọng Việt và dựng rãnh giọng — KHÔNG BAO GIỜ chồng tiếng (GĐ2 phần 2.3b; mục 9.3, 10.2 bước 4–7).

Quy tắc cho mỗi câu (theo thứ tự, mục 9.3 bản mô tả):
  cửa sổ = từ lúc miệng bắt đầu nói (mốc nói, không có thì lúc chữ hiện) tới trước câu sau `khoang_cach` giây
  1. vừa cửa sổ                      -> đặt đúng lúc miệng bắt đầu nói, tốc độ tự nhiên
  2. mượn tối đa `muon_truoc` giây phía trước (nếu chỗ đó trống)
  3. tăng tốc, tối đa `tang_toc_toi_da` lần
  4. vẫn tràn -> đọc ở tốc độ tối đa, CẮT phần tràn, giảm dần âm lượng `giam_dan` giây cuối, ghi "CẦN SỬA"
Không có ngoại lệ: câu sau luôn bắt đầu sau khi câu trước đã tắt hẳn + khoảng cách.
"""
from __future__ import annotations

import json
import math
import subprocess
import wave
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

SR = 48000
_KHONG_CUA_SO = getattr(subprocess, "CREATE_NO_WINDOW", 0)

MAC_DINH = {"khoang_cach": 0.15, "muon_truoc": 0.2, "tang_toc_toi_da": 1.5, "giam_dan": 0.15,
            "canh_bao_tang_toc": 1.2, "nguong_lang_db": -40.0, "chua_lang": 0.05, "toi_thieu": 0.25,
            # 13/12: câu đã đọc nhanh tối đa mà vẫn tràn thì được lấn vào khoảng nghỉ trước câu sau, chừa ít nhất
            # chừng này giây (thay vì cắt đuôi). Đo trên phim 90 phút: x1.5 còn 38 câu cắt, lấn khoảng nghỉ còn 3.
            "khoang_cach_toi_thieu": 0.03}


def cau_hinh(cfg: dict) -> dict:
    return {**MAC_DINH, **(cfg.get("xep_giong") or {})}


@dataclass
class ViTri:
    id: str
    bat_dau: float          # lúc đặt giọng (giây)
    dai_goc: float          # độ dài giọng sau khi cắt lặng (giây, tốc độ 1)
    toc_do: float           # 1.0 = tự nhiên
    dai: float              # độ dài thật nằm trên rãnh (sau tăng tốc, sau khi cắt)
    cat: float = 0.0        # số giây bị cắt đuôi
    muon_truoc: float = 0.0
    ly_do: list[str] = field(default_factory=list)

    @property
    def ket_thuc(self) -> float:
        return self.bat_dau + self.dai

    @property
    def can_sua(self) -> bool:
        return self.cat > 0 or any(l.startswith("CẦN SỬA") for l in self.ly_do)


def _moc(c: dict) -> tuple[float, float]:
    if c.get("speak_start") is not None and c.get("speak_end") is not None and c["speak_end"] > c["speak_start"]:
        return float(c["speak_start"]), float(c["speak_end"])
    return float(c["start"]), float(c["end"])


def xep_lich(cau: list[dict], do_dai: dict[str, float], tong: float, cfg: dict) -> list[ViTri]:
    """cau: các câu có giọng (id, start, end, speak_start, speak_end). do_dai: id -> độ dài giọng (đã cắt lặng)."""
    k = cau_hinh(cfg)
    gap, muon, vmax = float(k["khoang_cach"]), float(k["muon_truoc"]), float(k["tang_toc_toi_da"])
    gmin = min(gap, float(k["khoang_cach_toi_thieu"]))
    ds = sorted((c for c in cau if str(c["id"]) in do_dai), key=lambda c: (_moc(c)[0], str(c["id"])))
    out: list[ViTri] = []
    het_truoc = -1e9                                    # lúc câu trước tắt hẳn
    gap_sau = gap                                       # khoảng nghỉ câu trước để lại (gmin nếu câu trước đã lấn)
    for i, c in enumerate(ds):
        cid = str(c["id"])
        d = float(do_dai[cid])
        t0 = max(_moc(c)[0], 0.0)
        gioi_han = (_moc(ds[i + 1])[0] - gap) if i + 1 < len(ds) else tong
        som_nhat = max(0.0, het_truoc + gap_sau)        # không được bắt đầu trước khi câu trước tắt + khoảng cách
        gap_sau = gap
        t0 = max(t0, som_nhat)
        vt = ViTri(cid, t0, d, 1.0, d)
        if d <= gioi_han - t0:
            out.append(vt)                               # 1. vừa: tốc độ tự nhiên, căn theo lúc miệng nói
            het_truoc = vt.ket_thuc
            continue
        # 2. mượn phía trước (chỉ phần cần, tối đa `muon` giây, không lấn câu trước)
        t0m = max(t0 - muon, som_nhat)
        moi = max(t0m, min(t0, gioi_han - d))
        vt.muon_truoc, vt.bat_dau = round(t0 - moi, 3), moi
        cho = gioi_han - moi
        if d <= cho:
            out.append(vt)
            het_truoc = vt.ket_thuc
            continue
        if cho < float(k["toi_thieu"]):
            vt.toc_do, vt.dai, vt.cat = 1.0, 0.0, d
            vt.ly_do.append(f"CẦN SỬA: không còn chỗ để đọc (chỉ {max(cho, 0):.2f} giây trước câu sau) — bỏ không đọc")
            out.append(vt)
            continue
        # 3. tăng tốc
        can = d / cho
        vt.toc_do = round(min(can, vmax), 3)
        vt.dai = d / vt.toc_do
        if vt.dai > cho + 1e-6 and i + 1 < len(ds):      # 4. vẫn tràn: lấn khoảng nghỉ trước câu sau (chừa gmin)
            cho_lan = cho + (gap - gmin)
            gap_sau = gmin
            vt.ly_do.append(f"đọc nhanh {vt.toc_do:g} lần, lấn khoảng nghỉ trước câu sau "
                            f"{min(vt.dai, cho_lan) - cho:.2f} giây")
            cho = cho_lan
        if vt.dai > cho + 1e-6:                          # 5. vẫn tràn: cắt đuôi
            vt.cat = round(vt.dai - cho, 3)
            vt.dai = cho
            vt.ly_do.append(f"CẦN SỬA: dài quá {vt.cat:.2f} giây dù đã đọc nhanh {vt.toc_do:g} lần — đã cắt đuôi, "
                            "nên rút gọn câu")
        elif vt.toc_do >= float(k["canh_bao_tang_toc"]) and not vt.ly_do:
            vt.ly_do.append(f"đọc nhanh {vt.toc_do:g} lần")
        out.append(vt)
        het_truoc = vt.ket_thuc
    return out


def kiem_tra_chong(vi_tri: list[ViTri], cfg: dict) -> list[str]:
    """Mục 10.2 bước 6: hai câu giọng không được chồng nhau. Trả danh sách chỗ chồng (phải rỗng).
    Khoảng nghỉ tối thiểu = khoang_cach_toi_thieu (câu đã lấn khoảng nghỉ, xem xep_lich)."""
    k = cau_hinh(cfg)
    gap = min(float(k["khoang_cach"]), float(k["khoang_cach_toi_thieu"]))
    ds = sorted((v for v in vi_tri if v.dai > 0), key=lambda v: v.bat_dau)
    return [f"câu {a.id} ({a.bat_dau:.2f}–{a.ket_thuc:.2f}) chồng câu {b.id} (bắt đầu {b.bat_dau:.2f})"
            for a, b in zip(ds, ds[1:]) if a.ket_thuc + gap - 1e-6 > b.bat_dau]


# ======================= âm thanh =======================
def doc_am(ffmpeg: str, wav: Path, toc_do: float = 1.0, tu: float = 0.0, den: float | None = None) -> np.ndarray:
    """Giải mã -> float32 mono 48 kHz; cắt [tu, den) rồi đổi tốc độ (giữ cao độ)."""
    loc = [f"atrim=start={tu:.4f}" + (f":end={den:.4f}" if den is not None else ""), "asetpts=N/SR/TB"]
    v = toc_do
    while v > 2.0 + 1e-9:                                # atempo mỗi tầng tối đa 2.0
        loc.append("atempo=2.0")
        v /= 2.0
    if abs(v - 1) > 1e-3:
        loc.append(f"atempo={v:.4f}")
    loc.append(f"aresample={SR}")
    r = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", str(wav), "-af", ",".join(loc), "-ac", "1",
                        "-f", "f32le", "-"], capture_output=True, stdin=subprocess.DEVNULL,
                       creationflags=_KHONG_CUA_SO)
    if r.returncode != 0:
        raise RuntimeError(f"Đọc {wav.name} lỗi: {r.stderr.decode('utf-8', 'replace')[-200:]}")
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def doan_co_tieng(x: np.ndarray, cfg: dict) -> tuple[float, float]:
    """Mục 10.2 bước 4: (giây bắt đầu, giây kết thúc) của phần có tiếng — bỏ khoảng lặng thừa đầu/cuối."""
    k = cau_hinh(cfg)
    if x.size == 0:
        return 0.0, 0.0
    khung = int(0.01 * SR)
    n = x.size // khung
    if n == 0:
        return 0.0, x.size / SR
    e = np.sqrt(np.mean(x[:n * khung].reshape(n, khung).astype(np.float64) ** 2, axis=1)) + 1e-9
    co = np.nonzero(20 * np.log10(e) > float(k["nguong_lang_db"]))[0]
    if co.size == 0:
        return 0.0, 0.0
    chua = float(k["chua_lang"])
    return max(0.0, co[0] * 0.01 - chua), min(x.size / SR, (co[-1] + 1) * 0.01 + chua)


class _GhiAm:
    """Ghi âm thanh 16-bit 48 kHz ra file TỪNG KHỐI (không giữ cả phim trong RAM).
    '.wav': có đầu WAV (tối đa ~4 GB — phim mono dài hơn ~12 tiếng không vừa). Đuôi khác: PCM thô s16le, không giới hạn
    (FFmpeg đọc bằng -f s16le -ar 48000 -ac <số kênh>)."""

    def __init__(self, p: Path, kenh: int, so_mau: int, wav: bool):
        self.wav = wav
        if wav:
            if so_mau * kenh * 2 >= 0xFFFFFFFF - 64:
                raise ValueError(f"Âm thanh quá dài cho định dạng WAV ({so_mau / SR / 3600:.1f} giờ) — dùng file .pcm")
            self.f = wave.open(str(p), "wb")
            self.f.setnchannels(kenh)
            self.f.setsampwidth(2)
            self.f.setframerate(SR)
        else:
            self.f = open(p, "wb")
        self.kenh = kenh
        self.da_ghi = 0                                       # số mẫu (mỗi kênh) đã ghi
        self._lang = np.zeros(SR * 10 * kenh, dtype="<i2")

    def ghi(self, x: np.ndarray) -> None:
        """x: float32 trong [-1, 1], dạng (n,) nếu 1 kênh hoặc (n, kenh)."""
        b = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
        (self.f.writeframes if self.wav else self.f.write)(b)
        self.da_ghi += x.shape[0]

    def lang_den(self, i: int) -> None:
        """Ghi im lặng tới mẫu thứ i."""
        while self.da_ghi < i:
            m = min(i - self.da_ghi, self._lang.size // self.kenh)
            b = self._lang[:m * self.kenh].tobytes()
            (self.f.writeframes if self.wav else self.f.write)(b)
            self.da_ghi += m

    def dong(self) -> None:
        self.f.close()


def dung_ranh(vi_tri: list[ViTri], clip: dict[str, tuple[Path, float, float]], tong: float, ffmpeg: str,
              ra_wav: Path, cfg: dict, tien_do=None) -> dict:
    """Ghi rãnh giọng 48 kHz mono 16-bit (đuôi .wav = có đầu WAV, đuôi khác = PCM thô). clip: id -> (file wav, giây bắt
    đầu tiếng, giây hết tiếng). Mỗi mẫu âm thanh chỉ được ghi bởi MỘT câu (kiểm tra thật trên rãnh, không chỉ trên lịch).
    10/12: ghi lần lượt từng câu ra file — phim 711 phút trước đây cần ~15 GB RAM (MemoryError trên máy 16 GB)."""
    k = cau_hinh(cfg)
    n = int(math.ceil((tong + 1.0) * SR))
    giam = int(float(k["giam_dan"]) * SR)
    nho = int(0.005 * SR)                                    # 5 ms đầu/cuối: tránh tiếng "bụp"
    chong = []
    ds = [v for v in sorted(vi_tri, key=lambda v: v.bat_dau) if v.dai > 0]
    ra_wav.parent.mkdir(parents=True, exist_ok=True)
    tam = ra_wav.with_name(ra_wav.name + ".dang_ghi")
    w = _GhiAm(tam, 1, n, ra_wav.suffix.lower() == ".wav")
    cho: tuple[int, np.ndarray] | None = None               # câu vừa đặt, chưa ghi: câu sau chồng lên thì còn cắt được
    try:
        for j, v in enumerate(ds):
            f, tu, den = clip[v.id]
            x = doc_am(ffmpeg, f, v.toc_do, tu, den)
            m = int(round(v.dai * SR))
            if x.size > m:                                   # phần bị cắt đuôi (hoặc sai số làm tròn)
                x = x[:m].copy()
                if v.cat > 0 and m > giam:
                    x[-giam:] *= np.linspace(1.0, 0.0, giam, dtype=np.float32)
            if x.size > 2 * nho:
                x[:nho] *= np.linspace(0.0, 1.0, nho, dtype=np.float32)
                x[-nho:] *= np.linspace(1.0, 0.0, nho, dtype=np.float32)
            i0 = int(round(v.bat_dau * SR))
            x = x[:max(0, min(n, i0 + x.size) - i0)]
            het_truoc = cho[0] + cho[1].size if cho else w.da_ghi
            if x.size and i0 < het_truoc:
                chong.append(f"câu {v.id} đè lên câu đã đặt trước ở {i0 / SR:.2f}s")
            if cho:
                c0, cx = cho
                cx = cx[:max(0, i0 - c0)] if x.size else cx  # GHI ĐÈ (không cộng): câu sau thắng chỗ chồng
                w.lang_den(c0)
                if cx.size:
                    w.ghi(cx)
            if i0 < w.da_ghi:                                # (chỉ khi đã chồng — đã báo ở trên)
                x, i0 = x[w.da_ghi - i0:], w.da_ghi
            cho = (i0, x)
            if tien_do:
                tien_do(int((j + 1) / max(1, len(ds)) * 100))
        if cho:
            w.lang_den(cho[0])
            if cho[1].size:
                w.ghi(cho[1])
        w.lang_den(n)
    finally:
        w.dong()
    tam.replace(ra_wav)
    return {"chong": chong, "so_cau": len(ds)}


# ======================= báo cáo =======================
def bao_cao_can_sua(vi_tri: list[ViTri], cau: dict[str, dict], ra_xlsx: Path) -> int:
    """Mục 10.2 bước 7: TenPhim.can_sua.xlsx — các câu cần xem + lý do. Trả số câu CẦN SỬA."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from .bang_cau import dem_so_tieng
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CAN_SUA"
    ws.append(["ID", "THOI_GIAN", "TIENG_VIET", "SO_TIENG", "TOC_DO", "CAT_GIAY", "LY_DO"])
    for c in ws[1]:
        c.font = Font(bold=True)
    do = PatternFill("solid", fgColor="F8CBAD")
    vang = PatternFill("solid", fgColor="FFF2CC")
    n = 0
    for v in sorted(vi_tri, key=lambda v: v.bat_dau):
        if not v.ly_do:
            continue
        c = cau.get(v.id, {})
        from ..util import fmt_srt_time
        ws.append([int(v.id) if v.id.isdigit() else v.id, fmt_srt_time(v.bat_dau), c.get("vi", ""),
                   dem_so_tieng(c.get("vi", "")), v.toc_do, v.cat or None, "; ".join(v.ly_do)])
        to = do if v.can_sua else vang
        for o in ws[ws.max_row]:
            o.fill = to
        n += v.can_sua
    for cot, rong in zip("ABCDEFG", (7, 14, 50, 9, 8, 9, 70)):
        ws.column_dimensions[cot].width = rong
    ra_xlsx.parent.mkdir(parents=True, exist_ok=True)
    tam = ra_xlsx.with_name(ra_xlsx.name + ".dang_ghi")
    wb.save(tam)
    tam.replace(ra_xlsx)
    return n


def luu_lich(vi_tri: list[ViTri], p: Path) -> None:
    p.write_text(json.dumps([asdict(v) for v in vi_tri], ensure_ascii=False, indent=1), encoding="utf-8")
