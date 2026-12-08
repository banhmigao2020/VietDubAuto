"""Test công cụ thử chọn nguồn dịch (phần 2.1). Một "máy chủ giả" đóng vai Groq, Gemini và Ollama —
không cần key thật, không cần mạng, không cần tải mô hình."""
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

KEY_GROQ = "gsk_KHOA_THU_KHONG_PHAI_KEY_THAT_123456"
KEY_GEM = "AIza_KHOA_GEMINI_THU_KHONG_PHAI_THAT_789"
HUNYUAN = "MedAIBase/Tencent-HY-MT1.5:7b-q4_K_M"


class MayChuGia:
    def __init__(self, groq_models=("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"),
                 qwen_hong=False, ollama_models=(HUNYUAN,), ollama_mo=True, tra_429_lan_dau=True,
                 gemini_qua_tai=()):
        self.groq_models = list(groq_models)
        self.qwen_hong = qwen_hong
        self.ollama_models = list(ollama_models)
        self.ollama_mo = ollama_mo
        self.tra_429 = tra_429_lan_dau
        self.gemini_qua_tai = set(gemini_qua_tai)
        self.da_429 = 0
        self.yeu_cau: list[tuple[str, dict]] = []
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

            def _key(self, can):
                return self.headers.get("Authorization") == f"Bearer {can}"

            def do_GET(self):
                p = self.path
                if p.startswith("/openai/v1/models"):
                    if not self._key(KEY_GROQ):
                        return self._tra(401, {"error": {"message": "Invalid API Key"}})
                    return self._tra(200, {"data": [{"id": m} for m in me.groq_models]})
                if p.startswith("/v1beta/openai/models"):
                    if not self._key(KEY_GEM):
                        return self._tra(400, [{"error": {"message": "API key not valid"}}])
                    ds = ["models/gemini-3.8-flash", "models/gemini-3.9-flash-preview", "models/gemini-3.8-flash-lite",
                          "models/gemini-3.6-flash", "models/gemini-3.8-flash-image", "models/gemma-4-27b-it"]
                    return self._tra(200, {"data": [{"id": m} for m in ds]})
                if p.startswith("/api/tags"):
                    if not me.ollama_mo:
                        return self._tra(503, {})
                    return self._tra(200, {"models": [{"name": m, "model": m} for m in me.ollama_models]})
                self._tra(404, {})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
                p = self.path
                me.yeu_cau.append((p, body))
                if p.startswith("/api/chat"):
                    if not me.ollama_mo:
                        return self._tra(503, {})
                    return self._tra(200, {"message": {"role": "assistant", "content": "Bản dịch Hunyuan của câu"},
                                           "eval_count": 12, "prompt_eval_count": 80, "done": True})
                if p.startswith("/openai/v1/chat"):
                    if not self._key(KEY_GROQ):
                        return self._tra(401, {"error": {"message": "Invalid API Key"}})
                    model = body["model"]
                    if model.startswith("openai/gpt-oss") and "reasoning_format" in body:
                        return self._tra(400, {"error": {"message": "reasoning_format is not supported"}})
                    if body.get("reasoning_format") == "raw" and body.get("response_format"):
                        return self._tra(400, {"error": {"message": "raw not allowed with json"}})
                    if model not in me.groq_models:
                        return self._tra(404, {"error": {"message": "model not found"}})
                    if model.startswith("qwen/") and me.qwen_hong:
                        return self._tra(503, {"error": {"message": "Service Unavailable: model overloaded"}})
                    if me.tra_429 and me.da_429 == 0:
                        me.da_429 += 1
                        return self._tra(429, {"error": {"message": "rate limit"}}, {"retry-after": "1"})
                    return self._tra(200, me._tra_loi(body, "groq"))
                if p.startswith("/v1beta/openai/chat"):
                    if not self._key(KEY_GEM):
                        return self._tra(400, [{"error": {"message": "API key not valid"}}])
                    if "reasoning_format" in body or "include_reasoning" in body:
                        return self._tra(400, [{"error": {"message": "Unknown field"}}])
                    if body["model"] in me.gemini_qua_tai:
                        return self._tra(503, [{"error": {"message": "This model is currently experiencing high "
                                                                     "demand. Please try again later."}}])
                    return self._tra(200, me._tra_loi(body, "gemini"))
                self._tra(404, {})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        cong = self.srv.server_address[1]
        self.goc = f"http://127.0.0.1:{cong}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def _tra_loi(self, body, ben):
        he_thong, nguoi = body["messages"][0]["content"], body["messages"][1]["content"]
        if "lập HỒ SƠ PHIM" in he_thong:
            nv = [{"ten_trung": "苏小曼", "ten_han_viet": "Tô Tiểu Mạn", "gioi_tinh": "nữ", "than_phan": "phi tần",
                   "tuoi_tuong_doi": "trẻ"}]
            if ben == "gemini":
                nv.append({"ten_trung": "李都督", "ten_han_viet": "Lý đô đốc", "gioi_tinh": "nam",
                           "than_phan": "đô đốc", "tuoi_tuong_doi": ""})
            nd = {"the_loai": ["cung đình"], "thoi_dai": {"ten": "Minh", "bang_chung": "锦衣卫"}, "nhan_vat": nv,
                  "xung_ho": [], "dia_danh": [], "chuc_tuoc": [{"zh": "锦衣卫", "vi": "Cẩm Y Vệ"}], "thuat_ngu": []}
        else:
            ds = json.loads(nguoi.split("CẦN DỊCH:\n", 1)[1])
            nd = {"lines": [{"id": d["id"], "nguoi_noi": "Tô Tiểu Mạn", "nguoi_nghe": "Lý đô đốc",
                             "vi": ("câu dịch rất dài cố tình vượt quá số tiếng cho phép nhé"
                                    if int(d["id"]) % 10 == 0 else f"Câu dịch {ben} số {d['id']}")}
                            for d in ds if body["model"] != "openai/gpt-oss-120b" or int(d["id"]) % 7]}
        return {"choices": [{"message": {"content": json.dumps(nd, ensure_ascii=False)}}],
                "usage": {"total_tokens": 1234}}

    def cua(self, tien_to: str) -> list[dict]:
        return [b for p, b in self.yeu_cau if p.startswith(tien_to)]

    def dong(self):
        self.srv.shutdown()


