"""Phần 2.8 — trang "Nguồn theo dõi": thêm kênh / danh sách phát YouTube, Bilibili; chọn video; cài báo Telegram."""
from __future__ import annotations

import time

from flask import Flask, jsonify

from .core import dich_ai as da
from .core import telegram as tg
from .core import theo_doi as td
from .web_dich_ai import _json

SAI = ({"ok": False, "loi": "Yêu cầu không hợp lệ"}, 400)


def _loi(e: Exception):
    return jsonify({"ok": False, "loi": getattr(e, "thong_bao", str(e))}), 400


def gan_nguon(app: Flask, cfg: dict, bo_td, bao=None) -> None:
    """bo_td: luồng BoTheoDoi (None trong một số test: trang vẫn mở, các nút báo lỗi rõ ràng)."""

    def _can_bo():
        if bo_td is None:
            raise td.LoiNguon("Phần theo dõi nguồn chưa chạy — tắt VietDub và mở lại")
        return bo_td

    @app.get("/nguon")
    def trang_nguon():
        return TRANG

    @app.get("/api/nguon")
    def ds_nguon():
        d = td.doc(cfg)
        ke_tiep = bo_td.ke_tiep() if bo_td is not None else 0
        return jsonify({"nguon": d["nguon"], "ke_tiep": ke_tiep, "bay_gio": time.time(),
                        "dang_lam": getattr(bo_td, "dang_lam", ""), "co_ytdlp": td.co_ytdlp(cfg),
                        "moi_gio": td.cau_hinh(cfg)["kiem_tra_moi_gio"],
                        "tron_goi": da.cau_hinh(cfg).get("che_do") == "tu_dong", "telegram": tg.trang_thai(cfg)})

    @app.post("/api/nguon/them")
    def them_nguon():
        j = _json()
        if j is None:
            return jsonify(SAI[0]), SAI[1]
        try:
            nid = _can_bo().them(str(j.get("link") or ""), str(j.get("ten_phim") or ""), bool(j.get("mot_lan")),
                                 str(j.get("chon_san") or ""))
        except td.LoiNguon as e:
            return _loi(e)
        return jsonify({"ok": True, "id": nid})

    @app.post("/api/nguon/tim")
    def tim_nguon():
        j = _json()
        if j is None:
            return jsonify(SAI[0]), SAI[1]
        try:
            return jsonify({"ok": True, **td.tim(cfg, str(j.get("ten") or ""))})
        except td.LoiNguon as e:
            return _loi(e)

    @app.post("/api/nguon/<nid>/<hanh_dong>")
    def sua_nguon(nid: str, hanh_dong: str):
        j = _json()
        if j is None:
            return jsonify(SAI[0]), SAI[1]
        try:
            b = _can_bo()
            if hanh_dong == "chon":
                ds = j.get("tai") or []
                if not isinstance(ds, list):
                    return jsonify(SAI[0]), SAI[1]
                return jsonify({"ok": True, "so": b.chon(nid, ds)})
            if hanh_dong == "sua":
                b.sua(nid, str(j.get("ten_phim") or ""))
            elif hanh_dong == "xoa":
                b.xoa(nid)
            elif hanh_dong == "tai_lai":
                b.tai_lai(nid, str(j.get("video") or ""))
            elif hanh_dong == "doc_lai":
                b.doc_lai(nid)
            else:
                return jsonify(SAI[0]), SAI[1]
        except td.LoiNguon as e:
            return _loi(e)
        return jsonify({"ok": True})

    @app.post("/api/nguon_kiem_tra")
    def kiem_tra():
        if _json() is None:
            return jsonify(SAI[0]), SAI[1]
        try:
            _can_bo().kiem_tra_ngay()
        except td.LoiNguon as e:
            return _loi(e)
        return jsonify({"ok": True})

    @app.post("/api/telegram")
    def luu_telegram():
        j = _json()
        if j is None:
            return jsonify(SAI[0]), SAI[1]
        moi = {}
        if "token" in j:
            t = str(j.get("token") or "").strip()
            if t and not tg.hop_le_token(t):
                return jsonify({"ok": False, "loi": "Mã bot không đúng dạng (dạng đúng: 123456789:ABC...)"}), 400
            moi[tg.KHOA_TOKEN] = t
        if "chat_id" in j:
            c = str(j.get("chat_id") or "").strip()
            if c and not tg.hop_le_chat(c):
                return jsonify({"ok": False, "loi": "Chat id chỉ gồm chữ số"}), 400
            moi[tg.KHOA_CHAT] = c
        tg.ghi(cfg, **moi)
        return jsonify({"ok": True, "telegram": tg.trang_thai(cfg)})

    @app.post("/api/telegram/tim_chat")
    def tim_chat():
        if _json() is None:
            return jsonify(SAI[0]), SAI[1]
        try:
            kq = tg.tim_chat(cfg)
        except tg.LoiTelegram as e:
            return _loi(e)
        tg.ghi(cfg, **{tg.KHOA_CHAT: kq["chat_id"]})
        return jsonify({"ok": True, **kq, "telegram": tg.trang_thai(cfg)})

    @app.post("/api/telegram/thu")
    def thu_telegram():
        if _json() is None:
            return jsonify(SAI[0]), SAI[1]
        if not tg.san_sang(cfg):
            return jsonify({"ok": False, "loi": "Chưa có mã bot hoặc chat id"}), 400
        try:
            tg.gui(cfg, "👋 VietDubAuto: báo Telegram đã chạy. Có video mới, video xong hay lỗi cần xem, tui nhắn ở đây.")
        except tg.LoiTelegram as e:
            return _loi(e)
        return jsonify({"ok": True})


