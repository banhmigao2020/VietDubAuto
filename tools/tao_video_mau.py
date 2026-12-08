"""Tạo video mẫu 10 giây có phụ đề Trung in cứng + tiếng Trung (máy đọc) cho KIEM_TRA.bat và test.

Chỉ dùng khi phát triển (cần font chữ Hán và espeak-ng); file kết quả `mau/video_mau_10s.mp4` đã có sẵn
trong kho, fen không cần chạy file này.

Chạy:  python tools/tao_video_mau.py [đường_dẫn_font.ttc]
       python tools/tao_video_mau.py --nen-dong [đường_dẫn_font.ttc]   (video nền chuyển động, không tiếng)
       python tools/tao_video_mau.py --tieu-de [đường_dẫn_font.ttc]    (dòng tiêu đề trên phụ đề, không tiếng)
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


# Video thứ hai: nền CHUYỂN ĐỘNG sáng phía sau phụ đề (giống phim AI) — để đo cách quét chữ có dùng lại được
# kết quả khi chữ không đổi hay không. Không có tiếng.
RA_NEN_DONG = GOC / "mau" / "video_mau_nen_dong.mp4"
CAU_NEN_DONG = [
    (0.5, 3.2, "他们要找的是鹤发童颜的道门高人"),
    (3.5, 5.8, "可师傅明明是个白面书生"),
    (6.0, 8.6, "这一见面假秘籍和假高人全得穿帮"),
    (9.5, 12.0, "三日之内长安粮价必降"),
    (12.3, 15.4, "我在石炭商行的全部股份拱手相让"),
    (15.8, 19.2, "舍掉一点小利换来一整条街的生意"),
]


def tao_nen_dong(font: ImageFont.FreeTypeFont) -> None:
    import math
    so_khung = int(20.0 * FPS)
    with tempfile.TemporaryDirectory() as t:
        tm = Path(t)
        for k in range(so_khung):
            tg = k / FPS
            im = Image.new("RGB", (W, H))
            d = ImageDraw.Draw(im)
            for y in range(0, H, 4):
                d.rectangle([0, y, W, y + 4], fill=(40 + y // 10, 60 + y // 14, 90 + y // 9))
            for i in range(5):                     # các đốm sáng trôi qua vùng phụ đề
                cx = (W * (0.15 + 0.2 * i) + 260 * math.sin(tg * 0.9 + i)) % W
                cy = H * 0.82 + 70 * math.sin(tg * 1.3 + 2 * i)
                r = 90 + 30 * math.sin(tg + i)
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(235, 225, 200))
            chu = next((c for a, b, c in CAU_NEN_DONG if a <= tg < b), None)
            if chu:
                rong = d.textlength(chu, font=font)
                d.text(((W - rong) / 2, 600), chu, font=font, fill=(255, 255, 255), stroke_width=3,
                       stroke_fill=(0, 0, 0))
            im.save(tm / f"k{k:05d}.png")
        _chay("ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(tm / "k%05d.png"), "-c:v", "libx264",
              "-preset", "slow", "-crf", "32", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(RA_NEN_DONG))
    RA_NEN_DONG.with_suffix(".json").write_text(json.dumps(
        [{"bat_dau": a, "ket_thuc": b, "tieng_trung": c} for a, b, c in CAU_NEN_DONG], ensure_ascii=False,
        indent=1), encoding="utf-8")
    print(RA_NEN_DONG, RA_NEN_DONG.stat().st_size, "byte")


# Video thứ ba: dòng TIÊU ĐỀ (chữ to, vàng) nằm ngay trên phụ đề, hiện cùng lúc với câu 1 (như phim của fen,
# 08/12) + một phụ đề dài xuống 2 dòng. Đúng: bỏ tiêu đề, gộp 2 dòng phụ đề thành 1 câu.
RA_TIEU_DE = GOC / "mau" / "video_mau_tieu_de.mp4"
TIEU_DE = (0.0, 3.0, "王总在东山准备做团购")
CAU_TIEU_DE = [
    (0.0, 3.0, ["那是也不看看是谁的儿子"]),
    (3.3, 5.5, ["爹您先别骄傲"]),
    (6.0, 9.5, ["今日能不能活着回来", "还不一定呢"]),
]


def tao_tieu_de(font: ImageFont.FreeTypeFont) -> None:
    to = font.font_variant(size=60)
    with tempfile.TemporaryDirectory() as t:
        tm = Path(t)
        moc = sorted({0.0, 10.0, TIEU_DE[0], TIEU_DE[1]} | {x for a, b, _ in CAU_TIEU_DE for x in (a, b)})
        ds = []
        for k in range(len(moc) - 1):
            t0, t1 = moc[k], moc[k + 1]
            im = _khung(font, None)
            d = ImageDraw.Draw(im)
            if TIEU_DE[0] <= t0 < TIEU_DE[1]:
                rong = d.textlength(TIEU_DE[2], font=to)
                d.text(((W - rong) / 2, 520), TIEU_DE[2], font=to, fill=(255, 220, 40), stroke_width=3,
                       stroke_fill=(90, 20, 0))
            for a, b, dong in CAU_TIEU_DE:
                if a <= t0 < b:
                    for j, chu in enumerate(dong):
                        y = 600 - 58 * (len(dong) - 1 - j)
                        rong = d.textlength(chu, font=font)
                        d.text(((W - rong) / 2, y), chu, font=font, fill=(255, 255, 255), stroke_width=3,
                               stroke_fill=(0, 0, 0))
            p = tm / f"k{k}.png"
            im.save(p)
            ds.append(f"file '{p}'\nduration {t1 - t0:.3f}")
        ds.append(f"file '{tm / f'k{len(moc) - 2}.png'}'")
        (tm / "hinh.txt").write_text("\n".join(ds), encoding="utf-8")
        _chay("ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(tm / "hinh.txt"), "-r", str(FPS),
              "-c:v", "libx264", "-preset", "slow", "-crf", "30", "-pix_fmt", "yuv420p", "-t", "10",
              "-movflags", "+faststart", str(RA_TIEU_DE))
    RA_TIEU_DE.with_suffix(".json").write_text(json.dumps(
        [{"bat_dau": a, "ket_thuc": b, "tieng_trung": "".join(c)} for a, b, c in CAU_TIEU_DE], ensure_ascii=False,
        indent=1), encoding="utf-8")
    print(RA_TIEU_DE, RA_TIEU_DE.stat().st_size, "byte")


def main() -> None:
    font_p = next((a for a in sys.argv[1:] if not a.startswith("--")),
                  "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if "--tieu-de" in sys.argv:
        tao_tieu_de(ImageFont.truetype(font_p, 46))
        return
    if "--nen-dong" in sys.argv:
        tao_nen_dong(ImageFont.truetype(font_p, 46))
        return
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
