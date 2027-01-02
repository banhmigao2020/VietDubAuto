"""GĐ3a — màn hình chi tiết một video: sửa bản dịch từng câu, nghe thử, lưu và lồng tiếng lại; dán bản dịch.

Chỉ ĐỌC dữ liệu của video (thư mục tạm, csdl). Mọi thay đổi đi qua bộ điều phối (bo.goi) — đúng quy tắc
"một nơi duy nhất ghi trạng thái" của GĐ1.
"""
from __future__ import annotations

import io
import json
import subprocess
import time
import wave
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_file

from .core.dieuphoi import LoiThaoTac, ma_phim

_KHONG_CUA_SO = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _doc(p: Path, mac_dinh):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return mac_dinh


def gan_chi_tiet(app: Flask, cfg: dict, kho, bo) -> None:
    def _video(vid: int) -> dict:
        v = next((x for x in kho.tat_ca() if x["id"] == vid), None)
        if v is None:
            abort(404)
        return v

    def _tm(v: dict) -> Path:
        return cfg["work_dir"] / v["thu_muc_tam"]

    def _video_goc(v: dict) -> Path | None:
        for p in (cfg["input_dir"] / v["ten_file"],
                  cfg["input_dir"] / "_da_xu_ly" / (v.get("ten_trong_da_xu_ly") or v["ten_file"])):
            if p.exists():
                return p
        return None

    @app.get("/video/<int:vid>")
    def trang_video(vid: int):
        _video(vid)
        from .web_logo import KHUNG_LOGO_VIDEO
        from .web_nhac_nen import KHUNG_NHAC_VIDEO
        return TRANG_CHI_TIET.replace("__MA_VIDEO__", str(vid)).replace("<!--NHAC_NEN-->", KHUNG_NHAC_VIDEO) \
            .replace("<!--LOGO_KENH-->", KHUNG_LOGO_VIDEO)

    @app.get("/api/video/<int:vid>/cau")
    def bang_cau(vid: int):
        from .core.bang_cau import chuan_hoa_loi_doc, dem_so_tieng, so_tieng_toi_da, toc_do_giong
        v = _video(vid)
        tm = _tm(v)
        cau = _doc(tm / "cau.json", None)
        if cau is None:
            return jsonify({"ok": False, "loi": "Video này chưa xong lượt 1 (chưa có bảng câu)."}), 409
        nhan = _doc(tm / "ban_dich_nhan.json", {}).get("cau", {})
        lich = {x["id"]: x for x in _doc(tm / "lich.json", [])}
        giong = _doc(tm / "giong.json", {})
        toc = toc_do_giong(cfg)[0]
        from .core.dich_ai import la_file_ai
        can_xem = _doc(tm / "dich_ai" / "can_xem.json", {}) or {}         # 2.7: câu AI còn nghi sai xưng hô
        hang = []
        for c in cau:
            k = str(c["id"])
            vi = str((nhan.get(k) or {}).get("vi", ""))
            l = lich.get(k) or {}
            hang.append({"id": int(c["id"]), "bat_dau": c["start"], "ket_thuc": c["end"], "zh": c.get("zh", ""),
                         "vi": vi, "so_tieng": dem_so_tieng(chuan_hoa_loi_doc(vi, c.get("zh", ""))[0]) if vi else 0,
                         "toi_da": so_tieng_toi_da(c, cfg, toc), "toc_do": l.get("toc_do"), "cat": l.get("cat") or 0,
                         "ly_do": l.get("ly_do") or [], "co_giong": k in giong, "ghi_chu": c.get("note", ""),
                         "can_xem": str(can_xem.get(k) or "") if la_file_ai((nhan.get(k) or {}).get("file", "")) else ""})
        tp = _doc(tm / "ghep.json", {}).get("thanh_pham")
        return jsonify({"ok": True, "id": vid, "ma_phim": ma_phim(vid), "ten_file": v["ten_file"],
                        "trang_thai": v["trang_thai"], "ghi_chu": v["ghi_chu"], "loi": v["loi"],
                        "buoc": v["buoc"], "phan_tram": v["phan_tram"], "toc_do_giong": toc,
                        "co_thanh_pham": bool(tp and Path(tp).exists()), "cau": hang})

    @app.get("/api/video/<int:vid>/am/<int:cid>/<loai>")
    def nghe(vid: int, cid: int, loai: str):
        """loai = 'goc' (tiếng gốc đúng đoạn câu đó) | 'long' (giọng Việt đúng như đã đặt trên rãnh)."""
        v = _video(vid)
        tm = _tm(v)
        ffmpeg = str(cfg["ffmpeg"]["ffmpeg"])
        if loai == "goc":
            c = next((x for x in _doc(tm / "cau.json", []) if int(x["id"]) == cid), None)
            goc = _video_goc(v)
            if c is None or goc is None:
                abort(404)
            a = c["speak_start"] if c.get("speak_start") is not None else c["start"]
            b = c["speak_end"] if c.get("speak_end") is not None else c["end"]
            a, b = max(0.0, min(a, c["start"]) - 0.3), max(b, c["end"]) + 0.3
            r = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i",
                                str(goc), "-vn", "-ac", "2", "-ar", "44100", "-f", "wav", "-"], capture_output=True,
                               stdin=subprocess.DEVNULL, creationflags=_KHONG_CUA_SO, timeout=60)
            if r.returncode != 0:
                abort(500)
            return Response(r.stdout, mimetype="audio/wav")
        if loai == "long":
            import numpy as np
            from .core.xep_giong import SR, doc_am
            g = _doc(tm / "giong.json", {}).get(str(cid))
            l = next((x for x in _doc(tm / "lich.json", []) if str(x["id"]) == str(cid)), None)
            if not g:
                abort(404)
            toc = float(l["toc_do"]) if l else 1.0
            x = doc_am(ffmpeg, tm / "giong" / g["file"], toc, g["tu"], g["den"])
            if l and l.get("dai"):
                x = x[: int(float(l["dai"]) * SR)]
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
            return Response(buf.getvalue(), mimetype="audio/wav")
        abort(404)

    @app.post("/api/video/<int:vid>/sua_ban_dich")
    def sua_ban_dich(vid: int):
        body = request.get_json(force=True, silent=True) or {}
        try:
            kq = bo.goi("sua_ban_dich", vid, body.get("trang_thai"), du_lieu={"cau": body.get("cau") or {}})
        except LoiThaoTac as e:
            return jsonify({"ok": False, "loi": e.thong_bao}), e.ma_http
        return jsonify({"ok": True, **kq})

    @app.post("/api/video/<int:vid>/dan_ban_dich")
    def dan_ban_dich(vid: int):
        """Dán nguyên câu trả lời của ChatGPT / Claude: ghi thành file .txt trong '2. Da dich' (có mã phim trong tên)
        để bộ nhận bản dịch xử lý y như file fen tự lưu."""
        from .core.ban_dich import doc_file
        v = _video(vid)
        noi = str((request.get_json(force=True, silent=True) or {}).get("noi_dung") or "")
        if not noi.strip():
            return jsonify({"ok": False, "loi": "Chưa dán gì."}), 400
        ma = ma_phim(vid)
        dd: Path = cfg["da_dich_dir"]
        dd.mkdir(parents=True, exist_ok=True)
        ten = f"{Path(v['ten_file']).stem} [{ma}] - dan luc {time.strftime('%Y%m%d_%H%M%S')}.txt"
        tam = cfg["work_dir"] / f"_dan_{vid}.txt"
        tam.write_text(f"[{ma}]\n{noi}\n", encoding="utf-8")
        doc = doc_file(tam)
        if not doc.dong:
            tam.unlink(missing_ok=True)
            return jsonify({"ok": False, "loi": "Không thấy dòng nào dạng 'ID | câu tiếng Việt' trong phần đã dán."}), 400
        tam.replace(dd / ten)
        ids = sorted(i for i, vi, _ in doc.dong if vi)
        return jsonify({"ok": True, "file": ten, "so_dong": len(ids),
                        "tu_id": ids[0] if ids else None, "den_id": ids[-1] if ids else None})

    # -- 25/12 đợt 3: câu nghi người nói, gom theo đoạn; fen chọn người nói rồi AI dịch lại đúng đoạn đó --
    def _doan_can_xem(tm: Path) -> dict:
        from .core import bang_nhan_vat as bnv
        from .core.dich_ai import la_file_ai, nap_ket_qua_ai, nguoi_noi_fen_chon
        cau = _doc(tm / "cau.json", None) or []
        nhan = _doc(tm / "ban_dich_nhan.json", {}).get("cau", {})
        d = tm / "dich_ai"
        ai = nap_ket_qua_ai(d) if d.is_dir() else {}
        can_xem = _doc(d / "can_xem.json", {}) or {}
        cho = nguoi_noi_fen_chon(tm)

        def cua_ai(i: int) -> bool:
            n = nhan.get(str(i)) or {}
            return i in ai and (not n.get("vi") or la_file_ai(n.get("file", "")))
        ly_do = {}
        for i in ai:
            if cua_ai(i) and (str(i) in can_xem or (ai[i] or {}).get("nghi_noi") or i in cho):
                ly_do[i] = str(can_xem.get(str(i)) or (ai[i] or {}).get("nghi_noi") or "fen đã chọn, chờ dịch lại")
        vi_tri = [k for k, c in enumerate(cau) if int(c["id"]) in ly_do]
        nhom: list[list[int]] = []
        for k in vi_tri:
            if nhom and k - nhom[-1][-1] <= 3:
                nhom[-1].append(k)
            else:
                nhom.append([k])
        doan = []
        for g in nhom:
            hang = []
            for c in cau[max(0, g[0] - 2):g[-1] + 3]:
                i = int(c["id"])
                x = {**(ai.get(i) or {}), **(cho.get(i) or {})}
                hang.append({"id": i, "bat_dau": c.get("start", 0), "zh": c.get("zh", ""),
                             "vi": str((nhan.get(str(i)) or {}).get("vi") or x.get("vi") or ""),
                             "nguoi_noi": x.get("nguoi_noi", ""), "nguoi_nghe": x.get("nguoi_nghe", ""),
                             "nghi": i in ly_do, "ly_do": ly_do.get(i, ""), "cho_dich_lai": i in cho,
                             "cua_fen": not cua_ai(i)})
            doan.append({"tu": hang[0]["id"], "den": hang[-1]["id"], "cau": hang})
        ten = []
        hs = _doc(d / "ho_so.json", {}) or {}
        bang = bnv.doc(cfg, hs["khoa"]) if hs.get("khoa") else None
        for x in (bang or hs).get("nhan_vat") or []:
            if x.get("ten_han_viet") and x["ten_han_viet"] not in ten:
                ten.append(x["ten_han_viet"])
        return {"doan": doan, "nhan_vat": ten, "so_cho_dich_lai": len(cho)}

    @app.get("/api/video/<int:vid>/doan_can_xem")
    def doan_can_xem(vid: int):
        return jsonify({"ok": True, **_doan_can_xem(_tm(_video(vid)))})

    @app.post("/api/video/<int:vid>/dich_lai_doan")
    def dich_lai_doan(vid: int):
        """Fen chọn người nói / người nghe cho các câu nghi rồi bấm 'Dịch lại đoạn này': lưu lựa chọn (thắng AI), AI
        chỉ dịch lại đúng các câu đó (câu fen tự dịch giữ nguyên) rồi tự lồng tiếng lại."""
        from .core.dich_ai import ghi_nguoi_noi_fen_chon, la_file_ai
        v = _video(vid)
        tm = _tm(v)
        body = request.get_json(force=True, silent=True) or {}
        ids_cau = {int(c["id"]) for c in (_doc(tm / "cau.json", None) or [])}
        nhan = _doc(tm / "ban_dich_nhan.json", {}).get("cau", {})
        chon = {}
        for k, x in (body.get("chon") or {}).items():
            try:
                i = int(k)
            except (TypeError, ValueError):
                continue
            n = nhan.get(str(i)) or {}
            if i in ids_cau and isinstance(x, dict) and str(x.get("nguoi_noi") or "").strip() and \
                    (not n.get("vi") or la_file_ai(n.get("file", ""))):
                chon[i] = x
        if not chon:
            return jsonify({"ok": False, "loi": "Chưa chọn người nói cho câu nào (câu fen tự dịch không dịch lại)."}), 400
        so = ghi_nguoi_noi_fen_chon(tm, chon)
        try:
            bo.goi("dich_lai_bang", vid, v["trang_thai"])
        except LoiThaoTac as e:
            return jsonify({"ok": False, "da_luu": so, "loi": f"Đã lưu lựa chọn ({so} câu) nhưng chưa dịch lại được: "
                                                             f"{e.thong_bao}"}), e.ma_http
        return jsonify({"ok": True, "so_cau": so})

    @app.get("/api/video/<int:vid>/thanh_pham")
    def thanh_pham(vid: int):
        tp = _doc(_tm(_video(vid)) / "ghep.json", {}).get("thanh_pham")
        if not tp or not Path(tp).exists():
            abort(404)
        return send_file(tp, mimetype="video/mp4", conditional=True)

    @app.get("/api/video/<int:vid>/excel")
    def tai_excel(vid: int):
        """Excel lời thoại hiện tại (ID, thời gian, Trung, số tiếng tối đa, tiếng Việt) — để gửi AI sửa tiếp."""
        import openpyxl
        from .util import fmt_srt_time
        from .core.bang_cau import so_tieng_toi_da, toc_do_giong
        v = _video(vid)
        tm = _tm(v)
        cau = _doc(tm / "cau.json", None)
        if cau is None:
            abort(409)
        nhan = _doc(tm / "ban_dich_nhan.json", {}).get("cau", {})
        toc = toc_do_giong(cfg)[0]
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "DICH"
        ws.append(["ID", "THOI_GIAN", "TIENG_TRUNG", "SO_TIENG_TOI_DA", "TIENG_VIET", "GHI_CHU"])
        for c in cau:
            ws.append([int(c["id"]), fmt_srt_time(c["start"]), c.get("zh", ""), so_tieng_toi_da(c, cfg, toc),
                       (nhan.get(str(c["id"])) or {}).get("vi", ""), None])
        for cot, rong in zip("ABCDEF", (7, 14, 46, 10, 52, 20)):
            ws.column_dimensions[cot].width = rong
        tt = wb.create_sheet("THONG_TIN")
        tt.append(["MA_PHIM", ma_phim(vid)])
        tt.append(["TEN_VIDEO", v["ten_file"]])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=f"{Path(v['ten_file']).stem} [{ma_phim(vid)}].xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


