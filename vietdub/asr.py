"""Giai đoạn 2: nhận dạng giọng nói tiếng Trung -> các câu kèm mốc NÓI.
Mặc định FunASR (paraformer-zh + VAD + dấu câu); lỗi thì tự chuyển sang faster-whisper."""
from __future__ import annotations
import gc
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("vietdub.asr")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_SPLIT = re.compile(r"[，。！？；,.!?;]")


@dataclass
class AsrSeg:
    start: float
    end: float
    text: str


def extract_audio(ffmpeg: str, video: Path, out_wav: Path, sr: int = 16000) -> Path:
    if out_wav.exists() and out_wav.stat().st_size > 1000:
        return out_wav
    r = subprocess.run([ffmpeg, "-y", "-v", "error", "-nostdin", "-i", str(video), "-vn", "-ac", "1",
                        "-ar", str(sr), str(out_wav)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(f"Tách âm thanh lỗi: {r.stderr[-300:]}")
    return out_wav


# Mô hình đã nạp, giữ lại để nghe nhiều đoạn liên tiếp không phải nạp lại (mỗi lần nạp mất vài giây tới vài chục giây)
_MO_HINH: dict = {}


def bo_mo_hinh() -> None:
    """Giải phóng các mô hình đã nạp (đổi cách nghe / nghe xong)."""
    _MO_HINH.clear()
    gc.collect()


def _funasr(wav: Path, cfg: dict, chan_doan: dict | None = None) -> list[AsrSeg]:
    """chan_doan (không bắt buộc): ghi lại FunASR trả về những gì — để biết vì sao ra 0 câu."""
    from funasr import AutoModel
    # hub="hf" tải mô hình từ Hugging Face thay vì ModelScope (thường nhanh hơn nhiều ở VN/ĐNA);
    # chỉ ảnh hưởng lần tải đầu tiên, có thể đổi lại "ms" trong config.yaml (asr.hub) nếu cần.
    khoa = ("funasr", cfg["asr"].get("hub", "hf"), cfg["asr"]["device"])
    model = _MO_HINH.get(khoa)
    if model is None:
        model = _MO_HINH[khoa] = AutoModel(model="paraformer-zh", vad_model="fsmn-vad", punc_model="ct-punc",
                                           device=cfg["asr"]["device"], hub=cfg["asr"].get("hub", "hf"),
                                           disable_update=True)
    res = model.generate(input=str(wav), batch_size_s=300, sentence_timestamp=True)
    if chan_doan is not None:
        chan_doan["hub"] = cfg["asr"].get("hub", "hf")
        try:
            kw = getattr(model, "kwargs", None) or {}
            chan_doan["mo_hinh"] = str(kw.get("model_path") or kw.get("model") or "")[-120:]
        except Exception:
            pass
        try:
            ds = list(res or [])
            chan_doan["so_muc"] = len(ds)
            chan_doan["cac_khoa"] = sorted({str(k) for it in ds if isinstance(it, dict) for k in it})
            chan_doan["so_chu"] = sum(len(str(it.get("text") or "")) for it in ds if isinstance(it, dict))
            chan_doan["so_cau_co_moc"] = sum(len(it.get("sentence_info") or []) for it in ds
                                             if isinstance(it, dict))
            chan_doan["so_moc_chu"] = sum(len(it.get("timestamp") or []) for it in ds if isinstance(it, dict))
            chan_doan["chu_dau"] = str((ds[0].get("text") if ds and isinstance(ds[0], dict) else "") or "")[:60]
        except Exception as e:
            chan_doan["loi_chan_doan"] = str(e)[:200]
    segs: list[AsrSeg] = []
    for item in res or []:
        info = item.get("sentence_info")
        if info:
            for s in info:
                text = (s.get("text") or "").strip()
                if text:
                    segs.append(AsrSeg(s["start"] / 1000.0, s["end"] / 1000.0, text))
            continue
        # dự phòng: tự tách theo dấu câu nếu số mốc khớp số chữ
        text, ts = item.get("text") or "", item.get("timestamp") or []
        chars = [c for c in text if not _SPLIT.match(c) and not c.isspace()]
        if ts and len(ts) == len(chars):
            buf, first, k = "", None, 0
            for c in text:
                if _SPLIT.match(c) or c.isspace():
                    if buf and c != " " and _SPLIT.match(c):
                        segs.append(AsrSeg(first / 1000.0, ts[k - 1][1] / 1000.0, buf))
                        buf, first = "", None
                    continue
                if first is None:
                    first = ts[k][0]
                buf += c
                k += 1
            if buf:
                segs.append(AsrSeg(first / 1000.0, ts[k - 1][1] / 1000.0, buf))
        elif text and ts:
            segs.append(AsrSeg(ts[0][0] / 1000.0, ts[-1][1] / 1000.0, text))
    del model
    gc.collect()
    return segs


def _whisper(wav: Path, cfg: dict, chan_doan: dict | None = None) -> list[AsrSeg]:
    from faster_whisper import WhisperModel
    a = cfg["asr"]
    khoa = ("whisper", a["whisper_model"], a["device"], a["whisper_compute"])
    model = _MO_HINH.get(khoa)
    if model is None:
        model = _MO_HINH[khoa] = WhisperModel(a["whisper_model"], device=a["device"], compute_type=a["whisper_compute"])
    it, info = model.transcribe(str(wav), language=a["language"], vad_filter=True, beam_size=5,
                                initial_prompt="以下是普通话的句子。")
    segs = [AsrSeg(float(s.start), float(s.end), s.text.strip()) for s in it if s.text.strip()]
    if chan_doan is not None:
        for k in ("duration", "duration_after_vad", "language", "language_probability"):
            v = getattr(info, k, None)
            if v is not None:
                chan_doan[k] = round(v, 2) if isinstance(v, float) else v
        chan_doan["mo_hinh"] = a["whisper_model"]
    return segs


def transcribe(wav: Path, cfg: dict) -> list[AsrSeg]:
    order = [cfg["asr"]["engine"]] + [e for e in ("funasr", "whisper") if e != cfg["asr"]["engine"]]
    last = None
    for eng in order:
        try:
            log.info("Nhận dạng giọng nói bằng %s ...", eng)
            try:
                segs = (_funasr if eng == "funasr" else _whisper)(wav, cfg)
            finally:
                bo_mo_hinh()
            if segs:
                return segs
            log.warning("%s không trả về câu nào", eng)
        except Exception as e:          # thiếu thư viện/mô hình, hết RAM...
            last = e
            log.warning("%s lỗi: %s", eng, e)
    if last:
        raise RuntimeError(f"Không nhận dạng được giọng nói: {last}")
    return []