TRANG = """<!doctype html><html lang="vi"><meta charset="utf-8"><title>Nguồn theo dõi — VietDubAuto</title>
<style>body{font-family:Segoe UI,Arial,sans-serif;margin:20px;color:#222;max-width:1100px}a{color:#0b5cad}
.nut{padding:5px 10px;margin:2px;cursor:pointer;border:1px solid #bbb;border-radius:6px;background:#fff;font-size:14px}
.chinh{background:#191919;color:#fff;border-color:#191919}.gc{color:#666;font-size:12px}.loi{color:#b00020}.xong{color:#1b7f3a}
.cho{color:#8a5a00}.khung{border:1px solid #ddd;border-radius:8px;padding:10px 14px;margin:12px 0}
table{border-collapse:collapse;width:100%;margin-top:6px}th,td{border-bottom:1px solid #eee;padding:4px 6px;text-align:left;
vertical-align:top;font-size:14px}th{background:#f3f3f3}input[type=text]{font-size:14px;padding:4px;box-sizing:border-box}
.dong{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin:4px 0}ol{margin:4px 0;padding-left:22px}</style>
<p><a href="/">← Danh sách video</a></p><h2>📡 Nguồn theo dõi</h2>
<p class="gc">Thêm kênh hoặc danh sách phát YouTube / Bilibili đăng phim fen làm. Lần đầu fen tick video nào muốn làm; sau đó cứ
vài giờ VietDub xem lại, có video mới thì tự tải vào Video gốc. Douyin, Hồng Quả: fen tải tay như cũ.</p>
<div id="tren"></div>
<div class="khung"><b>Thêm nguồn bằng link</b>
<div class="dong"><input type="text" id="link" style="flex:1;min-width:320px" placeholder="https://www.youtube.com/@tenkenh  hoặc link danh sách phát / video / Bilibili">
<input type="text" id="ten_phim" style="width:260px" placeholder="Tên phim (để đặt tên file, không bắt buộc)">
<button class="nut chinh" onclick="them()">+ Thêm</button></div>
<label class="gc"><input type="checkbox" id="mot_lan"> Chỉ tải một lần, không theo dõi tiếp</label>
<p class="gc">Đặt tên phim khi kênh đăng mỗi tập một video: file sẽ tên "Tên phim - Tập 1.mp4", các tập dùng chung một bảng nhân vật.
Để trống khi kênh đăng trọn bộ phim trong một video: file lấy theo tiêu đề video.</p></div>
<div class="khung"><b>Tìm theo tên phim</b> <span class="gc">(tìm trên YouTube và Bilibili, mất khoảng nửa phút)</span>
<div class="dong"><input type="text" id="ten_tim" style="flex:1;min-width:320px" placeholder="Tên phim, tiếng Trung tìm ra nhiều hơn">
<button class="nut" onclick="tim()">🔎 Tìm</button></div><div id="kq_tim"></div></div>
<h3>Danh sách nguồn</h3><div id="ds"></div>
<div class="khung" id="tg"></div>
<script>
const e=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const L=u=>/^https?:\\/\\//i.test(String(u||''))?e(u):'#';
const TT={dang_doc:'<span class="cho">Đang đọc danh sách video…</span>',cho_chon:'<b class="cho">Chờ fen chọn video</b>',
 theo_doi:'<span class="xong">Đang theo dõi</span>',xong:'<span class="xong">Đã chọn xong (không theo dõi tiếp)</span>',
 loi_doc:'<span class="loi">Lỗi đọc nguồn</span>',loi_kiem_tra:'<span class="loi">Lỗi lần kiểm tra gần nhất</span>'};
const TV={cho_chon:'chờ chọn',bo_qua:'<span class="gc">bỏ qua</span>',cho_tai:'<span class="cho">chờ tải</span>',
 dang_tai:'<b class="cho">đang tải…</b>',da_tai:'<span class="xong">✔ đã tải</span>',loi_tai:'<span class="loi">lỗi tải</span>'};
const P={youtube:'YouTube',bilibili:'Bilibili'};let D=null,mo={};
const gio=t=>t?new Date(t*1000).toLocaleString('vi-VN',{hour:'2-digit',minute:'2-digit',day:'2-digit',month:'2-digit'}):'';
const phut=s=>s?Math.floor(s/60)+':'+String(Math.round(s%60)).padStart(2,'0'):'';
async function post(u,b){const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});
 let j={};try{j=await r.json()}catch(x){j={ok:false,loi:'Lỗi '+r.status}}return j}
async function tai(){D=await (await fetch('/api/nguon')).json();ve()}
function ve(){const d=D;let h='';
 if(!d.co_ytdlp)h+='<p class="loi"><b>Chưa cài yt-dlp.</b> Tắt VietDub, chạy lại CAI_DAT.bat một lần rồi mở lại.</p>';
 h+=`<p>Kiểm tra video mới mỗi ${d.moi_gio} giờ · lần tới lúc <b>${gio(d.ke_tiep)}</b> <button class="nut" onclick="kiem_tra()">🔄 Kiểm tra ngay</button>
 ${d.dang_lam?'<br><span class="cho">'+e(d.dang_lam)+'</span>':''}<br>Tự động trọn gói đang <b>${d.tron_goi?'BẬT':'TẮT'}</b>:
 ${d.tron_goi?'video tải về được dịch AI và lồng tiếng tới thành phẩm.':'video tải về dừng ở bước chờ bản dịch, như khi fen thả tay. Bật ở trang <a href="/cai_dat">Cài đặt</a>.'}</p>`;
 document.getElementById('tren').innerHTML=h;
 document.getElementById('ds').innerHTML=d.nguon.length?d.nguon.map(ve_nguon).join(''):'<p class="gc">Chưa có nguồn nào.</p>';
 ve_tg()}
function ve_nguon(n){let h=`<div class="khung"><div class="dong"><b>${e(n.ten_phim||n.ten_nguon||n.link)}</b>
 <span class="gc">${P[n.nen_tang]||''} · <a href="${L(n.link)}" target="_blank" rel="noopener noreferrer">mở link</a></span> — ${TT[n.trang_thai]||e(n.trang_thai)}</div>`;
 if(n.loi)h+=`<p class="loi">${e(n.loi)}</p>`;
 h+=`<div class="dong gc">Tên phim: <input type="text" id="tp_${n.id}" value="${e(n.ten_phim)}" style="width:240px">
 <button class="nut" onclick="sua('${n.id}')">Lưu tên</button>${n.trang_thai=='loi_doc'?`<button class="nut" onclick="hd('${n.id}','doc_lai')">Đọc lại</button>`:''}
 <button class="nut" onclick="xoa('${n.id}')">Xóa nguồn</button></div>`;
 const v=n.video||[];
 if(n.trang_thai=='cho_chon'){h+=`<p>Tick video muốn VietDub tải và làm (${v.length} video, mới nhất ở trên). Video không tick sẽ bỏ qua.
 <button class="nut" onclick="tick('${n.id}',true)">Tick hết</button><button class="nut" onclick="tick('${n.id}',false)">Bỏ tick hết</button></p>
 <table><tbody>${v.map(x=>`<tr><td><input type="checkbox" class="c_${n.id}" value="${e(x.id)}" onchange="T[n_k('${n.id}',this.value)]=this.checked"${(T[n_k(n.id,x.id)]??x.chon_san)?' checked':''}></td>
 <td><a href="${L(x.url)}" target="_blank" rel="noopener noreferrer">${e(x.tieu_de)}</a></td><td class="gc">${phut(x.thoi_luong)}</td></tr>`).join('')}</tbody></table>
 <p><button class="nut chinh" onclick="chon('${n.id}')">⬇ Tải các video đã tick</button></p>`}
 else if(v.length){const hien=mo[n.id]?v:v.filter(x=>x.trang_thai!='bo_qua').slice(0,15);
 h+=`<table><thead><tr><th>Video</th><th>Trạng thái</th><th>File trong Video gốc</th></tr></thead><tbody>${hien.map(x=>`<tr>
 <td><a href="${L(x.url)}" target="_blank" rel="noopener noreferrer">${e(x.tieu_de)}</a> <span class="gc">${phut(x.thoi_luong)}</span></td>
 <td>${TV[x.trang_thai]||e(x.trang_thai)}${x.loi?'<br><span class="loi gc">'+e(x.loi)+'</span>':''}
 ${x.trang_thai=='loi_tai'||x.trang_thai=='bo_qua'?`<br><button class="nut" onclick="tai_lai('${n.id}',${v.indexOf(x)})">Tải video này</button>`:''}</td>
 <td>${e(x.file)}</td></tr>`).join('')}</tbody></table>
 ${hien.length<v.length||mo[n.id]?`<button class="nut" onclick="mo['${n.id}']=!mo['${n.id}'];ve()">${mo[n.id]?'Thu gọn':'Xem cả '+v.length+' video (cả video bỏ qua)'}</button>`:''}`}
 return h+'</div>'}
function ve_tg(){const t=D.telegram;document.getElementById('tg').innerHTML=`<b>📨 Báo qua Telegram</b> —
 ${t.san_sang?'<span class="xong">đang bật</span>':'<span class="gc">chưa cài</span>'}
 <p class="gc">Nhắn fen khi có video mới, khi video làm xong và khi có lỗi cần xem.</p>
 <ol class="gc"><li>Trên Telegram, mở <b>@BotFather</b>, gõ <b>/newbot</b>, đặt tên bot theo hướng dẫn. BotFather gửi lại một mã dạng 123456789:ABC...</li>
 <li>Dán mã đó vào ô dưới, bấm Lưu.</li><li>Mở bot vừa tạo trên Telegram, bấm <b>Start</b> (hoặc nhắn một chữ bất kỳ).</li>
 <li>Bấm <b>Tìm chat id</b>, rồi bấm <b>Gửi thử</b>.</li></ol>
 <div class="dong">Mã bot: <input type="text" id="tg_token" style="width:330px" placeholder="${t.token?'Đã lưu: '+e(t.token)+' (dán mã mới để thay)':'123456789:ABC...'}">
 <button class="nut" onclick="luu_tg()">Lưu</button></div>
 <div class="dong">Chat id: <b>${e(t.chat_id)||'—'}</b> <button class="nut" onclick="tim_chat()">Tìm chat id</button>
 <button class="nut" onclick="thu_tg()">Gửi thử</button>${t.token||t.chat_id?'<button class="nut" onclick="xoa_tg()">Tắt báo Telegram</button>':''}</div><p id="tg_tb"></p>`}
const tb=(s,loi)=>{document.getElementById('tg_tb').innerHTML=loi?'<span class="loi">'+e(s)+'</span>':'<span class="xong">'+e(s)+'</span>'};
async function luu_tg(){const v=document.getElementById('tg_token').value.trim();if(!v)return;const j=await post('/api/telegram',{token:v});
 if(!j.ok){tb(j.loi,1);return}await tai();tb('Đã lưu mã bot. Giờ mở bot trên Telegram, bấm Start, rồi bấm Tìm chat id.')}
async function tim_chat(){const j=await post('/api/telegram/tim_chat');if(!j.ok){tb(j.loi,1);return}await tai();tb('Đã tìm thấy '+(j.ten||'')+'. Bấm Gửi thử.')}
async function thu_tg(){const j=await post('/api/telegram/thu');tb(j.ok?'Đã gửi, fen xem Telegram nhé.':j.loi,!j.ok)}
async function xoa_tg(){if(!confirm('Tắt báo Telegram (xóa mã bot và chat id đã lưu)?'))return;await post('/api/telegram',{token:'',chat_id:''});await tai()}
async function them(o){const b=o||{link:document.getElementById('link').value,ten_phim:document.getElementById('ten_phim').value,mot_lan:document.getElementById('mot_lan').checked};
 const j=await post('/api/nguon/them',b);if(!j.ok){alert(j.loi);return}if(!o){document.getElementById('link').value='';document.getElementById('ten_phim').value=''}await tai()}
let KQ=[];async function tim(){const t=document.getElementById('ten_tim').value.trim();if(!t)return;const k=document.getElementById('kq_tim');
 k.innerHTML='<p class="cho">Đang tìm…</p>';const j=await post('/api/nguon/tim',{ten:t});if(!j.ok){k.innerHTML='<p class="loi">'+e(j.loi)+'</p>';return}KQ=j.ket_qua;
 k.innerHTML=(j.loi||[]).map(x=>'<p class="loi gc">'+e(x)+'</p>').join('')+(KQ.length?`<p class="gc">Mở link xem thử, đúng phim thì bấm nút. Ô "Tên phim" phía trên được dùng làm tên file.</p><table><tbody>${KQ.map((x,i)=>`<tr>
 <td>${P[x.nen_tang]}</td><td><a href="${L(x.url)}" target="_blank" rel="noopener noreferrer">${e(x.tieu_de)}</a><br><span class="gc">${e(x.kenh)} · ${phut(x.thoi_luong)}</span></td>
 <td>${x.kenh_url?`<button class="nut" onclick="chon_kq(${i},1)">Theo dõi kênh này</button>`:''}<button class="nut" onclick="chon_kq(${i},0)">Chỉ tải video này</button></td></tr>`).join('')}</tbody></table>`:'<p>Không tìm thấy.</p>')}
function chon_kq(i,kenh){const x=KQ[i],tp=document.getElementById('ten_phim').value;
 them(kenh?{link:x.kenh_url,ten_phim:tp}:{link:x.url,ten_phim:tp,mot_lan:true,chon_san:x.id})}
const T={},n_k=(n,v)=>n+'|'+v;
function tick(id,b){for(const c of document.querySelectorAll('.c_'+id)){c.checked=b;T[n_k(id,c.value)]=b}}
function tai_lai(id,i){const n=D.nguon.find(x=>x.id==id);if(n&&n.video[i])hd(id,'tai_lai',{video:n.video[i].id})}
async function chon(id){const ds=[...document.querySelectorAll('.c_'+id)].filter(c=>c.checked).map(c=>c.value);
 if(!ds.length&&!confirm('Không tick video nào: bỏ qua hết video cũ, chỉ tải video đăng từ giờ. Đồng ý?'))return;
 const j=await post('/api/nguon/'+id+'/chon',{tai:ds});if(!j.ok){alert(j.loi);return}await tai()}
async function hd(id,h,b){const j=await post('/api/nguon/'+id+'/'+h,b);if(!j.ok)alert(j.loi);await tai()}
async function sua(id){await hd(id,'sua',{ten_phim:document.getElementById('tp_'+id).value})}
async function xoa(id){if(confirm('Xóa nguồn này? Video đã tải vẫn giữ nguyên.'))await hd(id,'xoa')}
async function kiem_tra(){await post('/api/nguon_kiem_tra');setTimeout(tai,800)}
tai();setInterval(()=>{if(!document.activeElement||document.activeElement.tagName!='INPUT')tai()},5000);
</script></html>"""
