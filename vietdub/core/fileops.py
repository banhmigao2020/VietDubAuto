"""Thao tác file an toàn trên Windows (mục 7 bản mô tả).

Windows không cho di chuyển/xóa file đang được chương trình khác mở (lỗi WinError 32 của bản cũ).
Mọi thao tác ở đây đều: chờ rồi thử lại vài lần, và chỉ được xóa bên trong thư mục tạm `_work`.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Callable, TypeVar

T = TypeVar("T")


def la_loi_khoa(e: BaseException) -> bool:
    """Lỗi kiểu 'file đang được tiến trình khác dùng' / 'bị từ chối truy cập' — loại lỗi chờ là hết."""
    if isinstance(e, PermissionError):
        return True
    return isinstance(e, OSError) and getattr(e, "winerror", None) in (5, 32, 33)


def thu_lai(viec: Callable[[], T], lan: int = 5, cho: float = 2.0) -> T:
    """Chạy `viec`; gặp lỗi khóa file thì chờ `cho` giây rồi thử lại, tối đa `lan` lần."""
    lan = max(1, int(lan))
    for i in range(lan):
        try:
            return viec()
        except OSError as e:
            if not la_loi_khoa(e) or i == lan - 1:
                raise
            time.sleep(cho)
    raise RuntimeError("không bao giờ tới đây")


def ten_khong_trung(thu_muc: Path, ten: str) -> Path:
    dich = thu_muc / ten
    if not dich.exists():
        return dich
    goc, duoi = Path(ten).stem, Path(ten).suffix
    n = 1
    while (thu_muc / f"{goc} ({n}){duoi}").exists():
        n += 1
    return thu_muc / f"{goc} ({n}){duoi}"


def chuyen_vao(src: Path, thu_muc_dich: Path, lan: int = 5, cho: float = 2.0) -> Path:
    """Chuyển file vào thư mục đích (tự thêm ' (1)' nếu trùng tên). Dùng os.rename — KHÔNG dùng
    shutil.move, vì khi file bị khóa shutil.move sẽ chép sang rồi xóa không được, để lại 2 bản."""
    thu_muc_dich.mkdir(parents=True, exist_ok=True)

    def _lam() -> Path:
        dich = ten_khong_trung(thu_muc_dich, src.name)
        os.rename(src, dich)
        return dich

    return thu_lai(_lam, lan, cho)


def chuyen_toi(src: Path, dich: Path, lan: int = 5, cho: float = 2.0) -> Path:
    """Chuyển file tới đúng đường dẫn `dich` (báo lỗi nếu đã có file trùng tên)."""
    if dich.exists():
        raise FileExistsError(f"Đã có file trùng tên: {dich}")
    dich.parent.mkdir(parents=True, exist_ok=True)
    thu_lai(lambda: os.rename(src, dich), lan, cho)
    return dich


def xoa_thu_muc_tam(goc_tam: Path, muc_tieu: Path, lan: int = 5, cho: float = 2.0) -> None:
    """Xóa một thư mục tạm. Chỉ cho phép xóa thư mục NẰM THẲNG trong `_work` — không bao giờ đụng
    Video gốc / Video thành phẩm."""
    goc_tam = goc_tam.resolve()
    muc_tieu = muc_tieu.resolve()
    if muc_tieu.parent != goc_tam or muc_tieu.name in ("", ".", ".."):
        raise ValueError(f"Từ chối xóa ngoài thư mục tạm: {muc_tieu}")
    if not muc_tieu.exists():
        return
    thu_lai(lambda: shutil.rmtree(muc_tieu), lan, cho)


def ghi_nguyen_tu(duong_dan: Path, noi_dung: str | bytes, lan: int = 10, cho: float = 0.05) -> None:
    """Ghi file kiểu 'tất cả hoặc không có gì': ghi ra tên tạm *.dang_ghi rồi mới đổi tên.
    Bị tắt ngang giữa chừng thì không bao giờ có file nửa vời."""
    duong_dan.parent.mkdir(parents=True, exist_ok=True)
    tam = duong_dan.with_name(duong_dan.name + ".dang_ghi")
    if isinstance(noi_dung, str):
        tam.write_text(noi_dung, encoding="utf-8")
    else:
        tam.write_bytes(noi_dung)
    thu_lai(lambda: os.replace(tam, duong_dan), lan, cho)
