"""R01–R03 (12/12) — HongVu_31-43: phim ghép nhiều tập, đổi cỡ hình giữa chừng (đầu file ghi 1280x720, từ phút 28
là 1920x1080). Cắt vùng phụ đề theo điểm ảnh cố định -> 22 phút không đọc được phụ đề, phải lấy lời từ phần nghe
tiếng (câu dài 20–50 giây) -> phụ đề Việt dồn thành một cục 5 dòng."""
from __future__ import annotations

import shutil
import subprocess

import pytest

can_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="cần ffmpeg")


def _phan(p, w, h):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"color=c=gray:s={w}x{h}:d=3,drawbox=x={w * 5 // 16}:y={h * 5 // 6}:w={w * 3 // 8}:h={h // 14}"
                    f":color=white:t=fill", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-f", "mpegts", str(p)],
                   check=True)


@can_ffmpeg
def test_R01_doi_co_hinh_giua_chung_van_cat_dung_vung_phu_de(tmp_path):
    from vietdub import ocr as O
    from vietdub.ffmpeg_tools import probe
    a, b, ab = tmp_path / "a.ts", tmp_path / "b.ts", tmp_path / "ab.mp4"
    _phan(a, 1280, 720)                                  # tập đầu 720p
    _phan(b, 1920, 1080)                                 # tập sau 1080p, cùng một file
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"concat:{a}|{b}", "-c", "copy", str(ab)], check=True)
    info = probe("ffprobe", ab)
    W, H = info["width"], info["height"]
    assert (W, H) == (1280, 720), "đầu file ghi cỡ của tập đầu"
    cx, cy, cw, ch = int(0.05 * W) // 2 * 2, int(0.70 * H) // 2 * 2, int(0.9 * W) // 2 * 2, int(0.3 * H) // 2 * 2

    def co_chu_sang(**kw):
        return [int((f[:, :, 0] > 240).sum() > 1000) for _, f in O._read_frames("ffmpeg", ab, 4, cx, cy, cw, ch, **kw)]
    cu = co_chu_sang()
    assert cu[:12] == [1] * 12 and sum(cu[12:]) == 0, "cách cũ: sau chỗ đổi cỡ cắt nhầm giữa màn hình"
    moi = co_chu_sang(W=W, H=H)
    assert len(moi) == 24 and all(moi), moi
    tu_giua = [int((f[:, :, 0] > 240).sum() > 1000)
               for _, f in O._read_frames("ffmpeg", ab, 4, cx, cy, cw, ch, bat_dau=4.0, W=W, H=H)]
    assert tu_giua and all(tu_giua), "quét từ giữa (đoạn 60 giây sau chỗ đổi cỡ) cũng đúng"


def test_R02_chia_cau_nghe_dai():
    from vietdub.asr import AsrSeg
    from vietdub.core.bang_cau import chia_cau_nghe
    dai = AsrSeg(2155.78, 2180.28, "你还敢要昨夜又挖狗洞带弟弟偷跑出去万一被人拐了怎么办本王在外得罪多少人你们不知道吗"
                                   "真被人带走了功课都不用写了是吧我想着出去一会儿便回来所以不走大门走狗洞")
    manh = chia_cau_nghe(dai)
    assert len(manh) >= 4 and all(m.end - m.start <= 5.01 and len(m.text) <= 20 for m in manh)
    assert "".join(m.text for m in manh) == dai.text and manh[0].start == dai.start and manh[-1].end == dai.end
    assert all(abs(x.end - y.start) < 1e-9 for x, y in zip(manh, manh[1:]))
    co_dau = chia_cau_nghe(AsrSeg(0, 8, "你好，我是谁？今天天气不错，我们出去走走吧。"))
    assert len(co_dau) == 2 and co_dau[0].text.endswith(("？", "不错"))     # cắt ở dấu câu gần điểm chia
    ngan = AsrSeg(0, 3, "你好吗")
    assert chia_cau_nghe(ngan) == [ngan]


def test_R03_gop_cau_khong_con_cau_nghe_dai():
    from vietdub.asr import AsrSeg
    from vietdub.config import DEFAULTS
    from vietdub.core.bang_cau import gop_cau
    from vietdub.ocr import OcrSeg
    ocr = [OcrSeg(0.0, 1.5, "八叔，帮我一回", (0.37, 0.83, 0.26, 0.075))]
    asr = [AsrSeg(0.0, 1.5, "八叔帮我一回"),
           AsrSeg(30.0, 55.0, "钱送父皇那儿了我悄悄过来谢谢给妙姐送一大钢兵去老爷妙锦说殿下会治病您去求一点吧"
                              "孩子都知道去殿下府里享福咱们怎么还在这受罪")]
    tk: dict = {}
    lines = gop_cau(ocr, asr, DEFAULTS, tk)
    nghe = [ln for ln in lines if ln.src == "asr"]
    assert len(nghe) >= 5 and all(ln.end - ln.start <= 5.01 for ln in nghe) and tk["chia_cau_nghe_dai"] == 1
    assert [ln.id for ln in lines] == [str(i) for i in range(1, len(lines) + 1)]
