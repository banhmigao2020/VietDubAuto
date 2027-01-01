"""Giao diện nhạc nền: phần chung ở trang Cài đặt, phần riêng ở trang từng video, và nghe thử."""
from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np
from flask import Flask, Response, abort, jsonify, request

from .core import nhac_nen as nn
from .core.dieuphoi import LoiThaoTac
from .core.xep_giong import SR
from .web_dich_ai import _json, luu_cai_dat


def _wav(x: np.ndarray) -> Response:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return Response(buf.getvalue(), mimetype="audio/wav", headers={"Cache-Control": "no-store"})


def gan_nhac_nen(app: Flask, cfg: dict, kho, bo) -> None:
    def _video(vid: int) -> tuple[dict, Path]:
        v = next((x for x in kho.tat_ca() if x["id"] == vid), None)
        if v is None:
            abort(404)
        return v, Path(cfg["work_dir"]) / v["thu_muc_tam"]

    def _loi(e, ma: int = 400):
        return jsonify({"ok": False, "loi": str(e)}), ma

    @app.get("/api/nhac_nen")
    def doc_nhac():
        return jsonify({"ds": nn.ds_nhac(cfg), **nn.cau_hinh(cfg)})

    @app.post("/api/nhac_nen")
    def ghi_nhac():
        b = _json()
        if b is None:
            return _loi("Yêu cầu không hợp lệ")
        bat = bool(b.get("bat"))
        try:
            file, al = nn.kiem_tra_chon(cfg, b.get("file"), b.get("am_luong"), can_file=bat)
        except nn.LoiNhac as e:
            return _loi(e)
        luu_cai_dat(cfg, "nhac_nen", {"bat": bat, "file": file, "am_luong": al})
        return jsonify({"ok": True})

    @app.get("/api/nhac_nen/nghe_thu")
    def nghe_thu_chung():
        try:
            file, al = nn.kiem_tra_chon(cfg, request.args.get("file"), request.args.get("am_luong"))
            return _wav(nn.nghe_thu(cfg, {"file": file, "am_luong": al}))
        except nn.LoiNhac as e:
            return _loi(e)

    @app.get("/api/video/<int:vid>/nhac_nen")
    def doc_nhac_video(vid: int):
        _, tm = _video(vid)
        r = nn.doc_tuy_chon(tm).get("nhac") or {}
        chung = nn.cau_hinh(cfg)
        return jsonify({"ds": nn.ds_nhac(cfg), "chung": chung, "kieu": r.get("kieu", "chung"),
                        "file": r.get("file") or chung["file"], "am_luong": r.get("am_luong", chung["am_luong"])})

    def _chon_gui_len(d) -> dict:
        kieu = str(d.get("kieu") or "")
        if kieu not in ("chung", "rieng", "tat"):
            raise nn.LoiNhac("Kiểu nhạc phải là chung, rieng hoặc tat.")
        if kieu != "rieng":
            return {"kieu": kieu}
        file, al = nn.kiem_tra_chon(cfg, d.get("file"), d.get("am_luong"))
        return {"kieu": kieu, "file": file, "am_luong": al}

    @app.post("/api/video/<int:vid>/nhac_nen")
    def ghi_nhac_video(vid: int):
        v, _ = _video(vid)
        b = _json()
        if b is None:
            return _loi("Yêu cầu không hợp lệ")
        try:
            kq = bo.goi("xuat_lai", vid, b.get("trang_thai"),
                        du_lieu={"tuy_chon": {"nhac": _chon_gui_len(b)}, "tu_buoc": "tron_am"})
        except nn.LoiNhac as e:
            return _loi(e)
        except LoiThaoTac as e:
            return _loi(e.thong_bao, e.ma_http)
        return jsonify({"ok": True, **kq})

    @app.get("/api/video/<int:vid>/nhac_nen/nghe_thu")
    def nghe_thu_video(vid: int):
        v, tm = _video(vid)
        goc = next((p for p in (cfg["input_dir"] / v["ten_file"],
                                cfg["input_dir"] / "_da_xu_ly" / (v.get("ten_trong_da_xu_ly") or v["ten_file"]))
                    if p.exists()), None)
        if goc is None:
            return _loi("Không thấy video gốc để nghe thử.", 409)
        try:
            c = _chon_gui_len(request.args)
            if c["kieu"] == "chung":
                chon = nn.chon_nhac(cfg)
            else:
                chon = c if c["kieu"] == "rieng" and c["am_luong"] > 0 else None
            return _wav(nn.nghe_thu(cfg, chon, goc, tm))
        except nn.LoiNhac as e:
            return _loi(e)


