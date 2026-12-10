"""Kiểm thử 10/12 — 5 lỗi của video 1.mp4 (11 tiếng):
Q01 cắt chữ logo đọc sai (黑熊影视 / 熊影视 / @抖音黑熊影倪...) khỏi câu thoại · Q02 tự tìm chữ logo, không nhận nhầm câu
thoại hay lặp · Q03 gộp câu: bỏ / cắt logo, dòng gộp 2 hàng chỉ che hàng dưới · Q04 làn logo nhấp nháy không được chọn
làm làn phụ đề · Q05 hộp đen gọn (cao ≈ chữ Trung, bo góc, chữ Việt co theo hộp) · Q06 ô ghi trơn "Bỏ" không lồng tiếng
dù đã có giọng cũ · Q07 tìm phút quét hỏng, cất dữ liệu cũ, giữ ID cũ · Q08 nút 'Sửa chỗ quét sai' chạy thật từ đầu tới
cuối: giữ bản dịch + giọng cũ, không xóa gì
"""
from __future__ import annotations

import json
import shutil

import pytest

can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")
LOGO = ["黑熊影视"]


def test_Q01_cat_logo_doc_sai():
    from vietdub.logo import cat_logo, la_logo
    # (chữ máy đọc được trên phim 1.mp4, chữ phải còn lại)
    mau = [("黑熊影视借我600贯", "借我600贯"), ("能影视今日收4贯", "今日收4贯"), ("熊影视快走快走", "快走快走"),
           ("@抖音黑熊影倪你们要我儿子的命", "你们要我儿子的命"), ("件百黑熊影优颜色发黄", "颜色发黄"),
           ("我爹天天催我成亲影视", "我爹天天催我成亲"), ("黑熊又是你", "又是你"), ("@抖音黑熊影視也给他一个交代", "也给他一个交代"),
           ("音黑虾影视大白天的", "大白天的"), ("熊影视和长安县有什么关系", "和长安县有什么关系"),
           ("黑熊影视", ""), ("熊影视", ""), ("@抖音黑熊影视", ""), ("曼能影视", ""),
           ("你们刚才说哪一年", "你们刚才说哪一年"), ("影子", "影子"), ("电视", "电视"), ("哈哈哈", "哈哈哈")]
    for goc, con in mau:
        assert cat_logo(goc, LOGO)[0] == con, (goc, cat_logo(goc, LOGO))
    assert la_logo("@抖音黑熊影悦", LOGO) and not la_logo("借我600贯", LOGO)
    assert cat_logo("黑熊影视借我600贯", [])[0] == "黑熊影视借我600贯"      # chưa có logo nào: không đụng


def _seg(t, chu, y=0.83, h=0.07, w=None):
    return {"start": t, "end": t + 1.5, "text": chu, "bbox": [0.5 - (w or 0.02 * len(chu)), y, 2 * (w or 0.02 * len(chu)), h]}


def test_Q02_tu_tim_logo():
    from vietdub.logo import dai_phu_de, tim_logo_tu_dong
    segs = []
    for phut in range(20):
        t = phut * 60
        segs += [_seg(t + 2 * k, f"第{phut}句话{k}") for k in range(20)]      # phụ đề
        segs.append(_seg(t + 5, "哈哈哈"))                                    # câu thoại lặp lại mọi phút: KHÔNG phải logo
        if phut % 2 == 0:
            segs.append(_seg(t + 7, "黑熊影视", y=0.73))                       # logo nằm trên dòng phụ đề
            segs.append(_seg(t + 9, "@抖音黑熊影視", y=0.75))
    y, h = dai_phu_de(segs)
    assert abs(y - 0.865) < 0.01 and abs(h - 0.07) < 0.001
    assert tim_logo_tu_dong(segs) == ["黑熊影视"]                              # bản đọc khác đã gộp vào bản chính
    assert tim_logo_tu_dong(segs[:300]) == ["黑熊影视"]
    assert tim_logo_tu_dong([s for s in segs if s["start"] < 4 * 60]) == []    # < 5 phút: chưa đủ chắc


