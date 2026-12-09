from __future__ import annotations
import logging
import os
import re
from functools import lru_cache
from pathlib import Path

from .script_io import Line
from .util import fmt_ass_time, fmt_srt_time

log = logging.getLogger("vietdub.subs")

# Giá trị mặc định: config.yaml cũ thiếu khoá nào thì dùng khoá này.
DEFAULT_SUB = {
    "font": "Arial",
    "font_file": "",                 # để trống = tự tìm arialbd.ttf (Windows) để đo chữ cho chính xác
    "font_size_ratio": 0.040,        # cỡ chữ Việt = tỉ lệ x chiều cao video
    "max_text_width": 0.80,          # chữ Việt rộng tối đa (tỉ lệ chiều rộng video), quá thì xuống dòng
    "zh_center_x": 0.50,             # tâm dòng chữ Trung gốc (tỉ lệ khung hình)
    "zh_center_y": 0.88,
    "zh_char_ratio": 0.048,          # cỡ 1 chữ Trung = tỉ lệ x chiều cao video
    "pad_x": 0.25,                   # đệm ngang quanh chữ, tính theo cỡ chữ Việt (08/12: 0,6 -> 0,25, fen thấy hộp rộng)
    "pad_y": 0.2,                    # đệm dọc (0,3 -> 0,2)
    "cover_opacity": 1.0,
    "cover_color": "000000",
    "text_color": "FFFFFF",
    "use_speech_time_for_subs": False,
    "che_cau_bo": False,             # câu ghi [BỎ] (watermark, quảng cáo...): có vẽ hộp che chữ Trung không
}

_CJK = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]")


def sub_cfg(cfg: dict) -> dict:
    return {**DEFAULT_SUB, **(cfg.get("subtitle") or {})}


def _bgr(rrggbb: str) -> str:
    rrggbb = rrggbb.strip("#").upper().rjust(6, "0")
    return rrggbb[4:6] + rrggbb[2:4] + rrggbb[0:2]


def _times(line: Line, use_speech: bool) -> tuple[float, float]:
    if use_speech and line.speak_start is not None and line.speak_end is not None:
        return line.speak_start, line.speak_end
    return line.start, line.end


@lru_cache(maxsize=8)
def _font(path: str, size: int):
    from PIL import ImageFont
    return ImageFont.truetype(path, size)


