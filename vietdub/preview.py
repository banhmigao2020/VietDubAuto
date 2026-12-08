from __future__ import annotations
import logging
from pathlib import Path

from . import ffmpeg_tools as ff
from .pipeline import _link_or_copy
from .script_io import find_script, load_script
from .subs import build_ass, write_text
from .util import slugify

log = logging.getLogger("vietdub.preview")


def _draw_grid(png: Path):
    from PIL import Image, ImageDraw
    im = Image.open(png).convert("RGB")
    d = ImageDraw.Draw(im)
    W, H = im.size
    for i in range(1, 20):
        y = int(H * i / 20)
        d.line([(0, y), (W, y)], fill=(255, 60, 60), width=1)
        d.text((6, y + 2), f"{i / 20:.2f}", fill=(255, 255, 0))
    for i in range(1, 10):
        x = int(W * i / 10)
        d.line([(x, 0), (x, H)], fill=(60, 160, 255), width=1)
        d.text((x + 3, 6), f"{i / 10:.1f}", fill=(255, 255, 0))
    im.save(png)


def preview(video: Path, cfg: dict, at: float | None = None, grid: bool = False,
            script: Path | None = None) -> Path:
    """Vẽ thử phụ đề + hộp che lên MỘT khung hình (vài giây), để chỉnh config.yaml mà không phải ghép cả phim."""
    ffm, ffp = cfg["ffmpeg"]["ffmpeg"], cfg["ffmpeg"]["ffprobe"]
    script = script or find_script(video, cfg["script_dir"])
    if script is None:
        raise SystemExit("Chưa có bảng lời cho video này (dùng --script đường_dẫn.xlsx)")
    lines = [l for l in load_script(script) if l.vi.strip() and not l.no_speech]
    if not lines:
        raise SystemExit("Bảng lời chưa có câu Việt nào để vẽ thử")
    if at is None:
        pick = max(lines, key=lambda l: len(l.vi))     # câu dài nhất = trường hợp xấu nhất
        at = (pick.start + pick.end) / 2
        log.info("Chọn câu dài nhất (ID %s) tại %.1fs", pick.id, at)
    info = ff.probe(ffp, video)
    workdir = cfg["work_dir"] / f"preview_{slugify(video.stem)}"
    workdir.mkdir(parents=True, exist_ok=True)
    write_text(workdir / "sub.ass", build_ass(lines, info["width"], info["height"], cfg))
    src = _link_or_copy(video, workdir / f"src{video.suffix.lower()}")
    out = cfg["work_dir"] / f"preview_{slugify(video.stem)}.png"
    # -ss đặt SAU -i để mốc thời gian của khung khớp với mốc trong file ASS
    rc, err = ff.run_ffmpeg(ffm, ["-i", str(src), "-ss", f"{at:.3f}", "-vf", "ass=sub.ass",
                                  "-frames:v", "1", str(out)], workdir, 0)
    if rc != 0:
        raise RuntimeError(f"FFmpeg lỗi: {err[-300:]}")
    if grid:
        _draw_grid(out)
    return out
