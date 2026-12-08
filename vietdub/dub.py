"""Giai đoạn 4: ghép từng câu giọng Việt lên đúng mốc NÓI, co giãn vừa phải, trộn với nhạc/tiếng nền."""
from __future__ import annotations
import logging
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .script_io import Line
from .util import make_progress_logger

log = logging.getLogger("vietdub.dub")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SR = 48000


@dataclass
class Placement:
    id: str
    t0: float
    dur: float          # sau khi co giãn
    speed: float
    overflow: float     # giây tràn sang câu sau (0 = ổn)


def _window(l: Line) -> tuple[float, float]:
    if l.speak_start is not None and l.speak_end is not None and l.speak_end > l.speak_start:
        return l.speak_start, l.speak_end
    return l.start, l.end


def plan(lines: list[Line], clips: dict[str, tuple[Path, float]], cfg: dict, total: float) -> list[Placement]:
    """Quyết định đặt từng câu ở đâu và co giãn bao nhiêu: mượn khoảng lặng trước, rồi mới tăng tốc, có trần."""
    dc, tc = cfg["dub"], cfg["tts"]
    spoken = sorted((l for l in lines if l.id in clips), key=lambda l: _window(l)[0])
    out: list[Placement] = []
    for i, l in enumerate(spoken):
        t0, t1 = _window(l)
        d = clips[l.id][1]
        nxt = _window(spoken[i + 1])[0] if i + 1 < len(spoken) else total
        avail = max(0.2, nxt - float(dc["min_gap"]) - t0)
        speed = 1.0
        if d > max(avail, t1 - t0):
            speed = min(d / avail, float(tc["max_speedup"]))
        dur = d / speed
        out.append(Placement(l.id, t0, dur, speed, max(0.0, t0 + dur - nxt + float(dc["min_gap"]))))
    return out


def _decode(ffmpeg: str, src: Path, speed: float) -> np.ndarray:
    af = (f"atempo={speed:.4f}," if abs(speed - 1) > 0.005 else "") + f"aresample={SR}"
    r = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", str(src), "-af", af, "-ac", "1",
                        "-f", "f32le", "-"], capture_output=True, creationflags=_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(f"Giải mã {src.name} lỗi: {r.stderr.decode('utf-8', 'replace')[-200:]}")
    return np.frombuffer(r.stdout, dtype=np.float32)


def _build_voice(ffmpeg: str, placements: list[Placement], clips, cfg: dict, total: float,
                 path: Path, progress) -> None:
    """Ghi rãnh giọng ra file đệm trên đĩa (memmap) để phim dài không ngốn RAM."""
    n = int((total + 2) * SR)
    voice = np.memmap(path, dtype=np.float32, mode="w+", shape=(n,))
    try:
        target = 10 ** (float(cfg["tts"]["target_rms_db"]) / 20)
        gain = 10 ** (float(cfg["dub"]["voice_gain_db"]) / 20)
        fade = int(0.01 * SR)
        log_p = make_progress_logger(log, "Trộn âm", "câu")
        for k, p in enumerate(placements):
            x = _decode(ffmpeg, clips[p.id][0], p.speed)
            if x.size == 0:
                continue
            rms = float(np.sqrt(np.mean(x.astype(np.float64) ** 2))) or 1e-6
            x = x * float(np.clip(target / rms, 0.3, 4.0)) * gain      # cân bằng độ to giữa các câu
            if x.size > 2 * fade:
                x[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
                x[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
            i0 = int(p.t0 * SR)
            i1 = min(n, i0 + x.size)
            voice[i0:i1] += x[:i1 - i0]
            if k % 10 == 0 or k == len(placements) - 1:
                if progress:
                    progress(min(99, int(k / max(1, len(placements)) * 100)))
                log_p(k + 1, len(placements))
        voice.flush()
    finally:
        # Luôn giải phóng memmap ngay cả khi lỗi giữa chừng — nếu không, lần thử lại sau sẽ
        # không ghi đè được file này (Windows báo "đang được tiến trình khác dùng").
        del voice


def _separate(ffmpeg: str, video: Path, workdir: Path, cfg: dict) -> Path | None:
    """Tùy chọn: tách nhạc/tiếng động nền, bỏ giọng Trung gốc bằng audio-separator (MDX)."""
    sep_dir = workdir / "sep"
    hit = list(sep_dir.glob("*nstrumental*.wav")) if sep_dir.exists() else []
    if hit:
        return hit[0]
    full = workdir / "orig_audio.wav"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "2", "-ar", "44100", str(full)],
                   check=True, creationflags=_NO_WINDOW)
    sep_dir.mkdir(exist_ok=True)
    r = subprocess.run(["audio-separator", str(full), "-m", cfg["dub"]["separator_model"],
                        "--output_dir", str(sep_dir), "--output_format", "WAV"],
                       capture_output=True, text=True, creationflags=_NO_WINDOW)
    hit = list(sep_dir.glob("*nstrumental*.wav"))
    if r.returncode != 0 or not hit:
        log.warning("Tách nhạc nền lỗi, quay về hạ âm lượng tiếng gốc. %s", (r.stderr or "")[-200:])
        return None
    return hit[0]


