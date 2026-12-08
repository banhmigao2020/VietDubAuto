from __future__ import annotations
import datetime as dt
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Tên cột theo "Excel chuẩn VietDub". Đọc theo TÊN cột; nếu dòng 1 không có tiêu đề thì đọc theo thứ tự 11 cột đầu.
FIRST_11 = ["ID", "CANH", "BAT_DAU", "KET_THUC", "TIENG_TRUNG", "TIENG_VIET", "TRANG_THAI",
            "GHI_CHU", "DU_AN", "BAT_DAU_GIAY", "KET_THUC_GIAY"]


@dataclass
class Line:
    id: str
    scene: str
    start: float            # mốc CHỮ hiện (giây)
    end: float              # mốc CHỮ tắt (giây)
    zh: str
    vi: str
    status: str = ""
    note: str = ""
    speak_start: float | None = None   # mốc NÓI (THOAI_TU_GIAY)
    speak_end: float | None = None     # mốc NÓI (THOAI_DEN_GIAY)
    no_speech: bool = False
    bbox: tuple[float, float, float, float] | None = None  # (x, y, w, h) tỉ lệ khung hình, đo bằng OCR
    src: str = "script"     # script | ocr | asr
    cover: bool = True      # False = không có chữ gốc trên hình, không cần hộp che


def parse_time(v: Any) -> float | None:
    """Nhận số giây, 'hh:mm:ss,mmm', 'mm:ss.x', datetime.time, timedelta."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dt.timedelta):
        return v.total_seconds()
    if isinstance(v, dt.time):
        return v.hour * 3600 + v.minute * 60 + v.second + v.microsecond / 1e6
    s = str(v).strip().replace(",", ".")
    if not s:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    parts = s.split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    t = 0.0
    for n in nums:
        t = t * 60 + n
    return t


def _norm_header(h: Any) -> str:
    return str(h or "").strip().upper().replace(" ", "_")


def _truthy(v: Any) -> bool:
    return str(v or "").strip().lower() in {"1", "true", "x", "co", "có", "yes", "y"}


def _falsy(v: Any) -> bool:
    return str(v).strip().lower() in {"0", "false", "khong", "không", "no", "n"}


def _bbox_from(r: dict[str, Any]):
    vals = [parse_time(r.get(k)) for k in ("BBOX_X", "BBOX_Y", "BBOX_W", "BBOX_H")]
    return tuple(vals) if all(v is not None for v in vals) else None


def _row_to_line(r: dict[str, Any], idx: int) -> Line | None:
    zh = str(r.get("TIENG_TRUNG") or "").strip()
    vi = str(r.get("TIENG_VIET") or "").strip()
    start = parse_time(r.get("BAT_DAU_GIAY"))
    end = parse_time(r.get("KET_THUC_GIAY"))
    if start is None:
        start = parse_time(r.get("BAT_DAU"))
    if end is None:
        end = parse_time(r.get("KET_THUC"))
    lid = str(r.get("ID") or "").strip()
    if not lid and not zh and not vi and start is None:
        return None   # dòng trống
    if start is None or end is None:
        raise ValueError(f"Dòng {idx} (ID={lid or '?'}): thiếu thời gian bắt đầu/kết thúc")
    return Line(
        id=lid or str(idx),
        scene=str(r.get("CANH") or ""),
        start=start, end=end, zh=zh, vi=vi,
        status=str(r.get("TRANG_THAI") or ""),
        note=str(r.get("GHI_CHU") or ""),
        speak_start=parse_time(r.get("THOAI_TU_GIAY")),
        speak_end=parse_time(r.get("THOAI_DEN_GIAY")),
        no_speech=_truthy(r.get("KHONG_CO_THOAI")),
        bbox=_bbox_from(r),
        src=str(r.get("NGUON") or "script").strip() or "script",
        cover=not (r.get("CO_CHE") not in (None, "") and _falsy(r.get("CO_CHE"))),
    )


def _load_xlsx(path: Path) -> list[Line]:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["LOI_THOAI"] if "LOI_THOAI" in wb.sheetnames else wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        return []
    headers = [_norm_header(h) for h in rows[0]]
    if "ID" in headers or "TIENG_VIET" in headers:
        data_rows, names = rows[1:], headers
    else:
        data_rows, names = rows, FIRST_11
    lines = []
    for i, row in enumerate(data_rows, start=2):
        rec = {names[j]: row[j] for j in range(min(len(names), len(row))) if names[j]}
        ln = _row_to_line(rec, i)
        if ln:
            lines.append(ln)
    return lines


def _load_json(path: Path) -> list[Line]:
    """Chấp nhận: danh sách dòng, hoặc đối tượng có khoá LOI_THOAI / loi_thoai / lines.
    Mỗi dòng dùng cùng tên khoá với tiêu đề Excel. (Cần chỉnh lại khi có file .vietdub.json thật.)"""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        for k in ("LOI_THOAI", "loi_thoai", "lines", "rows"):
            if k in data:
                data = data[k]
                break
    if not isinstance(data, list):
        raise ValueError("JSON không có danh sách lời thoại")
    lines = []
    for i, item in enumerate(data, start=1):
        rec = {_norm_header(k): v for k, v in item.items()}
        ln = _row_to_line(rec, i)
        if ln:
            lines.append(ln)
    return lines


def find_script(video: Path, script_dir: Path) -> Path | None:
    for base in (video.parent, script_dir):
        for ext in (".xlsx", ".json"):
            cand = base / (video.stem + ext)
            if cand.exists() and not cand.name.startswith("~$"):
                return cand
    return None


def load_script(path: Path) -> list[Line]:
    lines = _load_xlsx(path) if path.suffix.lower() == ".xlsx" else _load_json(path)
    lines.sort(key=lambda l: (l.start, l.end))
    return lines


EXPORT_COLS = ["ID", "CANH", "BAT_DAU", "KET_THUC", "TIENG_TRUNG", "TIENG_VIET", "TRANG_THAI", "GHI_CHU",
               "DU_AN", "BAT_DAU_GIAY", "KET_THUC_GIAY", "THOAI_TU_GIAY", "THOAI_DEN_GIAY",
               "NGUON", "CO_CHE", "BBOX_X", "BBOX_Y", "BBOX_W", "BBOX_H"]


def _hms(t: float) -> str:
    from .util import fmt_srt_time
    return fmt_srt_time(t)


def save_xlsx(lines: list[Line], path: Path, project: str = ""):
    """Xuất bảng lời tự động ra Excel để bạn đọc/sửa. Đặt lại vào thư mục kich_ban để lần sau dùng bản đã sửa."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "LOI_THOAI"
    ws.append(EXPORT_COLS)
    for l in lines:
        bb = l.bbox or (None, None, None, None)
        ws.append([l.id, l.scene, _hms(l.start), _hms(l.end), l.zh, l.vi, l.status, l.note, project,
                   round(l.start, 3), round(l.end, 3),
                   None if l.speak_start is None else round(l.speak_start, 3),
                   None if l.speak_end is None else round(l.speak_end, 3),
                   l.src, 1 if l.cover else 0,
                   *[None if v is None else round(v, 4) for v in bb]])
    widths = {"E": 38, "F": 48, "H": 24}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    wb.save(path)
