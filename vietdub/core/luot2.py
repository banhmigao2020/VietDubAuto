"""Lượt 2 THẬT của một video (mục 8.1 bước 5, mục 9, 10): đã nhận đủ bản dịch →
tạo giọng → xếp lịch giọng (không chồng) → trộn âm → phụ đề che chữ Trung → ghép video.

Mỗi bước có mốc `xong_<bước>`; tạo giọng lưu đệm TỪNG CÂU (tạm dừng / tắt ngang không mất công).
Trộn âm, phụ đề, ghép video làm lại cả bước (nhanh, an toàn hơn lưu dở) — mục 6.
"""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
import time
import wave
from dataclasses import replace
from pathlib import Path

import numpy as np

from . import luot1 as _luot1
from .fileops import ghi_nguyen_tu, la_loi_khoa, thu_lai
from .luot1 import Luot1, can_xem, doi_giay, tam_thoi

_KHONG_CUA_SO = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BUOC_LUOT_2 = [("tao_giong", "Tạo giọng"), ("xep_giong", "Xếp lịch giọng"), ("tron_am", "Trộn âm"),
               ("phu_de", "Phụ đề"), ("ghep", "Ghép video")]
F_HINH_CU = "hinh_cu.json"                         # có = lần ghép tới chép lại hình của thành phẩm cũ
_luot1.TEN_BUOC.update(dict(BUOC_LUOT_2))         # thông báo lỗi / đo thời gian ghi đúng tên bước


def ban_dich_du(thu_muc: Path) -> bool:
    try:
        return bool(json.loads((thu_muc / "ban_dich.json").read_text(encoding="utf-8")).get("du"))
    except Exception:
        return False


def ten_thanh_pham(ten_video: str) -> str:
    return f"{Path(ten_video).stem}_VI.mp4"


