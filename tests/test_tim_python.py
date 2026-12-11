"""T01 (11/12) — chọn môi trường Python để chạy VietDub (TIM_PYTHON.bat, chỉ chạy trên Windows).

Lỗi fen gặp: trong D:\\VietDubAuto-main có .venv gần như trống (do THU_MODEL.bat cũ tự tạo) -> CHAY_VIETDUB.bat chọn
nhầm -> "No module named 'flask'". Nay chỉ chọn môi trường có đủ thư viện.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GOC = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.name != "nt", reason="file .bat chỉ chạy trên Windows")


def _venv(p: Path, du: bool) -> Path:
    """Tạo môi trường Python: du=True thấy được thư viện của máy (flask, rapidocr...), du=False trống trơn."""
    lenh = [sys.executable, "-m", "venv", "--without-pip"] + (["--system-site-packages"] if du else []) + [str(p)]
    subprocess.run(lenh, check=True)
    return p / "Scripts" / "python.exe"


def _tim(thu_muc: Path, venv_cu: Path) -> tuple[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("VIETDUB_PY", "PY")}
    env["VENV_CU"] = str(venv_cu)
    kq = subprocess.run(["cmd", "/v:on", "/c", 'call TIM_PYTHON.bat & echo PY=[!PY!]'], cwd=thu_muc, env=env,
                        capture_output=True, text=True, timeout=120)
    dong = [d for d in kq.stdout.splitlines() if d.startswith("PY=[")]
    assert dong, kq.stdout + kq.stderr
    py = dong[-1][4:-1]
    return ("" if py == "!PY!" else py), kq.stdout          # biến chưa đặt thì cmd in nguyên chữ !PY!


def test_T01_bo_qua_moi_truong_thieu_thu_vien(tmp_path):
    pytest.importorskip("flask")
    pytest.importorskip("rapidocr_onnxruntime")
    moi = tmp_path / "VietDubAuto-main"
    moi.mkdir()
    shutil.copy(GOC / "TIM_PYTHON.bat", moi / "TIM_PYTHON.bat")
    py_cu = _venv(tmp_path / "cu" / ".venv", du=True)
    # 1) .venv trống trong thư mục mới + môi trường cũ đầy đủ -> dùng môi trường cũ
    py_trong = _venv(moi / ".venv", du=False)
    py, out = _tim(moi, tmp_path / "cu" / ".venv")
    assert Path(py) == py_cu, out
    # 2) không còn môi trường nào đủ -> dùng tạm cái trống và cảnh báo
    py, out = _tim(moi, tmp_path / "khong_co")
    assert Path(py) == py_trong and "CANH BAO" in out, out
    # 3) .venv trong thư mục mới đầy đủ -> ưu tiên nó
    shutil.rmtree(moi / ".venv")
    py_moi = _venv(moi / ".venv", du=True)
    py, out = _tim(moi, tmp_path / "cu" / ".venv")
    assert Path(py) == py_moi, out
    # 4) không có gì -> PY rỗng
    shutil.rmtree(moi / ".venv")
    py, out = _tim(moi, tmp_path / "khong_co")
    assert py == "", out


def test_T02_cac_file_chay_dung_chung_tim_python():
    for ten in ("CHAY_VIETDUB.bat", "KIEM_TRA.bat", "THU_MODEL.bat"):
        s = (GOC / ten).read_text(encoding="ascii")
        assert 'call "%~dp0TIM_PYTHON.bat"' in s, ten
        assert "python -m venv" not in s, f"{ten} không được tự tạo môi trường mới"
    assert b"\r\n" in (GOC / "TIM_PYTHON.bat").read_bytes(), "file .bat phải xuống dòng kiểu Windows"
