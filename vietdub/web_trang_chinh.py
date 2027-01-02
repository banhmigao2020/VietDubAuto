"""GĐ3b — giao diện chính (mục 12 bản mô tả): trang danh sách đầy đủ, mở thư mục, thời gian còn lại ước tính,
nhật ký chung, chi tiết các bước của từng video, trang Cài đặt (ghi vào cai_dat.yaml), hiệu chuẩn giọng, dọn tạm.

Chỉ ĐỌC dữ liệu; mọi thao tác trên video đi qua bộ điều phối (bo.goi).
"""
from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml
from flask import Flask, abort, jsonify, request

from .core import PHIEN_BAN
from .core.dieuphoi import LoiThaoTac

_KHONG_CUA_SO = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BUOC_1 = [("kiem_tra", "Kiểm tra video"), ("quet_chu", "Quét chữ Trung"), ("nghe_tieng", "Nghe tiếng"),
          ("gop_cau", "Gộp câu"), ("xuat_can_dich", "Xuất file cần dịch")]
BUOC_2 = [("tao_giong", "Tạo giọng"), ("xep_giong", "Xếp lịch giọng"), ("tron_am", "Trộn âm"),
          ("phu_de", "Phụ đề"), ("ghep", "Ghép video")]
# Khi chưa có số đo trên máy fen: giây xử lý cho mỗi phút phim (ước từ các lần chạy thử 08/12)
GIAY_MOI_PHUT_WHISPER = 70        # nghe tiếng bằng whisper medium trên CPU (không có card NVIDIA)
MAC_DINH_GIAY_MOI_PHUT = {"kiem_tra": 0.1, "quet_chu": 30, "nghe_tieng": 10, "gop_cau": 0.1, "xuat_can_dich": 0.1,
                          "tao_giong": 75, "xep_giong": 2, "tron_am": 1, "phu_de": 0.1, "ghep": 40}

# Các mục cài đặt được chỉnh trên giao diện: (khóa, nhãn, kiểu, nhỏ nhất, lớn nhất, bước, giải thích)
CAI_DAT = [
    ("xep_giong.tang_toc_toi_da", "Tốc độ đọc nhanh tối đa", "so", 1.0, 2.0, 0.05,
     "Câu dài hơn chỗ trống được đọc nhanh tới mức này; vẫn tràn thì lấn khoảng nghỉ, rồi AI rút gọn, cuối cùng mới "
     "cắt đuôi. Đã chốt: 1,5"),
    ("xep_giong.khoang_cach", "Khoảng nghỉ thường giữa 2 câu (giây)", "so", 0.05, 0.5, 0.05,
     "Câu đã đọc nhanh tối đa mà vẫn tràn được lấn vào khoảng nghỉ này, chừa ít nhất 0,03 giây"),
    ("xep_giong.rut_gon_ai", "AI rút gọn câu bị tràn (thay vì cắt đuôi)", "bat_tat", None, None, None,
     "Cần đã cài AI dịch. Mỗi phim thường chỉ vài câu, gần như không tốn tiền"),
    ("dub.goc_db", "Mức tiếng gốc cả video (dB)", "so", -40, 0, 1,
     "Tiếng gốc nhỏ đều cả video, có thoại hay không. Số càng âm càng nhỏ: -12 to hơn, -18 mặc định, -24 nhỏ hơn"),
    ("subtitle.hop_cao_them", "Hộp đen cao hơn chữ Trung (tỉ lệ)", "so", 0.0, 0.6, 0.02,
     "0,10 = cao hơn chữ Trung 10%. Chữ Việt tự co theo hộp"),
    ("subtitle.co_chu_toi_da", "Cỡ chữ Việt lớn nhất (tỉ lệ chiều cao video)", "so", 0.02, 0.08, 0.002, ""),
    ("subtitle.bo_goc", "Bo góc hộp đen (× chiều cao hộp)", "so", 0.0, 0.5, 0.05, "0 = góc vuông"),
    ("subtitle.dem_ngang", "Đệm 2 bên chữ (× chiều cao hộp)", "so", 0.0, 1.0, 0.05, "Nhỏ = hộp đen gọn hơn"),
    ("ocr.region_y.0", "Vùng quét chữ bắt đầu từ (tỉ lệ chiều cao, tính từ trên)", "so", 0.3, 0.95, 0.01,
     "0,70 = quét 30% dưới cùng khung hình. Phụ đề nằm cao hơn thì giảm số này"),
    ("ocr.gioi_han_tim_chu", "Giới hạn ảnh khi tìm chữ (điểm ảnh)", "so", 0, 2000, 10,
     "960 = nhanh; 0 = như bản cũ (chậm ~8 lần)"),
    ("ocr.doc_lai_tai_cho", "Đọc lại chữ tại chỗ cũ khi chữ chưa đổi (nhanh hơn)", "bat_tat", None, None, None, ""),
    ("ocr.chu_can_bo", "Chữ cần bỏ (watermark, logo kênh)", "ds_chu", None, None, None,
     "Cách nhau bởi dấu phẩy, vd: 黑熊影视. Cắt khỏi câu; câu chỉ còn chữ đó thì bỏ hẳn. Áp dụng cho video quét chữ sau này"),
    ("ocr.tu_tim_logo", "Tự tìm và bỏ chữ logo kênh", "bat_tat", None, None, None,
     "Chữ lặp lại ngoài dòng phụ đề qua nhiều phút phim (vd 黑熊影视) được cắt khỏi câu, kể cả khi đọc sai vài chữ"),
    ("subtitle.che_cau_bo", "Che chữ Trung ở câu ghi [BỎ]", "bat_tat", None, None, None,
     "Tắt = để nguyên hình gốc ở câu bỏ (watermark, quảng cáo)"),
    ("ocr.bo_chu_ngoai_phu_de", "Bỏ dòng chữ ngoài phụ đề (tiêu đề...)", "bat_tat", None, None, None,
     "Đã chốt phương án c"),
    ("luot_1.so_cau_moi_phan", "Số câu mỗi phần trong file .txt cần dịch", "so", 30, 500, 10, ""),
    ("dieu_phoi.cong", "Cổng của trang này", "so", 1024, 65535, 1, "Đổi xong phải tắt / mở lại CHAY_VIETDUB.bat"),
]