def _find_font_file(sc: dict) -> str | None:
    cands = [sc.get("font_file") or ""]
    windir = os.environ.get("WINDIR", r"C:\Windows")
    cands += [os.path.join(windir, "Fonts", "arialbd.ttf"),
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    return next((c for c in cands if c and os.path.exists(c)), None)


class Measurer:
    """Đo bề rộng chữ Việt bằng đúng font sẽ vẽ. Không có Pillow/font thì ước lượng thô."""

    def __init__(self, sc: dict, fs: int):
        self.fs = fs
        self.font = None
        path = _find_font_file(sc)
        if path:
            try:
                self.font = _font(path, fs)
            except Exception as e:     # Pillow chưa cài hoặc font hỏng
                log.warning("Không đo được bằng font (%s), dùng ước lượng", e)
        else:
            log.warning("Không tìm thấy font để đo, dùng ước lượng")

    def width(self, text: str) -> float:
        if self.font is not None:
            return float(self.font.getlength(text))
        return len(text) * self.fs * 0.58

    def wrap(self, text: str, max_w: float) -> list[str]:
        words = text.split()
        lines, cur = [], ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if cur and self.width(trial) > max_w:
                lines.append(cur)
                cur = w
            else:
                cur = trial
        if cur:
            lines.append(cur)
        return lines or [""]


def _clean(text: str) -> str:
    return text.replace("{", "(").replace("}", ")").replace("\r", "").replace("\n", " ")


def _zh_extent(ln: Line, sc: dict, W: int, H: int) -> tuple[float, float, float, float]:
    """Hộp chữ Trung gốc cần che: (tâm x, tâm y, rộng, cao) tính bằng pixel."""
    if ln.bbox:   # giai đoạn 5: tọa độ đo bằng OCR, chính xác từng câu
        x, y, w, h = ln.bbox
        return (x + w / 2) * W, (y + h / 2) * H, w * W, h * H
    char = sc["zh_char_ratio"] * H
    zh = re.sub(r"\s+", "", ln.zh or "")
    n = len(zh)
    # chữ Trung hay nằm trên 1 dòng; dòng dài thì tính tối đa bằng khung hình
    w = min(n * char, 0.96 * W) if n else 0.0
    return sc["zh_center_x"] * W, sc["zh_center_y"] * H, w, (char * 1.15 if n else 0.0)


def fit_box(ln: Line, sc: dict, W: int, H: int, m: Measurer) -> tuple[list[str], tuple[int, int, int, int]]:
    """Trả (các dòng chữ Việt, hộp che x1,y1,x2,y2) vừa đủ che chữ Trung và chứa chữ Việt."""
    fs = m.fs
    vi_lines = m.wrap(_clean(ln.vi), sc["max_text_width"] * W) if ln.vi.strip() else []
    vi_w = max((m.width(t) for t in vi_lines), default=0)
    vi_h = len(vi_lines) * fs * 1.2
    zcx, zcy, zw, zh = _zh_extent(ln, sc, W, H)
    box_w = max(vi_w, zw) + 2 * sc["pad_x"] * fs
    box_h = max(vi_h, zh) + 2 * sc["pad_y"] * fs
    box_w = min(box_w, W * 0.98)
    # tâm hộp bám theo dòng chữ Trung; dồn vào trong khung nếu sát mép
    cx = min(max(zcx, box_w / 2 + 0.01 * W), W - box_w / 2 - 0.01 * W)
    cy = min(max(zcy, box_h / 2 + 0.01 * H), H - box_h / 2 - 0.01 * H)
    return vi_lines, (round(cx - box_w / 2), round(cy - box_h / 2), round(cx + box_w / 2), round(cy + box_h / 2))


def build_ass(lines: list[Line], width: int, height: int, cfg: dict, chi_che: set | None = None) -> str:
    """chi_che: id các câu chỉ vẽ hộp che chữ Trung, không có chữ Việt (câu ghi [BỎ])."""
    sc = sub_cfg(cfg)
    fs = max(10, round(height * float(sc["font_size_ratio"])))
    m = Measurer(sc, fs)
    alpha = f"{round((1 - float(sc['cover_opacity'])) * 255):02X}"
    cover, cover_c = f"&H{alpha}&", f"&H{_bgr(sc['cover_color'])}&"
    text_c = f"&H00{_bgr(sc['text_color'])}"

    out = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",      # WrapStyle 2: không tự ngắt dòng, ta ngắt sẵn
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Vi,{sc['font']},{fs},{text_c},&H000000FF,&H00000000,&H00000000,"
        f"-1,0,0,0,100,100,0,0,1,2,0,5,10,10,10,163",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for ln in lines:
        chi = bool(chi_che) and ln.id in chi_che
        if ln.no_speech or not (ln.vi.strip() or chi):
            continue
        s, e = _times(ln, bool(sc["use_speech_time_for_subs"]))
        if e <= s:
            continue
        vi_lines, (x1, y1, x2, y2) = fit_box(ln, sc, width, height, m)
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        t0, t1 = fmt_ass_time(s), fmt_ass_time(e)
        if ln.cover:
            out.append(f"Dialogue: 0,{t0},{t1},Vi,,0,0,0,,{{\\an7\\pos(0,0)\\p1\\bord0\\shad0\\1c{cover_c}\\1a{cover}}}"
                       f"m {x1} {y1} l {x2} {y1} {x2} {y2} {x1} {y2}{{\\p0}}")
        if not chi:
            out.append(f"Dialogue: 1,{t0},{t1},Vi,,0,0,0,,{{\\an5\\pos({cx},{cy})}}" + "\\N".join(vi_lines))
    return "\n".join(out) + "\n"


def build_srt(lines: list[Line], cfg: dict) -> str:
    use_speech = bool(sub_cfg(cfg)["use_speech_time_for_subs"])
    blocks, n = [], 1
    for ln in lines:
        if ln.no_speech or not ln.vi.strip():
            continue
        s, e = _times(ln, use_speech)
        if e <= s:
            continue
        blocks.append(f"{n}\n{fmt_srt_time(s)} --> {fmt_srt_time(e)}\n{ln.vi.strip()}\n")
        n += 1
    return "\n".join(blocks)


def write_text(path: Path, text: str):
    path.write_text(text, encoding="utf-8")
