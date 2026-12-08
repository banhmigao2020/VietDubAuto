"""Thử chọn nguồn dịch (phần 2.1 kế hoạch GĐ2 — điểm Q6 bản mô tả).

So sánh 4 nguồn trên cùng 50 câu liên tiếp của một file .loi_thoai.xlsx:
  A. Groq  openai/gpt-oss-120b        (máy chủ ngoài, miễn phí có giới hạn)
  B. Groq  qwen/qwen3.8-27b           (máy chủ ngoài, bản xem trước)
  C. Google Gemini Flash              (máy chủ ngoài, miễn phí có giới hạn; gói miễn phí: Google dùng dữ liệu
                                       để cải thiện sản phẩm)
  D. Hunyuan-MT chạy trên máy qua Ollama (miễn phí, không giới hạn, dữ liệu không ra khỏi máy, chậm nếu không có
                                       card đồ họa)
A, B, C làm đúng 2 lượt như thiết kế (lập HỒ SƠ PHIM rồi DỊCH theo lô). D là mô hình chuyên dịch, không lập hồ sơ
được: dịch từng câu theo mẫu câu lệnh chính thức của Tencent, có kèm ngữ cảnh và tên riêng lấy từ hồ sơ của nguồn
khác.

Chạy:  THU_MODEL.bat  (kéo-thả file .loi_thoai.xlsx lên file .bat). Key đọc từ bi_mat.yaml hoặc config.yaml —
không bao giờ in ra màn hình.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SO_CAU, CO_LO = 50, 25
TIENG_MOI_GIAY_TAM = 5.0        # TẠM TÍNH — phần 2.3 sẽ thay bằng tốc độ đo thật từ giọng mẫu của fen
GIOI_HAN_CHU_HO_SO = 2500       # số chữ Hán tối đa gửi cho lượt hồ sơ (gói miễn phí Groq: 8.000 token/phút)
MUC_SUY_LUAN = "medium"         # đề xuất C: tăng từ "low" lên "medium"
GEMINI_MAC_DINH = "gemini-3.8-flash"
HUNYUAN_MAC_DINH = "MedAIBase/Tencent-HY-MT1.5:7b-q4_K_M"

PROMPT_HO_SO = """Bạn là trưởng nhóm biên dịch phim Trung Quốc sang tiếng Việt để lồng tiếng.
Đọc lời thoại tiếng Trung bên dưới (một đoạn của phim) và lập HỒ SƠ PHIM. Chưa dịch câu nào.
1. the_loai: chọn từ [hiện đại, cung đình, gia đấu, quyền thần, giang hồ, tiên hiệp, xuyên không, trùng sinh, dân quốc, khác]; được chọn nhiều.
2. thoi_dai: triều đại/thời kỳ + BẰNG CHỨNG là từ ngữ trong lời thoại hoặc tên phim (vd 官家 → Tống). Không đủ bằng chứng thì ghi "không rõ", không được đoán.
3. nhan_vat: [{ten_trung, ten_han_viet, gioi_tinh, than_phan, tuoi_tuong_doi}]. ten_han_viet BẮT BUỘC là âm Hán-Việt
   viết hoa từng chữ (vd 陈长命 → Trần Trường Mệnh, 李都督 → Lý đô đốc). TUYỆT ĐỐI không dùng phiên âm pinyin (Chen, Li...).
4. xung_ho: [{nguoi_noi, nguoi_nghe, tu_xung, goi_doi_phuong, bang_chung}] — viết bằng tiếng Việt.
5. dia_danh, chuc_tuoc, thuat_ngu: [{zh, vi}] — vi dùng cách gọi Hán-Việt quen thuộc với khán giả Việt (vd 锦衣卫 → Cẩm Y Vệ).
Chỉ trả về một đối tượng JSON với đúng các khóa trên, không thêm chữ nào khác."""

PROMPT_DICH = """Bạn là biên dịch viên lồng tiếng phim Trung Quốc cho khán giả Việt Nam.
HỒ SƠ PHIM (bắt buộc tuân theo): {ho_so}
QUY TẮC:
1. Dịch thoát ý, nói tự nhiên khi đọc thành tiếng; hạn chế ẩn dụ, điển tích — nói thẳng ý thật.
2. Giọng văn đúng thể loại/thời đại trong hồ sơ: hiện đại không dùng từ cổ; cổ trang không dùng từ hiện đại
   (vd không dùng "thành phố", "anh ấy", "tôi" trong phim cổ trang); xuyên không/trùng sinh làm theo ghi chú trong hồ sơ.
3. Xác định người nói và người nghe từ ngữ cảnh, dùng đúng bảng xung_ho. Cặp chưa có trong bảng:
   suy theo thân phận và tuổi, rồi giữ nhất quán.
