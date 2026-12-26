"""Phần 2.7 — trang "Bảng nhân vật": xem / sửa / duyệt bảng nhân vật từng bộ phim, dịch lại theo bảng mới."""
from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, request

from .core import bang_nhan_vat as bnv
from .core.dieuphoi import LoiThaoTac
from .web_dich_ai import _json


def _thu_muc(bo, v: dict) -> Path | None:
    if not v.get("thu_muc_tam"):
        return None
    try:
        return bo._thu_muc_cua(v)
    except Exception:
        return None


def _video_cua_phim(kho, bo) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for v in kho.tat_ca():
        if v["trang_thai"] == "da_loai_bo":
            continue
        k = bnv.khoa_phim(bnv.ten_phim(v["ten_file"]))
        tm = _thu_muc(bo, v)
        cho = False
        if tm is not None:
            f = tm / "dich_ai" / "cho_duyet_bang"
            try:
                cho = f.exists() and f.read_text(encoding="utf-8").strip() == k
            except OSError:
                cho = False
        out.setdefault(k, []).append({"id": v["id"], "ten_file": v["ten_file"], "trang_thai": v["trang_thai"],
                                      "cho_duyet": cho and v["trang_thai"] == "cho_ban_dich", "_tm": tm})
    return out


def _tom_tat(b: dict, vds: list[dict]) -> dict:
    return {"khoa": b["khoa"], "ten_phim": b.get("ten_phim", ""), "trang_thai": b.get("trang_thai", "cho_duyet"),
            "so_nhan_vat": len(b.get("nhan_vat") or []), "so_cap": len(b.get("xung_ho") or []),
            "so_moi": sum(1 for x in (b.get("nhan_vat") or []) + (b.get("xung_ho") or []) if x.get("moi")),
            "cap_nhat_luc": b.get("cap_nhat_luc", ""), "so_video": len(vds),
            "so_cho_duyet": sum(1 for x in vds if x["cho_duyet"])}