def test_Q03_gop_cau_bo_logo():
    from vietdub.config import DEFAULTS
    from vietdub.core.bang_cau import gop_cau
    from vietdub.ocr import OcrSeg
    segs = []
    for phut in range(10):
        t = phut * 60
        segs += [_seg(t + 3 * k, f"第{phut}句话{k}") for k in range(15)]
        segs.append(_seg(t + 50, "黑熊影视", y=0.73))
    segs.append({"start": 600.0, "end": 601.5, "text": "黑熊影视借我600贯", "bbox": [0.41, 0.763, 0.23, 0.142]})
    segs.append(_seg(603.0, "@抖音黑", y=0.75))                               # mảnh vụn logo ngoài dòng phụ đề
    segs.append(_seg(606.0, "熊影视快走快走"))
    ocr = [OcrSeg(s["start"], s["end"], s["text"], tuple(s["bbox"])) for s in segs]
    tk: dict = {}
    lines = gop_cau(ocr, [], DEFAULTS, tk)
    chu = [ln.zh for ln in lines]
    assert not any("黑" in c or "熊" in c for c in chu), [c for c in chu if "黑" in c or "熊" in c]
    assert "借我600贯" in chu and "快走快走" in chu and len(lines) == 150 + 2
    hai_hang = next(ln for ln in lines if ln.zh == "借我600贯")
    x, y, w, h = hai_hang.bbox
    assert abs(h - 0.07) < 1e-6 and abs(y + h - (0.763 + 0.142)) < 1e-6, "dòng gộp 2 hàng: chỉ che hàng dưới"
    assert tk["logo_tu_tim"] == ["黑熊影视"] and tk["bo_chu_can_bo"] == 11 and tk["cat_chu_can_bo"] == 2
    tat = {**DEFAULTS, "ocr": {**DEFAULTS["ocr"], "tu_tim_logo": False}}
    assert len(gop_cau(ocr, [], tat, {})) == 150 + 10 + 3, "tắt tự tìm + chưa khai chữ cần bỏ: như bản cũ"


