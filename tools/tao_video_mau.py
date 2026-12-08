"""Tạo video mẫu 10 giây có phụ đề Trung in cứng + tiếng Trung (máy đọc) cho KIEM_TRA.bat và test.

Chỉ dùng khi phát triển (cần font chữ Hán và espeak-ng); file kết quả `mau/video_mau_10s.mp4` đã có sẵn
trong kho, fen không cần chạy file này.

Chạy:  python tools/tao_video_mau.py [đường_dẫn_font.ttc]
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

GOC = Path(__file__).resolve().parents[1]
RA = GOC / "mau" / "video_mau_10s.mp4"
W, H, FPS, DAI = 1280, 720, 25, 10.0

# (bắt đầu chữ, kết thúc chữ, câu) — chữ hiện trùng lúc đọc
CAU = [
    (0.4, 2.6, "陛下，臣有要事禀报。"),
    (2.9, 4.7, "你们先退下吧。"),
    (5.0, 7.4, "此事关系重大，不可声张。"),
    (7.8, 9.6, "明日早朝再议。"),
]


def _chay(*lenh: str) -> None:
    subprocess.run(lenh, check=True, capture_output=True)


def _khung(font: ImageFont.FreeTypeFont, chu: str | None) -> Image.Image:
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):                      # nền chuyển màu cho giống cảnh phim
        d.line([(0, y), (W, y)], fill=(30 + y // 12, 40 + y // 16, 70 + y // 10))
    d.ellipse([760, 120, 1120, 480], fill=(120, 90, 60))
    d.text((32, 24), "VietDub", font=font.font_variant(size=30), fill=(220, 220, 220))   # "logo" góc trên
    if chu:
        rong = d.textlength(chu, font=font)
        d.text(((W - rong) / 2, 600), chu, font=font, fill=(255, 255, 255), stroke_width=3,
               stroke_fill=(0, 0, 0))
    return im


def main() -> None:
    font_p = sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
    font = ImageFont.truetype(font_p, 46)
    RA.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        tm = Path(t)
        # hình: danh sách khung theo thời lượng (concat demuxer)
        moc = [(0.0, None)]
        for a, b, c in CAU:
            moc += [(a, c), (b, None)]
        moc.append((DAI, None))
        ds = []
        for i in range(len(moc) - 1):
            (t0, c), (t1, _) = moc[i], moc[i + 1]
            p = tm / f"k{i}.png"
            _khung(font, c).save(p)
            ds.append(f"file '{p}'\nduration {t1 - t0:.3f}")
        ds.append(f"file '{tm / f'k{len(moc) - 2}.png'}'")
        (tm / "hinh.txt").write_text("\n".join(ds), encoding="utf-8")
        # tiếng: mỗi câu đọc bằng espeak-ng, bỏ khoảng lặng đầu, đặt đúng lúc chữ hiện
        vao, loc = [], []
        for i, (a, b, c) in enumerate(CAU):
            w = tm / f"c{i}.wav"
            _chay("espeak-ng", "-v", "cmn", "-s", "230", c, "-w", str(w))
            vao += ["-i", str(w)]
            loc.append(f"[{i}:a]silenceremove=start_periods=1:start_threshold=-45dB,"
                       f"atrim=0:{b - a:.2f},adelay={int(a * 1000)}|{int(a * 1000)}[a{i}]")
        loc.append("".join(f"[a{i}]" for i in range(len(CAU))) + f"amix=inputs={len(CAU)}:normalize=0,"
                   f"apad,atrim=0:{DAI},aresample=44100[am]")
        _chay("ffmpeg", "-y", "-v", "error", *vao, "-filter_complex", ";".join(loc), "-map", "[am]",
              "-ac", "1", str(tm / "am.wav"))
        _chay("ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(tm / "hinh.txt"),
              "-i", str(tm / "am.wav"), "-r", str(FPS), "-c:v", "libx264", "-preset", "slow", "-crf", "30",
              "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "48k", "-t", str(DAI), "-movflags", "+faststart",
              str(RA))
    (RA.with_suffix(".json")).write_text(json.dumps(
        [{"bat_dau": a, "ket_thuc": b, "tieng_trung": c} for a, b, c in CAU], ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(RA, RA.stat().st_size, "byte")


if __name__ == "__main__":
    main()
