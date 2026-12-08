"""Giai đoạn 4: tạo giọng Việt theo giọng mẫu của bạn (VieNeu-TTS, nhân bản từ 3-8 giây).
Mỗi câu ra một file wav trong _work/<job>/tts/, có lưu đệm theo (câu chữ, giọng, bộ máy)."""
from __future__ import annotations
import hashlib
import logging
import subprocess
from pathlib import Path
from typing import Callable

from .script_io import Line
from .util import make_progress_logger

log = logging.getLogger("vietdub.tts")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class TtsUnavailable(Exception):
    pass


class VieNeuEngine:
    name = "vieneu"

    def __init__(self, cfg: dict):
        voice = cfg["voice_wav"]
        if not voice.exists():
            raise TtsUnavailable(f"Chưa có giọng mẫu: đặt file 3-8 giây vào '{voice}'")
        try:
            from vieneu import Vieneu
        except ImportError as e:
            raise TtsUnavailable("Chưa cài VieNeu. Chạy: pip install vieneu "
                                 "--extra-index-url https://pnnbao97.github.io/llama-cpp-python-v0.3.16/cpu/") from e
        prec = cfg["tts"].get("vieneu_precision", "fp32")
        self.tts = Vieneu(precision=prec) if prec != "fp32" else Vieneu()
        self.voice = str(voice)
        self.voice_id = hashlib.sha1(voice.read_bytes()).hexdigest()[:10]   # đổi file giọng thì đệm tự làm mới
        self._saved = None
        try:                                    # lưu giọng một lần rồi gọi theo tên cho nhanh
            self.tts.add_voice("giong_cua_toi", self.voice)
            self._saved = "giong_cua_toi"
        except Exception as e:
            log.info("add_voice không dùng được (%s), nhân bản trực tiếp từ file mỗi câu", e)

    def synth(self, text: str, out_wav: Path):
        if self._saved:
            audio = self.tts.infer(text, voice=self._saved)
        else:
            audio = self.tts.infer(text, ref_audio=self.voice, denoise=True)
        self.tts.save(audio, str(out_wav))


class ToneEngine:
    """Chỉ để thử khung: tiếng bíp dài tỉ lệ số ký tự. Không phải giọng thật."""
    name = "test_tone"
    voice_id = "tone"

    def __init__(self, cfg: dict, ffmpeg: str):
        self.ffmpeg = ffmpeg

    def synth(self, text: str, out_wav: Path):
        dur = max(0.4, 0.065 * len(text))
        subprocess.run([self.ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i",
                        f"sine=frequency=300+{min(len(text), 400)}:duration={dur:.3f}:sample_rate=48000",
                        "-af", "volume=0.5", str(out_wav)], check=True, creationflags=_NO_WINDOW)


def make_engine(cfg: dict):
    eng = cfg["tts"]["engine"]
    if eng == "none":
        return None
    if eng == "test_tone":
        return ToneEngine(cfg, cfg["ffmpeg"]["ffmpeg"])
    if eng == "vieneu":
        return VieNeuEngine(cfg)
    raise TtsUnavailable(f"Bộ máy giọng '{eng}' chưa hỗ trợ (dùng vieneu | none | test_tone)")


def clip_duration(ffprobe: str, wav: Path) -> float:
    r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)],
                       capture_output=True, text=True, creationflags=_NO_WINDOW)
    return float(r.stdout.strip() or 0)


def synth_all(lines: list[Line], cfg: dict, workdir: Path,
              progress: Callable[[int], None] | None = None) -> dict[str, tuple[Path, float]]:
    """Trả {id câu: (file wav, thời lượng)}. Câu lỗi bị bỏ qua (im lặng) và ghi vào nhật ký."""
    engine = make_engine(cfg)
    if engine is None:
        return {}
    outdir = workdir / "tts"
    outdir.mkdir(exist_ok=True)
    todo = [l for l in lines if l.vi.strip() and not l.no_speech]
    clips: dict[str, tuple[Path, float]] = {}
    fails = 0
    log_p = make_progress_logger(log, "Lồng tiếng", "câu")
    for i, l in enumerate(todo):
        h = hashlib.sha1(f"{engine.name}|{engine.voice_id}|{l.vi.strip()}".encode("utf-8")).hexdigest()[:20]
        wav = outdir / f"{h}.wav"
        if not (wav.exists() and wav.stat().st_size > 500):
            ok = False
            for attempt in range(2):
                try:
                    engine.synth(l.vi.strip(), wav)
                    ok = wav.exists() and wav.stat().st_size > 500
                    if ok:
                        break
                except Exception as e:
                    log.warning("Câu %s tạo giọng lỗi (lần %d): %s", l.id, attempt + 1, e)
            if not ok:
                fails += 1
                wav.unlink(missing_ok=True)
                continue
        clips[l.id] = (wav, clip_duration(cfg["ffmpeg"]["ffprobe"], wav))
        if i % 5 == 0 or i == len(todo) - 1:
            if progress:
                progress(min(99, int(i / max(1, len(todo)) * 100)))
            log_p(i + 1, len(todo))
    if todo and fails / len(todo) > 0.2:
        raise RuntimeError(f"Tạo giọng lỗi {fails}/{len(todo)} câu, dừng để bạn kiểm tra VieNeu")
    return clips