def test_Q04_khong_chon_lan_logo_nhap_nhay():
    from vietdub.config import DEFAULTS
    from vietdub.ocr import _chia_cau
    oc = DEFAULTS["ocr"]
    pd = lambda chu: (0.83, 0.90, 0.5 - 0.02 * len(chu), 0.5 + 0.02 * len(chu), chu)       # noqa: E731
    logo = lambda chu: (0.70, 0.77, 0.40, 0.40 + 0.04 * len(chu), chu)                     # noqa: E731
    doc_sai = ["黑熊影视", "熊影视", "黑熊", "黑熊影视", "能影视", "黑熊影视"]
    khung = []
    for k in range(240):                                       # 60 giây, 4 khung/giây
        t, dong = k / 4, []
        if k % 2 == 0:                                         # logo nhấp nháy: đổi chữ liên tục
            dong.append(logo(doc_sai[(k // 2) % len(doc_sai)]))
        cau = int(t // 6)                                      # phụ đề đổi mỗi 6 giây (10 câu)
        if t % 6 < 5:
            dong.append(pd(f"第{cau}句台词"))
        khung.append((t, dong))
    out = _chia_cau(khung, 4.0, oc, False, 60.0, {})
    assert [s.text for s in out] == [f"第{c}句台词" for c in range(10)], [s.text for s in out][:12]
    # có gợi ý vị trí phụ đề (từ các phút trước) thì càng chắc
    out2 = _chia_cau(khung, 4.0, {**oc, "_goi_y": (0.865, 0.07)}, False, 60.0, {})
    assert [s.text for s in out2] == [s.text for s in out]


def _hop(dong: str) -> tuple[int, int, int, int]:
    import re
    so = [int(x) for x in re.findall(r"-?\d+", dong.split("}", 1)[1].split("{")[0])]
    return min(so[0::2]), min(so[1::2]), max(so[0::2]), max(so[1::2])


def test_Q05_hop_den_gon_bo_goc():
    from vietdub.script_io import Line
    from vietdub.subs import build_ass
    W, H = 1920, 1080
    ngan = Line(id="1", scene="", start=1, end=2, zh="我可能", vi="Con có thể", bbox=(0.44, 0.83, 0.12, 0.075))
    dai = Line(id="2", scene="", start=3, end=4, zh="不能仗着皇家身份拿人家的生意",
               vi="Không được cậy thân phận hoàng gia mà giành việc làm ăn của người ta, nghe chưa hả con",
               bbox=(0.22, 0.834, 0.56, 0.065))
    hai_hang = Line(id="3", scene="", start=5, end=6, zh="借我600贯", vi="Mượn sáu trăm quán",
                    bbox=(0.41, 0.763, 0.23, 0.142))
    thuong = [Line(id=str(10 + k), scene="", start=10 + k, end=10.5 + k, zh="好", vi="Được",
                   bbox=(0.48, 0.83, 0.04, 0.07)) for k in range(5)]
    ass = build_ass([ngan, dai, hai_hang] + thuong, W, H, {})
    dong = [d for d in ass.splitlines() if d.startswith("Dialogue")]
    hop = [d for d in dong if "\\p1" in d]
    chu = [d for d in dong if "\\p1" not in d]
    assert all(" b " in d for d in hop), "hộp phải bo góc (đường cong b)"
    x1, y1, x2, y2 = _hop(hop[0])
    zh_y1, zh_y2 = 0.83 * H, (0.83 + 0.075) * H
    assert y1 <= zh_y1 and y2 >= zh_y2, "hộp phải che hết chữ Trung"
    assert (y2 - y1) <= 0.075 * H * 1.15, f"hộp cao {y2 - y1}px, chữ Trung {0.075 * H:.0f}px"
    # câu dài: co chữ / xuống dòng nhưng vẫn trong khung hình
    x1, y1, x2, y2 = _hop(hop[1])
    assert x1 >= 0 and x2 <= W and "\\fs" in chu[1]
    # dòng gộp 2 hàng (logo + phụ đề): chỉ che hàng dưới
    x1, y1, x2, y2 = _hop(hop[2])
    assert y1 >= 0.763 * H + 0.06 * H and (y2 - y1) < 0.1 * H, (y1, y2)
    # kiểu cũ vẫn bật lại được
    cu = [d for d in build_ass([ngan], W, H, {"subtitle": {"hop_gon": False}}).splitlines() if "\\p1" in d]
    assert " b " not in cu[0]


def test_Q06_o_ghi_tron_bo_khong_long_tieng_du_co_giong_cu(tmp_path):
    from vietdub.config import load_config
    from vietdub.core.luot2 import Luot2
    import yaml
    goc = tmp_path / "goc"
    goc.mkdir()
    (goc / "config.yaml").write_text(yaml.safe_dump({}), encoding="utf-8")
    cfg = load_config(goc / "config.yaml")
    tm = goc / "_work" / "v"
    tm.mkdir(parents=True)
    cau = [{"id": str(i), "start": 2.0 * i, "end": 2.0 * i + 1.5, "zh": "字" * 3, "speak_start": None,
            "speak_end": None} for i in (1, 2, 3)]
    (tm / "cau.json").write_text(json.dumps(cau), encoding="utf-8")
    (tm / "ban_dich.json").write_text(json.dumps({"du": True, "cau": {"1": {"vi": "Một"}, "2": {"vi": "Bỏ"},
                                                                     "3": {"vi": "Ba"}}}), encoding="utf-8")
    # giọng đã tạo từ lần chạy trước (khi "Bỏ" còn bị coi là câu thoại)
    (tm / "giong.json").write_text(json.dumps({k: {"file": f"{k}.wav", "tu": 0.0, "den": 1.0, "doc": "x"}
                                               for k in ("1", "2", "3")}), encoding="utf-8")
    (tm / "kiem_tra.json").write_text(json.dumps({"duration": 10.0, "width": 640, "height": 360}), encoding="utf-8")
    l2 = Luot2(tmp_path / "v.mp4", tm, cfg, "VD0001", goc, in_ra=lambda d: None)
    assert [c.get("bo", False) for c in l2._cau()] == [False, True, False]
    import vietdub.core.xep_giong as xg
    bat = {}
    xg_cu = xg.dung_ranh

    def gia(lich, clip, *a, **k):
        bat["lich"] = lich
        raise RuntimeError("dừng ở đây")
    xg.dung_ranh = gia
    try:
        with pytest.raises(RuntimeError):
            l2.xep_giong()
    finally:
        xg.dung_ranh = xg_cu
    assert sorted(str(x.id) for x in bat["lich"]) == ["1", "3"], bat["lich"]


def _tm_gia(tmp_path, so_phut=12, hong=(4, 7)):
    """Thư mục tạm giả của phim đã xong: phút 4 bị chọn nhầm làn logo, phút 7 sót phụ đề."""
    tm = tmp_path / "v"
    (tm / "quet_chu").mkdir(parents=True)
    cau, nghe, i = [], [], 0
    for d in range(so_phut):
        segs = []
        if d == 4:
            segs = [_seg(d * 60 + 4 * k, ["黑熊影视", "熊影视", "黑熊"][k % 3], y=0.73) for k in range(12)]
        elif d == 7:
            segs = [_seg(d * 60 + 2, "只剩一句")]
        else:
            segs = [_seg(d * 60 + 3 * k, f"第{d}分{k}句") for k in range(18)]
        (tm / "quet_chu" / f"doan_{d:04d}.json").write_text(json.dumps(segs, ensure_ascii=False), encoding="utf-8")
        nghe += [{"start": d * 60 + 3 * k, "end": d * 60 + 3 * k + 2, "text": "x"} for k in range(18)]
        for s in segs:
            i += 1
            cau.append({"id": str(i), "start": s["start"], "end": s["end"], "zh": s["text"]})
    (tm / "nghe_tieng.json").write_text(json.dumps(nghe), encoding="utf-8")
    (tm / "kiem_tra.json").write_text(json.dumps({"duration": so_phut * 60.0}), encoding="utf-8")
    (tm / "cau.json").write_text(json.dumps(cau, ensure_ascii=False), encoding="utf-8")
    (tm / "ban_dich_nhan.json").write_text(json.dumps({"cau": {c["id"]: {"vi": "v" + c["id"]} for c in cau},
                                                       "file": {}}), encoding="utf-8")
    (tm / "ban_dich.json").write_text(json.dumps({"du": True, "cau": {}}), encoding="utf-8")
    for b in ("kiem_tra", "quet_chu", "nghe_tieng", "gop_cau", "xuat_can_dich", "tao_giong", "ghep"):
        (tm / f"xong_{b}").write_text("1")
    return tm, cau


def test_Q07_tim_phut_hong_cat_du_lieu_giu_id(tmp_path):
    from vietdub.config import DEFAULTS
    from vietdub.core.sua_quet import chuan_bi, dang_sua, giu_id_cu, phan_tich
    from vietdub.script_io import Line
    tm, cau = _tm_gia(tmp_path)
    assert phan_tich(tm, DEFAULTS)["hong"] == [4, 7]
    info = chuan_bi(tm, DEFAULTS)
    assert info["hong"] == [4, 7] and dang_sua(tm)
    assert not (tm / "quet_chu" / "doan_0004.json").exists() and (tm / "quet_chu" / "_truoc_sua" / "doan_0004.json").exists()
    assert (tm / "quet_chu" / "doan_0003.json").exists(), "phút tốt không quét lại"
    assert (tm / "xong_kiem_tra").exists() and (tm / "xong_nghe_tieng").exists()
    assert not any((tm / f"xong_{b}").exists() for b in ("quet_chu", "gop_cau", "xuat_can_dich", "tao_giong", "ghep"))
    assert json.loads((tm / "cau_truoc_sua.json").read_text(encoding="utf-8")) == cau
    assert json.loads((tm / "ban_dich.json").read_text(encoding="utf-8"))["du"] is False
    # gộp câu lại: câu cũ giữ ID, câu quét lại được (mới) đánh số tiếp
    moi = [Line(id="", scene="", start=c["start"], end=c["end"], zh=c["zh"], vi="") for c in cau
           if not (240 <= c["start"] < 300)]
    moi += [Line(id="", scene="", start=240 + 3 * k, end=241.5 + 3 * k, zh=f"新句{k}", vi="") for k in range(5)]
    moi.sort(key=lambda ln: ln.start)
    kq = giu_id_cu(moi, tm, LOGO)
    id_max = max(int(c["id"]) for c in cau)
    assert kq == {"giu": len(cau) - 12, "moi": 5, "bo": 12, "id_moi_tu": id_max + 1}, kq
    theo_chu = {ln.zh: ln.id for ln in moi}
    assert all(theo_chu[c["zh"]] == c["id"] for c in cau if c["zh"] in theo_chu)
    assert sorted(int(theo_chu[f"新句{k}"]) for k in range(5)) == list(range(id_max + 1, id_max + 6))
    # bấm lần 2: bảng câu GỐC (trước mọi lần sửa) vẫn giữ nguyên
    chuan_bi(tm, DEFAULTS)
    assert json.loads((tm / "cau_goc_truoc_sua.json").read_text(encoding="utf-8")) == cau


@can_ffmpeg
def test_Q08_nut_sua_cho_quet_sai_chay_that(tao_mt):
    from test_gd2_dich_ngoai import VI, _excel_dich, _mo
    mt, ten, v = _mo(tao_mt)
    _excel_dich(mt, v, "ban dich.xlsx")
    mt.cho_tt(ten, "xong", 240)
    tm = mt.thu_muc_cua(ten)
    id_cu = [c["id"] for c in json.loads((tm / "cau.json").read_text(encoding="utf-8"))]
    giong_cu = sorted(p.name for p in (tm / "giong").iterdir())
    assert "sua_quet_chu" in {n["ma"] for n in mt.v(ten)["nut"]}
    # giả lập một phút quét hỏng: cất đoạn quét đi (nút sẽ quét lại đúng đoạn thiếu)
    (tm / "quet_chu" / "doan_0000.json").rename(tm / "doan_0000.bak")
    ma, kq = mt.bam(ten, "sua_quet_chu", "xong")
    assert ma == 200, kq
    x = mt.cho_tt(ten, "xong", 300)
    assert x["loi"] == ""
    log = [d for _, d in mt.chay_log(tm)]
    assert log.count("XONG quet_chu_doan_0000") == 2 and log.count("XONG nghe_tieng") == 1, "không nghe lại"
    assert [c["id"] for c in json.loads((tm / "cau.json").read_text(encoding="utf-8"))] == id_cu, "giữ ID cũ"
    assert json.loads((tm / "sua_quet_id.json").read_text(encoding="utf-8"))["moi"] == 0
    assert sorted(p.name for p in (tm / "giong").iterdir()) == giong_cu, "giọng cũ dùng lại, không tạo mới"
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert all(VI[i] in srt for i in VI), "bản dịch cũ dùng tiếp"
    assert (tm / "cau_truoc_sua.json").exists() and (tm / "ban_dich_nhan_truoc_sua.json").exists()
    assert (mt.ra / "Tập 01 – Phim thử_VI.mp4").exists() and (mt.vgoc / "_da_xu_ly" / ten).exists()


@can_ffmpeg
def test_Q09_file_dich_cu_con_dong_da_bo_khong_bao_loi(tao_mt):
    """Lỗi fen gặp 10/12: sau 'Sửa chỗ quét sai', file dịch cũ còn 290 dòng logo đã bị bỏ -> báo 'ID không có trong
    phim' và đứng ở 'Chờ bản dịch'. Nay các ID đó bỏ qua lặng lẽ; ID lạ thật vẫn báo lỗi."""
    from test_gd2_dich_ngoai import VI, _excel_dich, _mo
    mt, ten, v = _mo(tao_mt)
    _excel_dich(mt, v, "ban dich.xlsx")
    mt.cho_tt(ten, "xong", 240)
    tm = mt.thu_muc_cua(ten)
    # giả lập bảng câu cũ có 1 dòng logo (ID 99) — quét lại sẽ không còn dòng này
    cau = json.loads((tm / "cau.json").read_text(encoding="utf-8"))
    cau.append({**cau[-1], "id": "99", "zh": "黑熊影视", "start": cau[-1]["end"] + 0.5, "end": cau[-1]["end"] + 1.5})
    (tm / "cau.json").write_text(json.dumps(cau, ensure_ascii=False), encoding="utf-8")
    # và 1 câu thật chưa có bản dịch -> video phải chờ bản dịch sau khi sửa
    nhan = json.loads((tm / "ban_dich_nhan.json").read_text(encoding="utf-8"))
    nhan["cau"].pop(str(cau[0]["id"]))
    (tm / "ban_dich_nhan.json").write_text(json.dumps(nhan, ensure_ascii=False), encoding="utf-8")
    ma, kq = mt.bam(ten, "sua_quet_chu", "xong")
    assert ma == 200, kq
    mt.cho_tt(ten, "cho_ban_dich", 240)
    import time
    for _ in range(100):                                   # chờ bộ nhận bản dịch xét xong bản dịch cũ
        x = mt.v(ten)
        if "còn 1 câu" in x["ghi_chu"]:
            break
        time.sleep(0.2)
    assert "Sửa chỗ quét sai: còn 1 câu mới chưa dịch" in x["ghi_chu"], x["ghi_chu"]
    assert "99" not in {c["id"] for c in json.loads((tm / "cau.json").read_text(encoding="utf-8"))}

    def them_dong(ws, i=99, chu="黑熊影视"):
        r = ws.max_row + 1
        ws.cell(r, 1).value, ws.cell(r, 3).value, ws.cell(r, 5).value = i, chu, "Bỏ"
    # file dịch đầy đủ, còn dòng ID 99 đã bị bỏ -> không lỗi, lồng tiếng luôn
    goc = mt.goc / "1. Can dich"
    for f in goc.glob(f"*[[]{v['ma_phim']}[]].xlsx"):
        f.unlink()
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "DICH"
    ws.append(["ID", "THOI_GIAN", "TIENG_TRUNG", "SO_TIENG_TOI_DA", "TIENG_VIET"])
    for c in cau[:-1]:
        ws.append([int(c["id"]), "", c["zh"], 99, VI[int(c["id"])]])
    them_dong(ws)
    wb.save(mt.goc / "_tam.xlsx")
    import os
    os.replace(mt.goc / "_tam.xlsx", mt.goc / "2. Da dich" / f"Phim thử [{v['ma_phim']}] lan 2.xlsx")
    x = mt.cho_tt(ten, "xong", 300)
    assert x["loi"] == "" and not list((mt.goc / "2. Da dich").glob("*kiem_tra*"))
    srt = (mt.ra / "Tập 01 – Phim thử.vi.srt").read_text(encoding="utf-8")
    assert all(VI[i] in srt for i in VI)
