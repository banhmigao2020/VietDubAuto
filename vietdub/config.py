from __future__ import annotations
from pathlib import Path
import yaml

DEFAULTS = {
    "auto": {"export_script_xlsx": True, "require_script": False},
    "watch": {"retry_failed_after_seconds": 60},
    "asr": {"enabled": True, "engine": "funasr", "language": "zh", "device": "cpu", "hub": "hf",
            "whisper_model": "medium", "whisper_compute": "int8"},
    "ocr": {"enabled": True, "fps": 4, "region_x": [0.05, 0.95], "region_y": [0.70, 1.0],
            "center_tol": 0.28, "min_score": 0.6, "bright_threshold": 190, "min_bright_pixels": 60,
            "mask_scale": 2, "reuse_abs": 14, "merge_gap": 0.45, "min_duration": 0.3,
            "similarity": 0.7, "min_h_ratio": 0.02, "max_h_ratio": 0.14},
    "match": {"overlap_tol": 1.5},
    "translate": {
        "enabled": True,
        "provider": "groq",              # groq (cloud, nhanh, miễn phí có giới hạn) | ollama (cục bộ)
        "fallback_provider": "ollama",   # tự chuyển qua provider này nếu provider chính lỗi/không gọi được
        "groq_api_key": "",              # lấy miễn phí tại console.groq.com, dán vào đây
        "groq_model": "llama-3.1-8b-instant",
        "ollama_url": "http://localhost:11434", "model": "qwen3:8b",
        "temperature": 0.2, "num_ctx": 8192, "batch_size": 12, "context_lines": 4,
        "max_cps": 18, "auto_glossary": True, "glossary": {}, "shorten": True,
        "style_rules": [
            "Dịch thoát ý, ưu tiên cách nói dễ hiểu cho người xem Việt Nam.",
            "Hạn chế tối đa nghĩa ẩn dụ và điển tích: diễn đạt thẳng ý thật của câu.",
            "Giữ giọng hợp bối cảnh cổ trang và xưng hô đúng quan hệ người nói.",
            "Xưng hô triều đình (vua, phi tần, quan lại tự xưng...) PHẢI suy theo đúng triều đại của phim "
            "(vd: thời Tống hoàng đế = 'quan gia', thời Minh/Thanh hoàng đế = 'bệ hạ'), không mặc định một kiểu.",
        ],
    },
    "tts": {"engine": "vieneu", "voice_wav": "Giong mau/giong.wav", "max_speedup": 1.25,
            "target_rms_db": -21.0, "vieneu_precision": "fp32"},
    "dub": {"bed": "duck", "duck_db": -17.0, "voice_gain_db": 0.0, "pad": 0.15, "min_gap": 0.12,
            "separator_model": "UVR-MDX-NET-Inst_HQ_3.onnx"},
}


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(path: str | Path) -> dict:
    path = Path(path).resolve()
    with open(path, "r", encoding="utf-8") as f:
        user = yaml.safe_load(f) or {}
    cfg = _merge(DEFAULTS, user)
    root = path.parent
    cfg["_root"] = root
    cfg["_config_path"] = path   # để Watcher biết chạy tiến trình con "once" với đúng file config này
    p = cfg["paths"]
    cfg["input_dir"] = (root / p["input_dir"]).resolve()
    cfg["output_dir"] = (root / p["output_dir"]).resolve()
    cfg["work_dir"] = (root / p["work_dir"]).resolve()
    cfg["script_dir"] = cfg["input_dir"] / p.get("script_subdir", "kich_ban")
    cfg["voice_wav"] = (root / cfg["tts"]["voice_wav"]).resolve()
    for d in (cfg["input_dir"], cfg["output_dir"], cfg["work_dir"], cfg["script_dir"]):
        d.mkdir(parents=True, exist_ok=True)
    (cfg["input_dir"] / "_da_xu_ly").mkdir(exist_ok=True)
    return cfg
