"""19/12 — fen hỏi: sao 6 tập đã dịch xong nằm chờ trong khi tập 7 đang nghe tiếng? Video vừa nhận đủ bản dịch phải
được lồng tiếng TRƯỚC các video chưa quét, sau các video đã dịch xong trước nó (ai dịch xong trước thì lồng tiếng trước)."""
from __future__ import annotations

from vietdub.core.dieuphoi import BoDieuPhoi


class _Kho:
    def __init__(self, rows):
        self.rows = rows

    def tat_ca_ghi(self):
        return [dict(r) for r in self.rows]


def _bo(tmp_path, rows, da_dich):
    bo = object.__new__(BoDieuPhoi)
    bo.kho, bo.tam = _Kho(rows), tmp_path
    for r in rows:
        (tmp_path / r["thu_muc_tam"]).mkdir()
        if r["id"] in da_dich:
            (tmp_path / r["thu_muc_tam"] / "ban_dich_nhan.json").write_text("{}", encoding="utf-8")
    return bo


def _r(i, tt, vt):
    return {"id": i, "trang_thai": tt, "vi_tri": vt, "thu_muc_tam": f"vd{i}"}


def _thu_tu(rows, vid, vt):
    cho = [r for r in rows if r["trang_thai"] == "cho" and r["id"] != vid] + [_r(vid, "cho", vt)]
    return [r["id"] for r in sorted(cho, key=lambda r: (r["vi_tri"], r["id"]))]


def test_Q01_dich_xong_xep_truoc_video_moi_sau_video_da_dich(tmp_path):
    # 1, 2 đã dịch xong đang chờ lồng tiếng; 3, 4 chưa quét; 9 vừa nhận đủ bản dịch
    rows = [_r(1, "cho", 1), _r(2, "cho", 2), _r(3, "cho", 3), _r(4, "cho", 4), _r(9, "cho_ban_dich", None)]
    bo = _bo(tmp_path, rows, {1, 2, 9})
    vt = bo._vi_tri_truoc_video_moi(9)
    assert _thu_tu(rows, 9, vt) == [1, 2, 9, 3, 4]


def test_Q02_khong_co_video_da_dich_thi_len_dau(tmp_path):
    rows = [_r(3, "cho", 5), _r(4, "cho", 6), _r(5, "dang_xu_ly", None), _r(9, "cho_ban_dich", None)]
    bo = _bo(tmp_path, rows, {9})
    assert _thu_tu(rows, 9, bo._vi_tri_truoc_video_moi(9)) == [9, 3, 4]


def test_Q03_khong_co_video_moi_thi_ve_cuoi(tmp_path):
    rows = [_r(1, "cho", 1), _r(2, "cho", 2), _r(9, "cho_ban_dich", None), _r(7, "loi_thu_lai", None)]
    bo = _bo(tmp_path, rows, {1, 2, 9})
    vt = bo._vi_tri_truoc_video_moi(9)
    assert vt > 2 and _thu_tu(rows, 9, vt) == [1, 2, 9]


def test_Q04_nhieu_video_lan_luot_dich_xong_giu_thu_tu(tmp_path):
    rows = [_r(1, "cho", 1), _r(3, "cho", 3), _r(4, "cho", 4)]
    da = {1}
    for vid in (10, 11, 12):                                  # ba video dịch xong lần lượt
        (tmp_path / str(vid)).mkdir()
        bo = _bo(tmp_path / str(vid), rows, da | {vid})
        rows.append(_r(vid, "cho", bo._vi_tri_truoc_video_moi(vid)))
        da.add(vid)
    cho = sorted(rows, key=lambda r: (r["vi_tri"], r["id"]))
    assert [r["id"] for r in cho] == [1, 10, 11, 12, 3, 4]