def gan_bang_nhan_vat(app: Flask, cfg: dict, kho, bo) -> None:
    @app.get("/bang_nhan_vat")
    def trang_bang():
        return TRANG

    @app.get("/api/bang_nhan_vat")
    def ds_bang():
        vds = _video_cua_phim(kho, bo)
        return jsonify({"phim": [_tom_tat(b, vds.get(b["khoa"], [])) for b in bnv.tat_ca(cfg)]})

    @app.get("/api/bang_nhan_vat/<khoa>")
    def mot_bang(khoa: str):
        try:
            b = bnv.doc(cfg, khoa)
        except ValueError:
            b = None
        if b is None:
            return jsonify({"ok": False, "loi": "Không có bảng nhân vật này"}), 404
        from .core.dich_ai import cau_can_dich_lai
        ds = []
        for x in _video_cua_phim(kho, bo).get(khoa, []):
            tm = x.pop("_tm")
            n = len(cau_can_dich_lai(tm, b)) if tm is not None and x["trang_thai"] in ("xong", "cho_ban_dich") \
                else 0
            ds.append({**x, "so_cau_anh_huong": n})
        return jsonify({"ok": True, "bang": b, "video": ds})

    @app.post("/api/bang_nhan_vat/<khoa>")
    def luu_bang(khoa: str):
        body = _json()
        if body is None:
            return jsonify({"ok": False, "loi": "Yêu cầu không hợp lệ"}), 400
        hanh_dong = str(body.get("hanh_dong") or "luu")
        if hanh_dong not in ("luu", "duyet", "dich_lai", "lap_lai"):
            return jsonify({"ok": False, "loi": "Thao tác không hợp lệ"}), 400
        with bnv.KHOA_GHI:
            try:
                b = bnv.doc(cfg, khoa)
            except ValueError:
                b = None
            if b is None:
                return jsonify({"ok": False, "loi": "Không có bảng nhân vật này"}), 404
            if hanh_dong == "lap_lai":                   # bảng trống / hỏng: xóa để AI lập lại từ lời thoại
                moi = bnv.bang_moi(b.get("ten_phim") or "")
                b.update({k: moi[k] for k in ("boi_canh", "the_loai", "thoi_dai", "nhan_vat", "xung_ho", "thuat_ngu")})
                b.update(trang_thai="cho_duyet", da_doc=[], phien_ban=int(b.get("phien_ban") or 0) + 1)
            elif isinstance(body.get("bang"), dict):
                try:
                    pb = int(body.get("phien_ban"))
                except (TypeError, ValueError):
                    pb = -1
                if pb != int(b.get("phien_ban") or 0):
                    return jsonify({"ok": False, "loi": "Bảng vừa được cập nhật (AI vừa thêm nhân vật từ tập mới). "
                                                         "Tải lại trang rồi sửa lại."}), 409
                moi = bnv.chuan_hoa(body["bang"])
                if any(moi[k] != bnv.chuan_hoa(b)[k] for k in moi):
                    b.update(moi)
                    b["phien_ban"] = int(b.get("phien_ban") or 0) + 1
            if hanh_dong in ("duyet", "dich_lai"):        # bấm dịch lại theo bảng = fen đã ưng bảng này
                b["trang_thai"] = "da_duyet"
                for k in ("nhan_vat", "xung_ho"):
                    for x in b.get(k) or []:
                        x.pop("moi", None)
            bnv.ghi(cfg, b)
        kq: dict = {"ok": True, "phien_ban": b["phien_ban"], "trang_thai": b["trang_thai"], "chay": [], "loi": []}
        if hanh_dong == "luu":
            return jsonify(kq)
        from .core.dich_ai import cau_can_dich_lai
        for x in _video_cua_phim(kho, bo).get(khoa, []):
            try:
                if hanh_dong == "duyet" and x["cho_duyet"]:
                    bo.goi("dich_ai", x["id"], "cho_ban_dich")
                    kq["chay"].append(x["ten_file"])
                elif hanh_dong == "lap_lai" and x["_tm"] is not None and x["trang_thai"] in ("xong", "cho_ban_dich"):
                    if any((x["_tm"] / "dich_ai").glob("lo_*.json")):
                        bo.goi("dich_lai_bang", x["id"], x["trang_thai"])
                    elif x["trang_thai"] == "cho_ban_dich":
                        bo.goi("dich_ai", x["id"], "cho_ban_dich")
                    else:
                        continue
                    kq["chay"].append(x["ten_file"])
                elif hanh_dong == "dich_lai" and x["trang_thai"] in ("xong", "cho_ban_dich") and x["_tm"] is not None \
                        and cau_can_dich_lai(x["_tm"], b):
                    bo.goi("dich_lai_bang", x["id"], x["trang_thai"])
                    kq["chay"].append(x["ten_file"])
            except LoiThaoTac as e:
                kq["loi"].append(f"{x['ten_file']}: {e.thong_bao}")
        kq["ok"] = not kq["loi"]
        return jsonify(kq)


