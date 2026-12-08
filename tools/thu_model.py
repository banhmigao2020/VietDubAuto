"""Thử chọn model Groq (phần 2.1 kế hoạch GĐ2 — điểm Q6 bản mô tả).

Lấy 50 câu liên tiếp từ một file .loi_thoai.xlsx, cho từng model làm đúng 2 lượt như thiết kế (lập HỒ SƠ PHIM rồi
DỊCH theo lô), xuất bảng so sánh so_sanh_model.xlsx để fen đọc và chọn model.

Chạy:  THU_MODEL.bat  (kéo-thả file .loi_thoai.xlsx lên file .bat, hoặc để trống: tự lấy file mới nhất trong
"Video thành phẩm").  API key đọc từ config.yaml trên máy — không bao giờ in ra màn hình.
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

UNG_VIEN = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
DU_PHONG = "openai/gpt-oss-20b"
SO_CAU, CO_LO = 50, 25
TIENG_MOI_GIAY_TAM = 5.0        # TẠM TÍNH — phần 2.3 sẽ thay bằng tốc độ đo thật từ giọng mẫu của fen
GIOI_HAN_CHU_HO_SO = 2500       # số chữ Hán tối đa gửi cho lượt hồ sơ (giới hạn 8.000 token/phút của gói miễn phí)

PROMPT_HO_SO = """Bạn là trưởng nhóm biên dịch phim Trung Quốc sang tiếng Việt để lồng tiếng.
Đọc lời thoại tiếng Trung bên dưới (một đoạn của phim) và lập HỒ SƠ PHIM. Chưa dịch câu nào.
1. the_loai: chọn từ [hiện đại, cung đình, gia đấu, quyền thần, giang hồ, tiên hiệp, xuyên không, dân quốc, khác]; được chọn nhiều.
2. thoi_dai: triều đại/thời kỳ + BẰNG CHỨNG là từ ngữ trong lời thoại (vd 官家 → Tống). Không đủ bằng chứng thì ghi "không rõ", không được đoán.
3. nhan_vat: [{ten_trung, ten_han_viet (âm Hán-Việt chuẩn), gioi_tinh, than_phan, tuoi_tuong_doi}].
4. xung_ho: [{nguoi_noi, nguoi_nghe, tu_xung, goi_doi_phuong, bang_chung}].
5. dia_danh, chuc_tuoc, thuat_ngu: [{zh, vi}].
Chỉ trả về một đối tượng JSON với đúng các khóa trên, không thêm chữ nào khác."""

PROMPT_DICH = """Bạn là biên dịch viên lồng tiếng phim Trung Quốc cho khán giả Việt Nam.
HỒ SƠ PHIM (bắt buộc tuân theo): {ho_so}
QUY TẮC:
1. Dịch thoát ý, nói tự nhiên khi đọc thành tiếng; hạn chế ẩn dụ, điển tích — nói thẳng ý thật.
2. Giọng văn đúng thể loại/thời đại trong hồ sơ: hiện đại không dùng từ cổ; cổ trang không dùng từ hiện đại;
   xuyên không làm theo ghi chú trong hồ sơ.
3. Xác định người nói và người nghe từ ngữ cảnh, dùng đúng bảng xung_ho. Cặp chưa có trong bảng:
   suy theo thân phận và tuổi, rồi giữ nhất quán.