class Luot2(Luot1):
    """Dùng chung tiện ích của Luot1 (mốc xong, đo thời gian, nhật ký, báo lỗi)."""
    # ---------------- chạy cả lượt ----------------
    def chay(self) -> dict:
        self._chay_buoc("tao_giong", self.tao_giong)
        self._chay_buoc("xep_giong", self.xep_giong)
        self._chay_buoc("tron_am", self.tron_am)
        self._chay_buoc("phu_de", self.phu_de)
        self._chay_buoc("ghep", self.ghep)
        return {**self._doc(self.thu_muc / "ghep.json", {}), "thoi_gian": self.thoi_gian}

    def _cau(self) -> list[dict]:
        """Bảng câu của lượt 1 + tiếng Việt đã nhận (chỉ lấy ID và tiếng Việt từ bản dịch — mục 8.1)."""
        cau = self._doc(self.thu_muc / "cau.json", [])
        bd = self._doc(self.thu_muc / "ban_dich.json", {}).get("cau", {})
        from .ban_dich import la_cau_bo
        for c in cau:
            c["vi"] = str((bd.get(str(c["id"])) or {}).get("vi", "")).strip()
            if la_cau_bo(c["vi"]):                  # [BỎ]: không lồng tiếng, không phụ đề, giữ nguyên tiếng gốc
                c["vi"], c["bo"] = "", True
        return cau

    # ---------------- 1. tạo giọng (đệm từng câu) ----------------
    def tao_giong(self) -> str:
        from ..tts import TtsUnavailable, make_engine
        from .bang_cau import chuan_hoa_loi_doc
        from .xep_giong import doan_co_tieng, doc_am
        cau = [c for c in self._cau() if c["vi"]]
        try:
            may = make_engine(self.cfg)
        except TtsUnavailable as e:
            raise can_xem("tao_giong", str(e), "Đặt giọng mẫu / cài VieNeu (CAI_DAT.bat) rồi bấm '▶ Chạy tiếp'.")
        except MemoryError:
            raise tam_thoi("tao_giong", "Máy hết bộ nhớ (RAM) khi mở bộ tạo giọng.")
        if may is None:
            self._ghi("giong.json", {})
            return "đang tắt lồng tiếng (tts.engine: none) — chỉ làm phụ đề"
        thu_muc = self.thu_muc / "giong"
        thu_muc.mkdir(exist_ok=True)
        ket_qua, loi = {}, []
        for k, c in enumerate(cau):
            tt, l = self._tao_mot_giong(may, c, thu_muc)
            if l:
                loi.append(l)
            if tt:
                ket_qua[str(c["id"])] = tt
            self._tien_do("tao_giong", int((k + 1) / max(1, len(cau)) * 100))
        if cau and len(loi) > max(3, 0.2 * len(cau)):
            raise tam_thoi("tao_giong", f"Tạo giọng lỗi {len(loi)}/{len(cau)} câu (vd: {loi[0]}).",
                           "VietDub sẽ tự thử lại (các câu đã tạo được giữ nguyên). Vẫn lỗi thì gửi tui nhat_ky.txt.")
        self._ghi("giong.json", ket_qua)
        self._ghi("giong_loi.json", loi)
        return f"{len(ket_qua)}/{len(cau)} câu" + (f"; {len(loi)} câu lỗi (sẽ thiếu tiếng)" if loi else "")

    def _log(self, s: str) -> None:
        self.in_ra(f"    {s}")

    def _tao_mot_giong(self, may, c: dict, thu_muc: Path) -> tuple[dict | None, str]:
        """Tạo (hoặc lấy từ đệm) giọng của một câu. Trả ({file, tu, den, doc} | None, lỗi)."""
        from .bang_cau import chuan_hoa_loi_doc
        from .xep_giong import doan_co_tieng, doc_am
        doc, _ = chuan_hoa_loi_doc(c["vi"], c.get("zh", ""))
        if not doc.strip():
            return None, ""
        h = hashlib.sha1(f"{may.name}|{getattr(may, 'voice_id', '')}|{doc}".encode("utf-8")).hexdigest()[:16]
        f = thu_muc / f"{h}.wav"
        loi = ""
        if not (f.exists() and f.stat().st_size > 500):
            tam = thu_muc / f"{h}.dang_ghi.wav"
            for lan in range(2):
                try:
                    may.synth(doc, tam)
                    if tam.exists() and tam.stat().st_size > 500:
                        tam.replace(f)
                        break
                except MemoryError:
                    raise tam_thoi("tao_giong", "Máy hết bộ nhớ (RAM) khi tạo giọng.")
                except Exception as e:
                    if lan == 1:
                        loi = f"câu {c['id']}: {str(e)[:120]}"
        if not f.exists():
            return None, loi
        a, b = doan_co_tieng(doc_am(str(self.cfg["ffmpeg"]["ffmpeg"]), f), self.cfg)
        if b - a < 0.05:
            return None, f"câu {c['id']}: giọng tạo ra không có tiếng"
        return {"file": f.name, "tu": a, "den": b, "doc": doc}, ""

    def _rut_gon_cau_tran(self, lich: list, cau: dict, giong: dict, do_dai: dict, tong: float) -> tuple[list, str]:
        """13/12: câu vẫn bị cắt đuôi (đã đọc nhanh tối đa + lấn khoảng nghỉ) -> AI rút gọn, tạo lại giọng câu đó,
        xếp lịch lại. Chưa cài AI dịch / AI lỗi / tắt (xep_giong.rut_gon_ai) -> giữ lịch cũ (cắt đuôi)."""
        from .bang_cau import dem_so_tieng
        from .xep_giong import cau_hinh, xep_lich
        k = cau_hinh(self.cfg)
        tran = [v for v in lich if v.cat > 0.02 and v.dai > 0 and v.id in cau]
        if not tran or not k.get("rut_gon_ai", True):
            return lich, ""
        from .dich_ai import _HAN, chon_ai
        rg = self._doc(self.thu_muc / "rut_gon.json", {})
        vmax = float(k["tang_toc_toi_da"])
        thu_tu = sorted(cau.values(), key=lambda c: c["start"])
        vi_tri = {str(c["id"]): i for i, c in enumerate(thu_tu)}
        moi: dict[str, str] = {}
        hoi: list[dict] = []
        for v in tran:
            c, cu = cau[v.id], cau[v.id]["vi"]
            truoc = rg.get(v.id) or {}
            if truoc.get("moi") == cu:
                continue                                  # đã rút gọn rồi mà vẫn tràn: thôi, không hỏi lại
            if truoc.get("cu") == cu and truoc.get("moi"):
                moi[v.id] = truoc["moi"]                  # bản dịch cũ quay lại: dùng lại câu đã rút gọn
                continue
            n = dem_so_tieng(cu)
            toi_da = min(n - 1, max(1, int(n * v.dai / (v.dai_goc / vmax) * 0.9)))
            if n < 2 or toi_da < 1:
                continue
            i = vi_tri.get(v.id, 0)
            hoi.append({"id": v.id, "zh": c.get("zh", ""), "vi": cu, "so_tieng_toi_da": toi_da,
                        "truoc": thu_tu[i - 1]["vi"] if i > 0 else "",
                        "sau": thu_tu[i + 1]["vi"] if i + 1 < len(thu_tu) else ""})
        if hoi:
            if chon_ai(self.cfg)["loi"]:
                return lich, f"; {len(tran)} câu cắt đuôi (cài AI dịch thì VietDub tự rút gọn các câu này)"
            from .rut_gon import rut_gon_ai
            ho_so = self._doc(self.thu_muc / "dich_ai" / "ho_so.json", {})
            try:
                tra = rut_gon_ai(self.cfg, hoi, ho_so, self._log)
            except Exception as e:                        # AI lỗi: không làm hỏng bước này, giữ lịch cũ
                self._log(f"Rút gọn câu tràn bằng AI lỗi: {str(e)[:200]}")
                tra = {}
            for x in hoi:
                m = tra.get(x["id"], "")
                if m and not _HAN.search(m) and dem_so_tieng(m) <= x["so_tieng_toi_da"] + 1 \
                        and dem_so_tieng(m) < dem_so_tieng(x["vi"]):
                    moi[x["id"]] = m
        if not moi:
            return lich, ""
        from ..tts import make_engine
        try:
            may = make_engine(self.cfg)
        except Exception as e:
            self._log(f"Rút gọn câu tràn: không mở được bộ tạo giọng ({str(e)[:120]})")
            return lich, ""
        if may is None:
            return lich, ""
        bd = self._doc(self.thu_muc / "ban_dich.json", {})
        doi = 0
        for cid, m in moi.items():
            cu = cau[cid]["vi"]
            tt, _ = self._tao_mot_giong(may, {**cau[cid], "vi": m}, self.thu_muc / "giong")
            if not tt:
                continue
            giong[cid], do_dai[cid] = tt, tt["den"] - tt["tu"]
            cau[cid] = {**cau[cid], "vi": m}
            dong = (bd.get("cau") or {}).get(cid)
            if isinstance(dong, dict):
                dong.setdefault("vi_truoc_rut_gon", cu)
                dong["vi"] = m
            rg[cid] = {"cu": rg.get(cid, {}).get("cu") or cu, "moi": m}
            doi += 1
        if not doi:
            return lich, ""
        if bd:
            self._ghi("ban_dich.json", bd)                # phụ đề hiện đúng câu đã rút gọn
        self._ghi("giong.json", giong)
        self._ghi("rut_gon.json", rg)
        lich = xep_lich([cau[k] for k in giong if k in cau and not cau[k].get("bo")], do_dai, tong, self.cfg)
        con = sum(1 for v in lich if v.cat > 0.02)
        self._log(f"Rút gọn câu tràn bằng AI: {doi} câu; còn {con} câu cắt đuôi")
        return lich, f"; AI rút gọn {doi} câu dài (còn {con} câu cắt đuôi)"

    # ---------------- 2. xếp lịch + dựng rãnh giọng ----------------
    def xep_giong(self) -> str:
        from .xep_giong import bao_cao_can_sua, dung_ranh, kiem_tra_chong, luu_lich, xep_lich
        giong = self._doc(self.thu_muc / "giong.json", {})
        tong = float(self._info()["duration"])
        if not giong:
            self._ghi("lich.json", [])
            return "không có câu nào cần lồng tiếng"
        cau = {str(c["id"]): c for c in self._cau()}
        do_dai = {k: v["den"] - v["tu"] for k, v in giong.items()}
        # câu bỏ ([BỎ] / "Bỏ") không xếp giọng — kể cả khi đã có giọng tạo từ bản dịch cũ
        lich = xep_lich([cau[k] for k in giong if k in cau and not cau[k].get("bo")], do_dai, tong, self.cfg)
        lich, rut_gon = self._rut_gon_cau_tran(lich, cau, giong, do_dai, tong)
        chong = kiem_tra_chong(lich, self.cfg)
        if chong:                                          # không bao giờ được xảy ra — mục 10.2 bước 6
            raise can_xem("xep_giong", f"Lịch giọng có chỗ chồng tiếng: {chong[:3]}", "Gửi tui file nhat_ky.txt.")
        clip = {k: (self.thu_muc / "giong" / v["file"], v["tu"], v["den"]) for k, v in giong.items()}
        kq = dung_ranh(lich, clip, tong, str(self.cfg["ffmpeg"]["ffmpeg"]), self.thu_muc / "ranh_giong.pcm",
                       self.cfg, lambda p: self._tien_do("xep_giong", p))
        if kq["chong"]:
            raise can_xem("xep_giong", f"Rãnh giọng có chỗ chồng tiếng: {kq['chong'][:3]}", "Gửi tui file nhat_ky.txt.")
        luu_lich(lich, self.thu_muc / "lich.json")
        n_sua = bao_cao_can_sua(lich, cau, self.thu_muc / "can_sua.xlsx")
        nhanh = sum(1 for v in lich if v.toc_do > 1.0)
        return (f"{kq['so_cau']} câu, 0 chỗ chồng tiếng; {nhanh} câu đọc nhanh hơn, {n_sua} câu CẦN SỬA (cắt đuôi)"
                + rut_gon)

    # ---------------- 3. trộn âm ----------------
    def tron_am(self) -> str:
        """Tiếng gốc (giữ nguyên 2 kênh — kể cả phim đảo sóng âm một kênh) hạ ĐỀU cả video xuống dub.goc_db + rãnh giọng
        Việt. 20/12 (fen duyệt): bỏ cách chỉ hạ ở đoạn có thoại — hết câu thoại tiếng gốc to vọt lên, khó chịu khi xem."""
        info = self._info()
        tong = float(info["duration"])
        from .nhac_nen import DocNhac, LoiNhac, chon_nhac, chong_meo
        from .xep_giong import SR, _GhiAm
        # 10/12: PCM thô thay cho WAV — phim 711 phút ra ~8 GB âm thanh 2 kênh, WAV chỉ chứa tối đa 4 GB.
        # Video đã xếp giọng bằng bản cũ (ranh_giong.wav) vẫn đọc được.
        ranh = self.thu_muc / "ranh_giong.pcm"
        ranh_cu = self.thu_muc / "ranh_giong.wav"
        ra = self.thu_muc / "am_thanh_tron.pcm"
        tam = self.thu_muc / "am_thanh_tron.pcm.dang_ghi"
        dc = self.cfg.get("dub") or {}
        goc_db = float(dc.get("goc_db", -18.0))
        ha = 10 ** (goc_db / 20)
        n = int(math.ceil(tong * SR))
        loi_nhac = "Chọn lại bài (hoặc tắt nhạc) ở Cài đặt / trang video này rồi bấm '▶ Chạy tiếp'."
        chon = chon_nhac(self.cfg, self.thu_muc)
        try:
            nhac = DocNhac(self.cfg, chon, n) if chon else None
        except LoiNhac as e:
            raise can_xem("tron_am", str(e), loi_nhac)
        # đọc từng khối, không nạp cả rãnh vào RAM
        if ranh.exists():
            giong_f = open(ranh, "rb")
            doc_giong = lambda m: giong_f.read(m * 2)            # noqa: E731
        elif ranh_cu.exists():
            giong_f = wave.open(str(ranh_cu))
            doc_giong = giong_f.readframes
        else:
            giong_f = None
        doc = None
        if info.get("has_audio", True):
            doc = subprocess.Popen([str(self.cfg["ffmpeg"]["ffmpeg"]), "-v", "error", "-nostdin", "-i", str(self.video),
                                    "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=_KHONG_CUA_SO)
        khoi = SR * 30
        w = _GhiAm(tam, 2, n, False)
        try:
            for b0 in range(0, n, khoi):
                b1 = min(n, b0 + khoi)
                m = b1 - b0
                tron = np.zeros((m, 2), dtype=np.float32)
                if giong_f is not None:
                    v = np.frombuffer(doc_giong(m), dtype="<i2").astype(np.float32) / 32767
                    tron[:v.size] += v[:, None]
                if doc is not None:
                    raw = doc.stdout.read(m * 8)
                    nen = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2) if raw else np.zeros((0, 2))
                    if nen.shape[0] < m:
                        nen = np.vstack([nen, np.zeros((m - nen.shape[0], 2), np.float32)])
                    tron += nen * ha
                if nhac is not None:
                    tron += nhac.doc(m)
                w.ghi(chong_meo(tron))
                self._tien_do("tron_am", int(b1 / n * 100))
        except LoiNhac as e:
            raise can_xem("tron_am", str(e), loi_nhac)
        finally:
            w.dong()
            if nhac is not None:
                nhac.dong()
            if giong_f is not None:
                giong_f.close()
            if doc is not None:
                doc.stdout.close()
                doc.kill()
                doc.wait()
        tam.replace(ra)
        return (f"tiếng gốc {goc_db:g} dB cả video"
                + (f"; nhạc nền '{chon['file']}' {chon['am_luong']:g}%" if chon else ""))

    # ---------------- 4. phụ đề ----------------
    def phu_de(self) -> str:
        from ..script_io import Line
        from ..subs import build_ass, build_srt
        from ..subs import sub_cfg
        info = self._info()
        (self.thu_muc / F_HINH_CU).unlink(missing_ok=True)   # phụ đề làm lại thì phải vẽ lại hình
        lines, chi_che = [], set()
        che_bo = bool(sub_cfg(self.cfg).get("che_cau_bo"))
        for c in self._cau():
            if not c.get("vi") and not (c.get("bo") and che_bo):
                continue
            d = {k: c.get(k) for k in Line.__dataclass_fields__ if k in c}
            ln = Line(**{**d, "bbox": tuple(c["bbox"]) if c.get("bbox") else None})
            if c.get("bo"):
                chi_che.add(ln.id)                  # câu [BỎ] mà fen bật "che chữ Trung ở câu bỏ": chỉ vẽ hộp che
            lines.append(replace(ln, vi=c["vi"]))
        ghi_nguyen_tu(self.thu_muc / "phu_de.ass", build_ass(lines, info["width"], info["height"], self.cfg,
                                                             chi_che=chi_che))
        ghi_nguyen_tu(self.thu_muc / "phu_de.srt", build_srt(lines, self.cfg))
        so_bo = sum(1 for c in self._cau() if c.get("bo"))
        return (f"{len(lines) - len(chi_che)} câu, che {sum(1 for l in lines if l.cover)} chỗ chữ Trung"
                + (f", bỏ {so_bo} câu ghi [BỎ]" if so_bo else ""))

    def _hinh_cu(self, tong: float) -> Path | None:
        """Bản thành phẩm cũ dùng lại được phần hình (bộ điều phối ghi khi chỉ cần trộn lại tiếng), nếu còn nguyên."""
        from ..ffmpeg_tools import probe
        d = self._doc(self.thu_muc / F_HINH_CU, {})
        try:
            p = Path(d["file"])
            st = p.stat()
            if [st.st_size, st.st_mtime_ns] == d["dau"] \
                    and abs(probe(str(self.cfg["ffmpeg"]["ffprobe"]), p)["duration"] - tong) <= 1.0:
                return p
        except (KeyError, OSError, RuntimeError, ValueError):
            pass
        return None

    # ---------------- 5. ghép video ----------------
    def ghep(self) -> str:
        from ..ffmpeg_tools import encoder_args, probe, run_ffmpeg
        from ..logo_kenh import LoiLogo, bo_loc, dau_logo, rieng_cua_video
        info = self._info()
        ff = self.cfg["ffmpeg"]
        rieng = rieng_cua_video(self.thu_muc)
        logo = dau_logo(self.cfg, rieng)
        try:
            loc = bo_loc("ass=phu_de.ass", self.thu_muc, int(info["width"]), int(info["height"]), self.cfg, rieng)
        except LoiLogo as e:
            raise can_xem("ghep", str(e), "Vào Cài đặt tải lại ảnh logo (hoặc tắt logo), rồi bấm '▶ Chạy tiếp'.")
        ra_dir: Path = self.cfg["output_dir"]
        ra_dir.mkdir(parents=True, exist_ok=True)
        ten = ten_thanh_pham(self.video.name)
        dich = ra_dir / ten
        tam = self.thu_muc / "thanh_pham.dang_ghi.mp4"
        tam.unlink(missing_ok=True)
        am = self.thu_muc / "am_thanh_tron.pcm"
        if am.exists():
            vao_am = ["-f", "s16le", "-ar", "48000", "-ac", "2", "-i", str(am)]
        else:                                                # trộn bằng bản cũ (trước 10/12)
            vao_am = ["-i", str(self.thu_muc / "am_thanh_tron.wav")]
        args = ["-i", str(self.video), *vao_am, "-map", "0:v:0", "-map", "1:a:0", "-vf", loc,
                *encoder_args("libx264", int(ff.get("crf", 20)), str(ff.get("preset", "veryfast"))),
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", str(ff.get("audio_bitrate", "192k")),
                "-t", f"{float(info['duration']):.3f}", "-movflags", "+faststart", "-f", "mp4", str(tam)]
        chay = lambda a: run_ffmpeg(str(ff["ffmpeg"]), a, self.thu_muc, float(info["duration"]),     # noqa: E731
                                    lambda p: self._tien_do("ghep", p))
        hinh_cu = self._hinh_cu(float(info["duration"]))
        if logo != self._doc(self.thu_muc / "logo_da_ghep.json", {}).get("logo"):
            hinh_cu = None                                   # logo đã đổi từ lần ghép trước: phải vẽ lại hình
        ma = -1
        if hinh_cu:                                          # chỉ đổi tiếng: chép nguyên hình của bản cũ, rất nhanh
            ma, loi = chay(["-i", str(hinh_cu), *vao_am, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                            "-b:a", str(ff.get("audio_bitrate", "192k")), "-t", f"{float(info['duration']):.3f}",
                            "-movflags", "+faststart", "-f", "mp4", str(tam)])
        if ma != 0:
            ma, loi = chay(args)
        if ma != 0:
            tam.unlink(missing_ok=True)
            raise tam_thoi("ghep", f"FFmpeg ghép video lỗi: {loi.strip()[-300:]}")
        ra = probe(str(ff["ffprobe"]), tam)
        if abs(ra["duration"] - float(info["duration"])) > 1.0:
            raise tam_thoi("ghep", f"Video ghép ra dài {ra['duration']:.1f} giây, video gốc {info['duration']:.1f} giây.")
        goc = self.video.stem
        try:
            thu_lai(lambda: tam.replace(dich), 5, 2.0)
            for f, dich_phu in ((self.thu_muc / "phu_de.srt", ra_dir / f"{goc}.vi.srt"),
                                (self.thu_muc / "can_sua.xlsx", ra_dir / f"{goc}.can_sua.xlsx")):
                if f.exists():
                    thu_lai(lambda f=f, d=dich_phu: d.write_bytes(f.read_bytes()), 5, 2.0)
        except OSError as e:
            if la_loi_khoa(e):
                raise tam_thoi("ghep", f"File thành phẩm đang mở ở chương trình khác ({e}).",
                               "Đóng trình xem phim đang mở file đó; VietDub sẽ tự thử lại.")
            raise
        self._ghi("logo_da_ghep.json", {"logo": logo})
        self._ghi("ghep.json", {"thanh_pham": str(dich), "kich_thuoc": dich.stat().st_size})
        (self.thu_muc / F_HINH_CU).unlink(missing_ok=True)
        return f"{dich.name} ({doi_giay(ra['duration'])})"


def _trung_binh_truot(x: np.ndarray, k: int) -> np.ndarray:
    """= np.convolve(x, ones(k)/k, mode="same") nhưng nhanh ~15 lần (tổng dồn) — phim dài có hàng nghìn khối."""
    bp = np.concatenate([np.zeros(k - 1), x.astype(np.float64), np.zeros(k - 1)])
    cs = np.concatenate([[0.0], np.cumsum(bp)])
    full = (cs[k:] - cs[:-k]) / k
    s = (k - 1) // 2
    return full[s:s + x.size].astype(np.float32)


def luu_ban_dich(thu_muc: Path, cau: dict[str, dict], du: bool, canh_bao: list) -> None:
    ghi_nguyen_tu(thu_muc / "ban_dich.json", json.dumps({"du": du, "cau": cau, "canh_bao": canh_bao,
                                                         "luc": time.time()}, ensure_ascii=False, indent=1))


