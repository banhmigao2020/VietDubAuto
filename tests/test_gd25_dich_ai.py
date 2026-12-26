"""Kiểm thử phần 2.5 — dịch bằng AI, chạy song song với dịch thủ công (AI giả, không cần key thật).

A01–A06: bộ máy dịch (vietdub/core/dich_ai.py) chạy trực tiếp.
A07–A11: ứng dụng chạy thật: AI tự dịch, nút Dịch bằng AI / Dừng AI, bản dịch của fen thắng AI, Cài đặt + key.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
import yaml

from ai_gia import AIGia

VI_AI = {1: "Bệ hạ, thần có chuyện gấp.", 2: "Các ngươi lui ra trước đi.", 3: "Việc này hệ trọng, không được để lộ.",
         4: "Sáng mai lên triều bàn tiếp."}
CAU = [{"id": 1, "start": 0.3, "end": 2.8, "zh": "陛下，臣有要事禀报。"},
       {"id": 2, "start": 3.0, "end": 4.8, "zh": "你们先退下吧。"},
       {"id": 3, "start": 5.0, "end": 7.6, "zh": "此事关系重大，不可声张。"},
       {"id": 4, "start": 7.8, "end": 9.8, "zh": "明日早朝再议。"}]
KEY = {"anthropic_api_key": "dung-anthropic-abcd1234", "openai_api_key": "dung-openai-efgh5678"}


@pytest.fixture
def ai():
    a = AIGia(VI_AI, cham_giay=1.0)
    yield a
    a.dong()


def _cfg(goc: Path, ai: AIGia, dich_ai: dict | None = None, key: dict | None = None):
    from vietdub.config import load_config
    goc.mkdir(parents=True, exist_ok=True)
    (goc / "config.yaml").write_text(yaml.safe_dump({"dich_ai": {"goc_rieng": ai.goc_rieng(), "cho_loi_giay": [0.1, 0.2],
                                                                 **(dich_ai or {})}}), encoding="utf-8")
    (goc / "bi_mat.yaml").write_text(yaml.safe_dump(KEY if key is None else key), encoding="utf-8")
    cfg = load_config(goc / "config.yaml")
    tm = cfg["work_dir"] / "phim_1"
    tm.mkdir(parents=True, exist_ok=True)
    (tm / "cau.json").write_text(json.dumps(CAU, ensure_ascii=False), encoding="utf-8")
    return cfg, tm


def _chay(cfg, tm):
    from vietdub.core.dich_ai import DichAI
    return DichAI(cfg, tm, "Tập 01 – Phim thử.mp4", "VD0001").chay()


def _doc_excel(p: Path) -> dict[int, str]:
    from vietdub.core.ban_dich import doc_file
    d = doc_file(p)
    assert "VD0001" in d.ma and not d.loi, (d.ma, d.loi)
    return {i: vi for i, vi, _ in d.dong}


def test_A01_dich_dung_ghi_file_tinh_tien_va_dich_tiep_khong_ton_tien(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai)
    kq = _chay(cfg, tm)
    assert kq["da_dich"] == 4 and not kq["thieu"] and kq["ai"] == ["Claude Haiku 5.5"], kq
    f = cfg["da_dich_dir"] / "Tập 01 – Phim thử [VD0001] - AI dich.xlsx"
    assert f.exists() and _doc_excel(f) == VI_AI
    assert [x["loai"] for x in ai.lan()] == ["ho_so", "dich"]
    assert all(x["kieu"] == "anthropic" and x["model"] == "claude-haiku-5-5" for x in ai.lan())
    # 3 lần gọi (hồ sơ, chốt người nói, dịch) x (1000 gửi + 400 nhận) theo giá Haiku 5.5 (0,10 / 0,50 USD mỗi triệu token)
    assert len(ai.lan("nguoi_noi")) == 1
    assert kq["token"] == {"claude_haiku": [3000, 1200]} and kq["chi_phi_usd"] == round(3000 / 1e6 * 0.1 + 1200 / 1e6 * 0.5, 4)
    nk = (tm / "dich_ai" / "nhat_ky.txt").read_text(encoding="utf-8") + (tm / "nhat_ky.txt").read_text(encoding="utf-8")
    assert "abcd1234" not in nk and "Xong dịch bằng AI: 4/4 câu" in nk
    # chạy lại (vd bấm Dừng rồi Dịch bằng AI lại): dùng hồ sơ + lô đã lưu, không gọi AI lần nào nữa
    f.unlink()
    kq2 = _chay(cfg, tm)
    assert len(ai.lan()) == 2 and kq2["da_dich"] == 4 and f.exists()


def test_A02_thieu_cau_gui_lai_va_cau_qua_dai_duoc_sua(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "claude_sonnet"},
                   {"anthropic_api_key": "thieu-anthropic-abcd1234"})
    kq = _chay(cfg, tm)
    dich = [x["ids"] for x in ai.lan("dich")]
    assert dich == [[1, 2, 3, 4], [4]], "chỉ gửi lại đúng câu bị thiếu"
    assert kq["da_dich"] == 4 and kq["da_sua"] == 0
    # câu quá dài -> AI tầng 2 sửa
    cfg2, tm2 = _cfg(tmp_path / "goc2", ai, {"tang_2": "claude_sonnet"}, {"anthropic_api_key": "dai-anthropic-abcd1234"})
    kq2 = _chay(cfg2, tm2)
    sua = ai.lan("sua", "dai-anthropic-abcd1234")
    assert [x["ids"] for x in sua] == [[3]] and sua[0]["model"] == "claude-sonnet-5-5"
    assert kq2["da_sua"] == 1 and _doc_excel(cfg2["da_dich_dir"] / "Tập 01 – Phim thử [VD0001] - AI dich.xlsx")[3] == VI_AI[3]
    assert set(kq2["token"]) == {"claude_haiku", "claude_sonnet"}


def test_A03_ai_chinh_loi_chuyen_sang_du_phong(tmp_path, ai):
    from vietdub.core.dich_ai import LoiAI
    for key_chinh in ("sai-anthropic-abcd1234", "het-anthropic-abcd1234"):
        cfg, tm = _cfg(tmp_path / key_chinh, ai, {"du_phong": "gpt_luna"},
                       {"anthropic_api_key": key_chinh, "openai_api_key": "dung-openai-efgh5678"})
        kq = _chay(cfg, tm)
        assert kq["da_dich"] == 4 and kq["ai"] == ["ChatGPT GPT-6 Luna"], kq
        luna = ai.lan(key="dung-openai-efgh5678")
        assert luna and all(x["kieu"] == "openai" and x["model"] == "gpt-6-luna" for x in luna)
        nk = (tm / "dich_ai" / "nhat_ky.txt").read_text(encoding="utf-8")
        assert "chuyển sang AI dự phòng ChatGPT GPT-6 Luna" in nk and "abcd1234" not in nk
    # không có dự phòng: báo lỗi rõ ràng, không lộ key
    cfg, tm = _cfg(tmp_path / "khong_du_phong", ai, {}, {"anthropic_api_key": "sai-anthropic-abcd1234"})
    with pytest.raises(LoiAI) as e:
        _chay(cfg, tm)
    assert e.value.loai == "key" and "sai" in e.value.thong_bao and "abcd1234" not in e.value.thong_bao


def test_A04_cau_fen_da_dich_ai_khong_dich_lai(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai)
    (tm / "ban_dich_nhan.json").write_text(json.dumps({"cau": {"1": {"vi": "Câu fen tự dịch.", "file": "fen.xlsx"},
                                                               "2": {"vi": "Bản AI cũ", "file": "x - AI dich.xlsx"}},
                                                       "file": {}}, ensure_ascii=False), encoding="utf-8")
    kq = _chay(cfg, tm)
    assert [x["ids"] for x in ai.lan("dich")] == [[2, 3, 4]] and kq["so_cau"] == 3
    assert set(_doc_excel(cfg["da_dich_dir"] / "Tập 01 – Phim thử [VD0001] - AI dich.xlsx")) == {2, 3, 4}


def test_A05_may_chu_loi_tam_thoi_va_ai_tu_choi(tmp_path, ai):
    cfg, tm = _cfg(tmp_path / "goc", ai, {}, {"anthropic_api_key": "loi500-anthropic-abcd1234"})
    kq = _chay(cfg, tm)
    assert kq["da_dich"] == 4 and [x["loai"] for x in ai.lan()][:2] == ["ho_so", "ho_so"]
    # từ chối lô có câu 2: chia đôi dần, chỉ câu 2 bị để trống
    cfg2, tm2 = _cfg(tmp_path / "goc2", ai, {"tang_2": "khong"}, {"openai_api_key": "tuchoi-openai-abcd1234"})
    kq2 = _chay(cfg2, tm2)
    assert kq2["thieu"] == [2] and kq2["da_dich"] == 3 and kq2["ai"] == ["ChatGPT GPT-6 Luna"]
    assert set(_doc_excel(cfg2["da_dich_dir"] / "Tập 01 – Phim thử [VD0001] - AI dich.xlsx")) == {1, 3, 4}


def test_A06_chon_ai_key_va_thu_ket_noi(tmp_path, ai):
    from vietdub.core import dich_ai as da
    cfg, _ = _cfg(tmp_path / "goc", ai, {}, {})
    assert da.chon_ai(cfg)["loi"].startswith("Chưa có key AI nào")
    da.ghi_key(cfg, "openai", "  dung-openai-efgh5678 ")
    bm = (tmp_path / "goc" / "bi_mat.yaml").read_text(encoding="utf-8")
    assert "openai_api_key: dung-openai-efgh5678" in bm and "KHÔNG gửi file này qua chat" in bm
    c = da.chon_ai(cfg)
    assert (c["tang_1"], c["tang_2"], c["du_phong"], c["loi"]) == ("gpt_luna", "gpt_luna", None, "")
    assert da.che_key("dung-openai-efgh5678") == "••••5678"
    t = da.thu_ket_noi(cfg, "gpt_luna")
    assert t["ok"] and t["tra_loi"].startswith("Bệ hạ"), t
    da.ghi_key(cfg, "openai", "sai-openai-xxxx9999")
    t = da.thu_ket_noi(cfg, "gpt_luna")
    assert not t["ok"] and "sai" in t["loi"] and "xxxx9999" not in t["loi"]
    da.ghi_key(cfg, "openai", "")
    assert "openai_api_key" not in (tmp_path / "goc" / "bi_mat.yaml").read_text(encoding="utf-8")
    cfg["dich_ai"]["tang_1"] = "claude_haiku"
    da.ghi_key(cfg, "openai", "dung-openai-efgh5678")
    assert "Claude Haiku 5.5" in da.chon_ai(cfg)["loi"], "AI đã chọn mà chưa có key thì phải báo, không tự đổi AI khác"


# ======================= ứng dụng chạy thật =======================
can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


def _mo_app(tao_mt, ai: AIGia, dich_ai: dict | None = None, key: dict | None = None, ten="Tập 01 – Phim thử.mp4",
            cho_tt: str | None = "cho_ban_dich"):
    from test_gd2_dich_ngoai import THAT
    from test_gd2_luot1 import _tha_that
    # 2.7: các test 2.5 không chờ duyệt bảng nhân vật (luồng duyệt bảng: test_gd27_bang_nhan_vat.py)
    mt = tao_mt({**THAT, "dich_ai": {"goc_rieng": ai.goc_rieng(), "cho_loi_giay": [0.1, 0.2],
                                     "duyet_bang_truoc": False, **(dich_ai or {})}})
    (mt.goc / "bi_mat.yaml").write_text(yaml.safe_dump(KEY if key is None else key), encoding="utf-8")
    mt.mo()
    _tha_that(mt, ten)
    v = mt.cho_tt(ten, cho_tt, 180) if cho_tt else None
    return mt, ten, v


def _post(mt, duong, body):
    from test_gd3a_sua_ban_dich import _post as p
    return p(mt, duong, body)


@can_ffmpeg
def test_A07_ai_tu_dich_roi_tu_long_tieng(tao_mt, ai):
    mt, ten, _ = _mo_app(tao_mt, ai, {"che_do": "tu_dong"}, cho_tt=None)
    v = mt.cho_tt(ten, "xong", 240)
    assert "AI: Claude Haiku 5.5" in v["ghi_chu"] or v["ghi_chu"] == "", v
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert all(x in srt for x in VI_AI.values())
    dung = mt.goc / "2. Da dich" / "_da_dung"
    assert any(" - AI dich" in f.name for f in dung.iterdir()), "file của AI phải được cất vào _da_dung như file của fen"
    assert [x["loai"] for x in ai.lan()] == ["ho_so", "dich"]


@can_ffmpeg
def test_A08_mac_dinh_thu_cong_bam_nut_dich_bang_ai(tao_mt, ai):
    mt, ten, v = _mo_app(tao_mt, ai, key={})
    time.sleep(2)
    assert mt.tt(ten) == "cho_ban_dich" and not ai.lan(), "mặc định thủ công: không được tự gửi AI"
    assert "dich_ai" in [n["ma"] for n in v["nut"]]
    ma, kq = mt.bam(ten, "dich_ai", "cho_ban_dich")
    assert ma == 409 and "Chưa có key AI nào" in kq["loi"]
    (mt.goc / "bi_mat.yaml").write_text(yaml.safe_dump(KEY), encoding="utf-8")
    ma, kq = mt.bam(ten, "dich_ai", "cho_ban_dich")
    assert ma == 200, kq
    mt.cho_tt(ten, "xong", 240)
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert VI_AI[2] in srt


@can_ffmpeg
def test_A09_ban_dich_cua_fen_thang_ai(tao_mt, ai):
    from test_gd2_dich_ngoai import VI, _excel_dich
    mt, ten, v = _mo_app(tao_mt, ai, {"so_cau_moi_lo": 1}, key={"anthropic_api_key": "cham-anthropic-abcd1234"})
    assert mt.bam(ten, "dich_ai", "cho_ban_dich")[0] == 200
    mt.cho(lambda: ai.lan("dich"), 30, "AI chưa bắt đầu dịch")
    assert mt.tt(ten) == "dang_dich_ai"
    _excel_dich(mt, v, "ban fen dich.xlsx")                  # fen thả bản dịch đủ câu trong lúc AI đang dịch
    mt.cho_tt(ten, "xong", 240)
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert all(VI[i] in srt for i in VI) and not any(VI_AI[i] in srt for i in VI_AI)
    n = len(ai.lan("dich"))
    time.sleep(3)
    assert len(ai.lan("dich")) <= n + 1, "AI phải dừng khi đã nhận bản dịch của fen"
    assert not any(" - AI dich" in f.name for f in (mt.goc / "2. Da dich").glob("*.xlsx"))


@can_ffmpeg
def test_A10_dung_ai_roi_dich_tiep_khong_dich_lai_lo_cu(tao_mt, ai):
    mt, ten, v = _mo_app(tao_mt, ai, {"so_cau_moi_lo": 2}, key={"anthropic_api_key": "cham-anthropic-abcd1234"})
    assert mt.bam(ten, "dich_ai", "cho_ban_dich")[0] == 200
    tm = mt.thu_muc_cua(ten)
    mt.cho(lambda: (tm / "dich_ai" / "lo_000.json").exists(), 30, "chưa xong lô đầu")
    ma, kq = mt.bam(ten, "dung_ai", "dang_dich_ai")
    assert ma == 200, kq
    v = mt.cho_tt(ten, "cho_ban_dich", 10)
    assert "Đã dừng AI" in v["ghi_chu"]
    time.sleep(2.5)
    truoc = [x["ids"] for x in ai.lan("dich")]
    assert mt.tt(ten) == "cho_ban_dich" and not list((mt.goc / "2. Da dich").glob("*AI dich*"))
    assert mt.bam(ten, "dich_ai", "cho_ban_dich")[0] == 200
    mt.cho_tt(ten, "xong", 240)
    sau = [x["ids"] for x in ai.lan("dich")][len(truoc):]
    # mỗi lô chỉ dịch (trả tiền) đúng 1 lần: lô xong trước khi dừng được giữ, dịch tiếp chỉ gửi lô còn lại.
    # 25/12 (đợt 2): lô chia theo chỗ im lặng lâu nhất nên không cố định là [1, 2], [3, 4] -> so theo lô đầu đã lưu
    lo_dau = json.loads((tm / "dich_ai" / "lo_000.json").read_text(encoding="utf-8"))["ids"]
    tat_ca = [i for lo in truoc + sau for i in lo]
    assert lo_dau in truoc and lo_dau not in sau and sorted(tat_ca) == [1, 2, 3, 4], (truoc, sau)
    assert len(ai.lan("ho_so")) == 1, "hồ sơ phim đã lập thì không lập lại"


def test_A11_cai_dat_dich_ai_va_key_tren_giao_dien(mt):
    from test_gd3a_sua_ban_dich import _get
    mt.mo()
    d = json.loads(_get(mt, "/api/dich_ai")[1])
    assert d["che_do"] == "thu_cong" and d["loi"].startswith("Chưa có key AI nào")
    assert [a["ma"] for a in d["ai"]][:4] == ["claude_haiku", "claude_sonnet", "gpt_luna", "deepseek_flash"]
    ma, kq = _post(mt, "/api/dich_ai/key", {"nha": "deepseek", "key": "sk-thu-nghiem-12345678"})
    assert ma == 200 and kq["key"] == "••••5678"
    assert _post(mt, "/api/dich_ai/key", {"nha": "khong_co", "key": "sk-12345678"})[0] == 400
    assert _post(mt, "/api/dich_ai/key", {"nha": "openai", "key": "ngan"})[0] == 400
    d = json.loads(_get(mt, "/api/dich_ai")[1])
    assert "12345678" not in json.dumps(d) and next(n for n in d["nha"] if n["ma"] == "deepseek")["key"] == "••••5678"
    assert d["dang_dung"]["tang_1"] == "DeepSeek Flash"
    ma, kq = _post(mt, "/api/dich_ai/cai_dat", {"che_do": "tu_dong", "tang_1": "deepseek_flash", "tang_2": "khong",
                                                 "du_phong": ""})
    assert ma == 200 and kq["ok"] and not kq["canh_bao"], kq
    assert _post(mt, "/api/dich_ai/cai_dat", {"tang_1": "khong_co"})[0] == 400
    cd = yaml.safe_load((mt.goc / "cai_dat.yaml").read_text(encoding="utf-8"))
    assert cd["dich_ai"] == {"che_do": "tu_dong", "tang_1": "deepseek_flash", "tang_2": "khong", "du_phong": ""}
    assert "sk-thu" not in (mt.goc / "cai_dat.yaml").read_text(encoding="utf-8")
    assert "sk-thu-nghiem-12345678" in (mt.goc / "bi_mat.yaml").read_text(encoding="utf-8")
    trang = _get(mt, "/cai_dat")[1].decode("utf-8")
    assert "Dịch bằng AI" in trang and "Thử kết nối" in trang and "sk-thu" not in trang


@can_ffmpeg
def test_A12_tat_ngang_khi_ai_dang_dich_mo_lai_dich_tiep(tao_mt, ai):
    mt, ten, v = _mo_app(tao_mt, ai, {"so_cau_moi_lo": 1}, key={"anthropic_api_key": "cham-anthropic-abcd1234"})
    assert mt.bam(ten, "dich_ai", "cho_ban_dich")[0] == 200
    tm = mt.thu_muc_cua(ten)
    mt.cho(lambda: (tm / "dich_ai" / "lo_000.json").exists(), 30, "chưa xong lô đầu")
    mt.dong()                                                   # tắt ngang chương trình
    mt.mo()
    mt.cho_tt(ten, "xong", 240)
    lan = [x["ids"] for x in ai.lan("dich")]
    assert lan.count([1]) == 1 and len(ai.lan("ho_so")) == 1, lan


def test_A13_trang_la_khong_doi_duoc_key(mt):
    import urllib.error
    import urllib.request
    mt.mo()
    req = urllib.request.Request(mt._url("/api/dich_ai/key"), method="POST", headers={"Content-Type": "text/plain"},
                                 data=json.dumps({"nha": "openai", "key": "sk-ke-xau-12345678"}).encode("utf-8"))
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 400 and not (mt.goc / "bi_mat.yaml").exists()


def test_A14_tat_ngang_luc_sua_cau_loi_mo_lai_sua_tiep(tmp_path, ai, monkeypatch):
    """Fen hỏi 10/12 (VD0002 đang 'sửa câu lỗi 241–260/4630'): trước đây tắt ngang lúc sửa thì mở lại sửa lại từ
    câu 1, trả tiền lại. Nay lưu sau mỗi nhóm 20 câu: mở lại chỉ gửi các nhóm chưa sửa."""
    import vietdub.core.dich_ai as da
    cau = [{"id": i, "start": 2.0 * i, "end": 2.0 * i + 1.8, "zh": "此事关系重大，不可声张。"} for i in range(1, 46)]
    cfg, tm = _cfg(tmp_path / "goc", ai, {"tang_2": "claude_sonnet", "so_cau_moi_lo": 60},
                   {"anthropic_api_key": "daihet-anthropic-abcd1234"})
    (tm / "cau.json").write_text(json.dumps(cau, ensure_ascii=False), encoding="utf-8")
    goi_that = da.MayAI.goi
    dem = {"sua": 0}

    def goi_roi_tat(self, he_thong, nguoi, json_mode=True, **kw):    # sửa xong nhóm thứ 2 thì "tắt ngang"
        kq = goi_that(self, he_thong, nguoi, json_mode, **kw)
        if "CẦN SỬA:" in nguoi:
            dem["sua"] += 1
            if dem["sua"] == 2:
                raise KeyboardInterrupt("tắt ngang")
        return kq
    monkeypatch.setattr(da.MayAI, "goi", goi_roi_tat)
    with pytest.raises(KeyboardInterrupt):
        _chay(cfg, tm)
    tam = json.loads((tm / "dich_ai" / "sua_tam.json").read_text(encoding="utf-8"))
    assert tam["xong_den"] == 20 and len(tam["da_sua"]) == 20 and len(tam["loi"]) == 45
    monkeypatch.setattr(da.MayAI, "goi", goi_that)
    kq = _chay(cfg, tm)                                         # mở lại
    sua = [x["ids"] for x in ai.lan("sua")]
    assert sua == [list(range(1, 21)), list(range(21, 41)), list(range(21, 41)), list(range(41, 46))], sua
    assert len(ai.lan("dich")) == 1, "các lô dịch không gửi lại"
    assert kq["da_sua"] == 45 and kq["da_dich"] == 45
    assert not (tm / "dich_ai" / "sua_tam.json").exists() and (tm / "dich_ai" / "sua.json").exists()
    vi = _doc_excel(cfg["da_dich_dir"] / "Tập 01 – Phim thử [VD0001] - AI dich.xlsx")
    assert all(vi[i] == VI_AI.get(i, f"Câu số {i} đã dịch xong") for i in range(1, 46)), vi
