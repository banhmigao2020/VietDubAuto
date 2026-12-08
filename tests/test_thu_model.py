"""Test công cụ thử chọn model Groq (phần 2.1). Dùng một "Groq giả" chạy tại chỗ — không cần key thật."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import GOC_REPO, LA_WINDOWS

KEY_THU = "gsk_KHOA_THU_KHONG_PHAI_KEY_THAT_123456"


class GroqGia:
    def __init__(self, models=("openai/gpt-oss-120b", "openai/gpt-oss-20b"), tra_429_lan_dau=True):
        self.models = list(models)
        self.tra_429 = tra_429_lan_dau
        self.da_429 = 0
        self.so_goi = 0
        self.loi_tham_so: list[str] = []
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _tra(self, ma, obj, them=None):
                b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(ma)
                self.send_header("Content-Type", "application/json")
                for k, v in (them or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def _dung_key(self):
                return self.headers.get("Authorization") == f"Bearer {KEY_THU}"

            def do_GET(self):
                if not self._dung_key():
                    return self._tra(401, {"error": {"message": "Invalid API Key"}})
                if self.path.endswith("/models"):
                    return self._tra(200, {"data": [{"id": m} for m in me.models]})
                self._tra(404, {})

            def do_POST(self):
                if not self._dung_key():
                    return self._tra(401, {"error": {"message": "Invalid API Key"}})
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
                model = body["model"]
                # bắt đúng các quy định tham số của Groq (docs/reasoning)
                if model.startswith("openai/gpt-oss") and "reasoning_format" in body:
                    me.loi_tham_so.append("gpt-oss + reasoning_format")
                    return self._tra(400, {"error": {"message": "reasoning_format is not supported"}})
                if body.get("reasoning_format") == "raw" and body.get("response_format"):
                    me.loi_tham_so.append("raw + json")
                    return self._tra(400, {"error": {"message": "raw not allowed with json"}})
                if model not in me.models:
                    return self._tra(404, {"error": {"message": "model not found"}})
                if me.tra_429 and me.da_429 == 0:
                    me.da_429 += 1
                    return self._tra(429, {"error": {"message": "rate limit"}}, {"retry-after": "1"})
                me.so_goi += 1
                he_thong = body["messages"][0]["content"]
                nguoi = body["messages"][1]["content"]
                if "lập HỒ SƠ PHIM" in he_thong:
                    noi_dung = {"the_loai": ["cung đình"], "thoi_dai": {"ten": "Tống", "bang_chung": "官家"},
                                "nhan_vat": [{"ten_trung": "苏小曼", "ten_han_viet": "Tô Tiểu Mạn",
                                              "gioi_tinh": "nữ", "than_phan": "tiểu thư", "tuoi_tuong_doi": "trẻ"}],
                                "xung_ho": [{"nguoi_noi": "Tô Tiểu Mạn", "nguoi_nghe": "quan gia",
                                             "tu_xung": "thần thiếp", "goi_doi_phuong": "quan gia",
                                             "bang_chung": "官家"}],
                                "dia_danh": [], "chuc_tuoc": [], "thuat_ngu": []}
                else:
                    ds = json.loads(nguoi.split("CẦN DỊCH:\n", 1)[1])
                    noi_dung = {"lines": [{"id": d["id"], "nguoi_noi": "A", "nguoi_nghe": "B",
                                           "vi": ("câu dịch rất dài cố tình vượt quá số tiếng cho phép nhé"
                                                  if int(d["id"]) % 10 == 0 else f"Câu dịch số {d['id']}")}
                                          for d in ds if model != "openai/gpt-oss-20b" or int(d["id"]) % 7]}
                self._tra(200, {"choices": [{"message": {"content": json.dumps(noi_dung, ensure_ascii=False)}}],
                                "usage": {"total_tokens": 1234}})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/openai/v1"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def dong(self):
        self.srv.shutdown()


def _tao_thu_muc(goc: Path, key: str = KEY_THU, so_cau: int = 120) -> Path:
    import yaml
    from vietdub.script_io import Line, save_xlsx
    goc.mkdir(parents=True, exist_ok=True)
    (goc / "config.yaml").write_text(yaml.safe_dump({
        "paths": {"input_dir": "Video gốc", "output_dir": "Video thành phẩm", "work_dir": "_work"},
        "translate": {"groq_api_key": key}}, allow_unicode=True), encoding="utf-8")
    ra = goc / "Video thành phẩm"
    ra.mkdir(exist_ok=True)
    lines = [Line(id=str(i), scene="", start=i * 3.0, end=i * 3.0 + 2.0, zh=f"官家，臣妾有事启奏第{i}句", vi="",
                  speak_start=i * 3.0 + 0.2, speak_end=i * 3.0 + 1.8) for i in range(1, so_cau + 1)]
    save_xlsx(lines, ra / "Phim thử.loi_thoai.xlsx", project="Phim thử")
    return goc


@pytest.fixture
def groq():
    g = GroqGia()
    yield g
    g.dong()


def _chay(goc: Path, url: str, *them) -> tuple[int, str]:
    env = dict(os.environ, PYTHONPATH=str(GOC_REPO), PYTHONIOENCODING="utf-8", VIETDUB_GROQ_URL=url)
    r = subprocess.run([sys.executable, "-m", "tools.thu_model", "--config", str(goc / "config.yaml"), *them],
                       cwd=str(goc), env=env, capture_output=True, timeout=180)
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


def test_T21a_so_sanh_hai_model_ra_file_excel(tmp_path, groq):
    goc = _tao_thu_muc(tmp_path / "Thư mục thử có dấu")
    ma, out = _chay(goc, groq.url)
    assert ma == 0, out
    assert KEY_THU not in out, "key bị in ra màn hình"
    assert "qwen/qwen3.8-27b" in out and "không còn" in out, "không báo model đã ngừng"
    assert "chạm giới hạn" in out, "không xử lý lỗi 429"
    assert groq.loi_tham_so == [], f"gửi sai tham số cho Groq: {groq.loi_tham_so}"
    import openpyxl
    wb = openpyxl.load_workbook(goc / "so_sanh_model.xlsx")
    ws = wb["SO_SANH"]
    tieu_de = [c.value for c in ws[1]]
    assert "gpt-oss-120b — BẢN DỊCH" in tieu_de and "gpt-oss-20b — BẢN DỊCH" in tieu_de, tieu_de
    assert ws.max_row == 51, f"phải có 50 câu, thấy {ws.max_row - 1}"
    ids = [int(ws.cell(row=r, column=2).value) for r in range(2, 52)]
    assert ids == list(range(ids[0], ids[0] + 50)) and 30 <= ids[0] <= 40, "không phải 50 câu liên tiếp giữa phim"
    cot_20b = tieu_de.index("gpt-oss-20b — BẢN DỊCH") + 1
    thieu = [r for r in range(2, 52) if "THIẾU" in str(ws.cell(row=r, column=cot_20b).value)]
    assert thieu and all(ws.cell(row=r, column=cot_20b).fill.fgColor.rgb.endswith("F4CCCC") for r in thieu)
    cot_so = tieu_de.index("gpt-oss-120b — SỐ TIẾNG") + 1
    vuot = [r for r in range(2, 52) if int(ws.cell(row=r, column=2).value) % 10 == 0]
    assert all(ws.cell(row=r, column=cot_so).fill.fgColor.rgb.endswith("FFF2CC") for r in vuot), "không tô vàng câu vượt"
    assert "HO_SO_gpt-oss-120b" in wb.sheetnames and "TONG_KET" in wb.sheetnames
    hs = wb["HO_SO_gpt-oss-120b"]
    assert any("Tô Tiểu Mạn" in str(c.value) for row in hs.iter_rows() for c in row)


def test_T21b_chua_co_key(tmp_path, groq):
    goc = _tao_thu_muc(tmp_path / "Thư mục thử", key="")
    ma, out = _chay(goc, groq.url)
    assert ma == 1 and "chưa có API key" in out, out


def test_T21c_key_sai(tmp_path, groq):
    goc = _tao_thu_muc(tmp_path / "Thư mục thử", key="gsk_SAI_SAI_SAI")
    ma, out = _chay(goc, groq.url)
    assert ma == 1 and "Key Groq sai" in out, out
    assert "gsk_SAI_SAI_SAI" not in out


def test_T21d_keo_tha_file_tu_thu_muc_khac(tmp_path, groq):
    cu = _tao_thu_muc(tmp_path / "Bản cũ v15")
    moi = _tao_thu_muc(tmp_path / "Bản thử nghiệm", so_cau=0)
    for f in (moi / "Video thành phẩm").glob("*.xlsx"):
        f.unlink()
    ma, out = _chay(moi, groq.url, str(cu / "Video thành phẩm" / "Phim thử.loi_thoai.xlsx"))
    assert ma == 0, out
    assert (moi / "so_sanh_model.xlsx").exists() and not (cu / "so_sanh_model.xlsx").exists(), \
        "phải ghi kết quả vào thư mục thử nghiệm, không đụng thư mục cũ"


@pytest.mark.skipif(not LA_WINDOWS, reason="Chạy file .bat chỉ có trên Windows")
def test_T21e_chay_that_file_bat(tmp_path, groq):
    import shutil
    goc = _tao_thu_muc(tmp_path / "Thư mục thử có dấu")
    shutil.copytree(GOC_REPO / "vietdub", goc / "vietdub", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(GOC_REPO / "tools", goc / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(GOC_REPO / "THU_MODEL.bat", goc / "THU_MODEL.bat")
    env = dict(os.environ, VIETDUB_GROQ_URL=groq.url)
    env.pop("PYTHONPATH", None)
    r = subprocess.run(["cmd", "/c", str(goc / "THU_MODEL.bat")], cwd=str(goc), env=env,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    assert (goc / "so_sanh_model.xlsx").exists(), out
    assert KEY_THU not in out