TRANG = """<!doctype html><html lang="vi"><meta charset="utf-8"><title>Bảng nhân vật — VietDubAuto</title>
<style>body{font-family:Segoe UI,Arial,sans-serif;margin:20px;color:#222}a{color:#0b5cad}
.nut{padding:5px 10px;margin:2px;cursor:pointer;border:1px solid #bbb;border-radius:6px;background:#fff;font-size:14px}
.chinh{background:#191919;color:#fff;border-color:#191919}.gc{color:#666;font-size:12px}.loi{color:#b00020}
table{border-collapse:collapse;width:100%;margin-top:8px}th,td{border-bottom:1px solid #e3e3e3;padding:4px 6px;
text-align:left;vertical-align:top;font-size:14px}th{background:#f3f3f3}td input,td select{width:100%;box-sizing:border-box;
font-size:14px;padding:3px}tr.moi{background:#fff7e0}.xong{color:#1b7f3a}.cho{color:#8a5a00}
.trong{border:1px solid #e0a0a0;background:#fff3f3;border-radius:6px;padding:8px 10px;margin:10px 0}
.chung{display:grid;grid-template-columns:120px minmax(0,600px);gap:6px;align-items:center}</style>
<p><a href="/">← Danh sách video</a></p><h2>👥 Bảng nhân vật</h2>
<p class="gc">Mỗi bộ phim một bảng, AI lập từ toàn bộ lời thoại tập đầu, các tập sau dùng lại. Bảng ghi giới tính và ai gọi
ai thế nào, để AI không dịch nhân vật nữ thành "anh" hay đổi cách xưng hô giữa chừng. Dòng nền vàng là nhân vật mới AI
vừa thêm từ tập sau.</p>
<div id="ds"></div><div id="sua"></div>
<script>
const e=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const q=new URLSearchParams(location.search).get('phim');let B=null,V=[];
const COT={nhan_vat:[['ten_trung','Tên tiếng Trung'],['ten_han_viet','Tên Hán-Việt'],['ten_goi_khac','Tên gọi khác (chữ Trung)'],['gioi_tinh','Giới tính'],['than_phan','Thân phận'],['quan_he','Quan hệ']],
 xung_ho:[['nguoi_noi','Người nói'],['nguoi_nghe','Người nghe'],['tu_xung','Tự xưng'],['goi_doi_phuong','Gọi người nghe là']],
 thuat_ngu:[['zh','Tiếng Trung'],['vi','Dịch là']]};
const TEN={nhan_vat:'Nhân vật',xung_ho:'Ai gọi ai thế nào',thuat_ngu:'Thuật ngữ, tên riêng'};
async function tai_ds(){const j=await (await fetch('/api/bang_nhan_vat')).json();
 if(!j.phim.length){document.getElementById('ds').innerHTML='<p>Chưa có bảng nào. Bảng được lập khi AI dịch tập đầu tiên của một bộ phim.</p>';return}
 document.getElementById('ds').innerHTML='<table><thead><tr><th>Phim</th><th>Trạng thái</th><th>Nhân vật</th><th>Cặp xưng hô</th><th>Video</th><th>Cập nhật</th></tr></thead><tbody>'+
 j.phim.map(p=>`<tr><td><a href="/bang_nhan_vat?phim=${encodeURIComponent(p.khoa)}">${e(p.ten_phim)}</a></td>
 <td>${p.trang_thai=='da_duyet'?'<span class="xong">✔ Đã duyệt</span>':!p.so_nhan_vat?'<span class="loi">⚠ Bảng trống</span>':'<span class="cho">Chờ fen duyệt</span>'}${p.so_cho_duyet?`<br><b>${p.so_cho_duyet} video đang chờ duyệt để dịch</b>`:''}${p.so_moi?`<br>${p.so_moi} mục mới`:''}</td>
 <td>${p.so_nhan_vat}</td><td>${p.so_cap}</td><td>${p.so_video}</td><td class="gc">${e(p.cap_nhat_luc)}</td></tr>`).join('')+'</tbody></table>'}
function o(k,i,c,v){if(c=='gioi_tinh')return `<select data-k="${k}" data-i="${i}" data-c="${c}">${['nam','nữ','không rõ'].map(g=>`<option${g==v?' selected':''}>${g}</option>`).join('')}</select>`;
 return `<input data-k="${k}" data-i="${i}" data-c="${c}" value="${e(v)}">`}
function ve(){const b=B;let h=`<h3>${e(b.ten_phim)} ${b.trang_thai=='da_duyet'?'<span class="xong">✔ Đã duyệt</span>':'<span class="cho">— chờ fen duyệt</span>'}</h3>
 <div class="chung"><label>Bối cảnh</label><input id="boi_canh" value="${e(b.boi_canh)}"><label>Thời đại</label><input id="thoi_dai" value="${e(b.thoi_dai)}">
 <label>Thể loại</label><input id="the_loai" value="${e((b.the_loai||[]).join(', '))}"></div>`;
 if(!(b.nhan_vat||[]).length&&b.trang_thai!='da_duyet')h+=`<div class="trong"><b class="loi">⚠ Bảng trống</b> — AI chưa lập được bảng
 (xem Nhật ký của video để biết lý do). Bấm nút dưới để AI đọc lại lời thoại và lập lại bảng.<br>
 <button class="nut chinh" onclick="gui('lap_lai')">🔄 Lập lại bảng</button></div>`;
 for(const k of ['nhan_vat','xung_ho','thuat_ngu']){h+=`<h4>${TEN[k]}</h4><table><thead><tr>${COT[k].map(c=>`<th>${c[1]}</th>`).join('')}<th></th></tr></thead><tbody>`+
  (b[k]||[]).map((x,i)=>`<tr class="${x.moi?'moi':''}">${COT[k].map(c=>`<td>${o(k,i,c[0],x[c[0]])}</td>`).join('')}<td><button class="nut" onclick="xoa('${k}',${i})">✖</button></td></tr>`).join('')+
  `</tbody></table><button class="nut" onclick="them('${k}')">+ Thêm dòng</button>`}
 const ah=V.filter(v=>v.so_cau_anh_huong>0);
 h+=`<p style="margin-top:16px"><button class="nut" onclick="gui('luu')">💾 Lưu</button>
 <button class="nut chinh" onclick="gui('duyet')">✔ Lưu và duyệt</button> <span class="gc">Duyệt xong, video đang chờ bảng này được AI dịch tiếp.</span></p>
 <h4>Video của phim này</h4><table><tbody>${V.map(v=>`<tr><td><a href="/video/${v.id}">${e(v.ten_file)}</a></td><td>${v.cho_duyet?'<b class="cho">chờ duyệt bảng</b>':e(v.trang_thai)}</td>
 <td>${v.so_cau_anh_huong?`${v.so_cau_anh_huong} câu cần dịch lại theo bảng đã lưu`:''}</td></tr>`).join('')}</tbody></table>
 ${ah.length?`<p><button class="nut chinh" onclick="gui('dich_lai')">🔁 Dịch lại theo bảng mới (${ah.length} video, ${ah.reduce((s,v)=>s+v.so_cau_anh_huong,0)} câu)</button>
 <span class="gc">AI chỉ dịch lại các câu trên (câu fen tự dịch giữ nguyên), rồi tự lồng tiếng lại. Sửa bảng xong nhớ bấm Lưu trước.</span></p>`:''}
 <p id="tb"></p>`;document.getElementById('sua').innerHTML=h}
function doc_form(){for(const el of document.querySelectorAll('[data-k]'))B[el.dataset.k][+el.dataset.i][el.dataset.c]=el.value;
 B.boi_canh=document.getElementById('boi_canh').value;B.thoi_dai=document.getElementById('thoi_dai').value;
 B.the_loai=document.getElementById('the_loai').value.split(',').map(s=>s.trim()).filter(Boolean)}
function them(k){doc_form();const x={};for(const c of COT[k])x[c[0]]=c[0]=='gioi_tinh'?'không rõ':'';(B[k]=B[k]||[]).push(x);ve()}
function xoa(k,i){doc_form();B[k].splice(i,1);ve()}
async function tai(){const j=await (await fetch('/api/bang_nhan_vat/'+encodeURIComponent(q))).json();
 if(!j.ok){document.getElementById('sua').innerHTML=`<p class="loi">${e(j.loi)}</p>`;return}B=j.bang;V=j.video;ve()}
async function gui(hd){doc_form();if(hd=='dich_lai'&&!confirm('Gửi AI dịch lại các câu bị ảnh hưởng rồi lồng tiếng lại? (tốn phí AI cho số câu này)'))return;
 if(hd=='lap_lai'&&!confirm('Gửi AI đọc lại lời thoại để lập lại bảng nhân vật? (tốn ít phí AI) Bảng lập xong sẽ chờ fen duyệt; video đã làm xong được dịch lại các câu bị ảnh hưởng rồi lồng tiếng lại.'))return;
 const body={hanh_dong:hd};if(hd=='luu'||hd=='duyet'){body.bang=B;body.phien_ban=B.phien_ban}
 const j=await (await fetch('/api/bang_nhan_vat/'+encodeURIComponent(q),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})).json();
 if(j.ok===false&&!j.chay){alert(j.loi);return}await tai();
 document.getElementById('tb').innerHTML=(hd=='luu'?'Đã lưu.':hd=='duyet'?'Đã duyệt.':hd=='lap_lai'?'Đã xóa bảng trống, AI đang lập lại.':'')+(j.chay&&j.chay.length?' Đã gửi AI: '+j.chay.map(e).join(', '):'')+
 (j.loi&&j.loi.length?'<br><span class="loi">'+j.loi.map(e).join('<br>')+'</span>':'')}
if(q){tai()}else{tai_ds()}
</script></html>"""
