from __future__ import annotations
import csv
import hashlib
import json
import logging
import os
import shutil
from dataclasses import asdict
from pathlib import Path

from . import ffmpeg_tools as ff
from .script_io import Line, find_script, load_script, save_xlsx
from .state import JobState
from .subs import build_ass, build_srt, write_text
from .util import job_id_for

log = logging.getLogger("vietdub.pipeline")


class Waiting(Exception):
    """Chưa làm được lúc này nhưng không phải lỗi hỏng (chưa bật Ollama, chưa có giọng mẫu...). Quét lại sau."""


def _link_or_copy(src: Path, dst: Path) -> Path:
    """Bản ASCII-path của video trong thư mục làm việc (hardlink, không tốn ổ đĩa). Lỗi thì dùng đường dẫn gốc."""
    try:
        if dst.exists():
            dst.unlink()
        os.link(src, dst)
        return dst
    except Exception:
        return src


def script_sig(video: Path, cfg: dict) -> str:
    p = find_script(video, cfg["script_dir"])
    return hashlib.sha1(p.read_bytes()).hexdigest()[:12] if p else ""


# ---------- lưu/đọc bảng câu ----------
def _dump_lines(lines: list[Line], path: Path):
    path.write_text(json.dumps([asdict(l) for l in lines], ensure_ascii=False, indent=1), encoding="utf-8")


def _load_lines(path: Path) -> list[Line]:
    out = []
    for d in json.loads(path.read_text(encoding="utf-8")):
        d["bbox"] = tuple(d["bbox"]) if d.get("bbox") else None
        out.append(Line(**d))
    return out


# ---------- kiểm tra tự động ----------
def _qc(lines: list[Line], src_dur: float, out_dur: float | None, cfg: dict, report: Path,
        placements=None) -> list[str]:
    qc = cfg["qc"]
    warnings: list[str] = []
    pl = {p.id: p for p in (placements or [])}
    rows, prev_end = [], -1.0
    for ln in sorted(lines, key=lambda l: l.start):
        issues = []
        if not ln.no_speech and not ln.vi.strip():
            issues.append("thiếu lời Việt")
        dur = ln.end - ln.start
        if dur <= 0:
            issues.append("thời gian không hợp lệ")
        cps = len(ln.vi) / dur if dur > 0 else 0
        if cps > qc["max_reading_chars_per_second"]:
            issues.append(f"chữ quá dày ({cps:.0f} ký tự/giây)")
        if ln.start < prev_end - 0.05:
            issues.append("chồng thời gian câu trước")
        if src_dur and ln.end > src_dur + 0.5:
            issues.append("vượt độ dài video")
        p = pl.get(ln.id)
        if p and p.speed > 1.001 and p.overflow > 0.05:
            issues.append(f"giọng tăng tốc {p.speed:.2f}x vẫn tràn {p.overflow:.1f}s")
        elif p and p.speed > 1.15:
            issues.append(f"giọng tăng tốc {p.speed:.2f}x")
        prev_end = max(prev_end, ln.end)
        rows.append([ln.id, f"{ln.start:.2f}", f"{ln.end:.2f}", len(ln.vi), f"{cps:.1f}",
                     f"{p.speed:.2f}" if p else "", f"{p.overflow:.2f}" if p else "", "; ".join(issues)])
    n_bad = sum(1 for r in rows if r[7])
    if n_bad:
        warnings.append(f"{n_bad}/{len(rows)} câu có cảnh báo (xem báo cáo)")
    if out_dur is not None and abs(out_dur - src_dur) > qc["max_duration_diff_seconds"]:
        warnings.append(f"độ dài thành phẩm lệch {out_dur - src_dur:+.2f}s so với video gốc")
    with open(report, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["ID", "BAT_DAU", "KET_THUC", "SO_KY_TU_VIET", "KY_TU_MOI_GIAY", "TOC_DO_GIONG", "TRAN_GIAY", "CANH_BAO"])
        w.writerows(rows)
        for msg in warnings:
            w.writerow(["#", "", "", "", "", "", "", msg])
    return warnings


