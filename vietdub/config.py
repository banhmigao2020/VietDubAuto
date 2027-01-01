from __future__ import annotations
from pathlib import Path
import yaml

DEFAULTS = {
    "paths": {"input_dir": "Video gốc", "output_dir": "Video thành phẩm", "work_dir": "_work",
              "script_subdir": "kich_ban", "can_dich_dir": "1. Can dich", "da_dich_dir": "2. Da dich",
              "nhac_dir": "Nhạc nền"},
    "ffmpeg": {"ffmpeg": "ffmpeg", "ffprobe": "ffprobe", "video_encoder": "libx264", "crf": 20,
               "preset": "veryfast", "audio_bitrate": "192k"},
    # Lượt 1 (bản làm lại, GĐ2): quét chữ -> nghe tiếng -> xuất file cần dịch cho ChatGPT / Claude
    "luot_1": {"doan_quet_giay": 60,          # quét chữ lưu tiến độ sau mỗi đoạn phim dài chừng này
               "toc_do_giong_tam": 5.0,       # số tiếng/giây TẠM khi chưa hiệu chuẩn giọng (phần 2.3b)
               "toc_do_tieng_trung": 4.0,     # chưa có mốc nói: ước thời lượng nói = số chữ Hán / chừng này (chữ/giây)
               "he_so_so_tieng": 1.1,
               "so_cau_moi_phan": 150, "doan_nghe_giay": 600},       # file .txt chia phần để dán vào khung chat
    "auto": {"export_script_xlsx": True, "require_script": False},
    "watch": {"retry_failed_after_seconds": 60},
    "asr": {"enabled": True, "engine": "funasr", "language": "zh", "device": "cpu", "hub": "hf",
            "whisper_model": "medium", "whisper_compute": "int8"},
    "ocr": {"enabled": True, "fps": 4, "region_x": [0.05, 0.95], "region_y": [0.70, 1.0],
            "center_tol": 0.28, "min_score": 0.6, "bright_threshold": 190, "min_bright_pixels": 60,
            "mask_scale": 2, "reuse_abs": 14, "merge_gap": 0.45, "min_duration": 0.3,
            "similarity": 0.7, "min_h_ratio": 0.02, "max_h_ratio": 0.14,
            "dem_vien": 0.03,              # viền thêm quanh vùng cắt (tỉ lệ chiều cao khung), 0 = như bản cũ
            "gioi_han_tim_chu": 960,       # cạnh dài nhất của ảnh khi tìm chữ; 0 = như bản cũ (chậm ~8 lần)
            "doc_lai_tai_cho": True,       # chữ chưa đổi thì chỉ đọc lại tại chỗ cũ, không tìm chữ lại
            "bo_chu_ngoai_phu_de": True,   # bỏ dòng chữ khác cỡ / lệch giờ với phụ đề (tiêu đề...) — fen chốt "c"
            "chu_can_bo": [],              # chữ watermark / logo kênh (vd 黑熊影视): cắt khỏi câu, câu chỉ còn chữ đó thì bỏ
            "tu_tim_logo": True},          # tự tìm chữ logo (lặp lại ngoài dòng phụ đề qua nhiều phút phim)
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
    # Xếp lịch giọng (mục 9.3): khoảng cách tối thiểu trước câu sau, mượn trước tối đa, tăng tốc tối đa (Q1 = 1,35; 13/12 nâng lên 1,5),
    # giảm dần âm lượng khi phải cắt đuôi, câu tăng tốc từ mức này trở lên thì ghi vào báo cáo
    "xep_giong": {"khoang_cach": 0.15, "muon_truoc": 0.2, "tang_toc_toi_da": 1.5, "giam_dan": 0.15,
                  "canh_bao_tang_toc": 1.2, "khoang_cach_toi_thieu": 0.03,
                  "rut_gon_ai": True},       # câu vẫn bị cắt đuôi -> nhờ AI rút gọn (nếu đã cài AI dịch)
    "dub": {"bed": "duck", "duck_db": -17.0, "goc_db": -18.0, "voice_gain_db": 0.0, "pad": 0.15, "min_gap": 0.12,
            "separator_model": "UVR-MDX-NET-Inst_HQ_3.onnx"},
    # Nhạc nền chung cho mọi video: bài trong thư mục "Nhạc nền", âm lượng 0-100 (xem core/nhac_nen.py)
    "nhac_nen": {"bat": False, "file": "", "am_luong": 20},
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
    # Cài đặt chỉnh trên giao diện (GĐ3b) nằm ở file riêng, đè lên config.yaml — không ghi vào config.yaml (giữ
    # nguyên các dòng ghi chú của fen; cập nhật phần mềm không đụng tới file này).
    cd = path.parent / "cai_dat.yaml"
    if cd.exists():
        try:
            with open(cd, "r", encoding="utf-8") as f:
                cfg = _merge(cfg, yaml.safe_load(f) or {})
        except (OSError, yaml.YAMLError):
            pass
    root = path.parent
    cfg["_root"] = root
    cfg["_config_path"] = path   # để Watcher biết chạy tiến trình con "once" với đúng file config này
    p = cfg["paths"]
    cfg["input_dir"] = (root / p["input_dir"]).resolve()
    cfg["output_dir"] = (root / p["output_dir"]).resolve()
    cfg["work_dir"] = (root / p["work_dir"]).resolve()
    cfg["script_dir"] = cfg["input_dir"] / p.get("script_subdir", "kich_ban")
    cfg["can_dich_dir"] = (root / p.get("can_dich_dir", "1. Can dich")).resolve()
    cfg["da_dich_dir"] = (root / p.get("da_dich_dir", "2. Da dich")).resolve()
    cfg["nhac_dir"] = (root / p.get("nhac_dir", "Nhạc nền")).resolve()
    cfg["voice_wav"] = (root / cfg["tts"]["voice_wav"]).resolve()
    for d in (cfg["input_dir"], cfg["output_dir"], cfg["work_dir"], cfg["script_dir"], cfg["can_dich_dir"],
              cfg["da_dich_dir"], cfg["nhac_dir"]):
        d.mkdir(parents=True, exist_ok=True)
    (cfg["input_dir"] / "_da_xu_ly").mkdir(exist_ok=True)
    return cfg