# Dùng chung cho 2 trang: nút nghe thử (bấm lần nữa là dừng) và danh sách bài
_JS_CHUNG = """
let nhacAm=null;
function nhac_dung(){if(nhacAm){nhacAm.pause();nhacAm=null}document.getElementById('nhac_thu').textContent='🔈 Nghe thử'}
async function nhac_phat(url){if(nhacAm){nhac_dung();return}const b=document.getElementById('nhac_thu'),o=document.getElementById('nhac_tb');
 b.disabled=true;b.textContent='Đang trộn thử…';o.textContent='';
 try{const r=await fetch(url);if(!r.ok){let l='Không nghe thử được.';try{l=(await r.json()).loi||l}catch(x){}o.textContent=l;nhac_dung();return}
  const u=URL.createObjectURL(await r.blob());nhacAm=new Audio(u);nhacAm.onended=()=>{URL.revokeObjectURL(u);nhac_dung()};await nhacAm.play();b.textContent='■ Dừng'}
 catch(x){o.textContent='Không phát được đoạn nghe thử.';nhac_dung()}finally{b.disabled=false}}
function nhac_bai(ds,chon){const o=ds.slice();if(chon&&!o.includes(chon))o.unshift(chon);
 return '<option value="">(chưa chọn bài)</option>'+o.map(t=>`<option value="${e(t)}">${e(t)}${ds.includes(t)?'':' (không thấy file)'}</option>`).join('')}
const nhac_gui=(url,b)=>fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json());
"""

KHUNG_NHAC = """<h3 id="nhac_nen">Nhạc nền</h3>
<p class="gc">Bỏ file nhạc (mp3, wav, m4a, flac...) vào thư mục <b>Nhạc nền</b> rồi chọn bài ở đây. Nhạc ngắn hơn phim tự lặp lại,
cuối phim nhỏ dần. Áp dụng cho mọi video xử lý từ bây giờ; muốn đổi riêng một video thì mở trang của video đó.
<button class="nut" onclick="nhac_mo()">📂 Mở thư mục Nhạc nền</button> <button class="nut" onclick="tai_nhac()">↻ Đọc lại danh sách</button></p>
<div class="muc muc_ai"><label for="nhac_bat">Thêm nhạc nền vào video</label><input type="checkbox" id="nhac_bat" style="justify-self:start"><span></span></div>
<div class="muc muc_ai"><label for="nhac_file">Bài nhạc</label><select id="nhac_file" onchange="nhac_dung()"></select><span class="gc" id="nhac_so"></span></div>
<div class="muc muc_ai"><label for="nhac_al">Âm lượng nhạc: <b id="nhac_so_al"></b></label>
<input type="range" id="nhac_al" min="0" max="100" step="1" oninput="nhac_dung();document.getElementById('nhac_so_al').textContent=this.value+'%'">
<span class="gc">20% là nhạc nhỏ nằm dưới giọng thuyết minh; 100% là to ngang giọng. Bài thu to hay nhỏ đều được cân về cùng mức.</span></div>
<p><button class="nut" id="nhac_thu" onclick="nhac_phat('/api/nhac_nen/nghe_thu?'+new URLSearchParams({file:document.getElementById('nhac_file').value,am_luong:document.getElementById('nhac_al').value}))">🔈 Nghe thử</button>
<button class="nut chinh" onclick="luu_nhac()">Lưu nhạc nền</button> <span id="nhac_tb"></span></p>
<script>""" + _JS_CHUNG + """
async function tai_nhac(){const j=await (await fetch('/api/nhac_nen')).json(),g=i=>document.getElementById(i);
 g('nhac_bat').checked=j.bat;g('nhac_file').innerHTML=nhac_bai(j.ds,j.file);g('nhac_file').value=j.file;
 g('nhac_al').value=j.am_luong;g('nhac_so_al').textContent=j.am_luong+'%';
 g('nhac_so').textContent=j.ds.length?`Có ${j.ds.length} bài trong thư mục`:'Thư mục Nhạc nền chưa có bài nào'}
async function nhac_mo(){const j=await (await fetch('/api/mo_thu_muc/nhac_nen',{method:'POST'})).json();if(!j.ok)alert(j.loi)}
async function luu_nhac(){const g=i=>document.getElementById(i);
 const j=await nhac_gui('/api/nhac_nen',{bat:g('nhac_bat').checked,file:g('nhac_file').value,am_luong:g('nhac_al').value});
 g('nhac_tb').textContent=j.ok?'Đã lưu. Áp dụng cho video xử lý từ bây giờ.':j.loi;if(j.ok)tai_nhac()}
tai_nhac();
</script>"""

