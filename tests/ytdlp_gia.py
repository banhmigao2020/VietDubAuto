"""yt-dlp GIẢ để kiểm thử phần 2.8 — không ra mạng. Gọi: python ytdlp_gia.py <file_kich_ban.json> <tham số yt-dlp...>

File kịch bản (test sửa được giữa chừng, mỗi lần gọi đọc lại):
  {"nguon": {"<link hoặc ytsearch8:ten>": {"title": "...", "entries": [{"id", "title", "duration"}...]}
                                           | {"loi": "ERROR: ..."}},
   "tai":   {"<link video>": {"loi": "ERROR: ...", "so_lan_loi": 1, "noi_dung": "{}"}}}
Mỗi lần gọi ghi một dòng JSON (danh sách tham số) vào <file_kich_ban>.goi để test xem đã gọi gì.
"""
import json
import sys
from pathlib import Path

kb_p = Path(sys.argv[1])
ts = sys.argv[2:]
with open(str(kb_p) + ".goi", "a", encoding="utf-8") as f:
    f.write(json.dumps(ts, ensure_ascii=False) + "\n")
kb = json.loads(kb_p.read_text(encoding="utf-8"))
dich = ts[ts.index("--") + 1] if "--" in ts else ""

if "-J" in ts:
    x = (kb.get("nguon") or {}).get(dich)
    if x is None or x.get("loi"):
        sys.stderr.write((x or {}).get("loi") or f"ERROR: [generic] Unsupported URL: {dich}\n")
        sys.exit(1)
    sys.stdout.write(json.dumps({"_type": "playlist", "title": x.get("title", ""), "channel": x.get("title", ""),
                                 "entries": x.get("entries", [])}, ensure_ascii=False) + "\n")
    sys.exit(0)

x = (kb.get("tai") or {}).get(dich) or {}
dem_p = Path(str(kb_p) + ".dem")
dem = json.loads(dem_p.read_text(encoding="utf-8")) if dem_p.exists() else {}
if x.get("loi") and dem.get(dich, 0) < int(x.get("so_lan_loi", 99)):
    dem[dich] = dem.get(dich, 0) + 1
    dem_p.write_text(json.dumps(dem), encoding="utf-8")
    sys.stderr.write(x["loi"] + "\n")
    sys.exit(1)
mau = ts[ts.index("-o") + 1]
Path(mau.replace("%(ext)s", "mp4")).write_text(x.get("noi_dung", "{}"), encoding="utf-8")
sys.exit(0)
