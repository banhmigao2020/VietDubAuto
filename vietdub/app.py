"""VietDubAuto — bản làm lại. Một chương trình, một cách chạy: giao diện web + bộ điều phối.

Chạy:  python -m vietdub.app [--config config.yaml] [--khong-mo-trinh-duyet]

GĐ1: chỉ có lõi (hàng chờ, nút bấm qua API, thử lại, chống chạy 2 bản). Giao diện đầy đủ ở GĐ3.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, request

from .config import load_config
from .core import PHIEN_BAN
from .core.csdl import NHAN_TRANG_THAI, Kho
from .core.dieuphoi import BoDieuPhoi, LoiThaoTac, cau_hinh_dieu_phoi, ma_phim, nut_duoc_bam
from .core.mot_ban import MotBan

log = logging.getLogger("vietdub.app")

NHAN_NUT = {
    "uu_tien": "⬆ Ưu tiên", "tam_dung": "⏸ Tạm dừng", "tiep_tuc": "▶ Tiếp tục", "loai_bo": "✖ Loại bỏ",
    "dua_lai": "↩ Đưa lại hàng chờ", "thu_ngay": "↻ Thử ngay", "lam_lai": "↻ Làm lại từ đầu",
    "don_dep": "🗑 Dọn dữ liệu tạm", "long_tieng_lai": "🎙 Lồng tiếng lại",
}


# Trang xem trạng thái TẠM (GĐ2 phần 2.4) — để dùng được quy trình 2 lượt trước khi có giao diện đầy đủ ở GĐ3.
TRANG_TAM = """<!doctype html><html lang="vi"><meta charset="utf-8"><title>VietDubAuto {PHIEN_BAN}</title>
<style>body{font-family:Segoe UI,Arial,sans-serif;margin:20px;color:#222}table{border-collapse:collapse;width:100%}
td,th{border-bottom:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top;font-size:14px}
th{background:#f3f3f3}.tt{font-weight:600;white-space:nowrap}.loi{color:#b00020}.gc{color:#555}
button{margin:2px;padding:3px 8px;cursor:pointer}.cho_ban_dich{color:#8a5a00}.xong{color:#1b7f3a}
.dang_xu_ly{color:#0b5cad}#vd{background:#fff7e0;border:1px solid #f0d58a;padding:8px;margin:10px 0;display:none}</style>
<h2>VietDubAuto {PHIEN_BAN}</h2>
<p class="gc">Trang tạm (giao diện đầy đủ ở GĐ3). Thả video vào <b>Video gốc</b> → file cần dịch ra <b>1. Can dich</b> →
dịch bằng ChatGPT / Claude → lưu vào <b>2. Da dich</b> → thành phẩm ở <b>Video thành phẩm</b>. Trang tự cập nhật.</p>
<div id="vd"></div>
<table><thead><tr><th>#</th><th>Video</th><th>Trạng thái</th><th>Ghi chú / lỗi</th><th></th></tr></thead>
<tbody id="ds"></tbody></table>
<script>
const e=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
async function tai(){
 try{
  const r=await (await fetch('/api/video')).json();
  document.getElementById('ds').innerHTML=r.danh_sach.map(v=>`<tr><td>${v.ma_phim}</td><td><a href="/video/${v.id}">${e(v.ten_file)}</a>${['xong','cho_ban_dich'].includes(v.trang_thai)?`<br><a href="/video/${v.id}"><small>✎ Sửa / dán bản dịch</small></a>`:''}</td>
   <td class="tt ${v.trang_thai}">${e(v.nhan)}${v.trang_thai=='dang_xu_ly'?`<br><small>${e(v.buoc)} ${v.phan_tram}%</small>`:''}</td>
   <td>${v.loi?`<div class="loi">${e(v.loi)}</div>`:''}<div class="gc">${e(v.ghi_chu)}</div></td>
   <td>${v.nut.map(n=>`<button onclick="bam(${v.id},'${n.ma}','${v.trang_thai}','${e(n.nhan)}')">${e(n.nhan)}</button>`).join('')}</td></tr>`).join('');
  const b=await (await fetch('/api/ban_dich')).json(), d=document.getElementById('vd');
  d.style.display=b.chua_nhan_ra.length?'block':'none';
  d.innerHTML='<b>File trong "2. Da dich" chưa dùng được:</b><br>'+b.chua_nhan_ra.map(x=>`${e(x.file)}: ${e(x.ly_do)}`).join('<br>');
 }catch(err){}
}
async function bam(id,ma,tt,nhan){
 if(!confirm(nhan+'?'))return;
 const r=await fetch(`/api/video/${id}/${ma}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({trang_thai:tt})});
 const j=await r.json(); if(!j.ok)alert(j.loi); tai();
}
tai(); setInterval(tai,3000);
</script></html>"""


def _mo_ta(v: dict, thu_tu: int | None, so_lan_toi_da: int) -> dict:
    tt = v["trang_thai"]
    nhan = NHAN_TRANG_THAI.get(tt, tt)
    if tt == "cho" and thu_tu is not None:
        nhan = f"{nhan} (#{thu_tu})"
    elif tt == "loi_thu_lai" and v["thu_lai_luc"]:
        nhan = f"{nhan} (lần {v['so_lan_thu']}/{so_lan_toi_da}, lúc " \
               f"{datetime.fromtimestamp(v['thu_lai_luc']).strftime('%H:%M:%S')})"
    return {
        "id": v["id"], "ma_phim": ma_phim(v["id"]), "ten_file": v["ten_file"], "trang_thai": tt, "nhan": nhan,
        "thu_tu": thu_tu,
        "buoc": v["buoc"], "phan_tram": v["phan_tram"], "loi": v["loi"], "ghi_chu": v["ghi_chu"],
        "so_lan_thu": v["so_lan_thu"], "thu_lai_luc": v["thu_lai_luc"], "pid": v["pid"],
        "thu_muc_tam": v["thu_muc_tam"], "bat_dau_luc": v["bat_dau_luc"], "xong_luc": v["xong_luc"],
        "nut": [{"ma": n, "nhan": NHAN_NUT[n]} for n in nut_duoc_bam(v)],
    }


def tao_app(cfg: dict, kho: Kho, bo: BoDieuPhoi) -> Flask:
    app = Flask(__name__)
    so_lan_toi_da = len(cau_hinh_dieu_phoi(cfg)["thu_lai_sau_giay"])

    @app.get("/api/ping")
    def ping():
        return jsonify({"app": "VietDubAuto", "phien_ban": PHIEN_BAN, "pid": os.getpid()})

    @app.get("/api/video")
    def danh_sach():
        rows = kho.tat_ca()
        cho = sorted((v for v in rows if v["trang_thai"] == "cho"),
                     key=lambda v: (v["vi_tri"] if v["vi_tri"] is not None else 0, v["id"]))
        thu_tu = {v["id"]: i for i, v in enumerate(cho, start=1)}
        return jsonify({"phien_ban": PHIEN_BAN, "che_do": cau_hinh_dieu_phoi(cfg)["che_do"],
                        "danh_sach": [_mo_ta(v, thu_tu.get(v["id"]), so_lan_toi_da) for v in rows]})

    @app.get("/api/ban_dich")
    def ban_dich():
        """File trong '2. Da dich' chưa dùng được và vì sao (GĐ3 hiện lên giao diện)."""
        return jsonify({"chua_nhan_ra": [{"file": k, "ly_do": v} for k, v in sorted(dict(bo._bd_van_de).items())]})

    @app.post("/api/video/<int:vid>/<hanh_dong>")
    def thao_tac(vid: int, hanh_dong: str):
        body = request.get_json(force=True, silent=True) or {}
        try:
            kq = bo.goi(hanh_dong, vid, body.get("trang_thai"))
        except LoiThaoTac as e:
            return jsonify({"ok": False, "loi": e.thong_bao}), e.ma_http
        return jsonify({"ok": True, **kq})

    @app.get("/")
    def trang_chu():
        return TRANG_TAM.replace("{PHIEN_BAN}", PHIEN_BAN)

    from .web_chi_tiet import gan_chi_tiet
    gan_chi_tiet(app, cfg, kho, bo)                 # GĐ3a: sửa bản dịch / nghe thử / dán bản dịch

    return app


def _cai_nhat_ky(work_dir: Path) -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S")
    goc = logging.getLogger()
    goc.setLevel(logging.INFO)
    h1 = logging.StreamHandler(sys.stdout)
    h1.setFormatter(fmt)
    h2 = logging.FileHandler(work_dir / "nhat_ky_chung.txt", encoding="utf-8")
    h2.setFormatter(fmt)
    goc.addHandler(h1)
    goc.addHandler(h2)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


def kiem_tra_cong(cong: int) -> str:
    """'trong' = dùng được · 'vietdub' = một VietDub khác đang dùng · 'khac' = chương trình khác đang dùng."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{cong}/api/ping", timeout=1.5) as r:
            data = json.loads(r.read().decode("utf-8"))
            return "vietdub" if data.get("app") == "VietDubAuto" else "khac"
    except urllib.error.HTTPError:
        return "khac"
    except (urllib.error.URLError, OSError, ValueError):
        pass
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind(("127.0.0.1", cong))
        return "trong"
    except OSError:
        return "khac"
    finally:
        s.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vietdub.app")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--khong-mo-trinh-duyet", action="store_true")
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    dp = cau_hinh_dieu_phoi(cfg)
    work_dir: Path = cfg["work_dir"]
    _cai_nhat_ky(work_dir)
    file_dang_chay = work_dir / "dang_chay.json"

    mb = MotBan(cfg["_root"], work_dir)
    if not mb.giu():
        try:
            cong = int(json.loads(file_dang_chay.read_text(encoding="utf-8"))["cong"])
        except Exception:
            cong = int(dp["cong"])
        print(f"VietDubAuto đang chạy rồi — mở giao diện ở http://127.0.0.1:{cong}", flush=True)
        if not a.khong_mo_trinh_duyet:
            webbrowser.open(f"http://127.0.0.1:{cong}")
        return 0

    cong = int(dp["cong"])
    tt = kiem_tra_cong(cong)
    if tt != "trong":
        ai = "một bản VietDubAuto khác (cài ở thư mục khác)" if tt == "vietdub" else "một chương trình khác"
        print(f"LỖI: cổng {cong} đang bị {ai} dùng. Tắt chương trình đó, hoặc đổi 'dieu_phoi: cong:' trong "
              f"config.yaml sang số khác (ví dụ 5050).", flush=True)
        return 2
    file_dang_chay.write_text(json.dumps({"cong": cong, "pid": os.getpid()}), encoding="utf-8")

    kho = Kho(work_dir / "vietdub.db")
    bo = BoDieuPhoi(cfg, kho)
    bo.start()
    bo.san_sang.wait(30)
    app = tao_app(cfg, kho, bo)

    from werkzeug.serving import make_server
    may_chu = make_server("127.0.0.1", cong, app, threaded=True)
    log.info("VietDubAuto %s (chế độ %s) đang chạy ở http://127.0.0.1:%d", PHIEN_BAN, dp["che_do"], cong)
    log.info("Theo dõi: %s", cfg["input_dir"])
    if not a.khong_mo_trinh_duyet:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{cong}")).start()
    try:
        may_chu.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        log.info("Đang tắt...")
        bo.dung()
        bo.join(30)
        try:
            file_dang_chay.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