KHUNG_NHAC_VIDEO = """<details id="hop_nhac"><summary>🎵 Nhạc nền của video này</summary>
<p><select id="nhac_kieu" onchange="nhac_ve()"><option value="chung">Theo cài đặt chung</option><option value="rieng">Chọn riêng cho video này</option><option value="tat">Không có nhạc</option></select>
<span id="nhac_rieng"><select id="nhac_file" onchange="nhac_dung()" aria-label="Bài nhạc"></select>
<label>Âm lượng <input type="range" id="nhac_al" min="0" max="100" step="1" style="vertical-align:middle" oninput="nhac_dung();document.getElementById('nhac_so_al').textContent=this.value+'%'"> <b id="nhac_so_al"></b></label></span>
<span class="gc" id="nhac_chung"></span></p>
<p><button class="nut" id="nhac_thu" onclick="nhac_phat(`/api/video/${VID}/nhac_nen/nghe_thu?`+new URLSearchParams(nhac_chon()))">🔈 Nghe thử</button>
<button class="nut chinh" id="nhac_luu" onclick="luu_nhac()">Lưu nhạc nền</button> <span id="nhac_tb"></span><br>
<span class="gc">Video đã xong: chỉ trộn lại tiếng rồi xuất lại, không dịch hay tạo giọng lại. Chưa có bài? Bỏ file vào thư mục Nhạc nền
(mở ở <a href="/cai_dat#nhac_nen">Cài đặt</a>).</span></p></details>
<script>""" + _JS_CHUNG + """
let NHAC=null;const ng=i=>document.getElementById(i);
const nhac_chon=()=>({kieu:ng('nhac_kieu').value,file:ng('nhac_file').value,am_luong:ng('nhac_al').value});
function nhac_ve(){nhac_dung();const k=ng('nhac_kieu').value,c=NHAC.chung;ng('nhac_rieng').style.display=k=='rieng'?'':'none';
 ng('nhac_chung').textContent=k!='chung'?'':c.bat&&c.file?`Đang là: ${c.file}, âm lượng ${c.am_luong}%`:'Đang là: không có nhạc'}
async function tai_nhac(){NHAC=await (await fetch(`/api/video/${VID}/nhac_nen`)).json();ng('nhac_kieu').value=NHAC.kieu;
 ng('nhac_file').innerHTML=nhac_bai(NHAC.ds,NHAC.file);ng('nhac_file').value=NHAC.file;ng('nhac_al').value=NHAC.am_luong;
 ng('nhac_so_al').textContent=NHAC.am_luong+'%';nhac_ve()}
function nhac_nut(tt){ng('nhac_luu').textContent=tt=='xong'?'Trộn nhạc và xuất lại':'Lưu nhạc nền';ng('nhac_luu').disabled=tt=='dang_xu_ly'}
async function luu_nhac(){if(!NHAC)return;const tt=D?D.trang_thai:undefined;if(tt=='xong'&&!confirm('Trộn lại tiếng và xuất lại video này? Bản thành phẩm cũ sẽ được thay.'))return;
 const j=await nhac_gui(`/api/video/${VID}/nhac_nen`,{...nhac_chon(),trang_thai:tt});
 ng('nhac_tb').textContent=j.ok?(j.xuat_lai?'Đã lưu. Video vào hàng chờ để trộn lại tiếng.':'Đã lưu. Nhạc sẽ được trộn khi video tới bước Trộn âm.'):j.loi;if(j.ok)tai()}
document.getElementById('hop_nhac').addEventListener('toggle',()=>{if(!NHAC)tai_nhac()});
</script>"""