TRANG_CHI_TIET = r"""<!doctype html><html lang="vi"><meta charset="utf-8"><title>VietDubAuto — sửa bản dịch</title>
<style>
body{font-family:Segoe UI,Arial,sans-serif;margin:20px;color:#222}
a{color:#0b5cad}
.dau{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.the{font-size:12px;padding:2px 8px;border-radius:6px;background:#eef3fb;color:#0b5cad}
.nut{padding:5px 10px;margin:2px;cursor:pointer;border:1px solid #bbb;border-radius:6px;background:#fff}
.chinh{background:#191919;color:#fff;border-color:#191919}
table{border-collapse:collapse;width:100%;margin-top:10px}
th,td{border-bottom:1px solid #e3e3e3;padding:6px;text-align:left;vertical-align:top;font-size:14px}
th{background:#f3f3f3;position:sticky;top:0}
textarea{width:100%;min-height:38px;font:14px Segoe UI,Arial;box-sizing:border-box;resize:vertical}
tr.do td{background:#fdeaea}tr.vang td{background:#fff6dc}tr.da_sua textarea{border:2px solid #0b5cad}
.qua{color:#b00020;font-weight:600}.gc{color:#666;font-size:12px}
#dan{width:100%;min-height:140px;font:13px Consolas,monospace}
#hop_dan{background:#fff7e0;border:1px solid #f0d58a;padding:10px;margin:10px 0;display:none}
#tb{margin:8px 0;font-weight:600}
details{margin:8px 0}summary{cursor:pointer;color:#0b5cad}.bc td{font-size:13px;padding:3px 8px}
pre{background:#f7f7f7;padding:8px;font:12px Consolas,monospace;white-space:pre-wrap;max-height:300px;overflow:auto}
</style>
<p><a href="/">← Danh sách video</a></p>
<div class="dau"><h2 id="ten" style="margin:0">…</h2><span class="the" id="tt"></span><span class="gc" id="tom"></span></div>
<div class="gc" id="ghi"></div>
<details id="hop_buoc"><summary>Các bước xử lý và nhật ký của video này</summary>
<table class="bc"><tbody id="buoc"></tbody></table><pre id="nk"></pre></details>
<!--NHAC_NEN-->
<!--LOGO_KENH-->
<div id="hop_dan"><b>Dán bản dịch</b> — chép nguyên câu trả lời của ChatGPT / Claude (dòng dạng <code>ID | câu</code>) rồi dán
vào đây. Phim dài: dán từng phần, mỗi lần một phần.<br><textarea id="dan" placeholder="1 | Bệ hạ, thần có việc gấp cần bẩm báo.&#10;2 | Các ngươi lui xuống trước đi."></textarea><br>
<button class="nut chinh" onclick="dan()">Nhận bản dịch đã dán</button></div>
<div id="tb"></div>
<div>
<label><input type="checkbox" id="loc" onchange="ve()"> Chỉ câu cần sửa / chưa dịch</label>
<a class="nut" id="xem" target="_blank" style="display:none">▶ Xem video thành phẩm</a>
<a class="nut" id="excel">⬇ Tải Excel lời thoại</a>
<button class="nut chinh" id="luu" onclick="luu()">Lưu và lồng tiếng lại</button>
<button class="nut" onclick="tai_doan()">👥 Cần xem người nói theo đoạn</button>
</div>
<div id="doan"></div><datalist id="dsnv"></datalist>
<table><thead><tr><th>ID</th><th>Lúc</th><th>Tiếng Trung</th><th style="width:40%">Tiếng Việt (sửa trực tiếp)</th>
<th>Số tiếng</th><th>Nghe</th></tr></thead><tbody id="ds"></tbody></table>
<script>
const VID=__MA_VIDEO__;let D=null;const sua={};let am=null;
const e=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const dem=s=>s.split(/\s+/).filter(w=>/[0-9A-Za-zÀ-ỹĐđ]/.test(w)).length;
const gio=t=>{t=Math.max(0,t);const m=Math.floor(t/60),s=(t%60).toFixed(1);return m+":"+(s<10?"0":"")+s};
function can_sua(c){return !c.vi||(c.can_xem&&!(c.id in sua))||c.cat>0||(c.toc_do&&c.toc_do>=1.2)||dem(sua[c.id]??c.vi)>c.toi_da}
function ve(){
 const loc=document.getElementById('loc').checked;
 document.getElementById('ds').innerHTML=D.cau.filter(c=>!loc||can_sua(c)).map(c=>{
  const vi=sua[c.id]??c.vi, n=dem(vi), lop=c.cat>0?'do':(c.toc_do&&c.toc_do>=1.2?'vang':'');
  const nhan=c.cat>0?`<br><span class="qua">cắt ${c.cat.toFixed(1)}s</span>`:(c.toc_do&&c.toc_do>1?`<br><span class="gc">nhanh ${c.toc_do.toFixed(2)}x</span>`:'');
  return `<tr class="${lop} ${c.id in sua?'da_sua':''}" id="h${c.id}"><td>${c.id}</td><td>${gio(c.bat_dau)}</td><td>${e(c.zh)}${c.ghi_chu?`<div class="gc">${e(c.ghi_chu)}</div>`:''}</td>
   <td><textarea data-id="${c.id}" oninput="go(this)">${e(vi)}</textarea>${c.can_xem&&!(c.id in sua)?`<div class="qua">⚠ Cần xem: ${e(c.can_xem)}</div>`:''}</td>
   <td id="n${c.id}" class="${n>c.toi_da?'qua':''}">${n} / ${c.toi_da}${nhan}</td>
   <td><button class="nut" title="Nghe tiếng gốc" onclick="nghe(${c.id},'goc')">🔈 gốc</button>${c.co_giong?`<button class="nut" title="Nghe giọng lồng" onclick="nghe(${c.id},'long')">🎙 lồng</button>`:''}</td></tr>`}).join('');
}
function go(t){const id=+t.dataset.id,c=D.cau.find(x=>x.id==id);if(t.value===c.vi)delete sua[id];else sua[id]=t.value;
 const n=dem(t.value),o=document.getElementById('n'+id);o.textContent=n+' / '+c.toi_da;o.className=n>c.toi_da?'qua':'';
 document.getElementById('h'+id).classList.toggle('da_sua',id in sua);nut()}
function nut(){const k=Object.keys(sua).length,b=document.getElementById('luu');
 b.textContent=D.trang_thai=='xong'?`Lưu và lồng tiếng lại (${k} câu đã sửa)`:`Lưu bản dịch (${k} câu)`;b.disabled=false}
function nghe(id,loai){if(am)am.pause();am=new Audio(`/api/video/${VID}/am/${id}/${loai}?t=${Date.now()}`);am.play().catch(()=>tb('Không phát được đoạn âm thanh này.'))}
function tb(s){document.getElementById('tb').textContent=s}
async function luu(){const k=Object.keys(sua).length;if(!k){tb('Chưa sửa câu nào.');return}
 if(!confirm(D.trang_thai=='xong'?`Lưu ${k} câu và lồng tiếng lại? (chỉ tạo lại giọng các câu đã sửa)`:`Lưu ${k} câu?`))return;
 const r=await fetch(`/api/video/${VID}/sua_ban_dich`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({trang_thai:D.trang_thai,cau:sua})});
 const j=await r.json();if(!j.ok){tb(j.loi);return}for(const x in sua)delete sua[x];tb('Đã lưu. VietDub đang lồng tiếng lại — trang tự cập nhật.');tai()}
async function dan(){const t=document.getElementById('dan').value;
 const r=await fetch(`/api/video/${VID}/dan_ban_dich`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({noi_dung:t})});
 const j=await r.json();if(!j.ok){tb(j.loi);return}document.getElementById('dan').value='';
 tb(`Đã nhận ${j.so_dong} câu (ID ${j.tu_id}–${j.den_id}). VietDub đang ghép vào bản dịch…`);setTimeout(tai,2500)}
const dg=g=>g==null?'':(g<60?g.toFixed(1)+' giây':Math.floor(g/60)+' phút '+Math.round(g%60)+' giây');
async function tai_buoc(){try{const j=await (await fetch(`/api/video/${VID}/chi_tiet`)).json();
 document.getElementById('buoc').innerHTML=j.buoc.map(b=>`<tr><td>${b.luot==1?'Lượt 1':'Lượt 2'}</td><td>${b.xong?'✔':'·'} ${e(b.ten)}</td>
  <td>${dg(b.giay)}</td><td class="gc">${e(b.ghi_chu)}</td></tr>`).join('')+(j.con_lai!=null?`<tr><td></td><td colspan="3"><b>Còn lại ước tính: ~${Math.max(1,Math.round(j.con_lai/60))} phút</b></td></tr>`:'');
 document.getElementById('nk').textContent=j.nhat_ky.join('\n')||'(chưa có nhật ký)'}catch(err){}}
async function tai(){
 tai_buoc();
 const r=await fetch(`/api/video/${VID}/cau`);const j=await r.json();
 if(!j.ok){document.getElementById('ten').textContent='Video #'+VID;tb(j.loi);setTimeout(tai,5000);return}
 const dang=(D&&D.trang_thai)!==j.trang_thai||!D;D=j;
 document.getElementById('ten').textContent=`${j.ma_phim} · ${j.ten_file}`;
 document.getElementById('tt').textContent=j.trang_thai=='dang_xu_ly'?`Đang xử lý: ${j.buoc} ${j.phan_tram}%`:j.trang_thai=='dang_dich_ai'?`${j.buoc||'Đang dịch bằng AI'} ${j.phan_tram}%`:({cho:'Trong hàng chờ',cho_ban_dich:'Chờ bản dịch',xong:'Xong',loi_can_xem:'Lỗi — cần xem',loi_thu_lai:'Lỗi — sẽ thử lại',tam_dung:'Đã tạm dừng'})[j.trang_thai]||j.trang_thai;
 const n=j.cau.length,chua=j.cau.filter(c=>!c.vi).length,cat=j.cau.filter(c=>c.cat>0).length,nh=j.cau.filter(c=>c.toc_do&&c.toc_do>=1.2).length;
 document.getElementById('tom').textContent=`${n} câu · chưa dịch ${chua} · cắt đuôi ${cat} · đọc nhanh ${nh}`;
 document.getElementById('ghi').textContent=(j.loi?j.loi+' ':'')+(j.ghi_chu||'');
 document.getElementById('hop_dan').style.display=['cho_ban_dich','dang_dich_ai'].includes(j.trang_thai)?'block':'none';
 const x=document.getElementById('xem');x.style.display=j.co_thanh_pham?'inline-block':'none';x.href=`/api/video/${VID}/thanh_pham`;
 document.getElementById('excel').href=`/api/video/${VID}/excel`;
 const sua_duoc=['xong','cho_ban_dich','dang_dich_ai'].includes(j.trang_thai);document.getElementById('luu').style.display=sua_duoc?'inline-block':'none';nhac_nut(j.trang_thai);logo_nut(j.trang_thai);
 if(dang||!document.activeElement||document.activeElement.tagName!='TEXTAREA')ve();nut();
 setTimeout(tai,['dang_xu_ly','cho','dang_dich_ai'].includes(j.trang_thai)?3000:10000);
}
async function tai_doan(){const j=await (await fetch(`/api/video/${VID}/doan_can_xem`)).json();const h=document.getElementById('doan');
 document.getElementById('dsnv').innerHTML=(j.nhan_vat||[]).map(t=>`<option value="${e(t)}">`).join('');
 if(!j.doan.length){h.innerHTML='<p class="gc">Không còn câu nào nghi nhầm người nói.</p>';return}
 h.innerHTML='<p class="gc">Mỗi đoạn là các câu AI nghi ghi nhầm người nói (nền vàng) và vài câu quanh đó. Chọn đúng người nói / người nghe rồi bấm <b>Dịch lại đoạn này</b>: AI chỉ dịch lại các câu nền vàng theo người fen chọn, rồi tự lồng tiếng lại. Câu fen tự dịch giữ nguyên.</p>'+
 j.doan.map((d,k)=>`<details open><summary>Đoạn câu ${d.tu}–${d.den}</summary><table><tbody>${d.cau.map(c=>`<tr class="${c.nghi?'vang':''}"><td>${c.id}</td><td>${gio(c.bat_dau)}</td><td>${e(c.zh)}</td><td>${e(c.vi)}${c.ly_do?`<div class="gc">${e(c.ly_do)}</div>`:''}</td>
 <td>${c.nghi&&!c.cua_fen?`<input list="dsnv" data-d="${k}" data-id="${c.id}" data-c="nguoi_noi" value="${e(c.nguoi_noi)}" placeholder="Người nói"> → <input list="dsnv" data-d="${k}" data-id="${c.id}" data-c="nguoi_nghe" value="${e(c.nguoi_nghe)}" placeholder="Người nghe">`:e([c.nguoi_noi,c.nguoi_nghe].filter(Boolean).join(' → '))}</td></tr>`).join('')}</tbody></table>
 <button class="nut chinh" onclick="dich_doan(${k})">🔁 Dịch lại đoạn này</button></details>`).join('')}
async function dich_doan(k){const chon={};for(const el of document.querySelectorAll(`[data-d="${k}"]`)){(chon[el.dataset.id]=chon[el.dataset.id]||{})[el.dataset.c]=el.value.trim()}
 if(!confirm('Gửi AI dịch lại các câu này theo người nói fen chọn rồi lồng tiếng lại? (tốn ít phí AI)'))return;
 const j=await (await fetch(`/api/video/${VID}/dich_lai_doan`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({chon})})).json();
 document.getElementById('tb').textContent=j.ok?`Đã gửi AI dịch lại ${j.so_cau} câu theo người nói fen chọn.`:j.loi;if(j.ok)tai()}
tai();
</script></html>"""
