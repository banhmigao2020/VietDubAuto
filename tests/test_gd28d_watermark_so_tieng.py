"""20/12 — fen báo 2 lỗi ở video 21:
- W: chữ watermark '墨色IO' / '墨色' (hiện ~1 giây ngay dòng phụ đề) bị coi là thoại, dịch thành 'Mặc Sắc'.
  Sửa: chữ ngắn (≤ 4 chữ Hán) trên hình mà lúc đó không ai nói -> nghi watermark, tự ghi [BỎ].
- S: số tiếng tối đa quá nhỏ ('今夜就搬去庄子上' 8 chữ chỉ được 2 tiếng) vì mốc nói máy nghe được quá ngắn.
  Sửa: lấy số lớn hơn giữa mốc nói và thời gian ước theo số chữ Hán (4 chữ/giây), vẫn kẹp trong lúc chữ hiện."""
from __future__ import annotations

import copy
import json
import sys

from conftest import GOC_REPO

sys.path.insert(0, str(GOC_REPO))

from vietdub.asr import AsrSeg  # noqa: E402
from vietdub.config import DEFAULTS  # noqa: E402
from vietdub.core.bang_cau import NGHI_WM_FILE, NGHI_WM_GHI_CHU, gop_cau, so_tieng_toi_da  # noqa: E402
from vietdub.ocr import OcrSeg  # noqa: E402

CFG = {"luot_1": DEFAULTS["luot_1"], "voice_wav": ""}
B = (0.3, 0.85, 0.4, 0.06)


def _o(a, b, t):
    return OcrSeg(a, b, t, B)


def test_S01_moc_noi_qua_ngan_van_du_tieng_theo_so_chu_trung():
    c = {"start": 285.8, "end": 289.0, "zh": "今夜就搬去庄子上", "speak_start": 286.0, "speak_end": 286.3}
    assert so_tieng_toi_da(c, CFG) == 11                     # 8 chữ / 4 = 2 giây × 5 × 1,1 = 11 (trước đây: 2)


def test_S02_moc_noi_dai_hon_thi_van_theo_moc_noi_va_kep_trong_cua_so():
    c = {"start": 0.0, "end": 5.0, "zh": "好", "speak_start": 0.0, "speak_end": 2.0}
    assert so_tieng_toi_da(c, CFG) == 11                     # 2 giây nói thật > 1 chữ / 4
    hep = {"start": 0.0, "end": 1.0, "zh": "今夜就搬去庄子上", "speak_start": 0.0, "speak_end": 0.3}
    assert so_tieng_toi_da(hep, CFG) == 5                    # không vượt lúc chữ hiện (1 giây)


def _asr_nen():
    return [AsrSeg(t, t + 1.5, "你先回去吧") for t in (100.0, 110.0, 120.0, 130.0, 140.0)]


def test_W01_chu_ngan_khong_ai_noi_la_nghi_watermark():
    ocr = [_o(10.0, 12.0, "你先回去吧"), _o(292.8, 293.4, "墨色IO"), _o(293.5, 294.2, "墨色"),
           _o(300.0, 303.0, "今夜就搬去庄子上")]                        # câu dài không ai nói: không nghi
    asr = [AsrSeg(10.1, 11.8, "你先回去吧")] + _asr_nen()
    tk: dict = {}
    lines = gop_cau(ocr, asr, CFG, tk)
    nghi = {l.zh for l in lines if l.note == NGHI_WM_GHI_CHU}
    assert nghi == {"墨色IO", "墨色"}, [(l.zh, l.note) for l in lines]
    assert tk["nghi_watermark"] == 2


def test_W02_khong_nghe_tieng_thi_khong_danh_dau():
    lines = gop_cau([_o(292.8, 293.4, "墨色")], [], CFG)
    assert lines[0].note != NGHI_WM_GHI_CHU


def test_W03_ghi_san_bo_khong_de_ban_dich_cu(tmp_path):
    from vietdub.core.luot1 import Luot1
    l1 = object.__new__(Luot1)
    l1.thu_muc = tmp_path
    (tmp_path / "ban_dich_nhan.json").write_text(json.dumps(
        {"cau": {"2": {"vi": "Mặc sắc lâu", "file": "fen.xlsx"}}, "file": {}}, ensure_ascii=False), encoding="utf-8")
    cau = [{"id": 1, "zh": "墨色", "note": NGHI_WM_GHI_CHU}, {"id": 2, "zh": "墨色IO", "note": NGHI_WM_GHI_CHU},
           {"id": 3, "zh": "你先回去吧", "note": ""}]
    assert l1._ghi_bo_nghi_watermark(cau) == 1
    nhan = json.loads((tmp_path / "ban_dich_nhan.json").read_text(encoding="utf-8"))
    assert nhan["cau"]["1"] == {"vi": "[BỎ]", "file": NGHI_WM_FILE}
    assert nhan["cau"]["2"]["vi"] == "Mặc sắc lâu" and "3" not in nhan["cau"]


def test_W04_file_excel_ghi_san_bo(tmp_path):
    import openpyxl

    from vietdub.core.xuat_can_dich import xuat
    cfg = copy.deepcopy(DEFAULTS)
    cfg["voice_wav"] = ""
    cau = [{"id": 1, "start": 10.0, "end": 12.0, "zh": "你先回去吧", "note": ""},
           {"id": 2, "start": 292.8, "end": 293.4, "zh": "墨色", "note": NGHI_WM_GHI_CHU}]
    kq = xuat(cau, "Phim thử.mp4", "VD0001", tmp_path, cfg, 300.0)
    ws = openpyxl.load_workbook(kq["xlsx"])["DICH"]
    assert ws.cell(2, 5).value is None and ws.cell(3, 5).value == "[BỎ]"
    assert "NGHI WATERMARK" in open(kq["txt"], encoding="utf-8-sig").read()
