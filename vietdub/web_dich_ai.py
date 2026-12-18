"""Phần 2.5 — giao diện dịch bằng AI trên trang Cài đặt: chọn cách dịch, chọn AI, nhập key, thử kết nối.

Key: ghi thẳng vào bi_mat.yaml trên máy fen; giao diện chỉ thấy 4 ký tự cuối, không bao giờ trả key về trình duyệt.
"""
from __future__ import annotations

from pathlib import Path

import yaml
from flask import Flask, jsonify, request

from .core import dich_ai as da


def luu_cai_dat(cfg: dict, nhanh: str, gia_tri: dict) -> None:
    """Ghi các mục của một nhánh (vd 'dich_ai') vào cai_dat.yaml (giữ các mục khác) và áp dụng ngay vào cfg."""
    p = Path(cfg["_config_path"]).parent / "cai_dat.yaml"
    try:
        cu = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}
    except (OSError, yaml.YAMLError):
        cu = {}
    cu.setdefault(nhanh, {}).update(gia_tri)
    tam = p.with_name(p.name + ".dang_ghi")
    tam.write_text("# Cài đặt chỉnh trên giao diện VietDubAuto — đè lên config.yaml. Xóa file này = về mặc định.\n"
                   + yaml.safe_dump(cu, allow_unicode=True, sort_keys=True), encoding="utf-8")
    tam.replace(p)
    cfg.setdefault(nhanh, {}).update(gia_tri)


def _json() -> dict | None:
    """Chỉ nhận yêu cầu kiểu application/json: trang web lạ không gửi được (trình duyệt chặn khi khác nguồn)."""
    if not request.is_json:
        return None
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else None


def gan_dich_ai(app: Flask, cfg: dict) -> None:
    @app.get("/api/dich_ai")
    def doc():
        ch = da.cau_hinh(cfg)
        bm = da.doc_bi_mat(cfg)
        c = da.chon_ai(cfg)
        ai = []
        for ma in da.ds_ai(cfg):
            tt = da.thong_tin_ai(cfg, ma)
            ai.append({"ma": ma, "ten": tt.get("ten", ma), "nha": tt["nha"], "ten_nha": da.NHA[tt["nha"]]["ten"],
                       "model": tt.get("model", ""), "gia": tt.get("gia") or [0, 0], "co_key": da.co_key(cfg, ma)})
        dung_nha = {a["nha"] for a in ai}
        nha = [{"ma": k, "ten": x["ten"], "lay_key": x["lay_key"], "key": da.che_key(str(bm.get(x["khoa"]) or ""))}
               for k, x in da.NHA.items() if k in dung_nha or bm.get(x["khoa"])]
        return jsonify({"che_do": ch.get("che_do"), "tang_1": ch.get("tang_1") or "", "tang_2": ch.get("tang_2") or "",
                        "du_phong": ch.get("du_phong") or "", "ai": ai, "nha": nha,
                        "dang_dung": {k: (da.thong_tin_ai(cfg, c[k]).get("ten") if c[k] else None)
                                      for k in ("tang_1", "tang_2", "du_phong")}, "loi": c["loi"]})

    @app.post("/api/dich_ai/cai_dat")
    def ghi():
        body = _json()
        if body is None:
            return jsonify({"ok": False, "loi": "Yêu cầu không hợp lệ"}), 400
        co = set(da.ds_ai(cfg))
        moi = {}
        if "che_do" in body:
            if body["che_do"] not in ("thu_cong", "tu_dong"):
                return jsonify({"ok": False, "loi": "Cách dịch phải là thu_cong hoặc tu_dong"}), 400
            moi["che_do"] = body["che_do"]
        for k, them in (("tang_1", {""}), ("tang_2", {"", "khong"}), ("du_phong", {""})):
            if k in body:
                x = str(body[k] or "")
                if x not in co | them:
                    return jsonify({"ok": False, "loi": f"Không có AI '{x}'"}), 400
                moi[k] = x
        luu_cai_dat(cfg, "dich_ai", moi)
        c = da.chon_ai(cfg)
        canh_bao = c["loi"] if moi.get("che_do") == "tu_dong" else ""
        return jsonify({"ok": True, "canh_bao": canh_bao})

    @app.post("/api/dich_ai/key")
    def key():
        body = _json()
        if body is None:
            return jsonify({"ok": False, "loi": "Yêu cầu không hợp lệ"}), 400
        nha = str(body.get("nha") or "")
        if nha not in da.NHA:
            return jsonify({"ok": False, "loi": "Không có nhà cung cấp này"}), 400
        k = str(body.get("key") or "").strip()
        if k and (len(k) < 8 or any(ch.isspace() for ch in k)):
            return jsonify({"ok": False, "loi": "Key không hợp lệ (quá ngắn hoặc có khoảng trắng)"}), 400
        da.ghi_key(cfg, nha, k)
        return jsonify({"ok": True, "key": da.che_key(k)})

    @app.post("/api/dich_ai/thu")
    def thu():
        ma = str((_json() or {}).get("ma") or "")
        if ma not in da.ds_ai(cfg):
            return jsonify({"ok": False, "loi": "Không có AI này"}), 400
        return jsonify(da.thu_ket_noi(cfg, ma))


