"""Dịch bằng AI (GĐ2 phần 2.5) — chạy SONG SONG với cách dịch thủ công, không thay nó.

Quy trình cho một video (sau lượt 1, khi đang "Chờ bản dịch"):
  0. Bỏ qua các câu fen đã tự dịch (file của fen / sửa trên giao diện luôn thắng AI).
  1. Hồ sơ phim: AI đọc một phần lời thoại, xác định thể loại, thời đại, nhân vật, xưng hô (lưu dich_ai/ho_so.json).
  2. Dịch theo lô (mặc định 60 câu), kèm hồ sơ + 5 câu trước làm ngữ cảnh. Thiếu câu thì gửi lại riêng câu thiếu.
     Lưu từng lô (dich_ai/lo_NNN.json): tắt ngang / bấm Dừng rồi dịch lại thì không tốn tiền dịch lại lô đã xong.
  3. Sửa câu lỗi (tầng 2): câu quá số tiếng tối đa, còn chữ Hán, chưa dịch được -> gửi riêng cho AI tầng 2.
  4. Ghi '<tên> [VDxxxx] - AI dich.xlsx' vào '2. Da dich'. Từ đây bộ nhận bản dịch xử lý y như file fen tự lưu.

AI tầng 1 lỗi hẳn (key sai, hết tiền / hết lượt, không còn model) -> tự chuyển sang AI dự phòng cho phần còn lại.

KEY: chỉ nằm trong bi_mat.yaml cạnh config.yaml trên máy fen, đọc lại ở MỖI lần gọi (đổi key trên giao diện có tác
dụng ngay), chỉ gửi tới đúng nhà cung cấp, không bao giờ ghi vào nhật ký / thông báo lỗi.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

import yaml

from .bang_cau import chuan_hoa_loi_doc, dem_so_tieng, so_tieng_toi_da, toc_do_giong
from .fileops import ghi_nguyen_tu, thu_lai

# ---------------- nhà cung cấp & các AI có sẵn ----------------
NHA = {
    "anthropic": {"ten": "Anthropic (Claude)", "kieu": "anthropic", "goc": "https://api.anthropic.com/v1",
                  "khoa": "anthropic_api_key", "lay_key": "https://console.anthropic.com"},
    "openai": {"ten": "OpenAI (ChatGPT)", "kieu": "openai", "goc": "https://api.openai.com/v1",
               "khoa": "openai_api_key", "lay_key": "https://platform.openai.com/api-keys"},
    "deepseek": {"ten": "DeepSeek", "kieu": "openai", "goc": "https://api.deepseek.com",
                 "khoa": "deepseek_api_key", "lay_key": "https://platform.deepseek.com"},
    "gemini": {"ten": "Google Gemini", "kieu": "openai",
               "goc": "https://generativelanguage.googleapis.com/v1beta/openai",
               "khoa": "gemini_api_key", "lay_key": "https://aistudio.google.com/apikey"},
    "groq": {"ten": "Groq", "kieu": "openai", "goc": "https://api.groq.com/openai/v1",
             "khoa": "groq_api_key", "lay_key": "https://console.groq.com/keys"},
}
# gia = [USD / 1 triệu token gửi, USD / 1 triệu token nhận] — giá niêm yết tra ngày 09/12/2026, chỉ để ƯỚC chi phí.
# them = tham số thêm (máy chủ không nhận thì tự gửi lại không kèm).
MAU_AI = {
    "claude_haiku": {"ten": "Claude Haiku 5.5", "nha": "anthropic", "model": "claude-haiku-5-5", "gia": [0.10, 0.50]},
    "claude_sonnet": {"ten": "Claude Sonnet 5.5", "nha": "anthropic", "model": "claude-sonnet-5-5", "gia": [2.0, 10.0]},
    "gpt_luna": {"ten": "ChatGPT GPT-6 Luna", "nha": "openai", "model": "gpt-6-luna", "gia": [0.10, 0.50],
                 "them": {"reasoning_effort": "low"}},
    "deepseek_flash": {"ten": "DeepSeek Flash", "nha": "deepseek", "model": "deepseek-flash", "gia": [0.30, 1.20]},
    "gemini_flash_lite": {"ten": "Gemini 3.1 Flash-Lite", "nha": "gemini", "model": "gemini-3.1-flash-lite",
                          "gia": [0.25, 1.50], "them": {"reasoning_effort": "low"}},
    "gemini_flash": {"ten": "Gemini 3.5 Flash", "nha": "gemini", "model": "gemini-3.5-flash", "gia": [1.50, 9.00],
                     "them": {"reasoning_effort": "low"}},
}
MAC_DINH = {
    "che_do": "thu_cong",       # thu_cong = như trước (fen tự dịch) · tu_dong = video mới tự gửi AI dịch
    "tang_1": "",               # mã AI dịch chính; "" = AI đầu tiên đã có key theo thứ tự UU_TIEN
    "tang_2": "",               # AI sửa câu lỗi; "" = cùng AI tầng 1 · "khong" = không sửa
    "du_phong": "",             # AI thay thế khi tầng 1 lỗi hẳn; "" = không có
    "so_cau_moi_lo": 60,
    "so_viec_cung_luc": 2,      # số video được AI dịch cùng lúc (không chiếm lượt xử lý video)
    "cho_loi_giay": [5, 15, 30, 60],   # lỗi mạng / máy chủ AI quá tải: chờ rồi thử lại
    "cac_ai": {},               # đè model / giá / tham số của từng AI: {gpt_luna: {model: "...", gia: [..]}}
    "goc_rieng": {},            # đè địa chỉ máy chủ theo nhà cung cấp (chỉ dùng để kiểm thử)
}
UU_TIEN = ["claude_haiku", "gpt_luna", "deepseek_flash", "gemini_flash_lite", "gemini_flash", "claude_sonnet"]
TEN_FILE_AI = " - AI dich"
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")

MAU_BI_MAT = """# KEY BÍ MẬT CỦA VIETDUB — KHÔNG gửi file này qua chat, KHÔNG đưa lên GitHub, KHÔNG chia sẻ cho ai.
# Nhập key trên trang Cài đặt của VietDub (mục "Dịch bằng AI") là được, không cần sửa tay file này.
"""

PROMPT_HO_SO = """Bạn là trưởng nhóm biên dịch phim Trung Quốc sang tiếng Việt để lồng tiếng.
Đọc lời thoại tiếng Trung bên dưới (một phần của phim) và lập HỒ SƠ PHIM. Chưa dịch câu nào.
1. boi_canh: "hiện đại" | "cổ trang" | "dân quốc" | "xuyên không" | "khác".
2. the_loai: chọn từ [cung đình, gia đấu, quyền thần, giang hồ, tiên hiệp, trùng sinh, ngôn tình, gia đình, hình sự, hài, khác]; được chọn nhiều.
3. thoi_dai: triều đại/thời kỳ + BẰNG CHỨNG là từ ngữ trong lời thoại hoặc tên phim (vd 官家 → Tống). Không đủ bằng chứng thì ghi "không rõ", không được đoán.
4. nhan_vat: [{ten_trung, ten_han_viet, gioi_tinh, than_phan}]. ten_han_viet BẮT BUỘC là âm Hán-Việt viết hoa từng chữ
   (vd 陈长命 → Trần Trường Mệnh, 李都督 → Lý đô đốc). TUYỆT ĐỐI không dùng phiên âm pinyin.