# ---------- giai đoạn 2: lấy lời Trung tự động ----------
def _auto_lines(video_src: Path, info: dict, cfg: dict, workdir: Path, state: JobState) -> list[Line]:
    from .asr import AsrSeg, extract_audio, transcribe
    from .merge import merge_sources
    from .ocr import OcrSeg, scan_hardsubs

    cached = workdir / "lines.json"
    if state.stage_done("merge") and cached.exists():
        return _load_lines(cached)

    asr_segs: list[AsrSeg] = []
    ap = workdir / "asr.json"
    if cfg["asr"]["enabled"]:
        if state.stage_done("asr") and ap.exists():
            asr_segs = [AsrSeg(**d) for d in json.loads(ap.read_text(encoding="utf-8"))]
        else:
            wav = extract_audio(cfg["ffmpeg"]["ffmpeg"], video_src, workdir / "audio16k.wav")
            state.mark("asr", "running")
            asr_segs = transcribe(wav, cfg)
            ap.write_text(json.dumps([s.__dict__ for s in asr_segs], ensure_ascii=False), encoding="utf-8")
            state.mark("asr", "done", n=len(asr_segs))
    ocr_segs: list[OcrSeg] = []
    op = workdir / "ocr.json"
    if cfg["ocr"]["enabled"]:
        if state.stage_done("ocr") and op.exists():
            ocr_segs = [OcrSeg(**{**d, "bbox": tuple(d["bbox"])}) for d in json.loads(op.read_text(encoding="utf-8"))]
        else:
            state.mark("ocr", "running", percent=0)
            ocr_segs = scan_hardsubs(video_src, info, cfg, lambda p: state.mark("ocr", "running", percent=p))
            op.write_text(json.dumps([s.__dict__ for s in ocr_segs], ensure_ascii=False), encoding="utf-8")
            state.mark("ocr", "done", n=len(ocr_segs))
    lines = merge_sources(ocr_segs, asr_segs, cfg)
    if not lines:
        raise RuntimeError("Không lấy được lời thoại nào (không có chữ trên hình và không nghe ra tiếng nói)")
    _dump_lines(lines, cached)
    state.mark("merge", "done", n=len(lines), ocr=len(ocr_segs), asr=len(asr_segs))
    return lines


