"""Logo kênh của fen ở một góc video thành phẩm (fen duyệt 02/01/2027).

Khác với logo.py (tìm / cắt chữ logo của kênh Trung khỏi lời thoại): file này THÊM logo của fen vào hình.

- Ảnh logo: thư mục 'Logo kenh' cạnh config.yaml, tải lên từ trang Cài đặt (luôn lưu lại thành PNG có nền trong suốt).
- Cài đặt chung: nhánh 'logo' trong cai_dat.yaml; từng video có thể đổi góc / tắt riêng.
- Lúc ghép video: vẽ sẵn logo đúng cỡ + độ mờ ra logo_xuat.png trong thư mục tạm, FFmpeg chỉ việc đặt vào góc.
"""
from __future__ import annotations

import io
from pathlib import Path

MAC_DINH = {"bat": False, "goc": "tren_phai", "co": 0.12, "do_mo": 0.85}
GOC = {"tren_trai": "Trên bên trái", "tren_phai": "Trên bên phải",
       "duoi_trai": "Dưới bên trái", "duoi_phai": "Dưới bên phải"}
GIOI_HAN = {"co": (0.04, 0.30), "do_mo": (0.10, 1.0)}
LE = 0.03                # cách mép = tỉ lệ x cạnh ngắn của video
RONG_TOI_DA = 0.35       # logo nằm ngang rất dài: không rộng quá chừng này x chiều rộng video
CANH_TOI_DA = 2000       # ảnh tải lên lớn hơn thì thu nhỏ trước khi lưu
TEN_XUAT = "logo_xuat.png"


class LoiLogo(ValueError):
    """Thông báo viết sẵn cho fen đọc."""


def tep_logo(cfg: dict) -> Path:
    return Path(cfg["_config_path"]).parent / "Logo kenh" / "logo.png"


def kiem_tra(muc: dict) -> dict:
    """Lọc + kiểm tra các mục logo gửi từ giao diện. Mục lạ hoặc sai giá trị -> LoiLogo."""
    ra = {}
    for k, x in muc.items():
        if k == "bat":
            if not isinstance(x, bool):
                raise LoiLogo("Bật / tắt logo phải là đúng hoặc sai")
            ra[k] = x
        elif k == "goc":
            if x not in GOC:
                raise LoiLogo("Góc đặt logo không đúng")
            ra[k] = x
        elif k in GIOI_HAN:
            a, b = GIOI_HAN[k]
            try:
                so = float(x)
            except (TypeError, ValueError):
                raise LoiLogo("Cỡ và độ mờ của logo phải là số")
            if not a <= so <= b:
                raise LoiLogo(f"{'Cỡ logo' if k == 'co' else 'Độ đậm của logo'} phải từ {a:.0%} tới {b:.0%}")
            ra[k] = so
        else:
            raise LoiLogo(f"Không có mục logo '{k}'")
    return ra


def cau_hinh(cfg: dict, rieng: dict | None = None) -> dict:
    """Cài đặt chung, rồi phần chỉnh riêng của video (nếu có) đè lên."""
    return {**MAC_DINH, **(cfg.get("logo") or {}), **(rieng or {})}


def rieng_cua_video(thu_muc: Path) -> dict:
    """Phần chỉnh riêng của một video (khóa 'logo' trong tuy_chon.json) để đè lên cài đặt chung; {} = theo chung."""
    from .core.nhac_nen import doc_tuy_chon
    r = doc_tuy_chon(thu_muc).get("logo") or {}
    if r.get("kieu") == "tat":
        return {"bat": False}
    if r.get("kieu") == "rieng":
        return {"bat": True, **{k: r[k] for k in ("goc", "co", "do_mo") if k in r}}
    return {}


def dau_logo(cfg: dict, rieng: dict | None = None) -> list | None:
    """Dấu nhận biết logo sẽ vẽ (góc, cỡ, độ đậm, ảnh nào); None = không có logo."""
    ch = cau_hinh(cfg, rieng)
    if not ch["bat"]:
        return None
    try:
        st = tep_logo(cfg).stat()
        anh = [st.st_size, st.st_mtime_ns]
    except OSError:
        anh = []
    return [ch["goc"], ch["co"], ch["do_mo"], *anh]