def _tao_thu_muc(goc: Path, may: MayChuGia, key_groq: str = KEY_GROQ, key_gem: str = KEY_GEM,
                 so_cau: int = 120, key_gem_trong_bi_mat: bool = False) -> Path:
    import yaml
    from vietdub.script_io import Line, save_xlsx
    goc.mkdir(parents=True, exist_ok=True)
    tr = {"groq_api_key": key_groq, "ollama_url": may.goc}
    if key_gem and not key_gem_trong_bi_mat:
        tr["gemini_api_key"] = key_gem
    (goc / "config.yaml").write_text(yaml.safe_dump({
        "paths": {"input_dir": "Video gốc", "output_dir": "Video thành phẩm", "work_dir": "_work"},
        "translate": tr}, allow_unicode=True), encoding="utf-8")
    if key_gem and key_gem_trong_bi_mat:
        (goc / "bi_mat.yaml").write_text(f'gemini_api_key: "{key_gem}"\n', encoding="utf-8")
    ra = goc / "Video thành phẩm"
    ra.mkdir(exist_ok=True)
    lines = [Line(id=str(i), scene="", start=i * 3.0, end=i * 3.0 + 2.0, zh=f"官家，李都督有事启奏第{i}句", vi="",
                  speak_start=i * 3.0 + 0.2, speak_end=i * 3.0 + 1.8) for i in range(1, so_cau + 1)]
    save_xlsx(lines, ra / "重生永曆帝九十八集 開門迎軍.loi_thoai.xlsx", project="Phim thử")
    return goc