4. Tên người, địa danh, chức tước: viết ĐÚNG như hồ sơ.
5. Mỗi câu không vượt so_tieng_toi_da (số chữ cách nhau bởi dấu cách); thiếu chỗ thì bỏ từ đệm, giữ ý chính.
6. Từ lặp trong tiếng Trung (好好好, 对对对): dịch một lần, trừ khi lặp mang nghĩa.
7. Viết cho máy đọc: số viết bằng chữ, không ngoặc, không chú thích, không viết tắt, không ghi tên người nói.
8. Không sót chữ Hán. Đủ mọi id, đúng thứ tự, không gộp hay tách câu.
Chỉ trả về JSON: {{"lines":[{{"id":"","nguoi_noi":"","nguoi_nghe":"","vi":""}}]}}"""

_CJK = re.compile(r"[㐀-鿿豈-﫿]")


class LoiGroq(Exception):
    pass


def so_tieng(s: str) -> int:
    return sum(1 for w in (s or "").split() if re.search(r"\w", w))


def _json_tu(text: str):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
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


def _goc_groq() -> str:
    return os.environ.get("VIETDUB_GROQ_URL", "https://api.groq.com/openai/v1").rstrip("/")


def _http(phuong_thuc: str, duong: str, key: str, body: dict | None = None, cho: float = 120):
    req = urllib.request.Request(_goc_groq() + duong, method=phuong_thuc,
                                 data=json.dumps(body).encode("utf-8") if body is not None else None,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                          "User-Agent": "VietDubAuto-thu-model"})
    with urllib.request.urlopen(req, timeout=cho) as r:
        return json.loads(r.read().decode("utf-8")), dict(r.headers)


def _thong_bao_http(e: urllib.error.HTTPError) -> str:
    try:
        noi_dung = e.read().decode("utf-8", "replace")
        noi_dung = json.loads(noi_dung).get("error", {}).get("message", noi_dung)
    except Exception:
        noi_dung = ""
    return str(noi_dung)[:300]


def danh_sach_model(key: str) -> list[str]:
    try:
        data, _ = _http("GET", "/models", key, cho=30)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise LoiGroq("Key Groq sai hoặc đã bị thu hồi. Vào console.groq.com → API Keys tạo key mới, dán vào "
                          "dòng groq_api_key trong config.yaml.")
        raise LoiGroq(f"Groq báo lỗi {e.code} khi hỏi danh sách model: {_thong_bao_http(e)}")
    except (urllib.error.URLError, OSError) as e:
        raise LoiGroq(f"Không kết nối được Groq (mất mạng?): {e}")
    return sorted(m.get("id", "") for m in data.get("data", []) if m.get("id"))


def goi(key: str, model: str, system: str, user: str, nhat_ky: list[str]) -> tuple[str, int]:
    """Gọi một lần, tự chờ khi chạm giới hạn lượt dùng. Trả (nội dung, số token)."""
    them = {}
    if model.startswith("openai/gpt-oss"):
        them = {"reasoning_effort": "low", "include_reasoning": False}
    elif model.startswith("qwen/"):
        them = {"reasoning_effort": "low", "reasoning_format": "hidden"}
    body = {"model": model, "temperature": 0.3, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], **them}
    da_bo_them = False
    for lan in range(8):
        try:
            data, _ = _http("POST", "/chat/completions", key, body)
            noi_dung = data["choices"][0]["message"].get("content") or ""
            return noi_dung, int((data.get("usage") or {}).get("total_tokens") or 0)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    cho = float(e.headers.get("retry-after") or 20)
                except ValueError:
                    cho = 20.0
                cho = min(max(cho, 1.0), 90.0)
                print(f"   Groq báo chạm giới hạn lượt dùng ({model}) — chờ {cho:.0f} giây rồi thử lại...", flush=True)
                nhat_ky.append(f"{model}: chạm giới hạn, chờ {cho:.0f}s")
                time.sleep(cho)
                continue
            tb = _thong_bao_http(e)
            if e.code in (401, 403):
                raise LoiGroq("Key Groq sai hoặc đã bị thu hồi (tạo key mới trên console.groq.com).")
            if e.code == 404:
                raise LoiGroq(f"Groq không còn model {model}.")
            if e.code == 413:
                raise LoiGroq(f"Yêu cầu quá lớn so với giới hạn của gói miễn phí ({model}): {tb}")
            if e.code == 400 and them and not da_bo_them:
                nhat_ky.append(f"{model}: Groq không nhận tham số suy luận ({tb}) — gửi lại không kèm")
                for k in them:
                    body.pop(k, None)
                da_bo_them = True
                continue
            if e.code >= 500:
                time.sleep(5)
                continue
            raise LoiGroq(f"Groq báo lỗi {e.code} ({model}): {tb}")
        except (urllib.error.URLError, OSError) as e:
            nhat_ky.append(f"{model}: lỗi mạng {e}, thử lại")
            time.sleep(5)
    raise LoiGroq(f"Gọi {model} thất bại sau nhiều lần thử")


def _chon_cau(lines):
    co_chu = [l for l in lines if l.zh.strip() and not l.no_speech]
    if len(co_chu) <= SO_CAU:
        return co_chu, co_chu
    bat_dau = max(0, len(co_chu) // 2 - SO_CAU // 2)                 # 50 câu liên tiếp ở khoảng giữa phim
    chon = co_chu[bat_dau:bat_dau + SO_CAU]
    # ngữ cảnh cho hồ sơ phim: mở rộng hai phía quanh đoạn được chọn tới khi đủ giới hạn chữ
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


def chay_mot_model(key: str, model: str, chon, ngu_canh, toi_da: dict[str, int]) -> dict:
    nhat_ky: list[str] = []
    t0, token = time.time(), 0
    print(f"\n== {model} ==", flush=True)
    print("   Lượt 1: lập hồ sơ phim...", flush=True)
    noi_dung, tk = goi(key, model, PROMPT_HO_SO, "\n".join(l.zh for l in ngu_canh), nhat_ky)
    token += tk
    ho_so = _json_tu(noi_dung)
    if not isinstance(ho_so, dict):
        nhat_ky.append("Hồ sơ phim trả về không đọc được — dịch tiếp với hồ sơ trống")
        ho_so = {}
    he_thong = PROMPT_DICH.format(ho_so=json.dumps(ho_so, ensure_ascii=False))
    ket_qua: dict[str, dict] = {}
    for b in range(0, len(chon), CO_LO):
        lo = chon[b:b + CO_LO]
        print(f"   Lượt 2: dịch câu {b + 1}–{b + len(lo)}...", flush=True)
        truoc = [l for l in chon[:b] if l.id in ket_qua][-5:]
        phan = []
        if truoc:
            phan.append("NGỮ CẢNH (đã dịch, chỉ để tham khảo):\n" +
                        "\n".join(f"{l.zh} => {ket_qua[l.id]['vi']}" for l in truoc))
        phan.append("CẦN DỊCH:\n" + json.dumps([{"id": l.id, "zh": l.zh, "so_tieng_toi_da": toi_da[l.id]}
                                               for l in lo], ensure_ascii=False))
        for lan in range(2):
            noi_dung, tk = goi(key, model, he_thong, "\n\n".join(phan), nhat_ky)
            token += tk
            obj = _json_tu(noi_dung)
            ds = obj.get("lines", []) if isinstance(obj, dict) else []
            for it in ds:
                if isinstance(it, dict) and str(it.get("id", "")).strip() and str(it.get("vi", "")).strip():
                    ket_qua[str(it["id"]).strip()] = {"vi": str(it["vi"]).strip(),
                                                      "nguoi_noi": str(it.get("nguoi_noi", "")).strip(),
                                                      "nguoi_nghe": str(it.get("nguoi_nghe", "")).strip()}
            if all(l.id in ket_qua for l in lo):
                break
            nhat_ky.append(f"Lô {b + 1}: thiếu {sum(1 for l in lo if l.id not in ket_qua)} câu, gửi lại")
    return {"model": model, "ho_so": ho_so, "ket_qua": ket_qua, "giay": time.time() - t0, "token": token,
            "nhat_ky": nhat_ky}


def _ten_ngan(model: str) -> str:
    return model.split("/")[-1]


def xuat_excel(duong_dan: Path, chon, toi_da, cac_kq: list[dict], con_song: list[str], nguon: Path) -> Path:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from vietdub.core.fileops import ten_khong_trung
    from vietdub.util import fmt_srt_time

    vang = PatternFill("solid", fgColor="FFF2CC")
    do = PatternFill("solid", fgColor="F4CCCC")
    dam = Font(bold=True)
    xuong = Alignment(wrap_text=True, vertical="top")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SO_SANH"
    tieu_de = ["STT", "ID", "THỜI GIAN", "TIẾNG TRUNG", "SỐ TIẾNG TỐI ĐA"]
    for kq in cac_kq:
        n = _ten_ngan(kq["model"])
        tieu_de += [f"{n} — BẢN DỊCH", f"{n} — SỐ TIẾNG", f"{n} — NÓI → NGHE"]
    tieu_de += ["FEN CHẤM (A / B / hòa)", "GHI CHÚ"]
    ws.append(tieu_de)
    for c in ws[1]:
        c.font = dam
    for i, l in enumerate(chon, start=1):
        dong = [i, l.id, fmt_srt_time(l.start), l.zh, toi_da[l.id]]
        for kq in cac_kq:
            r = kq["ket_qua"].get(l.id)
            if r:
                nn = " → ".join(x for x in (r["nguoi_noi"], r["nguoi_nghe"]) if x)
                dong += [r["vi"], so_tieng(r["vi"]), nn]
            else:
                dong += ["(THIẾU — model không trả câu này)", 0, ""]
        dong += ["", ""]
        ws.append(dong)
        for j, kq in enumerate(cac_kq):
            cot_dich = 6 + j * 3
            o_dich, o_so = ws.cell(row=i + 1, column=cot_dich), ws.cell(row=i + 1, column=cot_dich + 1)
            r = kq["ket_qua"].get(l.id)
            if not r or _CJK.search(r["vi"]):
                o_dich.fill = do
            elif so_tieng(r["vi"]) > toi_da[l.id]:
                o_so.fill = vang
    rong = {"A": 5, "B": 6, "C": 13, "D": 34, "E": 9}
    for k, w in rong.items():
        ws.column_dimensions[k].width = w
    for j in range(len(cac_kq)):
        cot = 6 + j * 3
        ws.column_dimensions[openpyxl.utils.get_column_letter(cot)].width = 46
        ws.column_dimensions[openpyxl.utils.get_column_letter(cot + 1)].width = 9
        ws.column_dimensions[openpyxl.utils.get_column_letter(cot + 2)].width = 22
    ws.column_dimensions[openpyxl.utils.get_column_letter(6 + len(cac_kq) * 3)].width = 14
    ws.column_dimensions[openpyxl.utils.get_column_letter(7 + len(cac_kq) * 3)].width = 30
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = xuong
    ws.freeze_panes = "E2"

    tk = wb.create_sheet("TONG_KET")
    tk.append(["VietDubAuto — thử chọn model Groq (phần 2.1)"])
    tk["A1"].font = Font(bold=True, size=13)
    tk.append([f"File nguồn: {nguon.name} — {len(chon)} câu liên tiếp ở khoảng giữa phim"])
    tk.append([f"Số tiếng tối đa đang TẠM TÍNH theo {TIENG_MOI_GIAY_TAM:g} tiếng/giây × thời lượng nói × 1,1 "
               "(phần 2.3 sẽ đo tốc độ thật của giọng mẫu)."])
    tk.append(["Model Groq còn hoạt động: " + ", ".join(con_song)])
    tk.append([])
    tk.append(["Model", "Thời gian (giây)", "Token đã dùng", "Câu thiếu", "Câu vượt số tiếng", "Câu còn chữ Hán",
               "Ghi chú khi chạy"])
    for c in tk[6]:
        c.font = dam
    for kq in cac_kq:
        thieu = sum(1 for l in chon if l.id not in kq["ket_qua"])
        vuot = sum(1 for l in chon if l.id in kq["ket_qua"] and so_tieng(kq["ket_qua"][l.id]["vi"]) > toi_da[l.id])
        han = sum(1 for l in chon if l.id in kq["ket_qua"] and _CJK.search(kq["ket_qua"][l.id]["vi"]))
        tk.append([kq["model"], round(kq["giay"], 1), kq["token"], thieu, vuot, han, "; ".join(kq["nhat_ky"])])
    tk.append([])
    ab = ", ".join(f"{chu} = {kq['model']}" for chu, kq in zip("AB", cac_kq))
    for dong in ["CÁCH CHẤM:",
                 f"1. Mở sheet SO_SANH, đọc từng câu. Cột 'FEN CHẤM' ghi A, B hoặc hòa ({ab}).",
                 "2. Để ý: xưng hô có đúng quan hệ không, tên riêng có thống nhất không, câu có dễ hiểu khi đọc thành tiếng không.",
                 "3. Ô SỐ TIẾNG tô vàng = vượt số tiếng tối đa (đọc sẽ phải nhanh). Ô BẢN DỊCH tô đỏ = thiếu câu hoặc còn chữ Hán.",
                 "4. Xem thêm sheet HO_SO_... để biết mỗi model hiểu bối cảnh, nhân vật, xưng hô của phim ra sao.",
                 "5. Chọn xong, nhắn tui tên model (hoặc gửi file này nếu muốn tui tổng hợp điểm)."]:
        tk.append([dong])
    tk.column_dimensions["A"].width = 30
    for k in "BCDEF":
        tk.column_dimensions[k].width = 16
    tk.column_dimensions["G"].width = 60

    for kq in cac_kq:
        hs = wb.create_sheet(("HO_SO_" + _ten_ngan(kq["model"]))[:31])
        h = kq["ho_so"] or {}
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


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="tools.thu_model")
    ap.add_argument("file", nargs="?", help="file .loi_thoai.xlsx (để trống: lấy file mới nhất trong Video thành phẩm)")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--models", default=",".join(UNG_VIEN))
    ap.add_argument("--tieng-moi-giay", type=float, default=TIENG_MOI_GIAY_TAM)
    a = ap.parse_args(argv)

    from vietdub.config import load_config
    from vietdub.script_io import load_script

    print("=== VietDubAuto — thử chọn model Groq ===")
    print("(API key đọc từ config.yaml, chỉ gửi tới Groq, không hiện ra màn hình)\n")
    try:
        cfg = load_config(a.config)
    except Exception as e:
        print(f"LỖI: không đọc được {a.config}: {e}")
        return 1
    key = str(cfg["translate"].get("groq_api_key") or "").strip()
    if not key:
        print("LỖI: chưa có API key Groq. Mở config.yaml, dán key vào dòng groq_api_key rồi chạy lại.")
        return 1

    if a.file:
        nguon = Path(a.file)
    else:
        ds = sorted(cfg["output_dir"].glob("*.loi_thoai.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not ds:
            print("LỖI: không thấy file .loi_thoai.xlsx nào trong 'Video thành phẩm'. Kéo-thả file đó lên "
                  "THU_MODEL.bat.")
            return 1
        nguon = ds[0]
    if not nguon.exists():
        print(f"LỖI: không thấy file {nguon}")
        return 1
    try:
        lines = load_script(nguon)
    except Exception as e:
        print(f"LỖI: không đọc được {nguon.name}: {e}")
        return 1
    chon, ngu_canh = _chon_cau(lines)
    if len(chon) < 10:
        print(f"LỖI: file chỉ có {len(chon)} câu tiếng Trung — cần ít nhất 10 câu để so sánh.")
        return 1
    toi_da = {l.id: max(1, math.floor(_thoi_luong(l) * a.tieng_moi_giay * 1.1)) for l in chon}
    print(f"File: {nguon.name} — lấy {len(chon)} câu liên tiếp ở khoảng giữa phim.")

    try:
        con_song = danh_sach_model(key)
    except LoiGroq as e:
        print(f"LỖI: {e}")
        return 1
    muon = [m.strip() for m in a.models.split(",") if m.strip()]
    dung = [m for m in muon if m in con_song]
    for m in muon:
        if m not in con_song:
            print(f"Lưu ý: Groq hiện không còn model {m}.")
    if len(dung) < 2 and DU_PHONG in con_song and DU_PHONG not in dung:
        dung.append(DU_PHONG)
        print(f"Dùng thêm {DU_PHONG} để có 2 model so sánh.")
    if not dung:
        print("LỖI: không còn model nào trong danh sách thử. Model Groq hiện có: " + ", ".join(con_song))
        return 1

    cac_kq = []
    for m in dung:
        try:
            cac_kq.append(chay_mot_model(key, m, chon, ngu_canh, toi_da))
        except LoiGroq as e:
            print(f"   LỖI với {m}: {e}")
            cac_kq.append({"model": m, "ho_so": {}, "ket_qua": {}, "giay": 0, "token": 0, "nhat_ky": [str(e)]})

    dich = xuat_excel(Path.cwd() / "so_sanh_model.xlsx", chon, toi_da, cac_kq, con_song, nguon)
    print(f"\nXONG. Mở file: {dich}")
    print("Đọc sheet SO_SANH và TONG_KET, rồi nhắn tui model fen chọn.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