def mix(ffmpeg: str, video: Path, has_audio: bool, lines: list[Line], placements: list[Placement],
        clips, cfg: dict, total: float, workdir: Path, out_wav: Path, progress=None) -> None:
    dc = cfg["dub"]
    vpath = workdir / "voice.f32"
    _build_voice(ffmpeg, placements, clips, cfg, total, vpath, progress)
    n = int((total + 2) * SR)
    voice = np.memmap(vpath, dtype=np.float32, mode="r", shape=(n,))
    reader = None
    try:
        bed_mode = dc["bed"] if has_audio else "none"
        bed_src = video
        if bed_mode == "separate":
            s = _separate(ffmpeg, video, workdir, cfg)
            bed_src = s if s else video
            bed_mode = "separate" if s else "duck"

        # đường cong hạ tiếng gốc: chỉ hạ ở những đoạn có lời thoại gốc (mốc NÓI), mượt 0,1 giây
        under = 10 ** (float(dc["duck_db"]) / 20) if bed_mode == "duck" else (0.7 if bed_mode == "separate" else 0.0)
        pad = float(dc["pad"])
        wins = [(max(0.0, _window(l)[0] - pad), _window(l)[1] + pad) for l in lines if l.id in clips or l.zh.strip()]

        if bed_mode != "none":
            reader = subprocess.Popen([ffmpeg, "-v", "error", "-nostdin", "-i", str(bed_src), "-vn", "-ac", "2",
                                       "-ar", str(SR), "-f", "f32le", "-"], stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        block = SR * 30
        smooth = np.ones(int(0.1 * SR), dtype=np.float32) / int(0.1 * SR)
        with wave.open(str(out_wav), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            for b0 in range(0, n, block):
                b1 = min(n, b0 + block)
                m = b1 - b0
                v = np.asarray(voice[b0:b1])
                mixed = np.repeat(v[:, None], 2, axis=1)
                if reader is not None:
                    raw = reader.stdout.read(m * 2 * 4)
                    bed = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2) if raw else np.zeros((0, 2), np.float32)
                    if bed.shape[0] < m:
                        bed = np.vstack([bed, np.zeros((m - bed.shape[0], 2), np.float32)])
                    env = np.ones(m + 2 * smooth.size, dtype=np.float32)
                    for a, z in wins:
                        i0, i1 = int(a * SR) - b0, int(z * SR) - b0
                        if i1 > -smooth.size and i0 < m + smooth.size:
                            env[max(0, i0 + smooth.size):max(0, i1 + smooth.size)] = under
                    env = np.convolve(env, smooth, mode="same")[smooth.size:smooth.size + m]
                    mixed = mixed + bed * env[:, None]
                peak = float(np.max(np.abs(mixed))) if m else 0.0
                if peak > 0.97:                                        # chống méo khi cộng giọng + nhạc
                    mixed = np.tanh(mixed * 0.9) / np.tanh(0.9) * 0.97
                w.writeframes((np.clip(mixed, -1, 1) * 32767).astype("<i2").tobytes())
    finally:
        # Luôn dọn reader + giải phóng memmap dù có lỗi giữa chừng hay không — để lần thử lại
        # sau không bị Windows chặn ghi đè file voice.f32 (nguyên nhân lỗi WinError 32 gặp phải).
        if reader is not None:
            reader.stdout.close()
            reader.kill()
            reader.wait()
        del voice
    vpath.unlink(missing_ok=True)
