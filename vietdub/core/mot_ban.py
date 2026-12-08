"""Chống chạy 2 bản cùng lúc (mục 4.1 bản mô tả).

Dùng khóa của hệ điều hành (Windows: mutex có tên; Linux/macOS: flock). Hệ điều hành tự nhả khóa
ngay khi chương trình tắt — kể cả tắt ngang, mất điện — nên không bao giờ có "khóa bị sót lại"
như file .dang_theo_doi.lock của bản cũ.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path


class MotBan:
    def __init__(self, thu_muc_cai_dat: Path, thu_muc_tam: Path):
        khoa = hashlib.sha1(str(Path(thu_muc_cai_dat).resolve()).lower().encode("utf-8")).hexdigest()[:16]
        self.ten = f"Local\\VietDubAuto_{khoa}"
        self.file_khoa = Path(thu_muc_tam) / ".mot_ban.khoa"
        self._giu = None

    def giu(self) -> bool:
        """True = đã giữ được (chưa có bản nào chạy). False = đã có bản khác đang chạy."""
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateMutexW.restype = wintypes.HANDLE
            k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            h = k32.CreateMutexW(None, False, self.ten)
            loi = ctypes.get_last_error()
            if not h:
                raise OSError(f"Không tạo được khóa hệ thống (mã {loi})")
            if loi == 183:      # ERROR_ALREADY_EXISTS
                k32.CloseHandle(h)
                return False
            self._giu = h       # giữ tham chiếu suốt đời chương trình
            return True
        import fcntl
        self.file_khoa.parent.mkdir(parents=True, exist_ok=True)
        f = open(self.file_khoa, "a")
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self._giu = f
        return True