def process(video: Path, cfg: dict) -> Path:
    """Chạy trọn một video: lấy lời -> dịch -> giọng Việt -> trộn âm -> phụ đề che -> ghép -> kiểm tra."""
    ffm, ffp = cfg["ffmpeg"]["ffmpeg"], cfg["ffmpeg"]["ffprobe"]
    jid = job_id_for(video)
    workdir = cfg["work_dir"] / jid
    workdir.mkdir(parents=True, exist_ok=True)
    state = JobState(workdir)

    script_path = find_script(video, cfg["script_dir"])
    if script_path is None and cfg["auto"]["require_script"]:
        raise Waiting(f"Chưa có bảng lời '{video.stem}.xlsx' (đang bật auto.require_script)")

    state.set_status("running")
    final_name = f"{video.stem}_VI.mp4"
    final_path = cfg["output_dir"] / final_name

    if not state.stage_done("probe"):
        state.mark("probe", "done", name=video.name, **ff.probe(ffp, video))
    info = state.info("probe")
    log.info("[%s] %dx%d, %.1fs", jid, info["width"], info["height"], info["duration"])
    src = _link_or_copy(video, workdir / f"src{video.suffix.lower()}")

    # --- lời thoại ---
    try:
        if script_path:
            lines = load_script(script_path)
            if not lines:
                raise RuntimeError("Bảng lời trống")
            state.mark("script", "done", file=script_path.name, n_lines=len(lines))
            log.info("[%s] dùng bảng lời có sẵn %s (%d câu)", jid, script_path.name, len(lines))
        else:
            log.info("[%s] không có bảng lời, tự nhận lời thoại", jid)
            lines = _auto_lines(src, info, cfg, workdir, state)
            log.info("[%s] %d câu (OCR %s, ASR %s)", jid, len(lines),
                     state.info("merge").get("ocr"), state.info("merge").get("asr"))

        # --- dịch ---
        if cfg["translate"]["enabled"] and any(l.zh.strip() and not l.vi.strip() and not l.no_speech for l in lines):
            from .translate import OllamaUnavailable, translate_lines, save_glossary_xlsx
            state.mark("translate", "running", percent=0)
            gfile = None
            for base in (video.parent, cfg["script_dir"]):
                for name in (f"{video.stem}.tu_dien.xlsx", f"{video.stem}.glossary.xlsx",
                            f"{video.stem}.glossary.json"):
                    if (base / name).exists():
                        gfile = base / name
                        break
                if gfile:
                    break
            # bối cảnh/triều đại riêng cho phim này (tùy chọn): đặt file văn bản thường
            # "<tên phim>.boi_canh.txt" cạnh video hoặc trong thư mục kịch bản, ví dụ nội dung:
            #   "Thời nhà Tống, xưng hô: hoàng đế = quan gia, phi tần tự xưng thần thiếp"
            era_context = ""
            for base in (video.parent, cfg["script_dir"]):
                bp = base / f"{video.stem}.boi_canh.txt"
                if bp.exists():
                    try:
                        era_context = bp.read_text(encoding="utf-8").strip()
                    except Exception:
                        pass
                    if era_context:
                        break
            try:
                stats = translate_lines(lines, cfg, workdir, gfile, era_context,
                                        lambda p: state.mark("translate", "running", percent=p))
            except OllamaUnavailable as e:
                raise Waiting(str(e)) from e
            glossary_used = stats.pop("glossary", None)
            state.mark("translate", "done", **stats)
            log.info("[%s] dịch xong: %s%s", jid, stats,
                     " (có bối cảnh riêng)" if era_context else "")
            if not script_path:
                _dump_lines(lines, workdir / "lines.json")
            if glossary_used:
                try:
                    save_glossary_xlsx(glossary_used, cfg["output_dir"] / f"{video.stem}.tu_dien.xlsx")
                except Exception as e:
                    log.warning("[%s] không xuất được file từ điển: %s", jid, e)

        if not script_path and cfg["auto"]["export_script_xlsx"]:
            save_xlsx(lines, cfg["output_dir"] / f"{video.stem}.loi_thoai.xlsx", project=video.stem)

        # --- giọng Việt + trộn âm ---
        placements = []
        dub = workdir / "dub.wav"
        dub.unlink(missing_ok=True)
        if cfg["tts"]["engine"] != "none":
            from . import dub as dubmod
            from .tts import TtsUnavailable, synth_all
            state.mark("tts", "running", percent=0)
            try:
                clips = synth_all(lines, cfg, workdir, lambda p: state.mark("tts", "running", percent=p))
            except TtsUnavailable as e:
                raise Waiting(str(e)) from e
            state.mark("tts", "done", n=len(clips))
            if clips:
                placements = dubmod.plan(lines, clips, cfg, info["duration"])
                state.mark("dub", "running", percent=0)
                dubmod.mix(ffm, src, info["has_audio"], lines, placements, clips, cfg, info["duration"],
                           workdir, dub, lambda p: state.mark("dub", "running", percent=p))
                state.mark("dub", "done", over=sum(1 for p in placements if p.overflow > 0.05))
    except Waiting as e:
        state.set_status("waiting", error=str(e))
        raise

    # --- phụ đề che đè + ghép ---
    ass_path = workdir / "sub.ass"
    write_text(ass_path, build_ass(lines, info["width"], info["height"], cfg))
    srt_path = cfg["output_dir"] / f"{video.stem}.vi.srt"
    write_text(srt_path, build_srt(lines, cfg))
    state.mark("subs", "done")

    part = cfg["output_dir"] / (final_name + ".part")
    wanted = cfg["ffmpeg"]["video_encoder"]
    candidates = ff.available_hw_encoders(ffm) if wanted == "auto" else ([wanted] if wanted != "libx264" else [])
    candidates = [c for c in candidates if c != "libx264"] + ["libx264"]
    last_err, ok = "", False
    for enc in candidates:
        args = ["-i", str(src)]
        if dub.exists():
            args += ["-i", str(dub), "-map", "0:v:0", "-map", "1:a:0"]
            audio = ["-c:a", "aac", "-b:a", cfg["ffmpeg"]["audio_bitrate"]]
        else:
            args += ["-map", "0:v:0"] + (["-map", "0:a:0"] if info["has_audio"] else [])
            audio = ["-c:a", "copy"] if info["has_audio"] else []
        args += ["-vf", "ass=sub.ass"] + ff.encoder_args(enc, cfg["ffmpeg"]["crf"], cfg["ffmpeg"]["preset"])
        args += ["-pix_fmt", "yuv420p"] + audio + ["-t", f"{info['duration']:.3f}",
                 "-movflags", "+faststart", "-f", "mp4", str(part)]
        log.info("[%s] ghép bằng %s ...", jid, enc)
        rc, err = ff.run_ffmpeg(ffm, args, workdir, info["duration"],
                                lambda pct: state.mark("mux", "running", percent=pct),
                                log_label="Ghép video")
        if rc == 0:
            ok = True
            break
        last_err = err
        log.warning("[%s] %s lỗi, thử bộ mã hóa khác.", jid, enc)
    if not ok:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"FFmpeg thất bại: {last_err.strip()[-400:]}")
    part.replace(final_path)
    state.mark("mux", "done", output=str(final_path))

    out_info = ff.probe(ffp, final_path)
    warnings = _qc(lines, info["duration"], out_info["duration"], cfg,
                   cfg["output_dir"] / f"{video.stem}.bao_cao.csv", placements)
    state.mark("qc", "done", warnings=warnings)
    for w in warnings:
        log.warning("[%s] CẢNH BÁO: %s", jid, w)

    sig = script_sig(video, cfg)
    if cfg["watch"].get("move_original_when_done", True):
        done_dir = cfg["input_dir"] / "_da_xu_ly"
        for f in (video, script_path):
            if f and f.exists():
                try:
                    shutil.move(str(f), str(done_dir / f.name))
                except Exception as e:
                    log.warning("Không chuyển được %s: %s", f.name, e)
    # chạy lại thành công sau khi từng lỗi -> dọn file ghi lỗi cũ (".loi.txt") kẻo còn sót,
    # gây hiểu lầm là vẫn đang lỗi
    old_err = cfg["input_dir"] / "_da_xu_ly" / f"{video.stem}.loi.txt"
    old_err.unlink(missing_ok=True)
    (workdir / f"src{video.suffix.lower()}").unlink(missing_ok=True)
    state.data["script_sig"] = sig
    state.set_status("done")
    return final_path