def _chay(goc: Path, may: MayChuGia, *them) -> tuple[int, str]:
    env = dict(os.environ, PYTHONPATH=str(GOC_REPO), PYTHONIOENCODING="utf-8", VIETDUB_THU_CHO_LOI="0.05",
               VIETDUB_THU_CHO_QUA_TAI="0.05,0.05,0.05",
               VIETDUB_GROQ_URL=may.goc + "/openai/v1", VIETDUB_GEMINI_URL=may.goc + "/v1beta/openai")
    r = subprocess.run([sys.executable, "-m", "tools.thu_model", "--config", str(goc / "config.yaml"), *them],
                       cwd=str(goc), env=env, capture_output=True, timeout=300)
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


def _doc(goc: Path):
    import openpyxl
    wb = openpyxl.load_workbook(goc / "so_sanh_model.xlsx")
    tk = {str(r[0]): r for r in wb["TONG_KET"].iter_rows(values_only=True) if r and r[0] in ("A", "B", "C", "D")}
    return wb, tk


@pytest.fixture
def may():
    m = MayChuGia()
    yield m
    m.dong()


def test_T21a_bon_nguon_ra_file_excel(tmp_path, may):
    goc = _tao_thu_muc(tmp_path / "Thư mục thử có dấu", may)
    ma, out = _chay(goc, may)
    assert ma == 0, out
    assert KEY_GROQ not in out and KEY_GEM not in out, "key bị in ra màn hình"
    assert "chạm giới hạn" in out, "không xử lý lỗi 429"
    wb, tk = _doc(goc)
    ws = wb["SO_SANH"]
    tieu_de = [c.value for c in ws[1]]
    for n in "ABCD":
        assert f"{n} — BẢN DỊCH" in tieu_de, tieu_de
    assert ws.max_row == 51
    ids = [int(ws.cell(row=r, column=2).value) for r in range(2, 52)]
    assert ids == list(range(ids[0], ids[0] + 50)) and 30 <= ids[0] <= 40
    for n in "ABCD":
        assert str(tk[n][7]).startswith("Chạy xong"), (n, tk[n])
    assert "gemini-3.8-flash" in str(tk["C"][1]), "phải chọn bản Flash chính thức mới nhất, bỏ bản preview/lite"
    cot_a = tieu_de.index("A — BẢN DỊCH") + 1
    thieu = [r for r in range(2, 52) if "THIẾU" in str(ws.cell(row=r, column=cot_a).value)]
    assert thieu and all(ws.cell(row=r, column=cot_a).fill.fgColor.rgb.endswith("F4CCCC") for r in thieu)
    cot_so_c = tieu_de.index("C — SỐ TIẾNG") + 1
    vuot = [r for r in range(2, 52) if int(ws.cell(row=r, column=2).value) % 10 == 0]
    assert all(ws.cell(row=r, column=cot_so_c).fill.fgColor.rgb.endswith("FFF2CC") for r in vuot)
    assert {"HO_SO_A", "HO_SO_B", "HO_SO_C"} <= set(wb.sheetnames) and "HO_SO_D" not in wb.sheetnames

    # (B) tên file phim được đưa vào lượt hồ sơ làm gợi ý bối cảnh
    ho_so = [b for b in may.cua("/openai/v1/chat") + may.cua("/v1beta/openai/chat")
             if "lập HỒ SƠ PHIM" in b["messages"][0]["content"]]
    assert ho_so and all("重生永曆帝九十八集" in b["messages"][1]["content"] for b in ho_so)
    # (C) mức suy luận "medium", đúng tham số cho từng loại model
    for b in may.cua("/openai/v1/chat"):
        assert b["reasoning_effort"] == "medium"
        if b["model"].startswith("openai/gpt-oss"):
            assert b["include_reasoning"] is False and "reasoning_format" not in b
        else:
            assert b["reasoning_format"] == "hidden"
    for b in may.cua("/v1beta/openai/chat"):
        assert b["reasoning_effort"] == "medium" and "reasoning_format" not in b and "include_reasoning" not in b
    # (D) Hunyuan: mẫu câu lệnh chính thức + tham số khuyến nghị + tên riêng lấy từ hồ sơ Gemini (ưu tiên C)
    hy = may.cua("/api/chat")
    assert len(hy) == 50
    for b in hy:
        assert b["model"] == HUNYUAN and b["stream"] is False
        assert b["options"] == {"temperature": 0.7, "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05}
        nd = b["messages"][0]["content"]
        assert "参考上面的信息，把下面的文本翻译成越南语" in nd and "李都督 翻译成 Lý đô đốc" in nd
    assert "Gemini" in str(tk["D"][7])


def test_T21b_khong_co_key_va_khong_mo_ollama(tmp_path):
    m = MayChuGia(ollama_mo=False)
    try:
        goc = _tao_thu_muc(tmp_path / "Thư mục thử", m, key_groq="", key_gem="")
        ma, out = _chay(goc, m)
        assert ma == 0, out
        _, tk = _doc(goc)
        assert "Không dùng được Groq" in str(tk["A"][7]) and "Không dùng được Groq" in str(tk["B"][7])
        assert "Chưa có key Gemini" in str(tk["C"][7]) and "aistudio.google.com" in str(tk["C"][7])
        assert "Ollama" in str(tk["D"][7])
        bm = (goc / "bi_mat.yaml").read_text(encoding="utf-8")
        assert 'gemini_api_key: ""' in bm and "KHÔNG gửi file này qua chat" in bm, "chưa tự tạo file mẫu bi_mat.yaml"
    finally:
        m.dong()


def test_T21c_key_sai_khong_in_key(tmp_path, may):
    goc = _tao_thu_muc(tmp_path / "Thư mục thử", may, key_groq="gsk_SAI_SAI_SAI", key_gem="AIza_SAI_SAI")
    ma, out = _chay(goc, may)
    assert ma == 0, out
    assert "gsk_SAI_SAI_SAI" not in out and "AIza_SAI_SAI" not in out
    _, tk = _doc(goc)
    assert "Không dùng được Groq" in str(tk["A"][7])
    assert "Key Gemini sai" in str(tk["C"][7]), tk["C"]
    assert str(tk["D"][7]).startswith("Chạy xong"), "nguồn D phải vẫn chạy khi các nguồn khác hỏng"


def test_T21d_keo_tha_file_tu_thu_muc_khac(tmp_path, may):
    cu = _tao_thu_muc(tmp_path / "Bản cũ v15", may)
    moi = _tao_thu_muc(tmp_path / "Bản thử nghiệm", may, so_cau=0)
    for f in (moi / "Video thành phẩm").glob("*.xlsx"):
        f.unlink()
    ma, out = _chay(moi, may, str(cu / "Video thành phẩm" / "重生永曆帝九十八集 開門迎軍.loi_thoai.xlsx"))
    assert ma == 0, out
    assert (moi / "so_sanh_model.xlsx").exists() and not (cu / "so_sanh_model.xlsx").exists()


def test_T21f_nguon_hong_mai_thi_ghi_ro_ly_do(tmp_path):
    """Đúng tình huống lần chạy thật đầu tiên: Qwen hỏng mà không biết vì sao."""
    m = MayChuGia(qwen_hong=True)
    try:
        goc = _tao_thu_muc(tmp_path / "Thư mục thử", m)
        ma, out = _chay(goc, m)
        assert ma == 0, out
        _, tk = _doc(goc)
        assert "503" in str(tk["B"][7]) and "overloaded" in str(tk["B"][7]), tk["B"]
        assert "503" in str(tk["B"][8]), "diễn biến khi chạy phải được giữ lại khi nguồn hỏng"
        assert "[B]" in out and "503" in out, "màn hình phải báo lý do ngay khi chạy"
        for n in "ACD":
            assert str(tk[n][7]).startswith("Chạy xong"), (n, tk[n])
    finally:
        m.dong()


def test_T21g_may_chua_tai_hunyuan(tmp_path):
    m = MayChuGia(ollama_models=("qwen3:8b",))
    try:
        goc = _tao_thu_muc(tmp_path / "Thư mục thử", m)
        ma, out = _chay(goc, m)
        assert ma == 0, out
        _, tk = _doc(goc)
        assert f"ollama pull {HUNYUAN}" in str(tk["D"][7]), tk["D"]
    finally:
        m.dong()


def test_T21h_key_gemini_trong_bi_mat(tmp_path, may):
    goc = _tao_thu_muc(tmp_path / "Thư mục thử", may, key_gem_trong_bi_mat=True)
    ma, out = _chay(goc, may)
    assert ma == 0, out
    _, tk = _doc(goc)
    assert str(tk["C"][7]).startswith("Chạy xong"), tk["C"]
    assert KEY_GEM not in out


def test_T21i_gemini_qua_tai_thi_tu_chuyen_model(tmp_path):
    """Đúng tình huống lần chạy thật thứ hai: gemini-3.8-flash báo 503 'high demand'."""
    m = MayChuGia(gemini_qua_tai=("gemini-3.8-flash",))
    try:
        goc = _tao_thu_muc(tmp_path / "Thư mục thử", m)
        ma, out = _chay(goc, m)
        assert ma == 0, out
        _, tk = _doc(goc)
        assert str(tk["C"][7]).startswith("Chạy xong"), tk["C"]
        assert "gemini-3.6-flash" in str(tk["C"][1]), "phải chuyển sang bản Flash chính thức kế tiếp, không phải preview"
        assert "gemini-3.8-flash → gemini-3.6-flash" in str(tk["C"][7])
        assert "CHUYỂN sang gemini-3.6-flash" in out and "lần 3/3" in out
        mo = [b["model"] for b in m.cua("/v1beta/openai/chat")]
        assert mo.count("gemini-3.8-flash") == 4, "phải chờ đủ 3 lần (tổng 4 lần gọi) rồi mới chuyển"
    finally:
        m.dong()


def test_T21j_moi_ban_gemini_deu_qua_tai(tmp_path):
    m = MayChuGia(gemini_qua_tai=("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.9-flash-preview",
                                  "gemini-3.8-flash-lite"))
    try:
        goc = _tao_thu_muc(tmp_path / "Thư mục thử", m)
        ma, out = _chay(goc, m)
        assert ma == 0, out
        _, tk = _doc(goc)
        assert "không còn model dự phòng" in str(tk["C"][7]) and "high demand" in str(tk["C"][7]), tk["C"]
        mo = [b["model"] for b in m.cua("/v1beta/openai/chat")]
        assert mo.index("gemini-3.6-flash") < mo.index("gemini-3.9-flash-preview") < mo.index("gemini-3.8-flash-lite")
        assert str(tk["D"][7]).startswith("Chạy xong"), "Hunyuan vẫn phải chạy khi Gemini hỏng hết"
    finally:
        m.dong()


@pytest.mark.skipif(not LA_WINDOWS, reason="Chạy file .bat chỉ có trên Windows")
def test_T21e_chay_that_file_bat(tmp_path, may):
    import shutil
    goc = _tao_thu_muc(tmp_path / "Thư mục thử có dấu", may)
    shutil.copytree(GOC_REPO / "vietdub", goc / "vietdub", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(GOC_REPO / "tools", goc / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(GOC_REPO / "THU_MODEL.bat", goc / "THU_MODEL.bat")
    env = dict(os.environ, VIETDUB_GROQ_URL=may.goc + "/openai/v1", VIETDUB_GEMINI_URL=may.goc + "/v1beta/openai",
               VIETDUB_THU_CHO_LOI="0.05", VIETDUB_THU_CHO_QUA_TAI="0.05,0.05,0.05")
    env.pop("PYTHONPATH", None)
    r = subprocess.run(["cmd", "/c", str(goc / "THU_MODEL.bat")], cwd=str(goc), env=env,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    assert (goc / "so_sanh_model.xlsx").exists(), out
    assert KEY_GROQ not in out and KEY_GEM not in out
