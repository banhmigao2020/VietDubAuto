"""Chia lời thoại thành đoạn theo khoảng lặng (25/12, chống nhầm người nói — đợt 2).

Trước đây AI dịch theo lô cứng 60 câu, cắt cả giữa cuộc nói chuyện (thử trên phim Hồng Vũ: 15/17 chỗ cắt rơi vào lúc
đang nói). Nay mỗi đoạn khoảng 60 câu (từ `it` tới `nhieu` câu), cắt ở chỗ im lặng LÂU NHẤT trong khoảng đó, nên chỗ
cắt thường là lúc chuyển cảnh. Mốc thời gian lấy từ cau.json (start / end của từng câu).
"""
from __future__ import annotations


def khoang_lang(cau: list[dict], k: int) -> float:
    """Số giây im lặng giữa câu k-1 và câu k (không có mốc thì 0)."""
    if k <= 0 or k >= len(cau):
        return 0.0
    try:
        return round(max(0.0, float(cau[k]["start"]) - float(cau[k - 1]["end"])), 2)   # bỏ sai số số thực
    except (KeyError, TypeError, ValueError):
        return 0.0


def chia_doan(cau: list[dict], muc: int = 60, it: int = 40, nhieu: int = 80) -> list[tuple[int, int]]:
    """Chia danh sách câu (theo thứ tự phim) thành các đoạn [a, b) — vị trí trong `cau`.

    Đoạn dài từ `it` tới `nhieu` câu, cắt trước câu có khoảng lặng phía trước dài nhất; bằng nhau thì chọn chỗ gần
    `muc` nhất. Phần còn lại không quá `nhieu` câu thì để chung một đoạn."""
    n = len(cau)
    nhieu = max(1, nhieu)
    it = max(1, min(it, nhieu))
    out: list[tuple[int, int]] = []
    a = 0
    while a < n:
        if n - a <= nhieu:
            out.append((a, n))
            break
        tot, cat = None, a + muc
        for k in range(a + it, max(a + it, min(a + nhieu, n - it)) + 1):   # phần sau cũng không dưới `it` câu
            diem = (khoang_lang(cau, k), -abs(k - a - muc))
            if tot is None or diem > tot:
                tot, cat = diem, k
        out.append((a, cat))
        a = cat
    return out