5. xung_ho: [{nguoi_noi, nguoi_nghe, tu_xung, goi_doi_phuong}] — viết bằng tiếng Việt, theo quy tắc xưng hô bên dưới.
6. thuat_ngu: [{zh, vi}] — địa danh, chức tước, môn phái... dùng cách gọi Hán-Việt quen thuộc (vd 锦衣卫 → Cẩm Y Vệ).
QUY TẮC XƯNG HÔ: phim cổ trang giữ Hán-Việt cho tước vị, chức quan và xưng hô cung đình / quan trường đúng triều đại
(hoàng đế: trẫm; phi tần: bổn cung, thần thiếp; thời Tống gọi vua là quan gia, thời Minh/Thanh là bệ hạ); lời nói thường
ngày Việt hóa cho dễ hiểu (ta, ngươi, huynh, muội, cha, mẹ...). Phim hiện đại dùng xưng hô hiện đại (tôi, anh, em...).
Chỉ trả về một đối tượng JSON với đúng các khóa trên, không thêm chữ nào khác."""

PROMPT_DICH = """Bạn là biên dịch viên lồng tiếng phim Trung Quốc cho khán giả Việt Nam.
HỒ SƠ PHIM (bắt buộc tuân theo): {ho_so}
QUY TẮC:
1. Dịch thoát ý, nói tự nhiên khi đọc thành tiếng; hạn chế tối đa ẩn dụ, điển tích — nói thẳng ý thật của câu.
2. Giọng văn và xưng hô theo BỐI CẢNH trong hồ sơ:
   - Cổ trang: giữ Hán-Việt cho tước vị, chức quan, xưng hô cung đình / quan trường, đúng triều đại (hoàng đế: trẫm;
     phi tần: bổn cung, thần thiếp; thời Tống gọi vua là quan gia). Lời nói thường ngày Việt hóa cho dễ hiểu
     (ta, ngươi, huynh, muội...). Không dùng từ hiện đại (thành phố, anh ấy, tôi, ok...).
   - Hiện đại: xưng hô hiện đại tự nhiên (tôi, anh, em, cậu, mình...), không dùng từ cổ.
   - Xuyên không / trùng sinh: theo ghi chú trong hồ sơ.
3. Xác định người nói và người nghe từ ngữ cảnh, dùng đúng bảng xung_ho; cặp chưa có thì suy theo thân phận, giữ nhất quán.
4. Tên người, địa danh, chức tước: viết ĐÚNG như hồ sơ, bằng âm Hán-Việt, không dùng pinyin.
5. Mỗi câu KHÔNG vượt so_tieng_toi_da (số chữ cách nhau bởi dấu cách); thiếu chỗ thì bỏ từ đệm, giữ ý chính.
6. Từ lặp (好好好, 走走走): dịch một lần, trừ khi lặp có nghĩa.
7. Viết cho máy đọc: số viết bằng chữ (5万 → năm vạn), không ngoặc, không chú thích, không viết tắt, không emoji,
   không ghi tên người nói.
8. Lời Trung do máy nhận dạng nên CÓ THỂ SAI chữ: suy theo ngữ cảnh mà dịch đúng ý.
9. Không sót chữ Hán. Đủ mọi id, không gộp hay tách câu.
10. Câu KHÔNG phải lời thoại (chữ watermark / logo kênh, quảng cáo chèn giữa phim, chữ máy đọc nhầm): vi ghi đúng
    "[BỎ]" — máy sẽ không lồng tiếng câu đó. Câu lẫn chữ watermark thì bỏ phần watermark, chỉ dịch lời thoại.