def luu_anh(cfg: dict, du_lieu: bytes) -> Path:
    """Nhận ảnh fen tải lên (PNG, JPG, WEBP), lưu thành PNG. Ảnh hỏng -> LoiLogo, giữ nguyên logo cũ."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(du_lieu), formats=("PNG", "JPEG", "WEBP"))
        im = ImageOps.exif_transpose(im).convert("RGBA")
    except Exception:
        raise LoiLogo("Không đọc được ảnh này. Hãy dùng file PNG, JPG hoặc WEBP.")
    vien = im.getchannel("A").getbbox()              # cắt phần trong suốt thừa quanh logo để nằm sát góc đúng cỡ
    if vien is None:
        raise LoiLogo("Ảnh này trong suốt hoàn toàn, không thấy logo nào.")
    im = im.crop(vien)
    im.thumbnail((CANH_TOI_DA, CANH_TOI_DA))
    p = tep_logo(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    tam = p.with_name("logo.dang_ghi.png")
    im.save(tam)
    tam.replace(p)
    return p


def ve_logo(tep: Path, rong: int, cao: int, ch: dict):
    """Logo (RGBA) đã đúng cỡ và độ mờ cho khung hình rong x cao. Cỡ tính theo cạnh ngắn: video dọc không bị to quá."""
    from PIL import Image
    with Image.open(tep) as f:
        im = f.convert("RGBA")
    ti_le = min(ch["co"] * min(rong, cao) / im.height, RONG_TOI_DA * rong / im.width)
    im = im.resize((max(1, round(im.width * ti_le)), max(1, round(im.height * ti_le))), Image.LANCZOS)
    im.putalpha(im.getchannel("A").point(lambda a: round(a * ch["do_mo"])))
    return im


def _le(rong: int, cao: int) -> int:
    return round(LE * min(rong, cao))


def vi_tri(goc: str, rong: int, cao: int, w: int, h: int) -> tuple[int, int]:
    le = _le(rong, cao)
    return (le if goc.endswith("trai") else rong - w - le, le if goc.startswith("tren") else cao - h - le)


def bo_loc(nen: str, thu_muc: Path, rong: int, cao: int, cfg: dict, rieng: dict | None = None) -> str:
    """Bộ lọc hình (-vf) cho bước ghép: `nen` (vẽ phụ đề), thêm logo nếu đang bật.
    Bật mà mất file ảnh -> LoiLogo: báo cho fen, không lặng lẽ xuất video thiếu logo."""
    ch = cau_hinh(cfg, rieng)
    if not ch["bat"]:
        return nen
    tep = tep_logo(cfg)
    if not tep.exists():
        raise LoiLogo("Đang bật logo kênh nhưng không thấy ảnh logo")
    try:
        ve_logo(tep, rong, cao, ch).save(thu_muc / TEN_XUAT)
    except OSError as e:
        raise LoiLogo(f"Không đọc được ảnh logo kênh ({e})")
    le = _le(rong, cao)
    x = str(le) if ch["goc"].endswith("trai") else f"W-w-{le}"
    y = str(le) if ch["goc"].startswith("tren") else f"H-h-{le}"
    # Phim ghép nhiều tập có thể đổi cỡ hình giữa chừng (vd 720p -> 1080p):
    # - scale đưa mọi đoạn về cỡ đầu phim (cỡ của file ra) để logo không bị nhỏ đi; xét chiều ngang / dọc vì phim quay
    #   dọc bằng điện thoại ghi cỡ chưa xoay. Cỡ không đổi thì scale không làm gì.
    # - movie= (không dùng -i thứ ba): FFmpeg dựng lại bộ lọc ở chỗ đổi cỡ thì tự nạp lại logo.
    dai, ngan = max(rong, cao), min(rong, cao)
    co = f"scale=w='if(gte(iw,ih),{dai},{ngan})':h='if(gte(iw,ih),{ngan},{dai})'"
    return f"{nen},{co}[hinh];movie={TEN_XUAT}[logo];[hinh][logo]overlay={x}:{y}"


def xem_thu(khung: bytes | None, tep: Path, ch: dict) -> bytes:
    """Ảnh JPG: một khung hình (hoặc nền xám nếu chưa có video nào) đã gắn logo."""
    from PIL import Image
    nen = Image.open(io.BytesIO(khung)).convert("RGB") if khung else Image.new("RGB", (1280, 720), (88, 96, 108))
    lg = ve_logo(tep, *nen.size, ch)
    nen.paste(lg, vi_tri(ch["goc"], *nen.size, *lg.size), lg)
    nen.thumbnail((960, 960))
    buf = io.BytesIO()
    nen.save(buf, "JPEG", quality=88)
    return buf.getvalue()
