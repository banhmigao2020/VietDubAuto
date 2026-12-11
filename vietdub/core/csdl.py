"""Nơi DUY NHẤT lưu trạng thái video: một file SQLite `_work/vietdub.db` (mục 4.2 bản mô tả).

Quy tắc: chỉ luồng của bộ điều phối được GHI (gọi nhan_quyen_ghi() một lần trong luồng đó).
Mọi nơi khác (giao diện web) chỉ được ĐỌC qua tat_ca() — mỗi lần đọc mở kết nối riêng.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

NHAN_TRANG_THAI = {
    "dang_chep": "Đang chép vào",
    "cho": "Trong hàng chờ",
    "dang_xu_ly": "Đang xử lý",
    "cho_ban_dich": "Chờ bản dịch",
    "dang_dich_ai": "Đang dịch bằng AI",
    "tam_dung": "Đã tạm dừng",
    "loi_thu_lai": "Lỗi — sẽ thử lại",
    "loi_can_xem": "Lỗi — cần xem",
    "xong": "Xong",
    "da_loai_bo": "Đã loại bỏ",
}

_LUOC_DO = """
CREATE TABLE IF NOT EXISTS video (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ten_file TEXT NOT NULL UNIQUE,          -- tên file trong Video gốc
    thu_muc_tam TEXT NOT NULL DEFAULT '',   -- tên thư mục con trong _work
    trang_thai TEXT NOT NULL,
    vi_tri REAL,                            -- thứ tự trong hàng chờ (nhỏ = trước)
    so_lan_thu INTEGER NOT NULL DEFAULT 0,  -- số lần đã tự thử lại
    thu_lai_luc REAL,
    buoc TEXT NOT NULL DEFAULT '',
    phan_tram INTEGER NOT NULL DEFAULT 0,
    loi TEXT NOT NULL DEFAULT '',
    ghi_chu TEXT NOT NULL DEFAULT '',
    pid INTEGER,
    ten_trong_loai_bo TEXT NOT NULL DEFAULT '',
    goc_chua_chuyen INTEGER NOT NULL DEFAULT 0,
    da_don INTEGER NOT NULL DEFAULT 0,
    tao_luc REAL NOT NULL,
    bat_dau_luc REAL,
    xong_luc REAL,
    cap_nhat_luc REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS thong_tin (khoa TEXT PRIMARY KEY, gia_tri TEXT);
INSERT OR IGNORE INTO thong_tin (khoa, gia_tri) VALUES ('phien_ban_csdl', '1');
"""

_COT = {"ten_file", "thu_muc_tam", "trang_thai", "vi_tri", "so_lan_thu", "thu_lai_luc", "buoc", "phan_tram",
        "loi", "ghi_chu", "pid", "ten_trong_loai_bo", "goc_chua_chuyen", "da_don", "bat_dau_luc", "xong_luc",
        "ten_trong_da_xu_ly", "an"}


class Kho:
    def __init__(self, duong_dan: Path):
        self.duong_dan = Path(duong_dan)
        self.duong_dan.parent.mkdir(parents=True, exist_ok=True)
        con = self._ket_noi()
        try:
            con.executescript(_LUOC_DO)
            cot = {r[1] for r in con.execute("PRAGMA table_info(video)")}
            if "ten_trong_da_xu_ly" not in cot:         # thêm cột (08/12, nút Chạy lại) — csdl cũ vẫn mở được
                con.execute("ALTER TABLE video ADD COLUMN ten_trong_da_xu_ly TEXT NOT NULL DEFAULT ''")
            if "an" not in cot:                         # thêm cột (11/12, nút Ẩn khỏi danh sách)
                con.execute("ALTER TABLE video ADD COLUMN an INTEGER NOT NULL DEFAULT 0")
            con.commit()
        finally:
            con.close()
        self._ghi: sqlite3.Connection | None = None
        self._chu: int | None = None

    def _ket_noi(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.duong_dan), timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    # ---------------- chỉ luồng điều phối ----------------
    def nhan_quyen_ghi(self) -> None:
        self._chu = threading.get_ident()
        self._ghi = self._ket_noi()

    def _kiem_chu(self) -> sqlite3.Connection:
        if self._ghi is None or threading.get_ident() != self._chu:
            raise RuntimeError("Chỉ bộ điều phối được ghi trạng thái")
        return self._ghi

    def them(self, ten_file: str, trang_thai: str = "dang_chep") -> int:
        con = self._kiem_chu()
        now = time.time()
        cur = con.execute("INSERT INTO video (ten_file, trang_thai, tao_luc, cap_nhat_luc) VALUES (?,?,?,?)",
                          (ten_file, trang_thai, now, now))
        con.commit()
        return int(cur.lastrowid)

    def cap_nhat(self, vid: int, **cot) -> None:
        con = self._kiem_chu()
        sai = set(cot) - _COT
        if sai:
            raise KeyError(f"Cột không có: {sai}")
        cot["cap_nhat_luc"] = time.time()
        ve = ", ".join(f"{k}=?" for k in cot)
        con.execute(f"UPDATE video SET {ve} WHERE id=?", (*cot.values(), vid))
        con.commit()

    def xoa(self, vid: int) -> None:
        con = self._kiem_chu()
        con.execute("DELETE FROM video WHERE id=?", (vid,))
        con.commit()

    def lay(self, vid: int) -> dict | None:
        r = self._kiem_chu().execute("SELECT * FROM video WHERE id=?", (vid,)).fetchone()
        return dict(r) if r else None

    def tat_ca_ghi(self) -> list[dict]:
        return [dict(r) for r in self._kiem_chu().execute("SELECT * FROM video ORDER BY id")]

    # ---------------- đọc từ bất kỳ đâu ----------------
    def tat_ca(self) -> list[dict]:
        con = self._ket_noi()
        try:
            return [dict(r) for r in con.execute("SELECT * FROM video ORDER BY id")]
        finally:
            con.close()
