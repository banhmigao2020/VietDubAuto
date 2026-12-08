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

MAC_DINH = {"khoang_cach": 0.15, "muon_truoc": 0.2, "tang_toc_toi_da": 1.35, "giam_dan": 0.15,
            "canh_bao_tang_toc": 1.2, "nguong_lang_db": -40.0, "chua_lang": 0.05, "toi_thieu": 0.25}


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
    ds = sorted((c for c in cau if str(c["id"]) in do_dai), key=lambda c: (_moc(c)[0], str(c["id"])))
    out: list[ViTri] = []
    het_truoc = -1e9                                    # lúc câu trước tắt hẳn
    for i, c in enumerate(ds):
        cid = str(c["id"])
        d = float(do_dai[cid])
        t0 = max(_moc(c)[0], 0.0)
        gioi_han = (_moc(ds[i + 1])[0] - gap) if i + 1 < len(ds) else tong
        som_nhat = max(0.0, het_truoc + gap)            # không được bắt đầu trước khi câu trước tắt + khoảng cách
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
        if vt.dai > cho + 1e-6:                          # 4. vẫn tràn: cắt đuôi
            vt.cat = round(vt.dai - cho, 3)
            vt.dai = cho
            vt.ly_do.append(f"CẦN SỬA: dài quá {vt.cat:.2f} giây dù đã đọc nhanh {vt.toc_do:g} lần — đã cắt đuôi, "
                            "nên rút gọn câu")
        elif vt.toc_do >= float(k["canh_bao_tang_toc"]):
            vt.ly_do.append(f"đọc nhanh {vt.toc_do:g} lần")
        out.append(vt)
        het_truoc = vt.ket_thuc
    return out


def kiem_tra_chong(vi_tri: list[ViTri], cfg: dict) -> list[str]:
    """Mục 10.2 bước 6: hai câu giọng không được chồng nhau. Trả danh sách chỗ chồng (phải rỗng)."""
    gap = float(cau_hinh(cfg)["khoang_cach"])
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


def dung_ranh(vi_tri: list[ViTri], clip: dict[str, tuple[Path, float, float]], tong: float, ffmpeg: str,
              ra_wav: Path, cfg: dict, tien_do=None) -> dict:
    """Ghi rãnh giọng ra wav 48 kHz mono 16-bit. clip: id -> (file wav, giây bắt đầu tiếng, giây hết tiếng).
    Mỗi mẫu âm thanh chỉ được ghi bởi MỘT câu (kiểm tra thật trên rãnh, không chỉ trên lịch)."""
    k = cau_hinh(cfg)
    n = int(math.ceil((tong + 1.0) * SR))
    ranh = np.zeros(n, dtype=np.float32)
    chu = np.full(n, -1, dtype=np.int32)                 # mẫu này thuộc câu nào (-1 = trống)
    giam = int(float(k["giam_dan"]) * SR)
    chong = []
    for j, v in enumerate(sorted(vi_tri, key=lambda v: v.bat_dau)):
        if v.dai <= 0:
            continue
        f, tu, den = clip[v.id]
        x = doc_am(ffmpeg, f, v.toc_do, tu, den)
        m = int(round(v.dai * SR))
        if x.size > m:                                   # phần bị cắt đuôi (hoặc sai số làm tròn)
            x = x[:m].copy()
            if v.cat > 0 and m > giam:
                x[-giam:] *= np.linspace(1.0, 0.0, giam, dtype=np.float32)
        nho = int(0.005 * SR)                            # 5 ms đầu/cuối: tránh tiếng "bụp"
        if x.size > 2 * nho:
            x[:nho] *= np.linspace(0.0, 1.0, nho, dtype=np.float32)
            x[-nho:] *= np.linspace(1.0, 0.0, nho, dtype=np.float32)
        i0 = int(round(v.bat_dau * SR))
        i1 = min(n, i0 + x.size)
        da_co = chu[i0:i1] >= 0
        if da_co.any():
            chong.append(f"câu {v.id} đè lên câu đã đặt trước ở {i0 / SR:.2f}s")
        ranh[i0:i1] = x[:i1 - i0]                        # GHI (không cộng đè) — nếu có chồng đã báo ở trên
        chu[i0:i1] = j
        if tien_do:
            tien_do(int((j + 1) / max(1, len(vi_tri)) * 100))
    ra_wav.parent.mkdir(parents=True, exist_ok=True)
    tam = ra_wav.with_name(ra_wav.name + ".dang_ghi")
    with wave.open(str(tam), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(ranh, -1, 1) * 32767).astype("<i2").tobytes())
    tam.replace(ra_wav)
    return {"chong": chong, "so_cau": sum(1 for v in vi_tri if v.dai > 0)}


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
