from __future__ import annotations
import argparse
import logging
import sys
from pathlib import Path

from .config import load_config
from .pipeline import Waiting, process
from .state import JobState
from .util import job_id_for
from .watcher import AlreadyWatching, Watcher


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="vietdub", description="VietDubAuto - giai đoạn 1 (khung tự động)")
    ap.add_argument("--config", default=str(Path(__file__).resolve().parent.parent / "config.yaml"))
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    w = sub.add_parser("watch", help="theo dõi thư mục Video gốc (mặc định)")
    w.add_argument("--retry-failed", action="store_true", help="chạy lại các job từng lỗi")
    o = sub.add_parser("once", help="xử lý đúng một video rồi thoát")
    o.add_argument("video")
    pv = sub.add_parser("preview", help="vẽ thử phụ đề lên 1 khung hình để chỉnh hộp che")
    pv.add_argument("video")
    pv.add_argument("--at", type=float, default=None, help="giây cần xem (mặc định: câu Việt dài nhất)")
    pv.add_argument("--grid", action="store_true", help="vẽ thước tỉ lệ để đọc tọa độ chữ Trung")
    pv.add_argument("--script", default=None, help="đường dẫn Excel/JSON nếu không đặt cạnh video")
    wb = sub.add_parser("web", help="mở giao diện web điều khiển (Dashboard, nhật ký, cài đặt, dọn dẹp)")
    wb.add_argument("--port", type=int, default=5000)
    wb.add_argument("--no-browser", action="store_true", help="không tự mở trình duyệt")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    cfg = load_config(args.config)

    if args.cmd == "preview":
        from .preview import preview
        out = preview(Path(args.video).resolve(), cfg, at=args.at, grid=args.grid,
                      script=Path(args.script).resolve() if args.script else None)
        print(f"Đã vẽ thử: {out}")
        return 0
    if args.cmd == "once":
        video = Path(args.video).resolve()
        try:
            out = process(video, cfg)
        except Waiting as e:
            print(f"Chưa chạy được: {e}", file=sys.stderr)
            return 2
        except Exception as e:
            # Giao diện web chạy mỗi video qua tiến trình con (để bấm Tạm dừng/Thử lại giết
            # được ngay) — ghi trạng thái lỗi NGAY TẠI ĐÂY (bên tiến trình con) để giữ đúng
            # nội dung lỗi gốc; tiến trình cha (watcher.py) chỉ cần đọc lại state.json.
            logging.getLogger("vietdub").exception("LỖI khi xử lý %s", video.name)
            state = JobState(cfg["work_dir"] / job_id_for(video))
            state.set_status("failed", error=str(e))
            err_file = cfg["input_dir"] / "_da_xu_ly" / f"{video.stem}.loi.txt"
            err_file.write_text(f"{video.name}\n{e}\n", encoding="utf-8")
            return 1
        print(f"Xong: {out}")
        return 0
    if args.cmd == "web":
        from .webui import run as run_web
        run_web(args.config, port=args.port, open_browser=not args.no_browser)
        return 0
    try:
        Watcher(cfg, retry_failed=getattr(args, "retry_failed", False)).loop()
    except KeyboardInterrupt:
        print("\nĐã dừng.")
    except AlreadyWatching as e:
        print(f"Không theo dõi được: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
