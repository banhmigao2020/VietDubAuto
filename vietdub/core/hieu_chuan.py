"""Hiệu chuẩn giọng (mục 9.2 bản mô tả): đo giọng mẫu của fen đọc được bao nhiêu TIẾNG mỗi giây.

Tạo 20 câu mẫu bằng chính giọng mẫu, cắt lặng đầu/cuối, chia tổng số tiếng cho tổng thời gian có tiếng.
Kết quả lưu cạnh giọng mẫu: `Giong mau/giong.toc_do.json` (kèm mã của file giọng — đổi giọng thì tự đo lại).
Đồng thời đo luôn mỗi câu tạo giọng mất bao lâu → ước được lượt 2 của một phim tốn bao nhiêu thời gian.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Callable

from .bang_cau import dem_so_tieng

CAU_MAU = [
    "Bệ hạ, thần có việc gấp cần bẩm báo.",
    "Các ngươi lui xuống trước đi.",
    "Chuyện này hệ trọng, không được để lộ ra ngoài.",
    "Sáng mai lên triều rồi bàn tiếp.",
    "Cha, cha đừng vội đắc ý.",
    "Hôm nay có sống sót trở về được hay không còn chưa biết.",
    "Không được đi.",
    "Ai cũng không được đi.",
    "Lời đã nói ra thì không rút lại được.",
    "Ba ngày sau, giá lương thực ở Trường An nhất định sẽ giảm.",
    "Nếu không giảm, toàn bộ cổ phần của ta xin dâng cả cho ngài.",
    "Một lời đã định.",
    "Ngươi muốn gì, cứ việc nói ra.",
    "Học trò chỉ thấy Vương công tử đứng gần hơn mà thôi.",
    "Dân chúng không tin lời ngươi nói, vậy thì đừng chỉ dựa vào miệng.",
    "Đốt ngay trước mặt họ cho họ xem.",
    "Rốt cuộc có khói độc hay không, để họ tự mình canh mà xem.",
    "Được.",
    "Mau đi gọi đại phu tới đây!",
    "Bỏ ra một chút lợi nhỏ, đổi lấy việc làm ăn của cả một con phố.",
]


def ma_giong(voice_wav: Path) -> str:
    return hashlib.sha1(voice_wav.read_bytes()).hexdigest()[:12] if voice_wav.exists() else ""


def file_ket_qua(cfg: dict) -> Path:
    return Path(cfg["voice_wav"]).with_suffix(".toc_do.json")


def doc_ket_qua(cfg: dict, ten_may: str | None = None) -> dict | None:
    """Kết quả hiệu chuẩn còn dùng được không (cùng file giọng, cùng bộ tạo giọng)."""
    p = file_ket_qua(cfg)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if d.get("ma_giong") != ma_giong(Path(cfg["voice_wav"])):
        return None
    if ten_may and d.get("bo_tao_giong") != ten_may:
        return None
    return d if float(d.get("tieng_moi_giay", 0)) > 0 else None


def hieu_chuan(cfg: dict, may, thu_muc: Path, bao: Callable[[int, int], None] | None = None) -> dict:
    """may: bộ tạo giọng (vietdub.tts.make_engine). Trả + lưu kết quả."""
    from .xep_giong import doan_co_tieng, doc_am
    thu_muc.mkdir(parents=True, exist_ok=True)
    ffmpeg = str(cfg["ffmpeg"]["ffmpeg"])
    tong_tieng, tong_giay, tong_tao, chi_tiet = 0, 0.0, 0.0, []
    for i, cau in enumerate(CAU_MAU):
        f = thu_muc / f"mau_{i:02d}.wav"
        t0 = time.time()
        may.synth(cau, f)
        tao = time.time() - t0
        a, b = doan_co_tieng(doc_am(ffmpeg, f), cfg)
        so = dem_so_tieng(cau)
        if b - a > 0.1:
            tong_tieng += so
            tong_giay += b - a
        tong_tao += tao
        chi_tiet.append({"cau": cau, "so_tieng": so, "giay_co_tieng": round(b - a, 2), "giay_tao": round(tao, 2)})
        if bao:
            bao(i + 1, len(CAU_MAU))
    if tong_giay <= 0:
        raise RuntimeError("Giọng tạo ra không có tiếng (toàn im lặng) — kiểm tra lại giọng mẫu / bộ tạo giọng")
    kq = {"tieng_moi_giay": round(tong_tieng / tong_giay, 2), "so_cau": len(CAU_MAU),
          "giay_tao_moi_cau": round(tong_tao / len(CAU_MAU), 2), "bo_tao_giong": getattr(may, "name", "?"),
          "ma_giong": ma_giong(Path(cfg["voice_wav"])), "ngay": time.strftime("%d/%m/%Y %H:%M"),
          "chi_tiet": chi_tiet}
    p = file_ket_qua(cfg)
    tam = p.with_name(p.name + ".dang_ghi")
    tam.write_text(json.dumps(kq, ensure_ascii=False, indent=1), encoding="utf-8")
    tam.replace(p)
    return kq


def chay_nen(config: str) -> int:
    """Chạy hiệu chuẩn giọng như một tiến trình riêng (nút 'Đo lại giọng' trên trang Cài đặt).
    Tiến độ / kết quả ghi vào _work/hieu_chuan_tien_do.json."""
    from ..config import load_config
    from ..tts import make_engine
    from .fileops import ghi_nguyen_tu
    cfg = load_config(config)
    f = Path(cfg["work_dir"]) / "hieu_chuan_tien_do.json"

    def ghi(**d):
        try:
            ghi_nguyen_tu(f, json.dumps({**d, "luc": time.time()}, ensure_ascii=False))
        except OSError:
            pass

    ghi(trang_thai="dang_chay", cau=0, tong=len(CAU_MAU))
    try:
        if not Path(cfg["voice_wav"]).exists():
            raise RuntimeError(f"Chưa có giọng mẫu: {cfg['voice_wav']}")
        may = make_engine(cfg)
        if may is None:
            raise RuntimeError("Đang tắt lồng tiếng (tts.engine: none)")
        kq = hieu_chuan(cfg, may, Path(cfg["work_dir"]) / "_hieu_chuan_giong",
                        bao=lambda i, n: ghi(trang_thai="dang_chay", cau=i, tong=n))
        ghi(trang_thai="xong", ket_qua={k: kq[k] for k in ("tieng_moi_giay", "giay_tao_moi_cau", "ngay")})
        return 0
    except Exception as e:
        ghi(trang_thai="loi", loi=f"{type(e).__name__}: {str(e)[:300]}")
        return 1


if __name__ == "__main__":
    import argparse
    import sys
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    sys.exit(chay_nen(ap.parse_args().config))