SO_NGUYEN = {"ocr.gioi_han_tim_chu", "luot_1.so_cau_moi_phan", "dieu_phoi.cong"}


def _lay(cfg: dict, khoa: str):
    """Giá trị đang dùng — kể cả mục chưa có trong config (lấy mặc định của phần dùng nó)."""
    if khoa.startswith("subtitle."):
        from .subs import sub_cfg
        return sub_cfg(cfg).get(khoa.split(".", 1)[1])
    if khoa.startswith("dieu_phoi."):
        from .core.dieuphoi import cau_hinh_dieu_phoi
        return cau_hinh_dieu_phoi(cfg).get(khoa.split(".", 1)[1])
    v = cfg
    for k in khoa.split("."):
        if isinstance(v, list):
            v = v[int(k)]
        else:
            v = (v or {}).get(k)
    return v


def _dat(d: dict, khoa: str, gia_tri, cfg: dict) -> None:
    phan = khoa.split(".")
    if phan[-1].isdigit():                               # vd ocr.region_y.0 -> ghi cả danh sách
        ds = list(_lay(cfg, ".".join(phan[:-1])) or [])
        ds[int(phan[-1])] = gia_tri
        phan, gia_tri = phan[:-1], ds
    for k in phan[:-1]:
        d = d.setdefault(k, {})
    d[phan[-1]] = gia_tri


_MA_MAU = re.compile(r"(?:\x1b|\ufffd)\[[0-9;?]*[A-Za-z]")


def sach_nhat_ky(text: str) -> list[str]:
    """Bỏ mã màu / thanh tiến độ của thư viện (vd '[34m', '[A', dòng ghi đè bằng \\r) cho dễ đọc."""
    out = []
    for dong in text.split("\n"):
        dong = _MA_MAU.sub("", dong).split("\r")[-1].rstrip()
        if dong.strip():
            out.append(dong)
    return out