4. Tên người, địa danh, chức tước: viết ĐÚNG như hồ sơ, bằng âm Hán-Việt, không dùng pinyin.
5. Mỗi câu không vượt so_tieng_toi_da (số chữ cách nhau bởi dấu cách); thiếu chỗ thì bỏ từ đệm, giữ ý chính.
6. Từ lặp trong tiếng Trung (好好好, 对对对): dịch một lần, trừ khi lặp mang nghĩa.
7. Viết cho máy đọc: số viết bằng chữ (vd 5万 → năm vạn), không ngoặc, không chú thích, không viết tắt,
   không ghi tên người nói.
8. Không sót chữ Hán. Đủ mọi id, đúng thứ tự, không gộp hay tách câu.
9. nguoi_noi, nguoi_nghe: ghi bằng tiếng Việt (tên Hán-Việt hoặc thân phận), không ghi chữ Hán.
Chỉ trả về JSON: {{"lines":[{{"id":"","nguoi_noi":"","nguoi_nghe":"","vi":""}}]}}"""

_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


class LoiNguon(Exception):
    pass


def so_tieng(s: str) -> int:
    return sum(1 for w in (s or "").split() if re.search(r"\w", w))


def _cho_loi_mang() -> float:
    try:
        return float(os.environ.get("VIETDUB_THU_CHO_LOI", "5"))
    except ValueError:
        return 5.0


def _cho_qua_tai() -> list[float]:
    """Máy chủ quá tải (503/500/502) hoặc chạm giới hạn (429): chờ tăng dần 15 → 30 → 60 giây,
    vẫn không được thì chuyển sang model dự phòng (nếu có)."""
    try:
        ds = [float(x) for x in os.environ.get("VIETDUB_THU_CHO_QUA_TAI", "15,30,60").split(",") if x.strip()]
        return ds or [15.0, 30.0, 60.0]
    except ValueError:
        return [15.0, 30.0, 60.0]


def _json_tu(text: str):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                return None
    return None


def _thong_bao_http(e: urllib.error.HTTPError) -> str:
    try:
        noi_dung = e.read().decode("utf-8", "replace")
        try:
            obj = json.loads(noi_dung)
            if isinstance(obj, list) and obj:
                obj = obj[0]
            noi_dung = (obj.get("error") or {}).get("message", noi_dung) if isinstance(obj, dict) else noi_dung
        except Exception:
            pass
    except Exception:
        noi_dung = ""
    return re.sub(r"\s+", " ", str(noi_dung))[:300]


def _la_key_sai(ma: int, thong_bao: str) -> bool:
    t = thong_bao.lower()
    return ma in (401, 403) or ("api key" in t and ("not valid" in t or "invalid" in t)) or "api_key_invalid" in t


def _http(url: str, key: str | None, body: dict | None = None, cho: float = 180):
    headers = {"Content-Type": "application/json", "User-Agent": "VietDubAuto-thu-model"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, method="POST" if body is not None else "GET", headers=headers,
                                 data=json.dumps(body).encode("utf-8") if body is not None else None)
    with urllib.request.urlopen(req, timeout=cho) as r:
        return json.loads(r.read().decode("utf-8"))


class NguonOpenAI:
    """Nguồn kiểu OpenAI (Groq, Gemini): lập hồ sơ + dịch theo lô. Có thể kèm danh sách model dự phòng:
    model đang dùng quá tải hoặc bị khai tử thì tự chuyển sang model kế tiếp."""
    la_llm = True

    def __init__(self, nhan: str, ten_nguon: str, goc: str, key: str, model: str, them: dict,
                 du_phong: list[str] | None = None):
        self.nhan, self.ten_nguon, self.goc, self.key, self.model, self.them = nhan, ten_nguon, goc, key, model, them
        self.du_phong = list(du_phong or [])
        self.da_chuyen: list[str] = []
        self.nhat_ky: list[str] = []

    @property
    def ten(self) -> str:
        return f"{self.ten_nguon} {self.model}"

    def ghi(self, dong: str) -> None:
        self.nhat_ky.append(dong)
        print(f"   [{self.nhan}] {dong}", flush=True)

    def _chuyen_model(self, ly_do: str) -> bool:
        if not self.du_phong:
            return False
        cu = self.model
        self.model = self.du_phong.pop(0)
        self.da_chuyen.append(f"{cu} → {self.model}")
        self.ghi(f"{ly_do} — CHUYỂN sang {self.model}")
        return True

    def _than(self, system: str, user: str, bo_them: bool, bo_json: bool) -> dict:
        body = {"model": self.model, "temperature": 0.3,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if not bo_json:
            body["response_format"] = {"type": "json_object"}
        if not bo_them:
            body.update(self.them)
        return body

    def goi(self, system: str, user: str) -> tuple[str, int]:
        cho_qt = _cho_qua_tai()
        bo_them = bo_json = False
        lan_qua_tai = lan_mang = 0
        loi_cuoi = ""
        for _ in range(60):
            try:
                data = _http(self.goc + "/chat/completions", self.key, self._than(system, user, bo_them, bo_json))
                noi_dung = data["choices"][0]["message"].get("content") or ""
                return noi_dung, int((data.get("usage") or {}).get("total_tokens") or 0)
            except urllib.error.HTTPError as e:
                tb = _thong_bao_http(e)
                loi_cuoi = f"HTTP {e.code}: {tb}"
                if _la_key_sai(e.code, tb):
                    raise LoiNguon(f"Key {self.ten_nguon} sai, hết hạn hoặc không có quyền dùng model này ({loi_cuoi})")
                if e.code == 404:
                    if self._chuyen_model(f"không còn model {self.model}"):
                        lan_qua_tai, bo_them, bo_json = 0, False, False
                        continue
                    raise LoiNguon(f"Không còn model {self.model} ({loi_cuoi})")
                if e.code == 413:
                    raise LoiNguon(f"Yêu cầu quá lớn so với giới hạn gói miễn phí ({loi_cuoi})")
                if e.code == 400 and not bo_them and self.them:
                    self.ghi(f"máy chủ không nhận tham số suy luận ({tb[:150]}) — gửi lại không kèm")
                    bo_them = True
                    continue
                if e.code == 400 and not bo_json:
                    self.ghi(f"máy chủ không nhận chế độ JSON ({tb[:150]}) — gửi lại không kèm")
                    bo_json = True
                    continue
                if e.code == 429 or e.code >= 500:
                    if lan_qua_tai < len(cho_qt):
                        cho = cho_qt[lan_qua_tai]
                        if e.code == 429:
                            try:
                                cho = max(cho, min(float(e.headers.get("retry-after") or 0), 90.0))
                            except ValueError:
                                pass
                        lan_qua_tai += 1
                        vi_sao = "chạm giới hạn lượt dùng" if e.code == 429 else f"máy chủ báo lỗi {e.code} (quá tải)"
                        self.ghi(f"{vi_sao} — chờ {cho:.0f} giây rồi thử lại, lần {lan_qua_tai}/{len(cho_qt)} "
                                 f"({tb[:120]})")
                        time.sleep(cho)
                        continue
                    if self._chuyen_model(f"{self.model} vẫn lỗi sau {len(cho_qt)} lần chờ"):
                        lan_qua_tai, bo_them, bo_json = 0, False, False
                        continue
                    raise LoiNguon(f"Vẫn lỗi sau {len(cho_qt)} lần chờ và không còn model dự phòng. "
                                   f"Lỗi cuối: {loi_cuoi}")
                raise LoiNguon(loi_cuoi)
            except (urllib.error.URLError, OSError) as e:
                lan_mang += 1
                loi_cuoi = f"lỗi mạng: {e}"
                if lan_mang > 5:
                    raise LoiNguon(f"Lỗi mạng liên tục. Lỗi cuối: {loi_cuoi}")
                self.ghi(f"{loi_cuoi} — chờ rồi thử lại")
                time.sleep(_cho_loi_mang())
        raise LoiNguon(f"Thất bại sau nhiều lần thử. Lỗi cuối: {loi_cuoi}")


class NguonHunyuan:
    """Hunyuan-MT chạy trên máy qua Ollama: dịch từng câu theo mẫu câu lệnh chính thức của Tencent."""
    la_llm = False

    def __init__(self, nhan: str, goc_ollama: str, model: str):
        self.nhan, self.goc, self.model = nhan, goc_ollama.rstrip("/"), model
        self.nhat_ky: list[str] = []

    @property
    def ten(self) -> str:
        return f"Máy (Ollama) {self.model}"

    def ghi(self, dong: str) -> None:
        self.nhat_ky.append(dong)
        print(f"   [{self.nhan}] {dong}", flush=True)

    def kiem_tra(self) -> None:
        try:
            data = _http(self.goc + "/api/tags", None, cho=10)
        except (urllib.error.URLError, OSError) as e:
            raise LoiNguon(f"Ollama chưa mở (không kết nối được {self.goc}): {e}. Mở ứng dụng Ollama rồi chạy lại.")
        co = {m.get("name", "") for m in data.get("models", [])} | {m.get("model", "") for m in data.get("models", [])}
        if self.model not in co and f"{self.model}:latest" not in co:
            raise LoiNguon(f"Máy chưa có mô hình {self.model}. Mở CMD, gõ:  ollama pull {self.model}  (tải khoảng "
                           "4,6 GB) rồi chạy lại.")

    def dich_cau(self, zh: str, ngu_canh: list[str], thuat_ngu: dict[str, str]) -> tuple[str, int]:
        phan = []
        if thuat_ngu:
            phan.append("参考下面的翻译：\n" + "\n".join(f"{k} 翻译成 {v}" for k, v in thuat_ngu.items()))
        if ngu_canh:
            phan.append("\n".join(ngu_canh))
        if phan:
            prompt = "\n\n".join(phan) + f"\n参考上面的信息，把下面的文本翻译成越南语，注意不需要翻译上文，也不要额外解释：\n{zh}"
        else:
            prompt = f"将以下文本翻译为越南语，注意只需要输出翻译后的结果，不要额外解释：\n\n{zh}"
        body = {"model": self.model, "stream": False, "messages": [{"role": "user", "content": prompt}],
                "options": {"temperature": 0.7, "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05}}
        loi_cuoi = ""
        for _ in range(3):
            try:
                data = _http(self.goc + "/api/chat", None, body, cho=300)
                return (data.get("message") or {}).get("content", "").strip(), \
                    int(data.get("eval_count") or 0) + int(data.get("prompt_eval_count") or 0)
            except urllib.error.HTTPError as e:
                loi_cuoi = f"HTTP {e.code}: {_thong_bao_http(e)}"
                self.ghi(f"Ollama báo lỗi ({loi_cuoi}) — thử lại")
            except (urllib.error.URLError, OSError) as e:
                loi_cuoi = f"lỗi kết nối Ollama: {e}"
                self.ghi(f"{loi_cuoi} — thử lại")
            time.sleep(_cho_loi_mang())
        raise LoiNguon(f"Thất bại sau 3 lần thử. Lỗi cuối: {loi_cuoi}")


def _chon_cau(lines):
    co_chu = [l for l in lines if l.zh.strip() and not l.no_speech]
    if len(co_chu) <= SO_CAU:
        return co_chu, co_chu
    bat_dau = max(0, len(co_chu) // 2 - SO_CAU // 2)
    chon = co_chu[bat_dau:bat_dau + SO_CAU]
    trai, phai = bat_dau, bat_dau + SO_CAU
    tong = sum(len(l.zh) for l in chon)
    while tong < GIOI_HAN_CHU_HO_SO and (trai > 0 or phai < len(co_chu)):
        if trai > 0:
            trai -= 1
            tong += len(co_chu[trai].zh)
        if phai < len(co_chu) and tong < GIOI_HAN_CHU_HO_SO:
            tong += len(co_chu[phai].zh)
            phai += 1
    return chon, co_chu[trai:phai]


def _thoi_luong(l) -> float:
    if l.speak_start is not None and l.speak_end is not None and l.speak_end > l.speak_start:
        return l.speak_end - l.speak_start
    return max(0.3, l.end - l.start)


def _ket_qua_rong(nguon, loi: str = "") -> dict:
    return {"nguon": nguon, "ten": nguon.ten, "ho_so": {}, "ket_qua": {}, "giay": 0.0, "token": 0, "loi": loi}


def chay_llm(nguon: NguonOpenAI, chon, ngu_canh, toi_da: dict[str, int], ten_phim: str) -> dict:
    kq = _ket_qua_rong(nguon)
    t0 = time.time()
    print(f"\n== {nguon.nhan}. {nguon.ten} ==", flush=True)
    try:
        print("   Lượt 1: lập hồ sơ phim...", flush=True)
        nguoi = f"Tên file phim (gợi ý bối cảnh, có thể chứa tên phim/tập): {ten_phim}\n\nLỜI THOẠI:\n" + \
                "\n".join(l.zh for l in ngu_canh)
        noi_dung, tk = nguon.goi(PROMPT_HO_SO, nguoi)
        kq["token"] += tk
        ho_so = _json_tu(noi_dung)
        if not isinstance(ho_so, dict):
            nguon.ghi("hồ sơ phim trả về không đọc được — dịch tiếp với hồ sơ trống")
            ho_so = {}
        kq["ho_so"] = ho_so
        he_thong = PROMPT_DICH.format(ho_so=json.dumps(ho_so, ensure_ascii=False))
        for b in range(0, len(chon), CO_LO):
            lo = chon[b:b + CO_LO]
            print(f"   Lượt 2: dịch câu {b + 1}–{b + len(lo)}...", flush=True)
            truoc = [l for l in chon[:b] if l.id in kq["ket_qua"]][-5:]
            phan = []
            if truoc:
                phan.append("NGỮ CẢNH (đã dịch, chỉ để tham khảo):\n" +
                            "\n".join(f"{l.zh} => {kq['ket_qua'][l.id]['vi']}" for l in truoc))
            phan.append("CẦN DỊCH:\n" + json.dumps([{"id": l.id, "zh": l.zh, "so_tieng_toi_da": toi_da[l.id]}
                                                   for l in lo], ensure_ascii=False))
            for _ in range(2):
                noi_dung, tk = nguon.goi(he_thong, "\n\n".join(phan))
                kq["token"] += tk
                obj = _json_tu(noi_dung)
                for it in (obj.get("lines", []) if isinstance(obj, dict) else []):
                    if isinstance(it, dict) and str(it.get("id", "")).strip() and str(it.get("vi", "")).strip():
                        kq["ket_qua"][str(it["id"]).strip()] = {
                            "vi": str(it["vi"]).strip(), "nguoi_noi": str(it.get("nguoi_noi", "")).strip(),
                            "nguoi_nghe": str(it.get("nguoi_nghe", "")).strip()}
                thieu = sum(1 for l in lo if l.id not in kq["ket_qua"])
                if not thieu:
                    break
                nguon.ghi(f"lô câu {b + 1}–{b + len(lo)}: thiếu {thieu} câu, gửi lại")
    except LoiNguon as e:
        kq["loi"] = str(e)
        print(f"   [{nguon.nhan}] DỪNG: {e}", flush=True)
    kq["giay"] = time.time() - t0
    kq["ten"] = nguon.ten
    if nguon.da_chuyen:
        kq["ghi_chu"] = "Đã chuyển model: " + "; ".join(nguon.da_chuyen)
    return kq


def _thuat_ngu_tu_ho_so(ho_so: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for it in ho_so.get("nhan_vat") or []:
        if isinstance(it, dict) and it.get("ten_trung") and it.get("ten_han_viet"):
            out[str(it["ten_trung"])] = str(it["ten_han_viet"])
    for muc in ("dia_danh", "chuc_tuoc", "thuat_ngu"):
        for it in ho_so.get(muc) or []:
            if isinstance(it, dict) and it.get("zh") and it.get("vi") and not _CJK.search(str(it["vi"])):
                out[str(it["zh"])] = str(it["vi"])
    return out


def chay_hunyuan(nguon: NguonHunyuan, chon, thuat_ngu_day_du: dict[str, str], nguon_ho_so: str) -> dict:
    kq = _ket_qua_rong(nguon)
    kq["ghi_chu"] = (f"Tên riêng/thuật ngữ lấy từ hồ sơ của {nguon_ho_so}" if nguon_ho_so
                     else "Không có hồ sơ của nguồn nào — dịch không kèm tên riêng")
    t0 = time.time()
    print(f"\n== {nguon.nhan}. {nguon.ten} ==", flush=True)
    try:
        nguon.kiem_tra()
        for i, l in enumerate(chon):
            if i % 10 == 0:
                print(f"   Dịch câu {i + 1}–{min(i + 10, len(chon))} (từng câu một, chạy bằng CPU nên chậm)...",
                      flush=True)
            ngu_canh = [x.zh for x in chon[max(0, i - 3):i]]
            thuat_ngu = {k: v for k, v in thuat_ngu_day_du.items() if k in l.zh or any(k in c for c in ngu_canh)}
            vi, tk = nguon.dich_cau(l.zh, ngu_canh, thuat_ngu)
            kq["token"] += tk
            if vi:
                kq["ket_qua"][l.id] = {"vi": vi, "nguoi_noi": "", "nguoi_nghe": ""}
    except LoiNguon as e:
        kq["loi"] = str(e)
        print(f"   [{nguon.nhan}] DỪNG: {e}", flush=True)
    kq["giay"] = time.time() - t0
    return kq


def xuat_excel(duong_dan: Path, chon, toi_da, cac_kq: list[dict], thong_tin: list[str], nguon: Path) -> Path:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from vietdub.core.fileops import ten_khong_trung
    from vietdub.util import fmt_srt_time

    vang, do = PatternFill("solid", fgColor="FFF2CC"), PatternFill("solid", fgColor="F4CCCC")
    dam, xuong = Font(bold=True), Alignment(wrap_text=True, vertical="top")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SO_SANH"
    tieu_de = ["STT", "ID", "THỜI GIAN", "TIẾNG TRUNG", "SỐ TIẾNG TỐI ĐA"]
    for kq in cac_kq:
        n = kq["nguon"].nhan
        tieu_de += [f"{n} — BẢN DỊCH", f"{n} — SỐ TIẾNG", f"{n} — NÓI → NGHE"]
    tieu_de += ["FEN CHẤM (nguồn tốt nhất: " + "/".join(k["nguon"].nhan for k in cac_kq) + ")", "GHI CHÚ"]
    ws.append(tieu_de)
    for c in ws[1]:
        c.font = dam
    for i, l in enumerate(chon, start=1):
        dong = [i, l.id, fmt_srt_time(l.start), l.zh, toi_da[l.id]]
        for kq in cac_kq:
            r = kq["ket_qua"].get(l.id)
            if r:
                dong += [r["vi"], so_tieng(r["vi"]), " → ".join(x for x in (r["nguoi_noi"], r["nguoi_nghe"]) if x)]
            else:
                dong += ["(THIẾU — nguồn này không trả câu này)", 0, ""]
        ws.append(dong + ["", ""])
        for j, kq in enumerate(cac_kq):
            cot = 6 + j * 3
            r = kq["ket_qua"].get(l.id)
            if not r or _CJK.search(r["vi"]):
                ws.cell(row=i + 1, column=cot).fill = do
            elif so_tieng(r["vi"]) > toi_da[l.id]:
                ws.cell(row=i + 1, column=cot + 1).fill = vang
    for k, w in {"A": 5, "B": 6, "C": 13, "D": 30, "E": 9}.items():
        ws.column_dimensions[k].width = w
    for j in range(len(cac_kq)):
        cot = 6 + j * 3
        ws.column_dimensions[get_column_letter(cot)].width = 40
        ws.column_dimensions[get_column_letter(cot + 1)].width = 8
        ws.column_dimensions[get_column_letter(cot + 2)].width = 20
    ws.column_dimensions[get_column_letter(6 + len(cac_kq) * 3)].width = 16
    ws.column_dimensions[get_column_letter(7 + len(cac_kq) * 3)].width = 30
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = xuong
    ws.freeze_panes = "E2"

    tk = wb.create_sheet("TONG_KET")
    tk.append(["VietDubAuto — thử chọn nguồn dịch (phần 2.1)"])
    tk["A1"].font = Font(bold=True, size=13)
    tk.append([f"File nguồn: {nguon.name} — {len(chon)} câu liên tiếp"])
    tk.append([f"Số tiếng tối đa đang TẠM TÍNH theo {TIENG_MOI_GIAY_TAM:g} tiếng/giây × thời lượng nói × 1,1 "
               "(phần 2.3 sẽ đo tốc độ thật của giọng mẫu)."])
    for d in thong_tin:
        tk.append([d])
    tk.append([])
    tk.append(["Nguồn", "Tên", "Thời gian (giây)", "Token", "Câu thiếu", "Câu vượt số tiếng", "Câu còn chữ Hán",
               "Kết quả / lý do lỗi", "Diễn biến khi chạy"])
    for c in tk[tk.max_row]:
        c.font = dam
    for kq in cac_kq:
        thieu = sum(1 for l in chon if l.id not in kq["ket_qua"])
        vuot = sum(1 for l in chon if l.id in kq["ket_qua"] and so_tieng(kq["ket_qua"][l.id]["vi"]) > toi_da[l.id])
        han = sum(1 for l in chon if l.id in kq["ket_qua"] and _CJK.search(kq["ket_qua"][l.id]["vi"]))
        ket = ("LỖI: " + kq["loi"]) if kq["loi"] else "Chạy xong"
        if kq.get("ghi_chu"):
            ket += f" · {kq['ghi_chu']}"
        tk.append([kq["nguon"].nhan, kq["ten"], round(kq["giay"], 1), kq["token"], thieu, vuot, han, ket,
                   "; ".join(kq["nguon"].nhat_ky)])
    tk.append([])
    for d in ["CÁCH CHẤM:",
              "1. Mở sheet SO_SANH, đọc từng câu. Cột 'FEN CHẤM' ghi chữ cái của nguồn dịch tốt nhất câu đó "
              "(hoặc 'hòa').",
              "2. Để ý: xưng hô đúng quan hệ không, tên riêng có đúng Hán-Việt và thống nhất không, câu có dễ hiểu "
              "khi đọc thành tiếng không, có dùng từ hiện đại trong phim cổ trang không.",
              "3. Ô SỐ TIẾNG tô vàng = vượt số tiếng tối đa. Ô BẢN DỊCH tô đỏ = thiếu câu hoặc còn chữ Hán.",
              "4. Sheet HO_SO_... cho thấy mỗi nguồn hiểu bối cảnh, nhân vật, xưng hô của phim ra sao.",
              "5. Cột 'Thời gian' cho biết nguồn nào nhanh/chậm trên máy fen (nguồn D chạy hoàn toàn trên máy).",
              "6. Chọn xong, nhắn tui (hoặc gửi file này để tui tổng hợp)."]:
        tk.append([d])
    for k, w in {"A": 8, "B": 36, "C": 10, "D": 9, "E": 9, "F": 10, "G": 10, "H": 60, "I": 70}.items():
        tk.column_dimensions[k].width = w
    for row in tk.iter_rows(min_row=1):
        for c in row:
            c.alignment = xuong

    for kq in cac_kq:
        if not kq["nguon"].la_llm:
            continue
        hs = wb.create_sheet(f"HO_SO_{kq['nguon'].nhan}")
        h = kq["ho_so"] or {}
        hs.append(["Nguồn", kq["ten"]])
        hs.append(["Thể loại", json.dumps(h.get("the_loai", ""), ensure_ascii=False)])
        hs.append(["Thời đại", json.dumps(h.get("thoi_dai", ""), ensure_ascii=False)])
        for muc, cot in (("nhan_vat", ["ten_trung", "ten_han_viet", "gioi_tinh", "than_phan", "tuoi_tuong_doi"]),
                         ("xung_ho", ["nguoi_noi", "nguoi_nghe", "tu_xung", "goi_doi_phuong", "bang_chung"]),
                         ("dia_danh", ["zh", "vi"]), ("chuc_tuoc", ["zh", "vi"]), ("thuat_ngu", ["zh", "vi"])):
            hs.append([])
            hs.append([muc.upper()] + cot)
            hs.cell(row=hs.max_row, column=1).font = dam
            ds = h.get(muc) or []
            for it in ds if isinstance(ds, list) else []:
                if isinstance(it, dict):
                    hs.append([""] + [str(it.get(k, "")) for k in cot])
        hs.column_dimensions["A"].width = 14
        for k in "BCDEF":
            hs.column_dimensions[k].width = 24

    dich = ten_khong_trung(duong_dan.parent, duong_dan.name) if duong_dan.exists() else duong_dan
    wb.save(dich)
    return dich


MAU_BI_MAT = """# File cất KEY của VietDubAuto. KHÔNG gửi file này qua chat, KHÔNG đưa lên GitHub (đã được chặn sẵn).
# Dán key vào GIỮA 2 dấu ngoặc kép, lưu file lại (Ctrl+S).
# Key Gemini: tạo miễn phí ở aistudio.google.com (đăng nhập tài khoản Google -> Get API key).
# Key Groq: để trống thì công cụ dùng key Groq có sẵn trong config.yaml.
gemini_api_key: ""
groq_api_key: ""
"""


def _doc_bi_mat(thu_muc: Path) -> dict:
    p = thu_muc / "bi_mat.yaml"
    if not p.exists():
        try:
            p.write_text(MAU_BI_MAT, encoding="utf-8")
            print(f"Đã tạo file mẫu {p.name} trong thư mục này — mở bằng Notepad để dán key Gemini.\n")
        except OSError:
            pass
        return {}
    import yaml
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except Exception as e:
        print(f"Lưu ý: không đọc được bi_mat.yaml ({e}) — bỏ qua file này.")
        return {}


def _chon_gemini(goc: str, key: str, ghi) -> list[str]:
    """Danh sách model Gemini Flash theo thứ tự thử: bản chính thức mới nhất → bản chính thức cũ hơn →
    bản xem trước → bản Flash-Lite (nhẹ hơn, dùng khi mọi bản kia đều quá tải)."""
    try:
        data = _http(goc + "/models", key, cho=30)
        ids = [str(m.get("id", "")).split("/")[-1] for m in data.get("data", [])]
    except urllib.error.HTTPError as e:
        tb = _thong_bao_http(e)
        if _la_key_sai(e.code, tb):
            raise LoiNguon(f"Key Gemini sai hoặc chưa bật (HTTP {e.code}: {tb})")
        ghi(f"không lấy được danh sách model Gemini (HTTP {e.code}) — dùng mặc định {GEMINI_MAC_DINH}")
        return [GEMINI_MAC_DINH]
    except (urllib.error.URLError, OSError) as e:
        ghi(f"không lấy được danh sách model Gemini ({e}) — dùng mặc định {GEMINI_MAC_DINH}")
        return [GEMINI_MAC_DINH]
    bo = ("image", "tts", "audio", "live", "embedding", "thinking", "exp", "native")
    ung = [i for i in ids if i.startswith("gemini-") and "flash" in i and not any(x in i for x in bo)]

    def khoa(i: str):
        m = re.match(r"gemini-(\d+)(?:\.(\d+))?", i)
        so = (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)
        nhom = 2 if "lite" in i else (1 if "preview" in i else 0)
        return (nhom, (-so[0], -so[1]), len(i), i)

    ung = sorted(set(ung), key=khoa)
    if not ung:
        ghi(f"không thấy model Gemini Flash trong danh sách — dùng mặc định {GEMINI_MAC_DINH}")
        return [GEMINI_MAC_DINH]
    return ung


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="tools.thu_model")
    ap.add_argument("file", nargs="?", help="file .loi_thoai.xlsx (để trống: lấy file mới nhất trong Video thành phẩm)")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--gemini-model", default="")
    ap.add_argument("--hunyuan-model", default="")
    ap.add_argument("--tieng-moi-giay", type=float, default=TIENG_MOI_GIAY_TAM)
    a = ap.parse_args(argv)

    from vietdub.config import load_config
    from vietdub.script_io import load_script

    print("=== VietDubAuto — thử chọn nguồn dịch (4 nguồn) ===")
    print("(Key đọc từ bi_mat.yaml / config.yaml, chỉ gửi tới đúng nhà cung cấp, không hiện ra màn hình)\n")
    try:
        cfg = load_config(a.config)
    except Exception as e:
        print(f"LỖI: không đọc được {a.config}: {e}")
        return 1
    bm = _doc_bi_mat(Path(a.config).resolve().parent)
    key_groq = str(bm.get("groq_api_key") or cfg["translate"].get("groq_api_key") or "").strip()
    key_gemini = str(bm.get("gemini_api_key") or cfg["translate"].get("gemini_api_key") or "").strip()

    if a.file:
        nguon_file = Path(a.file)
    else:
        ds = sorted(cfg["output_dir"].glob("*.loi_thoai.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not ds:
            print("LỖI: không thấy file .loi_thoai.xlsx nào trong 'Video thành phẩm'. Kéo-thả file đó lên "
                  "THU_MODEL.bat.")
            return 1
        nguon_file = ds[0]
    if not nguon_file.exists():
        print(f"LỖI: không thấy file {nguon_file}")
        return 1
    try:
        lines = load_script(nguon_file)
    except Exception as e:
        print(f"LỖI: không đọc được {nguon_file.name}: {e}")
        return 1
    chon, ngu_canh = _chon_cau(lines)
    if len(chon) < 10:
        print(f"LỖI: file chỉ có {len(chon)} câu tiếng Trung — cần ít nhất 10 câu để so sánh.")
        return 1
    toi_da = {l.id: max(1, math.floor(_thoi_luong(l) * a.tieng_moi_giay * 1.1)) for l in chon}
    ten_phim = re.sub(r"\.loi_thoai$", "", nguon_file.stem)
    print(f"File: {nguon_file.name} — lấy {len(chon)} câu liên tiếp.")

    goc_groq = os.environ.get("VIETDUB_GROQ_URL", "https://api.groq.com/openai/v1").rstrip("/")
    goc_gemini = os.environ.get("VIETDUB_GEMINI_URL",
                                "https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")
    goc_ollama = str(cfg["translate"].get("ollama_url") or "http://localhost:11434")
    thong_tin: list[str] = []
    cac_kq: list[dict] = []

    def bao(dong: str) -> None:
        thong_tin.append(dong)
        print(dong, flush=True)

    # ---- A, B: Groq ----
    con_groq: list[str] = []
    if not key_groq:
        bao("Groq: chưa có key — bỏ qua A, B.")
    else:
        try:
            data = _http(goc_groq + "/models", key_groq, cho=30)
            con_groq = sorted(m.get("id", "") for m in data.get("data", []) if m.get("id"))
            bao("Model Groq còn hoạt động: " + ", ".join(con_groq))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                bao("Groq: key sai hoặc đã bị thu hồi — bỏ qua A, B.")
            else:
                bao(f"Groq: không lấy được danh sách model (HTTP {e.code}) — vẫn thử A, B.")
                con_groq = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
        except (urllib.error.URLError, OSError) as e:
            bao(f"Groq: không kết nối được ({e}) — bỏ qua A, B.")
    for nhan, model, them in (
            ("A", "openai/gpt-oss-120b", {"reasoning_effort": MUC_SUY_LUAN, "include_reasoning": False}),
            ("B", "qwen/qwen3.8-27b", {"reasoning_effort": MUC_SUY_LUAN, "reasoning_format": "hidden"})):
        n = NguonOpenAI(nhan, "Groq", goc_groq, key_groq, model, them)
        if not con_groq:
            cac_kq.append(_ket_qua_rong(n, "Không dùng được Groq (xem dòng thông tin phía trên)"))
        elif model not in con_groq:
            cac_kq.append(_ket_qua_rong(n, "Groq hiện không còn model này"))
        else:
            cac_kq.append(chay_llm(n, chon, ngu_canh, toi_da, ten_phim))

    # ---- C: Gemini ----
    ngc = NguonOpenAI("C", "Gemini", goc_gemini, key_gemini, a.gemini_model or GEMINI_MAC_DINH,
                      {"reasoning_effort": MUC_SUY_LUAN})
    if not key_gemini:
        cac_kq.append(_ket_qua_rong(ngc, "Chưa có key Gemini — tạo miễn phí ở aistudio.google.com rồi ghi vào "
                                         "bi_mat.yaml (dòng gemini_api_key)"))
    else:
        try:
            ds = _chon_gemini(goc_gemini, key_gemini, ngc.ghi)
            ngc.model = a.gemini_model or ds[0]
            ngc.du_phong = [m for m in ds if m != ngc.model]
            bao(f"Gemini: bắt đầu bằng {ngc.model}; dự phòng khi quá tải: {', '.join(ngc.du_phong) or '(không có)'} "
                "(gói miễn phí: Google dùng dữ liệu gửi lên để cải thiện sản phẩm).")
            cac_kq.append(chay_llm(ngc, chon, ngu_canh, toi_da, ten_phim))
        except LoiNguon as e:
            cac_kq.append(_ket_qua_rong(ngc, str(e)))

    # ---- D: Hunyuan trên máy ----
    nhd = NguonHunyuan("D", goc_ollama, a.hunyuan_model or HUNYUAN_MAC_DINH)
    thuat_ngu, nguon_ho_so = {}, ""
    for kq in sorted((k for k in cac_kq if k["ho_so"]), key=lambda k: {"C": 0, "A": 1, "B": 2}.get(k["nguon"].nhan, 9)):
        thuat_ngu = _thuat_ngu_tu_ho_so(kq["ho_so"])
        if thuat_ngu:
            nguon_ho_so = kq["ten"]
            break
    cac_kq.append(chay_hunyuan(nhd, chon, thuat_ngu, nguon_ho_so))

    dich = xuat_excel(Path.cwd() / "so_sanh_model.xlsx", chon, toi_da, cac_kq, thong_tin, nguon_file)
    print("\n=== TÓM TẮT ===")
    for kq in cac_kq:
        trang_thai = f"LỖI: {kq['loi']}" if kq["loi"] else f"xong {len(kq['ket_qua'])}/{len(chon)} câu"
        print(f"  {kq['nguon'].nhan}. {kq['ten']}: {trang_thai} ({kq['giay']:.0f} giây)")
    print(f"\nMở file: {dich}")
    print("Đọc sheet SO_SANH và TONG_KET, rồi nhắn tui nguồn fen chọn.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