Chỉ trả về JSON: {{"lines":[{{"id":0,"nguoi_noi":"","nguoi_nghe":"","vi":""}}]}}"""

PROMPT_SUA = """Bạn là biên tập viên lồng tiếng phim Trung Quốc sang tiếng Việt.
HỒ SƠ PHIM: {ho_so}
Các câu trong mục CẦN SỬA bị lỗi (ghi ở trường loi): quá số tiếng tối đa, còn chữ Hán, hoặc chưa có bản dịch.
Viết lại từng câu: giữ ý chính, dịch thoát ý, xưng hô đúng hồ sơ, KHÔNG vượt so_tieng_toi_da (số chữ cách nhau bởi
dấu cách), không chữ Hán, số viết bằng chữ, không ngoặc / chú thích. Mục NGỮ CẢNH chỉ để tham khảo, không sửa.
Chỉ trả về JSON: {{"lines":[{{"id":0,"vi":""}}]}}"""


class LoiAI(Exception):
    """loai: key | het_luot | model | mang | tu_choi | khac | dung"""

    def __init__(self, thong_bao: str, loai: str = "khac"):
        super().__init__(thong_bao)
        self.thong_bao, self.loai = thong_bao, loai


# ---------------- cấu hình, key ----------------
def cau_hinh(cfg: dict) -> dict:
    return {**MAC_DINH, **(cfg.get("dich_ai") or {})}


def f_bi_mat(cfg: dict) -> Path:
    return Path(cfg["_root"]) / "bi_mat.yaml"


def doc_bi_mat(cfg: dict) -> dict:
    try:
        d = yaml.safe_load(f_bi_mat(cfg).read_text(encoding="utf-8")) or {}
        return d if isinstance(d, dict) else {}
    except (OSError, yaml.YAMLError):
        return {}


def lay_key(cfg: dict, nha: str) -> str:
    return str(doc_bi_mat(cfg).get(NHA[nha]["khoa"]) or "").strip()


def che_key(key: str) -> str:
    key = (key or "").strip()
    return ("••••" + key[-4:]) if len(key) >= 8 else ("••••" if key else "")


def ghi_key(cfg: dict, nha: str, key: str) -> None:
    """Ghi / xóa (key rỗng) key của một nhà cung cấp vào bi_mat.yaml; giữ nguyên các key khác."""
    if nha not in NHA:
        raise ValueError(f"Không có nhà cung cấp '{nha}'")
    key = re.sub(r"\s+", "", key or "")
    d = doc_bi_mat(cfg)
    if key:
        d[NHA[nha]["khoa"]] = key
    else:
        d.pop(NHA[nha]["khoa"], None)
    p = f_bi_mat(cfg)
    tam = p.with_name(p.name + ".dang_ghi")
    tam.write_text(MAU_BI_MAT + yaml.safe_dump(d, allow_unicode=True, sort_keys=True), encoding="utf-8")
    os.replace(tam, p)


def thong_tin_ai(cfg: dict, ma: str) -> dict:
    """Thông tin một AI (mẫu có sẵn + phần fen đè trong cấu hình)."""
    ch = cau_hinh(cfg)
    if ma not in MAU_AI and ma not in (ch.get("cac_ai") or {}):
        raise LoiAI(f"Không có AI '{ma}' trong danh sách", "khac")
    tt = {**MAU_AI.get(ma, {}), **((ch.get("cac_ai") or {}).get(ma) or {})}
    tt["ma"] = ma
    return tt


def ds_ai(cfg: dict) -> list[str]:
    ch = cau_hinh(cfg)
    return list(MAU_AI) + [m for m in (ch.get("cac_ai") or {}) if m not in MAU_AI]


def co_key(cfg: dict, ma: str) -> bool:
    try:
        return bool(lay_key(cfg, thong_tin_ai(cfg, ma)["nha"]))
    except (LoiAI, KeyError):
        return False


def chon_ai(cfg: dict) -> dict:
    """{'tang_1', 'tang_2' (hoặc None), 'du_phong' (hoặc None), 'loi'} — loi khác rỗng = chưa dịch AI được."""
    ch = cau_hinh(cfg)
    t1 = ch.get("tang_1") or next((m for m in UU_TIEN if co_key(cfg, m)), "")
    if not t1:
        return {"tang_1": None, "tang_2": None, "du_phong": None,
                "loi": "Chưa có key AI nào — vào Cài đặt → Dịch bằng AI để nhập key."}
    if not co_key(cfg, t1):
        return {"tang_1": None, "tang_2": None, "du_phong": None,
                "loi": f"AI dịch chính ({thong_tin_ai(cfg, t1).get('ten', t1)}) chưa có key — vào Cài đặt để nhập."}
    t2 = ch.get("tang_2") or t1
    t2 = None if t2 == "khong" else (t2 if co_key(cfg, t2) else t1)
    dp = ch.get("du_phong") or None
    dp = dp if dp and dp != t1 and co_key(cfg, dp) else None
    return {"tang_1": t1, "tang_2": t2, "du_phong": dp, "loi": ""}


# ---------------- gọi AI qua mạng ----------------
def _thong_bao_http(e: urllib.error.HTTPError) -> str:
    try:
        noi = e.read().decode("utf-8", "replace")
        try:
            obj = json.loads(noi)
            if isinstance(obj, list) and obj:
                obj = obj[0]
            if isinstance(obj, dict):
                er = obj.get("error")
                noi = (er.get("message") if isinstance(er, dict) else er) or obj.get("message") or noi
        except ValueError:
            pass
    except Exception:
        noi = ""
    return re.sub(r"\s+", " ", str(noi))[:300]


def _post(url: str, headers: dict, body: dict, cho: float) -> dict:
    """POST JSON. cho = số giây chờ tối đa cho một lần gọi."""
    req = urllib.request.Request(url, method="POST", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": "VietDubAuto", **headers})
    with urllib.request.urlopen(req, timeout=cho) as r:
        return json.loads(r.read().decode("utf-8"))


# hết tiền / hết lượt trong ngày (khác với chạm giới hạn lượt/phút — cái đó chờ là hết)
_HET_LUOT = ("insufficient", "balance", "credit", "billing", "per day", "perday", "daily", "payment")


class MayAI:
    """Một AI cụ thể. goi() trả (chữ trả về, token gửi, token nhận); lỗi -> LoiAI (key không bao giờ lọt ra ngoài)."""

    def __init__(self, cfg: dict, ma: str, dung: threading.Event | None = None,
                 ghi: Callable[[str], None] | None = None):
        self.cfg, self.ma = cfg, ma
        self.tt = thong_tin_ai(cfg, ma)
        self.nha = NHA[self.tt["nha"]]
        ch = cau_hinh(cfg)
        self.goc = str((ch.get("goc_rieng") or {}).get(self.tt["nha"]) or self.nha["goc"]).rstrip("/")
        self.cho_loi = [float(x) for x in (ch.get("cho_loi_giay") or [5])]
        self.dung = dung or threading.Event()
        self.ghi = ghi or (lambda s: None)
        self.cho_toi_da = 300.0

    @property
    def ten(self) -> str:
        return self.tt.get("ten") or self.ma

    def _cho(self, giay: float) -> None:
        if self.dung.wait(max(0.0, giay)):
            raise LoiAI("Đã dừng", "dung")

    def _gui(self, key: str, he_thong: str, nguoi: str, them: dict, json_mode: bool) -> tuple[str, int, int]:
        model = self.tt["model"]
        if self.nha["kieu"] == "anthropic":
            body = {"model": model, "max_tokens": 8192, "system": he_thong,
                    "messages": [{"role": "user", "content": nguoi}], **them}
            d = _post(self.goc + "/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"}, body,
                      self.cho_toi_da)
            if d.get("stop_reason") == "refusal":
                raise LoiAI("AI từ chối dịch đoạn này", "tu_choi")
            text = "".join(b.get("text", "") for b in d.get("content") or [] if b.get("type") == "text")
            u = d.get("usage") or {}
            return text, int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
        body = {"model": model, "messages": [{"role": "system", "content": he_thong},
                                             {"role": "user", "content": nguoi}], **them}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        d = _post(self.goc + "/chat/completions", {"Authorization": f"Bearer {key}"}, body, self.cho_toi_da)
        ch = (d.get("choices") or [{}])[0]
        msg = ch.get("message") or {}
        if msg.get("refusal") or (ch.get("finish_reason") == "content_filter" and not msg.get("content")):
            raise LoiAI("AI từ chối dịch đoạn này", "tu_choi")
        u = d.get("usage") or {}
        return str(msg.get("content") or ""), int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)

    def goi(self, he_thong: str, nguoi: str, json_mode: bool = True) -> tuple[str, int, int]:
        them = dict(self.tt.get("them") or {})
        loi_cuoi, n_loi, n_429 = "", 0, 0
        while True:
            if self.dung.is_set():
                raise LoiAI("Đã dừng", "dung")
            key = lay_key(self.cfg, self.tt["nha"])          # đọc lại mỗi lần: đổi key trên giao diện có tác dụng ngay
            if not key:
                raise LoiAI(f"Chưa có key {self.nha['ten']} (Cài đặt → Dịch bằng AI)", "key")

            def sach(s: str) -> str:                         # không bao giờ để key lọt vào thông báo
                return s.replace(key, "••••") if key else s
            try:
                return self._gui(key, he_thong, nguoi, them, json_mode)
            except urllib.error.HTTPError as e:
                tb = sach(_thong_bao_http(e))
                loi_cuoi = f"HTTP {e.code}: {tb}"
                t = tb.lower()
                if e.code in (401, 403) or "api key" in t and ("invalid" in t or "not valid" in t) \
                        or "api_key_invalid" in t:
                    raise LoiAI(f"Key {self.nha['ten']} sai, hết hạn hoặc không có quyền dùng {self.tt['model']} "
                                f"({loi_cuoi})", "key")
                if e.code == 402 or (e.code in (400, 429) and any(x in t for x in _HET_LUOT)):
                    raise LoiAI(f"{self.ten}: hết tiền / hết lượt dùng ({loi_cuoi})", "het_luot")
                if e.code == 404:
                    raise LoiAI(f"{self.nha['ten']} không còn model {self.tt['model']} ({loi_cuoi})", "model")
                if e.code == 429:
                    n_429 += 1
                    if n_429 > 6:
                        raise LoiAI(f"{self.ten}: chạm giới hạn lượt dùng quá nhiều lần ({loi_cuoi})", "het_luot")
                    m = re.search(r"retry in ([\d.]+)\s*s", t)
                    try:
                        cho = float(e.headers.get("retry-after") or (m.group(1) if m else 0) or
                                    self.cho_loi[min(n_429, len(self.cho_loi)) - 1])
                    except (TypeError, ValueError):
                        cho = self.cho_loi[-1]
                    self.ghi(f"{self.ten}: chạm giới hạn lượt/phút — chờ {cho:.0f} giây rồi gửi lại")
                    self._cho(min(cho, 90.0))
                    continue
                if e.code == 400 and them:
                    self.ghi(f"{self.ten}: máy chủ không nhận tham số {', '.join(them)} — gửi lại không kèm")
                    them = {}
                    continue
                if e.code == 400 and json_mode and self.nha["kieu"] == "openai":
                    self.ghi(f"{self.ten}: máy chủ không nhận chế độ JSON — gửi lại không kèm")
                    json_mode = False
                    continue
                if e.code >= 500 and n_loi < len(self.cho_loi):
                    self.ghi(f"{self.ten}: máy chủ AI lỗi {e.code} — chờ {self.cho_loi[n_loi]:.0f} giây rồi thử lại")
                    self._cho(self.cho_loi[n_loi])
                    n_loi += 1
                    continue
                raise LoiAI(f"{self.ten}: {loi_cuoi}", "mang" if e.code >= 500 else "khac")
            except LoiAI:
                raise
            except (urllib.error.URLError, OSError, ValueError) as e:
                loi_cuoi = sach(f"lỗi mạng: {e}")
                if n_loi < len(self.cho_loi):
                    self.ghi(f"{self.ten}: {loi_cuoi} — chờ {self.cho_loi[n_loi]:.0f} giây rồi thử lại")
                    self._cho(self.cho_loi[n_loi])
                    n_loi += 1
                    continue
                raise LoiAI(f"{self.ten}: {loi_cuoi}", "mang")


def thu_ket_noi(cfg: dict, ma: str) -> dict:
    """Nút 'Thử kết nối' trên Cài đặt: gửi một câu ngắn."""
    may = MayAI(cfg, ma)
    may.cho_loi, may.cho_toi_da = may.cho_loi[:1], 60.0
    t0 = time.time()
    try:
        text, vao, ra = may.goi('Dịch câu tiếng Trung sang tiếng Việt. Chỉ trả về JSON {"vi": "<bản dịch>"}.',
                                "陛下，臣有要事禀报。", json_mode=True)
    except LoiAI as e:
        return {"ok": False, "loi": e.thong_bao}
    obj = _json_tu(text)
    vi = str(obj.get("vi") if isinstance(obj, dict) else text).strip()[:200]
    return {"ok": True, "tra_loi": vi, "giay": round(time.time() - t0, 1), "token_gui": vao, "token_nhan": ra}


def _json_tu(text: str):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    for thu in (text, (re.search(r"\{.*\}", text, re.S) or [None])[0]):
        if thu:
            try:
                return json.loads(thu)
            except ValueError:
                continue
    return None


def _dong_tra_ve(obj) -> dict[int, dict]:
    out: dict[int, dict] = {}
    ds = obj.get("lines") if isinstance(obj, dict) else obj if isinstance(obj, list) else None
    for it in ds or []:
        if not isinstance(it, dict):
            continue
        try:
            i = int(str(it.get("id", "")).strip())
        except ValueError:
            continue
        vi = re.sub(r"\s+", " ", str(it.get("vi") or "")).strip()
        if vi:
            out[i] = {"vi": vi, "nguoi_noi": str(it.get("nguoi_noi") or "").strip(),
                      "nguoi_nghe": str(it.get("nguoi_nghe") or "").strip()}
    return out


def la_file_ai(ten: str) -> bool:
    return TEN_FILE_AI.lower() in str(ten or "").lower()


# ---------------- bộ máy dịch một video ----------------
class DichAI:
    def __init__(self, cfg: dict, thu_muc: Path, ten_video: str, ma: str, dung: threading.Event | None = None,
                 bao: Callable[[str, int], None] | None = None, ghi_log: Callable[[str], None] | None = None):
        self.cfg, self.tm, self.ten_video, self.ma = cfg, Path(thu_muc), ten_video, ma
        self.dung = dung or threading.Event()
        self.bao = bao or (lambda s, p: None)
        self._log = ghi_log or (lambda s: None)
        self.ch = cau_hinh(cfg)
        self.d = self.tm / "dich_ai"
        self.d.mkdir(parents=True, exist_ok=True)
        self.token: dict[str, list[int]] = {}
        self.ho_so: dict = {}

    # -- tiện ích --
    def _kiem_dung(self) -> None:
        """Fen bấm Dừng AI / bản dịch của fen tới: không làm tiếp, KHÔNG ghi file bản dịch (phần đã trả tiền vẫn lưu)."""
        if self.dung.is_set():
            raise LoiAI("Đã dừng", "dung")

    def ghi(self, s: str) -> None:
        dong = f"[{time.strftime('%H:%M:%S')}] {s}"
        try:
            with open(self.d / "nhat_ky.txt", "a", encoding="utf-8") as f:
                f.write(dong + "\n")
            with open(self.tm / "nhat_ky.txt", "a", encoding="utf-8") as f:
                f.write(dong + "\n")
        except OSError:
            pass
        self._log(s)

    def _doc(self, p: Path, mac_dinh):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return mac_dinh

    def _ghi_json(self, p: Path, d) -> None:
        ghi_nguyen_tu(p, json.dumps(d, ensure_ascii=False, indent=1))

    def _tinh_token(self, ma: str, vao: int, ra: int) -> None:
        t = self.token.setdefault(ma, [0, 0])
        t[0] += vao
        t[1] += ra

    def chi_phi(self, token: dict | None = None) -> float:
        tong = 0.0
        for ma, (vao, ra) in (token or self.token).items():
            try:
                g = thong_tin_ai(self.cfg, ma).get("gia") or [0, 0]
            except LoiAI:
                g = [0, 0]
            tong += vao / 1e6 * float(g[0]) + ra / 1e6 * float(g[1])
        return tong

    # -- chọn AI, chuyển dự phòng --
    def _chuan_bi_ai(self) -> None:
        c = chon_ai(self.cfg)
        if c["loi"]:
            raise LoiAI(c["loi"], "key")
        self.ds = [c["tang_1"]] + ([c["du_phong"]] if c["du_phong"] else [])
        self.i = 0
        self.tang_2 = c["tang_2"]
        self.may = {m: MayAI(self.cfg, m, self.dung, self.ghi) for m in set(self.ds + [self.tang_2] if self.tang_2
                                                                          else self.ds)}

    @property
    def ai_dang_dung(self) -> str:
        return self.ds[self.i]

    def _goi_dich(self, he_thong: str, nguoi: str) -> str:
        """Gọi AI dịch chính; lỗi hẳn thì chuyển sang AI dự phòng (nếu có) cho phần còn lại."""
        while True:
            ma = self.ai_dang_dung
            try:
                text, vao, ra = self.may[ma].goi(he_thong, nguoi)
                self._tinh_token(ma, vao, ra)
                return text
            except LoiAI as e:
                if e.loai in ("dung", "tu_choi") or self.i + 1 >= len(self.ds):
                    raise
                self.i += 1
                self.ghi(f"{self.may[ma].ten} lỗi ({e.thong_bao}) — chuyển sang AI dự phòng "
                         f"{self.may[self.ai_dang_dung].ten}")

    # -- các bước --
    def _lap_ho_so(self, cau: list[dict]) -> None:
        f = self.d / "ho_so.json"
        if f.exists():
            self.ho_so = self._doc(f, {})
            return
        chon, tong = [], 0
        buoc = max(1, len(cau) // 200)                       # rải đều cả phim, tối đa ~2.500 chữ Hán
        for c in cau[::buoc]:
            if tong > 2500:
                break
            chon.append(c["zh"])
            tong += len(c["zh"])
        self.bao("Dịch bằng AI: lập hồ sơ phim", 2)
        text = self._goi_dich(PROMPT_HO_SO, f"Tên file phim (gợi ý bối cảnh): {Path(self.ten_video).stem}\n\n"
                                            "LỜI THOẠI:\n" + "\n".join(chon))
        obj = _json_tu(text)
        self.ho_so = obj if isinstance(obj, dict) else {}
        if not self.ho_so:
            self.ghi("Hồ sơ phim trả về không đọc được — dịch tiếp với hồ sơ trống")
        self._ghi_json(f, self.ho_so)
        self.ghi("Hồ sơ phim: bối cảnh " + str(self.ho_so.get("boi_canh", "?")) + ", thời đại "
                 + str(self.ho_so.get("thoi_dai", "?")) + f", {len(self.ho_so.get('nhan_vat') or [])} nhân vật")

    def _dich_lo(self, lo: list[dict], ket_qua: dict[int, dict], cau: list[dict], toi_da: dict[int, int],
                 da_co: dict[int, str]) -> None:
        he_thong = PROMPT_DICH.format(ho_so=json.dumps(self.ho_so, ensure_ascii=False))
        vi_tri = {int(c["id"]): k for k, c in enumerate(cau)}
        dau = vi_tri[int(lo[0]["id"])]
        truoc = []
        for c in cau[max(0, dau - 5):dau]:
            vi = (ket_qua.get(int(c["id"])) or {}).get("vi") or da_co.get(int(c["id"]))
            if vi:
                truoc.append(f"{c['zh']} => {vi}")
        con = list(lo)
        for lan in range(3):
            phan = []
            if truoc:
                phan.append("NGỮ CẢNH (đã dịch, chỉ để tham khảo):\n" + "\n".join(truoc))
            phan.append("CẦN DỊCH:\n" + json.dumps([{"id": int(c["id"]), "zh": c["zh"],
                                                     "so_tieng_toi_da": toi_da[int(c["id"])]} for c in con],
                                                   ensure_ascii=False))
            try:
                text = self._goi_dich(he_thong, "\n\n".join(phan))
            except LoiAI as e:
                if e.loai != "tu_choi":
                    raise
                if len(con) > 1:                             # chia đôi dần: chỉ mất đúng câu bị từ chối
                    self.ghi(f"AI từ chối dịch câu {con[0]['id']}–{con[-1]['id']} — chia nhỏ để dịch")
                    giua = len(con) // 2
                    self._dich_lo(con[:giua], ket_qua, cau, toi_da, da_co)
                    self._dich_lo(con[giua:], ket_qua, cau, toi_da, da_co)
                    return
                self.ghi(f"AI từ chối dịch câu {con[0]['id']} — để trống cho fen dịch tay")
                return
            moi = _dong_tra_ve(_json_tu(text))
            ids = {int(c["id"]) for c in con}
            for i, x in moi.items():
                if i in ids:
                    ket_qua[i] = x
            con = [c for c in con if int(c["id"]) not in ket_qua]
            if not con:
                return
            if lan < 2:
                self.ghi(f"Lô câu {lo[0]['id']}–{lo[-1]['id']}: thiếu {len(con)} câu — gửi lại riêng các câu thiếu")

    def _loi_cau(self, i: int, vi: str, zh: str, toi_da: int) -> str:
        from .ban_dich import la_cau_bo
        if not vi:
            return "chưa có bản dịch"
        if la_cau_bo(vi):
            return ""
        if _HAN.search(vi):
            return "còn chữ Hán"
        doc, _ = chuan_hoa_loi_doc(vi, zh)
        n = dem_so_tieng(doc)
        if toi_da and n > toi_da:
            return f"{n} tiếng, quá số tiếng tối đa {toi_da}"
        return ""

    def _sua(self, can: list[dict], ket_qua: dict[int, dict], cau: list[dict], toi_da: dict[int, int],
             da_co: dict[int, str]) -> int:
        f = self.d / "sua.json"
        if f.exists():
            for k, x in self._doc(f, {}).get("da_sua", {}).items():
                ket_qua[int(k)] = {**ket_qua.get(int(k), {}), "vi": x, "da_sua": True}
            return len(self._doc(f, {}).get("da_sua", {}))
        # 10/12: lưu sau MỖI nhóm 20 câu (sua_tam.json) — tắt ngang / bấm Dừng rồi chạy lại thì sửa tiếp từ nhóm đang
        # dở, không gửi lại (không trả tiền lại) các nhóm đã sửa
        f_tam = self.d / "sua_tam.json"
        tam = self._doc(f_tam, {}) or {}
        if tam.get("loi"):
            loi = {int(i): l for i, l in tam["loi"].items()}
            da_sua: dict[str, str] = dict(tam.get("da_sua") or {})
            bat_dau = int(tam.get("xong_den") or 0)
            for k, x in da_sua.items():
                ket_qua[int(k)] = {**ket_qua.get(int(k), {}), "vi": x, "da_sua": True}
        else:
            loi = {int(c["id"]): self._loi_cau(int(c["id"]), (ket_qua.get(int(c["id"])) or {}).get("vi", ""),
                                               c["zh"], toi_da[int(c["id"])]) for c in can}
            loi = {i: l for i, l in loi.items() if l}
            da_sua, bat_dau = {}, 0
        if loi and self.tang_2:
            may = self.may[self.tang_2]
            he_thong = PROMPT_SUA.format(ho_so=json.dumps(self.ho_so, ensure_ascii=False))
            vi_tri = {int(c["id"]): k for k, c in enumerate(cau)}
            ids = sorted(loi)
            self.ghi(f"Sửa {len(ids)} câu lỗi bằng {may.ten}"
                     + (f" — sửa tiếp từ câu thứ {bat_dau + 1} (đã sửa xong {bat_dau} câu ở lần trước)" if bat_dau else ""))
            for k in range(bat_dau, len(ids), 20):
                self._kiem_dung()
                # mốc: các nhóm trước câu thứ k đã sửa xong (ghi trước khi gửi nhóm k)
                self._ghi_json(f_tam, {"loi": {str(i): l for i, l in loi.items()}, "xong_den": k, "da_sua": da_sua})
                self._ghi_json(self.d / "token.json", self.token)
                nhom = ids[k:k + 20]
                self.bao(f"Dịch bằng AI: sửa câu lỗi {k + 1}–{k + len(nhom)}/{len(ids)}", 90)
                ngu_canh = []
                for i in nhom:
                    for c in cau[max(0, vi_tri[i] - 3):vi_tri[i] + 4]:
                        j = int(c["id"])
                        if j not in loi:
                            vi = (ket_qua.get(j) or {}).get("vi") or da_co.get(j, "")
                            ngu_canh.append(f"{j}. {c['zh']} => {vi}")
                yc = [{"id": i, "zh": cau[vi_tri[i]]["zh"], "ban_dich_cu": (ket_qua.get(i) or {}).get("vi", ""),
                       "loi": loi[i], "so_tieng_toi_da": toi_da[i]} for i in nhom]
                try:
                    text, vao, ra = may.goi(he_thong, "NGỮ CẢNH:\n" + "\n".join(dict.fromkeys(ngu_canh)) +
                                            "\n\nCẦN SỬA:\n" + json.dumps(yc, ensure_ascii=False))
                    self._tinh_token(self.tang_2, vao, ra)
                except LoiAI as e:
                    if e.loai == "dung":
                        raise
                    self.ghi(f"Không sửa được nhóm câu {nhom[0]}–{nhom[-1]} ({e.thong_bao}) — giữ bản dịch tầng 1")
                    continue
                for i, x in _dong_tra_ve(_json_tu(text)).items():
                    if i in loi:
                        c = cau[vi_tri[i]]
                        cu = (ket_qua.get(i) or {}).get("vi", "")
                        moi_loi = self._loi_cau(i, x["vi"], c["zh"], toi_da[i])
                        # chỉ nhận khi bản sửa hết lỗi, hoặc ít nhất không tệ hơn bản cũ
                        if not moi_loi or not cu or (not _HAN.search(x["vi"]) and dem_so_tieng(x["vi"]) <
                                                     dem_so_tieng(cu)):
                            ket_qua[i] = {**(ket_qua.get(i) or {}), "vi": x["vi"], "da_sua": True}
                            da_sua[str(i)] = x["vi"]
        self._ghi_json(f, {"da_sua": da_sua, "loi_truoc_khi_sua": {str(i): l for i, l in loi.items()}})
        f_tam.unlink(missing_ok=True)
        return len(da_sua)

    def _ghi_excel(self, cau: list[dict], ket_qua: dict[int, dict], toi_da: dict[int, int]) -> Path:
        import openpyxl
        from openpyxl.styles import Font
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "DICH"
        ws.append(["ID", "TIENG_TRUNG", "TIENG_VIET", "SO_TIENG_TOI_DA", "NGUOI_NOI", "GHI_CHU"])
        for c in ws[1]:
            c.font = Font(bold=True)
        for c in cau:
            i = int(c["id"])
            x = ket_qua.get(i)
            if not x:
                continue
            nn = " → ".join(s for s in (x.get("nguoi_noi"), x.get("nguoi_nghe")) if s)
            ws.append([i, c["zh"], x["vi"], toi_da[i], nn, "đã sửa câu lỗi" if x.get("da_sua") else ""])
        for col, w in zip("ABCDEF", (6, 40, 50, 10, 30, 18)):
            ws.column_dimensions[col].width = w
        tt = wb.create_sheet("THONG_TIN")
        dung = ", ".join(f"{thong_tin_ai(self.cfg, m).get('ten', m)}" for m in self.token)
        for r in (["Mã phim", f"[{self.ma}]"], ["Video", self.ten_video], ["Dịch bằng", dung],
                  ["Ngày", time.strftime("%d/%m/%Y %H:%M")],
                  ["Ghi chú", "File do VietDub tạo bằng AI. Sửa câu nào thì sửa thẳng ở đây hoặc trên trang video."]):
            tt.append(r)
        ten = f"{Path(self.ten_video).stem} [{self.ma}]{TEN_FILE_AI}.xlsx"
        tam = self.d / "_dang_ghi.xlsx"
        wb.save(tam)
        dich = Path(self.cfg["da_dich_dir"]) / ten
        dich.parent.mkdir(parents=True, exist_ok=True)

        def _chuyen():
            try:
                os.replace(tam, dich)
            except OSError as e:
                if getattr(e, "errno", None) == 18:          # khác ổ đĩa
                    shutil.copy2(tam, dich)
                    tam.unlink(missing_ok=True)
                else:
                    raise
        thu_lai(_chuyen, 5, 2.0)
        return dich

    # -- chạy cả video --
    def chay(self) -> dict:
        cau = self._doc(self.tm / "cau.json", None)
        if not cau:
            raise LoiAI("Video chưa có bảng câu (lượt 1 chưa xong)", "khac")
        cau = [c for c in cau if str(c.get("zh") or "").strip()]
        nhan = self._doc(self.tm / "ban_dich_nhan.json", {}) or {}
        da_co = {int(k): x["vi"] for k, x in (nhan.get("cau") or {}).items()
                 if x.get("vi") and not la_file_ai(x.get("file", ""))}     # fen đã dịch: AI không dịch lại
        toc = toc_do_giong(self.cfg)[0]
        toi_da = {int(c["id"]): so_tieng_toi_da(c, self.cfg, toc) for c in cau}
        can = [c for c in cau if int(c["id"]) not in da_co]
        if not can:
            self.ghi("Fen đã dịch đủ mọi câu — AI không cần dịch")
            return {"khong_can": True, "so_cau": 0}
        self._chuan_bi_ai()
        self.token = {k: list(v) for k, v in (self._doc(self.d / "token.json", {}) or {}).items()}
        t0 = time.time()
        self.ghi(f"Bắt đầu dịch bằng AI: {len(can)} câu"
                 + (f" (bỏ qua {len(da_co)} câu fen đã dịch)" if da_co else "")
                 + f" — AI chính {self.may[self.ai_dang_dung].ten}"
                 + (f", dự phòng {self.may[self.ds[1]].ten}" if len(self.ds) > 1 else "")
                 + (f", sửa câu lỗi bằng {self.may[self.tang_2].ten}" if self.tang_2 else ", không sửa câu lỗi"))
        try:
            self._lap_ho_so(cau)
            n = max(1, int(self.ch.get("so_cau_moi_lo") or 60))
            cac_lo = [can[k:k + n] for k in range(0, len(can), n)]
            ket_qua: dict[int, dict] = {}
            for k, lo in enumerate(cac_lo):
                f = self.d / f"lo_{k:03d}.json"
                ids = [int(c["id"]) for c in lo]
                cu = self._doc(f, {})
                if cu.get("ids") == ids:                      # lô đã dịch ở lần trước
                    ket_qua.update({int(i): x for i, x in cu.get("ket_qua", {}).items()})
                    continue
                self.bao(f"Dịch bằng AI: lô {k + 1}/{len(cac_lo)} ({self.may[self.ai_dang_dung].ten})",
                         5 + int(80 * k / len(cac_lo)))
                moi: dict[int, dict] = {}
                self._dich_lo(lo, moi, cau, toi_da, {**da_co, **{i: x["vi"] for i, x in ket_qua.items()}})
                ket_qua.update(moi)
                self._ghi_json(f, {"ids": ids, "ai": self.ai_dang_dung,
                                   "ket_qua": {str(i): x for i, x in moi.items()}})
                self._ghi_json(self.d / "token.json", self.token)
                self._kiem_dung()
            self._kiem_dung()
            so_sua = self._sua(can, ket_qua, cau, toi_da, da_co)
            self._kiem_dung()
            self._ghi_json(self.d / "token.json", self.token)
            thieu = [int(c["id"]) for c in can if int(c["id"]) not in ket_qua]
            self.bao("Dịch bằng AI: ghi file bản dịch", 97)
            file = self._ghi_excel(cau, ket_qua, toi_da) if ket_qua else None
        finally:
            self._ghi_json(self.d / "token.json", self.token)
        tien = self.chi_phi()
        kq = {"so_cau": len(can), "da_dich": len(ket_qua), "thieu": thieu, "da_sua": so_sua,
              "file": file.name if file else "", "chi_phi_usd": round(tien, 4), "giay": round(time.time() - t0, 1),
              "token": self.token, "ai": [thong_tin_ai(self.cfg, m).get("ten", m) for m in self.token]}
        self._ghi_json(self.d / "ket_qua.json", kq)
        self.ghi(f"Xong dịch bằng AI: {len(ket_qua)}/{len(can)} câu, sửa {so_sua} câu lỗi, "
                 f"{sum(v[0] for v in self.token.values()):,} token gửi / {sum(v[1] for v in self.token.values()):,} "
                 f"token nhận, chi phí ước {tien:.4f} USD" + (f", còn thiếu {len(thieu)} câu" if thieu else ""))
        return kq
