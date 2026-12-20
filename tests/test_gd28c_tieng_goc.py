"""20/12 — fen: tiếng gốc chỉ nhỏ lúc có thuyết minh, hết câu lại to vọt lên, rất khó chịu. Fen duyệt: tiếng gốc nhỏ ĐỀU
cả video ở mức cố định (mặc định -18 dB, chỉnh ở Cài đặt), không hạ theo giọng thuyết minh nữa."""
from __future__ import annotations

import json
import shutil
import subprocess

import numpy as np
import pytest

from vietdub.core.luot2 import Luot2

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")
SR = 48000


def _tron(tmp_path, dub: dict) -> tuple[np.ndarray, np.ndarray, str]:
    video = tmp_path / "goc.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=4:sample_rate=48000",
                    "-ac", "2", str(video)], check=True)
    tm = tmp_path / "tam"
    tm.mkdir()
    (tm / "kiem_tra.json").write_text(json.dumps({"duration": 4.0, "has_audio": True}), encoding="utf-8")
    # một câu thoại 1,0–2,0 giây: trước đây tiếng gốc chỉ bị hạ trong đoạn này
    (tm / "cau.json").write_text(json.dumps([{"id": 1, "start": 1.0, "end": 2.0, "zh": "你好", "speak_start": 1.0,
                                              "speak_end": 2.0}], ensure_ascii=False), encoding="utf-8")
    (tm / "lich.json").write_text(json.dumps([{"id": 1, "bat_dau": 1.0, "dai": 1.0}]), encoding="utf-8")
    l2 = object.__new__(Luot2)
    l2.thu_muc, l2.video = tm, video
    l2.cfg = {"dub": dub, "ffmpeg": {"ffmpeg": shutil.which("ffmpeg")}}
    l2._tien_do = lambda *a, **k: None
    ghi_chu = l2.tron_am()
    ra = np.frombuffer((tm / "am_thanh_tron.pcm").read_bytes(), dtype="<i2").astype(np.float32).reshape(-1, 2) / 32767
    goc = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return ra, np.frombuffer(goc, dtype=np.float32).reshape(-1, 2), ghi_chu


def _rms(x, a, b):
    return float(np.sqrt(np.mean(x[int(a * SR):int(b * SR)] ** 2)))


def test_A01_tieng_goc_nho_deu_ca_video_mac_dinh_tru_18(tmp_path):
    ra, goc, ghi_chu = _tron(tmp_path, {})
    muc = 10 ** (-18 / 20)
    for a, b in ((0.2, 0.8), (1.2, 1.8), (2.5, 3.5)):          # trước, trong và sau câu thoại: như nhau
        assert _rms(ra, a, b) == pytest.approx(_rms(goc, a, b) * muc, rel=0.03), (a, b)
    assert "-18 dB cả video" in ghi_chu, ghi_chu


def test_A02_chinh_muc_trong_cai_dat(tmp_path):
    ra, goc, _ = _tron(tmp_path, {"goc_db": -12})
    assert _rms(ra, 2.5, 3.5) == pytest.approx(_rms(goc, 2.5, 3.5) * 10 ** (-12 / 20), rel=0.03)