def doc_lich_su(cfg: dict) -> dict[str, float]:
    """Giây xử lý cho mỗi phút phim của từng bước, trung bình 10 lần gần nhất trên máy fen."""
    ten_sang_khoa = {ten: k for k, ten in BUOC_1 + BUOC_2}
    p = Path(cfg["work_dir"]) / "thoi_gian_cac_buoc.csv"
    gom: dict[str, list[float]] = {}
    try:
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                k = ten_sang_khoa.get(r.get("BUOC", ""))
                try:
                    x = float(r.get("GIAY_CHO_MOI_PHUT_PHIM") or "")
                except ValueError:
                    continue
                if k == "nghe_tieng" and "bằng whisper" in (r.get("GHI_CHU") or ""):
                    continue            # lần nghe bằng whisper (FunASR lỗi): không trộn vào tốc độ FunASR
                if k and float(r.get("THOI_LUONG_PHIM_GIAY") or 0) >= 30:   # bỏ video mẫu 10 giây
                    gom.setdefault(k, []).append(x)
    except OSError:
        pass
    return {k: sum(v[-10:]) / len(v[-10:]) for k, v in gom.items() if v}


def uoc_con_lai(v: dict, cfg: dict, lich_su: dict[str, float]) -> float | None:
    """Số giây còn lại ước tính cho video đang xử lý (lượt đang chạy)."""
    if v["trang_thai"] != "dang_xu_ly":
        return None
    tm = Path(cfg["work_dir"]) / v["thu_muc_tam"]
    try:
        dai = float(json.loads((tm / "kiem_tra.json").read_text(encoding="utf-8"))["duration"]) / 60
    except Exception:
        return None
    try:
        luot2 = bool(json.loads((tm / "ban_dich.json").read_text(encoding="utf-8")).get("du"))
    except Exception:
        luot2 = False
    con = 0.0
    for k, ten in (BUOC_2 if luot2 else BUOC_1):
        if (tm / f"xong_{k}").exists():
            continue
        moi = lich_su.get(k, MAC_DINH_GIAY_MOI_PHUT[k]) * dai
        if k == "nghe_tieng" and "whisper" in str(v["buoc"] or "").lower():
            # lịch sử là tốc độ FunASR; whisper trên CPU chậm hơn nhiều (máy fen 18/12: ~66 giây / phút phim)
            moi = max(moi, GIAY_MOI_PHUT_WHISPER * dai)
        if str(v["buoc"] or "").startswith(ten):        # vd "Nghe tiếng bằng funasr — đoạn 3/72"
            moi *= max(0.0, 1 - int(v["phan_tram"] or 0) / 100)
        con += moi
    return round(con)


