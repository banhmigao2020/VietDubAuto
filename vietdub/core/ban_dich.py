"""Nhận bản dịch từ ngoài (ChatGPT / Claude) — mục 8.1, 8.3, 8.6 bản mô tả (GĐ2 phần 2.4).

- doc_file: đọc một file trong `2. Da dich` (Excel bất kỳ tên / sheet; hoặc .txt dạng `ID | câu`, `ID. câu`,
  `ID: câu`, `ID<Tab>câu`, bảng markdown `| ID | câu |`). Dòng không bắt đầu bằng số thì bỏ qua (lời chào của AI).
- nhan_ra: file này là bản dịch của video nào (mã phim → tên file → nội dung). Không chắc thì KHÔNG đoán.
- kiem_tra: lỗi nặng (chưa chạy lượt 2) / thiếu câu (chờ tiếp) / cảnh báo (vẫn chạy, ghi báo cáo).
Từ file trả về chỉ lấy ID và tiếng Việt — thời gian, hộp che, mốc nói luôn lấy từ VietDub.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .bang_cau import chuan_hoa_loi_doc, dem_so_tieng

# mã phim: [VD0001], VD0001 ..., VD0001_ten_file (09/12: '_' dính liền mã trước đây không nhận ra)
MA_RE = re.compile(r"(?<![A-Za-z0-9])(VD\d{4})(?!\d)", re.IGNORECASE)
# câu fen / AI cố ý bỏ (watermark, quảng cáo, không phải lời thoại): không lồng tiếng, không phụ đề, giữ tiếng gốc
CAU_BO = "[BỎ]"
_BO_RE = re.compile(r"^\s*[\[(<]\s*(bỏ|bo|bỏ qua|bo qua|skip)\s*[\])>]\s*$", re.IGNORECASE)
# 10/12: AI khác hay ghi trơn "Bỏ" (không ngoặc) cho dòng watermark — cả ô chỉ có đúng chữ đó cũng tính là bỏ
_BO_TRON_RE = re.compile(r"^\s*(bỏ|bỏ qua|skip)\s*$", re.IGNORECASE)


def la_cau_bo(vi) -> bool:
    import unicodedata
    t = unicodedata.normalize("NFC", str(vi or ""))
    return bool(_BO_RE.match(t) or _BO_TRON_RE.match(t))
_HAN = re.compile(r"[㐀-鿿]")
DUOI_NHAN = {".xlsx", ".xlsm", ".txt", ".md", ".csv"}
TEN_COT_VI = {"TIENG_VIET", "TIENGVIET", "BAN_DICH", "BANDICH", "VI", "VIET", "VIETNAMESE", "DICH",
              "CAU_TIENG_VIET", "LOI_VIET", "TIENG_VIET_DICH"}
TEN_COT_ID = {"ID", "STT", "SO", "SO_THU_TU", "MA_CAU"}


def bo_dau(s: str) -> str:
    s = str(s or "").replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _ten_cot(v) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", bo_dau(str(v or "")).upper()).strip("_")


def la_file_nhan(p: Path) -> bool:
    """File trong `2. Da dich` có cần đọc không (bỏ file tạm của Excel / trình duyệt, báo cáo do VietDub tạo)."""
    ten = p.name.lower()
    return (p.is_file() and p.suffix.lower() in DUOI_NHAN and not ten.startswith(("~$", ".")) and
            not ten.endswith((".kiem_tra.xlsx",)) and not ten.startswith("_vietdub"))


@dataclass
class DocKetQua:
    ten: str
    dong: list[tuple[int, str, str]] = field(default_factory=list)   # (ID, tiếng Việt, tiếng Trung nếu có)
    ma: set[str] = field(default_factory=set)
    loi: list[str] = field(default_factory=list)                     # lỗi nặng của chính file này
    khoa: bool = False                                               # file đang bị khóa (đang mở / đang ghi)


def _doc_xlsx(p: Path, kq: DocKetQua) -> None:
    import openpyxl
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    try:
        tot = None
        for ws in wb.worksheets:
            hang = list(ws.iter_rows(values_only=True))
            for r in hang[:200]:                                      # mã phim có thể nằm ở THONG_TIN / HUONG_DAN
                for v in r or ():
                    if v and isinstance(v, str):
                        kq.ma.update(m.upper() for m in MA_RE.findall(v))
            for i, r in enumerate(hang[:6]):
                ten = [_ten_cot(v) for v in (r or ())]
                if any(t in TEN_COT_ID for t in ten) and any(t in TEN_COT_VI for t in ten):
                    c_id = next(j for j, t in enumerate(ten) if t in TEN_COT_ID)
                    c_vi = next(j for j, t in enumerate(ten) if t in TEN_COT_VI)
                    c_zh = next((j for j, t in enumerate(ten) if t in ("TIENG_TRUNG", "ZH", "TRUNG")), None)
                    if tot is None or ws.title.upper() == "DICH":
                        tot = (hang[i + 1:], c_id, c_vi, c_zh)
                    break
        if tot is None:
            kq.loi.append("không thấy sheet nào có cột ID và cột TIENG_VIET")
            return
        hang, c_id, c_vi, c_zh = tot
        for r in hang:
            if not r or c_id >= len(r):
                continue
            try:
                i = int(float(str(r[c_id]).strip()))
            except (TypeError, ValueError):
                continue
            vi = str(r[c_vi]).strip() if c_vi < len(r) and r[c_vi] is not None else ""
            zh = str(r[c_zh]).strip() if c_zh is not None and c_zh < len(r) and r[c_zh] is not None else ""
            kq.dong.append((i, vi, zh))
    finally:
        wb.close()


_DONG_RE = re.compile(r"^\s*(?:\*\*)?\s*(\d{1,5})\s*(?:\*\*)?\s*(?:\||\.|:|：|\t|\)|-|–)\s*(.*)$")


def _giai_ma(b: bytes) -> str:
    if b.startswith(b"\xff\xfe") or b.startswith(b"\xfe\xff"):
        return b.decode("utf-16")
    if b.count(b"\x00") > len(b) // 4:                           # UTF-16 không có BOM
        try:
            return b.decode("utf-16-le")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "cp1258", "cp1252"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", errors="replace")


def _doc_txt(p: Path, kq: DocKetQua) -> None:
    cac = []
    for dong in _giai_ma(p.read_bytes()).splitlines():
        kq.ma.update(m.upper() for m in MA_RE.findall(dong))
        s = dong.strip()
        if s.startswith("|"):                                     # bảng markdown: | 12 | câu |
            s = s.strip("|").strip()
            if re.fullmatch(r"[-:|\s]+", s):
                continue
        m = _DONG_RE.match(s)
        if m:
            cac.append((m, s[m.end(1):].lstrip(" *")[:1]))
    # Có dòng dạng 'ID | câu' (đúng dạng câu lệnh mẫu yêu cầu) thì CHỈ nhận dạng đó; không có thì nhận dạng chiếm
    # đa số. Để lời giải thích đánh số của AI ('1. Tôi đã giữ xưng hô...') không ghi đè lên câu 1.
    loai = [k for _, k in cac]
    if "|" in loai:
        cac = [(m, k) for m, k in cac if k == "|"]
    elif loai:
        chinh = max(set(loai), key=loai.count)
        cac = [(m, k) for m, k in cac if k == chinh]
    for m, _ in cac:
        phan = [x.strip() for x in re.split(r"\s*\|\s*", m.group(2)) if x.strip()]
        if not phan:
            kq.dong.append((int(m.group(1)), "", ""))
            continue
        # `ID | tiếng Trung | tiếng Việt` hoặc `ID | tiếng Việt`: lấy phần CUỐI có chữ Latin, không phải con số
        vi = next((x for x in reversed(phan) if re.search(r"[A-Za-zÀ-ỹĐđ]", x) and not _HAN.search(x)), None)
        if vi is None:
            vi = next((x for x in reversed(phan) if not re.fullmatch(r"\d+", x)), "")
        zh = next((x for x in phan if _HAN.search(x)), "")
        kq.dong.append((int(m.group(1)), vi.strip().strip("*").strip(), zh))


def doc_file(p: Path) -> DocKetQua:
    kq = DocKetQua(p.name)
    kq.ma.update(m.upper() for m in MA_RE.findall(p.name))
    try:
        if p.suffix.lower() in (".xlsx", ".xlsm"):
            _doc_xlsx(p, kq)
        else:
            _doc_txt(p, kq)
    except PermissionError:
        kq.khoa = True
    except OSError as e:
        if getattr(e, "winerror", None) in (32, 33):
            kq.khoa = True
        else:
            kq.loi.append(f"không đọc được file ({e})")
    except Exception as e:
        kq.loi.append(f"file hỏng hoặc không phải bản dịch ({type(e).__name__}: {str(e)[:120]})")
    if not kq.khoa and not kq.loi and not kq.dong:
        kq.loi.append("không thấy dòng nào dạng 'ID | câu tiếng Việt'")
    # cùng một ID xuất hiện 2 lần trong CÙNG file mà nội dung khác nhau -> lỗi nặng
    gap: dict[int, str] = {}
    for i, vi, _ in kq.dong:
        if vi and i in gap and gap[i] and gap[i] != vi:
            kq.loi.append(f"ID {i} có 2 bản dịch khác nhau trong cùng file")
        if vi:
            gap[i] = vi
    return kq


# ======================= nhận ra của video nào =======================
def _ten_chuan(s: str) -> str:
    s = MA_RE.sub(" ", bo_dau(Path(s).stem)).lower()
    return re.sub(r"[^0-9a-z㐀-鿿]+", "", s)


@dataclass
class UngVien:
    vid: int
    ma: str
    ten_video: str
    cau: dict[int, str]                                               # ID -> tiếng Trung


def nhan_ra(doc: DocKetQua, ung_vien: list[UngVien], ma_da_biet: set[str] | None = None
            ) -> tuple[UngVien | None, str]:
    """(video, cách nhận ra) hoặc (None, lý do không nhận ra).
    ma_da_biet: mã phim của MỌI video VietDub đang biết (mọi trạng thái)."""
    ghi_chu_ma = ""
    if doc.ma:
        khop = [u for u in ung_vien if u.ma in doc.ma]
        if len(khop) == 1:
            return khop[0], f"mã phim [{khop[0].ma}]"
        if len(khop) > 1:
            return None, f"file ghi nhiều mã phim ({', '.join(sorted(doc.ma))}) — mỗi file chỉ nên là của một phim"
        biet = sorted(doc.ma & (ma_da_biet or set()))
        if biet:
            # mã của một video VietDub ĐANG có nhưng chưa tới lượt chờ bản dịch: chờ, không gán sang video khác
            return None, (f"mã phim {', '.join(biet)} là của video chưa tới lượt 'Chờ bản dịch' (còn đang xử lý lượt "
                          "1?) — cứ để file đó, VietDub sẽ tự nhận khi tới lượt")
        # mã lạ (vd VD9000 của file xuất từ KIEM_TRA, hoặc từ máy khác): xét tiếp theo tên file / nội dung
        ghi_chu_ma = f"; mã trong file ({', '.join(sorted(doc.ma))}) không phải của video nào — bỏ qua mã"
    ten = _ten_chuan(doc.ten)
    khop = [u for u in ung_vien if _ten_chuan(u.ten_video) and _ten_chuan(u.ten_video) in ten]
    if len(khop) == 1:
        return khop[0], "tên file" + ghi_chu_ma
    ids = {i for i, vi, _ in doc.dong}
    if not ids:
        return None, "file không có dòng nào"
    diem = []
    for u in ung_vien:
        if not ids <= set(u.cau):
            continue
        cap = [(u.cau[i], zh) for i, _, zh in doc.dong if zh and i in u.cau]
        giong = (sum(difflib.SequenceMatcher(None, a, b).ratio() for a, b in cap) / len(cap)) if cap else None
        if giong is None or giong >= 0.6:
            diem.append((u, giong))
    co_zh = [x for x in diem if x[1] is not None]
    if len(co_zh) == 1 or (len(diem) == 1):
        u = (co_zh or diem)[0][0]
        return u, "so nội dung" + (" (lời Trung khớp)" if co_zh else " (bộ ID khớp)") + ghi_chu_ma
    if len(diem) > 1:
        return None, (f"khớp {len(diem)} video ({', '.join(u.ten_video for u, _ in diem[:4])}) — không đoán bừa. "
                      "Thêm mã phim [VDxxxx] vào tên file (hoặc dòng đầu file .txt) rồi lưu lại")
    return None, "không khớp video nào đang 'Chờ bản dịch' (ID hoặc lời Trung không khớp)"


# ======================= kiểm tra bản dịch của một video =======================
def kiem_tra(cau: list[dict], nhan: dict[int, dict], so_tieng_toi_da: dict[int, int]) -> dict:
    """cau: các câu của video (id, zh...). nhan: ID -> {"vi", "file"} đã ghép (file mới nhất thắng).
    Trả {"thieu": [ID...], "bo": [ID câu ghi [BỎ]...], "canh_bao": [(ID, lời nhắn)], "du": bool}."""
    ids = [int(c["id"]) for c in cau]
    thieu = [i for i in ids if not (nhan.get(i) or {}).get("vi", "").strip()]
    bo = [i for i in ids if la_cau_bo((nhan.get(i) or {}).get("vi", ""))]
    canh_bao = []
    zh = {int(c["id"]): c.get("zh", "") for c in cau}
    for i in ids:
        vi = (nhan.get(i) or {}).get("vi", "").strip()
        if not vi or la_cau_bo(vi):
            continue
        doc, doi = chuan_hoa_loi_doc(vi, zh.get(i, ""))
        n, toi_da = dem_so_tieng(doc), so_tieng_toi_da.get(i)
        if toi_da and n > toi_da:
            canh_bao.append((i, f"{n} tiếng, quá số tiếng tối đa {toi_da}"))
        if _HAN.search(vi):
            canh_bao.append((i, "còn chữ Hán"))
        if doi:
            canh_bao.append((i, "VietDub tự sửa để đọc: " + ", ".join(doi)))
    return {"thieu": thieu, "bo": bo, "canh_bao": canh_bao, "du": not thieu}


def rut_gon_ds(ids: list[int], toi_da: int = 12) -> str:
    """[1,2,3,7,9,10] -> '1–3, 7, 9–10'"""
    if not ids:
        return ""
    ids = sorted(ids)
    khoang, a, b = [], ids[0], ids[0]
    for x in ids[1:]:
        if x == b + 1:
            b = x
            continue
        khoang.append((a, b))
        a = b = x
    khoang.append((a, b))
    s = [f"{x}–{y}" if x != y else f"{x}" for x, y in khoang]
    return ", ".join(s[:toi_da]) + (f", … (+{len(s) - toi_da} khoảng)" if len(s) > toi_da else "")


def bao_cao_kiem_tra(ra: Path, ma: str, ten_video: str, loi: list[tuple[str, str]], canh_bao: list[tuple[int, str]],
                     thieu: list[int]) -> None:
    """`TenPhim [VDxxxx].kiem_tra.xlsx`: đỏ = lỗi nặng (chưa chạy lượt 2), vàng = cảnh báo (vẫn chạy)."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "KIEM_TRA"
    ws.append([f"Bản dịch phim [{ma}] {ten_video}"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append(["MUC", "FILE / ID", "NOI_DUNG"])
    do, vang = PatternFill("solid", fgColor="F8CBAD"), PatternFill("solid", fgColor="FFF2CC")
    for f, l in loi:
        ws.append(["LỖI — phải sửa", f, l])
        for o in ws[ws.max_row]:
            o.fill = do
    if thieu:
        ws.append(["CÒN THIẾU", f"{len(thieu)} câu", "ID " + rut_gon_ds(thieu, 40)])
    for i, l in canh_bao:
        ws.append(["Cảnh báo", i, l])
        for o in ws[ws.max_row]:
            o.fill = vang
    for cot, rong in zip("ABC", (18, 40, 100)):
        ws.column_dimensions[cot].width = rong
    tam = ra.with_name(ra.name + ".dang_ghi")
    wb.save(tam)
    tam.replace(ra)
