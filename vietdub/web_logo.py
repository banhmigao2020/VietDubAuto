"""Khung "Logo kênh" trên trang Cài đặt: tải ảnh, chọn góc, cỡ, độ đậm, xem thử trên một khung hình."""
from __future__ import annotations

import base64
import binascii
import json
import subprocess
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request

from . import logo_kenh as lk
from .web_dich_ai import _json, luu_cai_dat

_KHONG_CUA_SO = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ANH_TOI_DA = 10 * 1024 * 1024


def _khung_hinh(cfg: dict, v: dict) -> bytes | None:
    """Một khung hình ở khoảng 1/3 phim gốc; không lấy được thì None."""
    goc = next((p for p in (cfg["input_dir"] / v["ten_file"],
                            cfg["input_dir"] / "_da_xu_ly" / (v.get("ten_trong_da_xu_ly") or v["ten_file"]))
                if p.exists()), None)
    if goc is None:
        return None
    try:
        dai = float(json.loads((cfg["work_dir"] / v["thu_muc_tam"] / "kiem_tra.json").read_text("utf-8"))["duration"])
    except (OSError, ValueError, KeyError, TypeError):
        dai = 0.0
    try:
        r = subprocess.run([str(cfg["ffmpeg"]["ffmpeg"]), "-v", "error", "-nostdin", "-ss", f"{dai / 3:.2f}", "-i",
                            str(goc), "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "-"], capture_output=True,
                           stdin=subprocess.DEVNULL, creationflags=_KHONG_CUA_SO, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 and r.stdout else None


def gan_logo(app: Flask, cfg: dict, kho) -> None:
    @app.get("/api/logo")
    def doc_logo():
        return jsonify({**{k: lk.cau_hinh(cfg)[k] for k in lk.MAC_DINH}, "co_anh": lk.tep_logo(cfg).exists(),
                        "cac_goc": lk.GOC})

    @app.post("/api/logo")
    def ghi_logo():
        body = _json()
        if body is None:
            return jsonify({"ok": False, "loi": "Yêu cầu không hợp lệ"}), 400
        try:
            moi = lk.kiem_tra(body)
        except lk.LoiLogo as e:
            return jsonify({"ok": False, "loi": str(e)}), 400
        if moi.get("bat") and not lk.tep_logo(cfg).exists():
            return jsonify({"ok": False, "loi": "Chưa có ảnh logo: hãy chọn ảnh trước khi bật."}), 400
        luu_cai_dat(cfg, "logo", moi)
        return jsonify({"ok": True})

    @app.post("/api/logo/anh")
    def tai_anh():
        du_lieu = str((_json() or {}).get("anh") or "").rpartition(",")[2]      # data:image/png;base64,....
        try:
            anh = base64.b64decode(du_lieu, validate=True)
        except (binascii.Error, ValueError):
            anh = b""
        if not anh:
            return jsonify({"ok": False, "loi": "Chưa nhận được ảnh."}), 400
        if len(anh) > ANH_TOI_DA:
            return jsonify({"ok": False, "loi": "Ảnh nặng quá 10 MB, fen chọn ảnh nhỏ hơn."}), 400
        try:
            lk.luu_anh(cfg, anh)
        except lk.LoiLogo as e:
            return jsonify({"ok": False, "loi": str(e)}), 400
        return jsonify({"ok": True})

    @app.get("/api/logo/xem_thu")
    def xem_thu():
        """Ảnh xem thử với góc / cỡ / độ đậm đang chọn (chưa cần lưu). Có ?vid thì lấy hình đúng video đó."""
        tep = lk.tep_logo(cfg)
        if not tep.exists():
            abort(404)
        try:
            ch = lk.cau_hinh(cfg, lk.kiem_tra({k: request.args[k] for k in ("goc", "co", "do_mo") if k in request.args}))
        except lk.LoiLogo:
            abort(400)
        vid = request.args.get("vid", type=int)
        ds = [v for v in kho.tat_ca() if vid is None or v["id"] == vid]
        khung = next((k for k in (_khung_hinh(cfg, v) for v in sorted(ds, key=lambda v: -v["id"])[:3]) if k), None)
        return Response(lk.xem_thu(khung, tep, ch), mimetype="image/jpeg", headers={"Cache-Control": "no-store"})


KHUNG_LOGO = """<h3 id="logo">Logo kênh ở góc video</h3>
<p class="gc">Logo hiện suốt video thành phẩm. Nên dùng ảnh PNG nền trong suốt. Góc dưới dễ đụng phụ đề, nên chọn góc trên.
Logo của kênh Trung có sẵn trong phim không bị xóa, fen chọn góc còn trống.</p>
<div class="muc"><label for="lg_tep">Ảnh logo (PNG, JPG, WEBP)</label><input type="file" id="lg_tep" accept="image/png,image/jpeg,image/webp" style="width:160px"><span class="gc" id="lg_anh"></span></div>
<div class="muc"><label for="lg_bat">Hiện logo trên video</label><input type="checkbox" id="lg_bat"><span class="gc">Từng video có thể chỉnh riêng ở trang của video đó</span></div>
<div class="muc"><label for="lg_goc">Góc đặt logo</label><select id="lg_goc"></select><span></span></div>
<div class="muc"><label for="lg_co">Cỡ logo</label><input type="range" id="lg_co" min="0.04" max="0.3" step="0.01"><span class="gc" id="lg_co_so"></span></div>
<div class="muc"><label for="lg_do_mo">Độ đậm</label><input type="range" id="lg_do_mo" min="0.1" max="1" step="0.05"><span class="gc" id="lg_do_mo_so"></span></div>
<p><button class="nut chinh" onclick="luu_logo()">Lưu logo</button> <span id="lg_tb"></span></p>
<img id="lg_xem" alt="Xem thử logo trên một khung hình" style="display:none;max-width:640px;width:100%;border:1px solid #ccc">
<script>
const lg=k=>document.getElementById('lg_'+k);let lg_hen=0;
function lg_so(){lg('co_so').textContent=Math.round(lg('co').value*100)+'% chiều cao video';lg('do_mo_so').textContent=Math.round(lg('do_mo').value*100)+'% (càng thấp càng mờ)'}
function lg_ve(){lg_so();clearTimeout(lg_hen);lg_hen=setTimeout(()=>{lg('xem').src='/api/logo/xem_thu?'+new URLSearchParams({goc:lg('goc').value,co:lg('co').value,do_mo:lg('do_mo').value,t:Date.now()})},250)}
async function tai_logo(){const j=await (await fetch('/api/logo')).json();
 lg('goc').innerHTML=Object.entries(j.cac_goc).map(([k,t])=>`<option value="${k}">${e(t)}</option>`).join('');
 lg('goc').value=j.goc;lg('co').value=j.co;lg('do_mo').value=j.do_mo;lg('bat').checked=j.bat;lg_anh(j.co_anh)}
function lg_anh(co){lg('anh').textContent=co?'Đã có ảnh logo. Chọn ảnh khác để thay':'Chưa có ảnh logo';lg('bat').disabled=!co;
 lg('xem').style.display=co?'block':'none';if(co)lg_ve();else lg_so()}
const lg_post=async(duong,b)=>(await fetch(duong,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})).json();
lg('tep').onchange=()=>{const f=lg('tep').files[0];if(!f)return;const r=new FileReader();r.onload=async()=>{const j=await lg_post('/api/logo/anh',{anh:r.result});
 lg('tb').textContent=j.ok?'Đã nhận ảnh. Chỉnh xong nhớ bấm Lưu logo.':j.loi;lg('tep').value='';if(j.ok){lg_anh(true);lg('bat').checked=true}};r.readAsDataURL(f)};
for(const k of ['goc','co','do_mo'])lg(k).oninput=lg_ve;
async function luu_logo(){const j=await lg_post('/api/logo',{bat:lg('bat').checked,goc:lg('goc').value,co:+lg('co').value,do_mo:+lg('do_mo').value});
 lg('tb').textContent=j.ok?'Đã lưu. Áp dụng cho video ghép từ bây giờ.':j.loi}
tai_logo();
</script>"""