def gan_trang_chinh(app: Flask, cfg: dict, kho, bo) -> None:
    from .web_bang_nhan_vat import gan_bang_nhan_vat
    from .web_dich_ai import KHUNG_AI, gan_dich_ai
    from .web_logo import KHUNG_LOGO
    from .web_nhac_nen import KHUNG_NHAC
    gan_dich_ai(app, cfg)
    gan_bang_nhan_vat(app, cfg, kho, bo)
    cfg_path = Path(cfg["_config_path"])

    @app.get("/")
    def trang_chu():
        return TRANG_CHINH.replace("__PHIEN_BAN__", PHIEN_BAN)

    @app.get("/cai_dat")
    def trang_cai_dat():
        return TRANG_CAI_DAT.replace("__PHIEN_BAN__", PHIEN_BAN).replace(
            "</html>", KHUNG_LOGO + KHUNG_NHAC + KHUNG_AI + "</html>")

    @app.get("/nhat_ky")
    def trang_nhat_ky():
        return TRANG_NHAT_KY

    @app.get("/api/con_lai")
    def con_lai():
        ls = doc_lich_su(cfg)
        return jsonify({str(v["id"]): uoc_con_lai(v, cfg, ls) for v in kho.tat_ca() if v["trang_thai"] == "dang_xu_ly"})

    THU_MUC = {"video_goc": "input_dir", "can_dich": "can_dich_dir", "da_dich": "da_dich_dir",
               "thanh_pham": "output_dir", "nhac_nen": "nhac_dir"}

    @app.post("/api/mo_thu_muc/<ten>")
    def mo_thu_muc(ten: str):
        if ten not in THU_MUC:
            abort(404)
        p = Path(cfg[THU_MUC[ten]])
        p.mkdir(parents=True, exist_ok=True)
        if not os.environ.get("VIETDUB_KHONG_MO_THU_MUC"):
            try:
                if os.name == "nt":
                    os.startfile(str(p))                         # type: ignore[attr-defined]
                else:
                    subprocess.Popen(["xdg-open", str(p)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
            except OSError as e:
                return jsonify({"ok": False, "loi": f"Không mở được thư mục: {e}", "duong_dan": str(p)}), 500
        return jsonify({"ok": True, "duong_dan": str(p)})

    @app.get("/api/nhat_ky")
    def nhat_ky():
        p = Path(cfg["work_dir"]) / "nhat_ky_chung.txt"
        n = min(int(request.args.get("dong", 300)), 2000)
        try:
            dong = sach_nhat_ky(p.read_text(encoding="utf-8", errors="replace"))[-n:]
        except OSError:
            dong = []
        return jsonify({"dong": dong})

    @app.get("/api/video/<int:vid>/chi_tiet")
    def chi_tiet(vid: int):
        v = next((x for x in kho.tat_ca() if x["id"] == vid), None)
        if v is None:
            abort(404)
        tm = Path(cfg["work_dir"]) / v["thu_muc_tam"]
        try:
            tg = json.loads((tm / "thoi_gian.json").read_text(encoding="utf-8"))
        except Exception:
            tg = {}
        buoc = [{"khoa": k, "ten": ten, "luot": 1 if (k, ten) in BUOC_1 else 2, "xong": (tm / f"xong_{k}").exists(),
                 "giay": (tg.get(k) or {}).get("giay"), "ghi_chu": (tg.get(k) or {}).get("ghi_chu", "")}
                for k, ten in BUOC_1 + BUOC_2]
        try:
            nk = sach_nhat_ky((tm / "nhat_ky.txt").read_text(encoding="utf-8", errors="replace"))[-200:]
        except OSError:
            nk = []
        return jsonify({"buoc": buoc, "nhat_ky": nk,
                        "con_lai": uoc_con_lai(v, cfg, doc_lich_su(cfg))})

    @app.get("/api/cai_dat")
    def doc_cai_dat():
        from .core.hieu_chuan import doc_ket_qua
        hc = doc_ket_qua(cfg)
        return jsonify({"muc": [{"khoa": k, "nhan": n, "kieu": kieu, "min": a, "max": b, "buoc": st, "giai_thich": g,
                                 "gia_tri": _lay(cfg, k)} for k, n, kieu, a, b, st, g in CAI_DAT],
                        "giong_mau": str(cfg["voice_wav"]), "co_giong_mau": Path(cfg["voice_wav"]).exists(),
                        "hieu_chuan": ({k: hc[k] for k in ("tieng_moi_giay", "giay_tao_moi_cau", "ngay")}
                                       if hc else None)})

    @app.post("/api/cai_dat")
    def ghi_cai_dat():
        body = request.get_json(force=True, silent=True) or {}
        dinh_nghia = {k: (kieu, a, b) for k, _, kieu, a, b, _, _ in CAI_DAT}
        p = cfg_path.parent / "cai_dat.yaml"
        try:
            cu = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}
        except (OSError, yaml.YAMLError):
            cu = {}
        doi = []
        for k, x in body.items():
            if k not in dinh_nghia:
                return jsonify({"ok": False, "loi": f"Không có mục cài đặt '{k}'"}), 400
            kieu, a, b = dinh_nghia[k]
            if kieu == "bat_tat":
                x = bool(x)
            elif kieu == "ds_chu":
                ds = x if isinstance(x, list) else re.split(r"[,\n;，、]+", str(x or ""))
                x = [str(t).strip() for t in ds if str(t).strip()]
                if any(len(t) > 40 for t in x):
                    return jsonify({"ok": False, "loi": f"'{k}': mỗi chữ cần bỏ tối đa 40 ký tự"}), 400
            else:
                try:
                    x = float(x)
                except (TypeError, ValueError):
                    return jsonify({"ok": False, "loi": f"'{k}' phải là số"}), 400
                if not (a <= x <= b):
                    return jsonify({"ok": False, "loi": f"'{k}' phải từ {a} tới {b}"}), 400
                if k in SO_NGUYEN:
                    x = int(round(x))
            hien = _lay(cfg, k)
            if hien is not None and (hien == x if kieu in ("bat_tat", "ds_chu") else abs(float(hien) - x) < 1e-9):
                continue                                  # không đổi -> không ghi đè config.yaml
            _dat(cu, k, x, cfg)
            _dat(cfg, k, x, cfg)                          # áp dụng ngay cho các trang đang xem
            doi.append(k)
        tam = p.with_name(p.name + ".dang_ghi")
        tam.write_text("# Cài đặt chỉnh trên giao diện VietDubAuto — đè lên config.yaml. Xóa file này = về mặc định.\n"
                       + yaml.safe_dump(cu, allow_unicode=True, sort_keys=True), encoding="utf-8")
        tam.replace(p)
        return jsonify({"ok": True, "da_doi": doi,
                        "ghi_chu": "Áp dụng cho video bắt đầu xử lý từ bây giờ"
                                   + ("; đổi cổng phải mở lại CHAY_VIETDUB.bat" if "dieu_phoi.cong" in doi else "")})

    hc_tt: dict = {"proc": None}

    @app.post("/api/hieu_chuan")
    def bat_dau_hieu_chuan():
        pr = hc_tt["proc"]
        if pr is not None and pr.poll() is None:
            return jsonify({"ok": False, "loi": "Đang đo giọng rồi, chờ xong đã."}), 409
        f = Path(cfg["work_dir"]) / "hieu_chuan_tien_do.json"
        f.unlink(missing_ok=True)
        hc_tt["proc"] = subprocess.Popen([sys.executable, "-m", "vietdub.core.hieu_chuan", "--config", str(cfg_path)],
                                         cwd=str(Path(__file__).resolve().parents[1]), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         creationflags=_KHONG_CUA_SO)
        return jsonify({"ok": True})

    @app.get("/api/hieu_chuan")
    def tien_do_hieu_chuan():
        f = Path(cfg["work_dir"]) / "hieu_chuan_tien_do.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            d = {"trang_thai": "chua_chay"}
        pr = hc_tt["proc"]
        if d.get("trang_thai") == "dang_chay" and (pr is None or pr.poll() is not None) \
                and time.time() - float(d.get("luc", 0)) > 30:
            d = {"trang_thai": "loi", "loi": "Tiến trình đo giọng đã dừng giữa chừng"}
        return jsonify(d)

    @app.post("/api/don_tam_tat_ca")
    def don_tat_ca():
        xong, loi = 0, []
        for v in kho.tat_ca():
            if v["trang_thai"] == "xong" and not v["da_don"]:
                try:
                    bo.goi("don_dep", v["id"], "xong")
                    xong += 1
                except LoiThaoTac as e:
                    loi.append(f"{v['ten_file']}: {e.thong_bao}")
        return jsonify({"ok": not loi, "da_don": xong, "loi": loi})

    @app.post("/api/an_tat_ca_xong")
    def an_tat_ca_xong():
        """Ẩn mọi video đã xong + (18/12) mọi video đã loại bỏ."""
        xong, loi = 0, []
        for v in kho.tat_ca():
            if v["trang_thai"] in ("xong", "da_loai_bo") and not v.get("an"):
                try:
                    bo.goi("an_khoi_ds", v["id"], v["trang_thai"])
                    xong += 1
                except LoiThaoTac as e:
                    loi.append(f"{v['ten_file']}: {e.thong_bao}")
        return jsonify({"ok": not loi, "da_an": xong, "loi": loi})


_CSS = """body{font-family:Segoe UI,Arial,sans-serif;margin:20px;color:#222}a{color:#0b5cad}
.dau{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.dau h2{margin:0 10px 0 0}
.nut{padding:5px 10px;margin:2px;cursor:pointer;border:1px solid #bbb;border-radius:6px;background:#fff;font-size:14px;
color:#222;text-decoration:none;display:inline-block}.nut:hover{background:#f3f3f3}
.chinh{background:#191919;color:#fff;border-color:#191919}.chinh:hover{background:#3c3c3c}
table{border-collapse:collapse;width:100%;margin-top:10px}th,td{border-bottom:1px solid #e3e3e3;padding:6px 8px;
text-align:left;vertical-align:top;font-size:14px}th{background:#f3f3f3}.gc{color:#666;font-size:12px}
.loi{color:#b00020}.tt{font-weight:600;white-space:nowrap}.dang_xu_ly{color:#0b5cad}.xong{color:#1b7f3a}
.cho_ban_dich{color:#8a5a00}.dang_dich_ai{color:#6a3fb5}.loi_can_xem,.loi_thu_lai{color:#b00020}.da_loai_bo{color:#888}
.vd{background:#fff7e0;border:1px solid #f0d58a;padding:8px;margin:10px 0}.thanh{height:6px;background:#e7eef8;
border-radius:3px;margin-top:3px;width:140px}.thanh>div{height:6px;background:#0b5cad;border-radius:3px}"""

TRANG_CHINH = """<!doctype html><html lang="vi"><meta charset="utf-8"><title>VietDubAuto __PHIEN_BAN__</title>
<style>""" + _CSS + """</style>
<div class="dau"><h2>VietDubAuto <small class="gc">__PHIEN_BAN__</small></h2>
<button class="nut" onclick="mo('video_goc')">📂 Video gốc</button><button class="nut" onclick="mo('can_dich')">📂 1. Can dich</button>
<button class="nut" onclick="mo('da_dich')">📂 2. Da dich</button><button class="nut" onclick="mo('thanh_pham')">📂 Video thành phẩm</button>
<a class="nut" href="/bang_nhan_vat">👥 Bảng nhân vật</a><a class="nut" href="/nguon">📡 Nguồn theo dõi</a>
<a class="nut" href="/cai_dat">⚙ Cài đặt</a><a class="nut" href="/nhat_ky">📜 Nhật ký</a></div>
<p class="gc">Thả video vào <b>Video gốc</b> → file cần dịch ra <b>1. Can dich</b> → dịch bằng ChatGPT / Claude → dán vào trang của video
(bấm tên video) hoặc lưu vào <b>2. Da dich</b> → thành phẩm ở <b>Video thành phẩm</b>.</p>
<div id="tb" class="gc"></div><div id="vd" class="vd" style="display:none"></div>
<table><thead><tr><th>#</th><th>Video</th><th>Trạng thái</th><th>Ghi chú / lỗi</th><th></th></tr></thead><tbody id="ds"></tbody></table>
<p><button class="nut" onclick="antat()">🗂 Ẩn mọi video đã xong / đã loại bỏ</button> <span id="so_an" class="gc"></span><br>
<button class="nut" onclick="dontat()">🗑 Dọn dữ liệu tạm của mọi video đã xong</button>
<span class="gc">(giải phóng ổ đĩa; không đụng video thành phẩm)</span></p>
<script>
const e=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const HQ={uu_tien:'Đưa video này lên chạy ngay sau video đang xử lý?',tam_dung:'Tạm dừng video này? Tiến độ được giữ, video kế tiếp chạy ngay.',
tiep_tuc:'Đưa video về cuối hàng chờ, làm tiếp từ chỗ đã lưu?',loai_bo:'Loại bỏ video này? Video gốc (và file đi kèm) được cất vào Video gốc\\\\_da_loai_bo — không xóa vĩnh viễn.',
dua_lai:'Đưa video về hàng chờ, xử lý lại từ đầu?',thu_ngay:'Thử lại ngay?',lam_lai:'Làm lại từ đầu? Dữ liệu tạm bị xóa, chạy lại cả quét chữ (bản dịch đã dùng được trả về để tự nhận lại).',
don_dep:'Xóa dữ liệu tạm của video này? Không đụng video thành phẩm; sau đó chỉ còn "Làm lại từ đầu".',
long_tieng_lai:'Lồng tiếng lại? Giữ quét chữ, đọc thêm bản dịch mới trong 2. Da dich, làm lại giọng và ghép video.',
chay_tiep:'Chạy tiếp video này từ bước bị lỗi? Mọi bước đã xong được giữ nguyên.',
dich_ai:'Gửi AI dịch video này? (AI chọn ở Cài đặt → Dịch bằng AI; tốn vài trăm tới vài nghìn đồng/tập.) Câu fen đã dịch được giữ nguyên. Dịch xong tự lồng tiếng.',
dung_ai:'Dừng AI? Video về "Chờ bản dịch", fen dịch tay như thường. Phần AI đã dịch được giữ, bấm lại "Dịch bằng AI" thì dịch tiếp, không tốn tiền phần cũ.',
an_loai_bo:'Ẩn video đã loại bỏ này khỏi danh sách? Video gốc vẫn nằm trong Video gốc\\\\_da_loai_bo (muốn bỏ hẳn thì tự xóa ở đó). Muốn làm lại thì kéo video từ _da_loai_bo về Video gốc.',
an_khoi_ds:'Ẩn video này khỏi danh sách? Dữ liệu tạm của nó được dọn luôn. Video thành phẩm và video gốc (Video gốc\\\\_da_xu_ly) giữ nguyên. Muốn hiện lại thì thả lại video vào Video gốc.',
sua_quet_chu:'Sửa chỗ quét sai? VietDub quét lại các phút bị sót phụ đề, bỏ chữ logo, giữ bản dịch + giọng cũ. Câu mới (nếu có) cần dịch thêm, rồi ghép lại video. Không xóa gì.'};
const pt=g=>g==null?'':(g<60?'< 1 phút':`~${Math.round(g/60)} phút`);
async function tai(){try{
 const r=await (await fetch('/api/video')).json(),cl=await (await fetch('/api/con_lai')).json();
 document.getElementById('ds').innerHTML=r.danh_sach.map(v=>`<tr><td>${v.ma_phim}</td>
  <td><a href="/video/${v.id}">${e(v.ten_file)}</a>${['xong','cho_ban_dich','dang_dich_ai'].includes(v.trang_thai)?`<br><a href="/video/${v.id}"><small>✎ Sửa / dán bản dịch</small></a>`:''}</td>
  <td class="tt ${v.trang_thai}">${e(v.nhan)}${['dang_xu_ly','dang_dich_ai'].includes(v.trang_thai)&&v.buoc?`<br><small>${e(v.buoc)} ${v.phan_tram}%${cl[v.id]!=null?' · còn '+pt(cl[v.id]):''}</small><div class="thanh"><div style="width:${v.phan_tram}%"></div></div>`:''}</td>
  <td>${v.loi?`<div class="loi">${e(v.loi)}</div>`:''}<div class="gc">${e(v.ghi_chu)}</div></td>
  <td>${v.nut.map(n=>`<button class="nut" onclick="bam(${v.id},'${n.ma}','${v.trang_thai}')">${e(n.nhan)}</button>`).join('')}</td></tr>`).join('')
  ||'<tr><td colspan="5" class="gc">Chưa có video nào. Thả video vào thư mục Video gốc.</td></tr>';
 document.getElementById('so_an').textContent=r.so_an?`(đang ẩn ${r.so_an} video; thả lại video vào Video gốc thì hiện lại)`:'';
 const b=await (await fetch('/api/ban_dich')).json(),d=document.getElementById('vd');
 d.style.display=b.chua_nhan_ra.length?'block':'none';
 d.innerHTML='<b>File trong "2. Da dich" chưa dùng được:</b><br>'+b.chua_nhan_ra.map(x=>`${e(x.file)}: ${e(x.ly_do)}`).join('<br>');
}catch(err){document.getElementById('tb').textContent='Không kết nối được VietDubAuto — cửa sổ CHAY_VIETDUB.bat còn mở không?'}}
async function bam(id,ma,tt){if(!confirm((ma=='an_khoi_ds'&&tt=='da_loai_bo'?HQ.an_loai_bo:HQ[ma])||'Chắc chắn?'))return;
 const r=await fetch(`/api/video/${id}/${ma}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({trang_thai:tt})});
 const j=await r.json();if(!j.ok)alert(j.loi);tai()}
async function mo(t){const j=await (await fetch('/api/mo_thu_muc/'+t,{method:'POST'})).json();if(!j.ok)alert(j.loi)}
async function antat(){if(!confirm('Ẩn MỌI video đã xong và đã loại bỏ khỏi danh sách? Dữ liệu tạm của chúng được dọn luôn. Video thành phẩm, video gốc (kể cả trong _da_loai_bo) giữ nguyên.'))return;
 const j=await (await fetch('/api/an_tat_ca_xong',{method:'POST'})).json();alert(`Đã ẩn ${j.da_an} video`+(j.loi.length?'\\n'+j.loi.join('\\n'):''));tai()}
async function dontat(){if(!confirm('Xóa dữ liệu tạm của MỌI video đã xong? Video thành phẩm giữ nguyên; các video đó chỉ còn "Làm lại từ đầu".'))return;
 const j=await (await fetch('/api/don_tam_tat_ca',{method:'POST'})).json();alert(`Đã dọn ${j.da_don} video`+(j.loi.length?'\\n'+j.loi.join('\\n'):''));tai()}
tai();setInterval(tai,3000);
</script></html>"""

TRANG_CAI_DAT = """<!doctype html><html lang="vi"><meta charset="utf-8"><title>Cài đặt — VietDubAuto</title>
<style>""" + _CSS + """.muc{display:grid;grid-template-columns:minmax(0,360px) 160px minmax(0,1fr);gap:10px;align-items:center;
padding:8px 0;border-bottom:1px solid #eee}input[type=number]{width:140px;padding:4px}</style>
<p><a href="/">← Danh sách video</a></p><h2>Cài đặt <small class="gc">__PHIEN_BAN__</small></h2>
<h3>Giọng mẫu và hiệu chuẩn giọng</h3><div id="giong" class="gc"></div>
<p><button class="nut" onclick="do_giong()">🎙 Đo lại giọng</button> <span id="hc" class="gc"></span></p>
<h3>Lồng tiếng, phụ đề, quét chữ</h3><div id="ds"></div>
<p class="gc">Nghe lại giọng (máy tự nghe lại để bắt đọc lặp / thừa từ): sẽ có ở phần 2.6.</p>
<p><button class="nut chinh" onclick="luu()">Lưu cài đặt</button> <span id="tb"></span></p>
<script>
let M=[];const e=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
async function tai(){const j=await (await fetch('/api/cai_dat')).json();M=j.muc;
 document.getElementById('giong').innerHTML=(j.co_giong_mau?`Giọng mẫu: ${e(j.giong_mau)}`:`<span class="loi">Chưa có giọng mẫu: đặt file giọng 3–8 giây vào ${e(j.giong_mau)}</span>`)
  +'<br>'+(j.hieu_chuan?`Đã đo: <b>${j.hieu_chuan.tieng_moi_giay} tiếng/giây</b>, tạo mỗi câu ~${j.hieu_chuan.giay_tao_moi_cau} giây (ngày ${e(j.hieu_chuan.ngay)})`:'Chưa đo giọng — số tiếng tối đa đang dùng con số tạm 5 tiếng/giây');
 document.getElementById('ds').innerHTML=M.map((m,i)=>`<div class="muc"><label for="m${i}">${e(m.nhan)}</label>
  ${m.kieu=='bat_tat'?`<input type="checkbox" id="m${i}" ${m.gia_tri?'checked':''}>`:m.kieu=='ds_chu'?`<input type="text" id="m${i}" value="${e((m.gia_tri||[]).join(', '))}" style="width:150px">`:`<input type="number" id="m${i}" min="${m.min}" max="${m.max}" step="${m.buoc}" value="${m.gia_tri}">`}
  <span class="gc">${e(m.giai_thich)}</span></div>`).join('')}
async function luu(){const body={};M.forEach((m,i)=>{const o=document.getElementById('m'+i);body[m.khoa]=m.kieu=='bat_tat'?o.checked:o.value});
 const j=await (await fetch('/api/cai_dat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})).json();
 document.getElementById('tb').textContent=j.ok?'Đã lưu. '+j.ghi_chu:j.loi;if(j.ok)tai()}
async function do_giong(){const j=await (await fetch('/api/hieu_chuan',{method:'POST'})).json();if(!j.ok){alert(j.loi);return}theo()}
async function theo(){const j=await (await fetch('/api/hieu_chuan')).json(),o=document.getElementById('hc');
 if(j.trang_thai=='dang_chay'){o.textContent=`Đang đo… câu ${j.cau}/${j.tong}`;setTimeout(theo,1500)}
 else if(j.trang_thai=='xong'){o.textContent=`Xong: ${j.ket_qua.tieng_moi_giay} tiếng/giây`;tai()}
 else if(j.trang_thai=='loi'){o.innerHTML=`<span class="loi">${e(j.loi)}</span>`}}
tai();theo();
</script></html>"""

TRANG_NHAT_KY = """<!doctype html><html lang="vi"><meta charset="utf-8"><title>Nhật ký — VietDubAuto</title>
<style>""" + _CSS + """pre{background:#f7f7f7;padding:10px;font:12px Consolas,monospace;white-space:pre-wrap}</style>
<p><a href="/">← Danh sách video</a></p><h2>Nhật ký chung</h2><pre id="nk"></pre>
<script>async function tai(){const j=await (await fetch('/api/nhat_ky?dong=400')).json();
document.getElementById('nk').textContent=j.dong.slice().reverse().join('\\n')}tai();setInterval(tai,3000)</script></html>"""