KHUNG_AI = """<style>.muc_ai{grid-template-columns:minmax(0,360px) 300px minmax(0,1fr)}.muc_ai select{width:100%}</style>
<h3>Dịch bằng AI</h3>
<p class="gc">Dịch thủ công (ChatGPT / Claude trên web rồi lưu vào <b>2. Da dich</b> hoặc dán trên trang video) vẫn chạy
như cũ. AI chỉ dịch khi fen bật "Tự động trọn gói" dưới đây, hoặc bấm <b>🤖 Dịch bằng AI</b> trên một video đang chờ bản dịch.
Bản dịch của fen luôn được ưu tiên hơn bản của AI.</p>
<div class="muc muc_ai"><label for="ai_che_do">Tự động trọn gói</label><select id="ai_che_do">
<option value="thu_cong">Tắt — tui làm thủ công (như trước)</option><option value="tu_dong">Bật — Tự động trọn gói</option>
</select><span class="gc">Bật: video mới tự dịch bằng AI, soát, sửa, lồng tiếng tới cuối, không chờ duyệt bảng nhân vật
(fen sửa bảng sau rồi bấm "Dịch lại theo bảng mới"). Tắt: fen tự dịch, hoặc bấm "Dịch bằng AI" từng video; tập đầu của
mỗi phim chờ fen duyệt bảng nhân vật rồi mới dịch.</span></div>
<div class="muc muc_ai"><label for="ai_tang_1">AI dịch chính</label><select id="ai_tang_1"></select><span class="gc" id="ai_dung_1"></span></div>
<div class="muc muc_ai"><label for="ai_tang_2">AI sửa câu lỗi (quá dài, sót chữ Hán, chưa dịch)</label><select id="ai_tang_2"></select><span class="gc" id="ai_dung_2"></span></div>
<div class="muc muc_ai"><label for="ai_du_phong">AI dự phòng (khi AI chính hết lượt / lỗi key)</label><select id="ai_du_phong"></select><span class="gc" id="ai_dung_3"></span></div>
<p><button class="nut chinh" onclick="luu_ai()">Lưu cách dịch</button> <span id="ai_tb"></span></p>
<h4>Các AI</h4><table><thead><tr><th>AI</th><th>Model</th><th>Giá ước (USD / 1 triệu token gửi → nhận)</th><th>Key</th><th></th></tr></thead><tbody id="ai_ds"></tbody></table>
<h4>Key</h4><p class="gc">Key chỉ lưu trong file <b>bi_mat.yaml</b> trên máy này, chỉ gửi tới đúng nhà cung cấp. <b>Không gửi key qua chat.</b></p>
<table><tbody id="ai_key"></tbody></table>
<script>
let A=null;
async function tai_ai(){A=await (await fetch('/api/dich_ai')).json();
 const op=(ds,dau)=>dau.map(([v,t])=>`<option value="${v}">${e(t)}</option>`).join('')+ds.map(a=>`<option value="${a.ma}">${e(a.ten)}${a.co_key?'':' (chưa có key)'}</option>`).join('');
 document.getElementById('ai_che_do').value=A.che_do;
 document.getElementById('ai_tang_1').innerHTML=op(A.ai,[['','Tự chọn: AI đầu tiên đã có key']]);
 document.getElementById('ai_tang_2').innerHTML=op(A.ai,[['','Cùng AI dịch chính'],['khong','Không sửa']]);
 document.getElementById('ai_du_phong').innerHTML=op(A.ai,[['','Không có']]);
 for(const k of ['tang_1','tang_2','du_phong'])document.getElementById('ai_'+k).value=A[k];
 document.getElementById('ai_dung_1').innerHTML=A.loi?`<span class="loi">${e(A.loi)}</span>`:'Đang dùng: '+e(A.dang_dung.tang_1);
 document.getElementById('ai_dung_2').textContent=A.dang_dung.tang_2?'Đang dùng: '+A.dang_dung.tang_2:(A.loi?'':'Không sửa');
 document.getElementById('ai_dung_3').textContent=A.dang_dung.du_phong?'Đang dùng: '+A.dang_dung.du_phong:'';
 document.getElementById('ai_ds').innerHTML=A.ai.map(a=>`<tr><td>${e(a.ten)}<br><span class="gc">${e(a.ten_nha)}</span></td><td><code>${e(a.model)}</code></td>
  <td>${a.gia[0]} → ${a.gia[1]}</td><td>${a.co_key?'✔ có':'<span class="gc">chưa có</span>'}</td>
  <td><button class="nut" onclick="thu_ai('${a.ma}',this)" ${a.co_key?'':'disabled'}>Thử kết nối</button> <span class="gc" id="thu_${a.ma}"></span></td></tr>`).join('');
 document.getElementById('ai_key').innerHTML=A.nha.map(n=>`<tr><td>${e(n.ten)}</td><td>${n.key?'<b>'+e(n.key)+'</b>':'<span class="gc">chưa có</span>'}</td>
  <td><input type="password" id="key_${n.ma}" placeholder="dán key mới vào đây" autocomplete="off" style="width:260px"></td>
  <td><button class="nut" onclick="luu_key('${n.ma}')">Lưu key</button>${n.key?` <button class="nut" onclick="xoa_key('${n.ma}')">Xóa</button>`:''}</td>
  <td class="gc">Lấy key: <a href="${n.lay_key}" target="_blank" rel="noopener">${e(n.lay_key.replace('https://',''))}</a></td></tr>`).join('')}
async function luu_ai(){const b={};for(const k of ['che_do','tang_1','tang_2','du_phong'])b[k]=document.getElementById('ai_'+k).value;
 const j=await (await fetch('/api/dich_ai/cai_dat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})).json();
 document.getElementById('ai_tb').textContent=j.ok?('Đã lưu.'+(j.canh_bao?' Lưu ý: '+j.canh_bao:'')):j.loi;tai_ai()}
async function luu_key(n){const o=document.getElementById('key_'+n),k=o.value.trim();if(!k){alert('Chưa dán key.');return}
 const j=await (await fetch('/api/dich_ai/key',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nha:n,key:k})})).json();
 o.value='';if(!j.ok)alert(j.loi);tai_ai()}
async function xoa_key(n){if(!confirm('Xóa key này khỏi máy?'))return;
 await fetch('/api/dich_ai/key',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nha:n,key:''})});tai_ai()}
async function thu_ai(ma,b){const o=document.getElementById('thu_'+ma);o.textContent='Đang thử...';b.disabled=true;
 try{const j=await (await fetch('/api/dich_ai/thu',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ma})})).json();
 o.innerHTML=j.ok?`✔ "${e(j.tra_loi)}" (${j.giay} giây)`:`<span class="loi">${e(j.loi)}</span>`}finally{b.disabled=false}}
tai_ai();
</script>"""
