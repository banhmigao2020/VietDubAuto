from __future__ import annotations

import collections
import json
import logging
import os
import re
import shutil
import threading
import time
import webbrowser
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory

from .config import load_config
from .state import JobState
from .watcher import Watcher

log = logging.getLogger("vietdub.webui")

# ---------------------------------------------------------------------------
# Bộ nhớ log trong RAM để hiển thị lên web (không cần đọc file log trên đĩa)
# ---------------------------------------------------------------------------
_LOG_BUFFER: collections.deque[tuple[int, str]] = collections.deque(maxlen=2000)
_LOG_SEQ = {"n": 0}
_LOG_LOCK = threading.Lock()


class _RingBufferHandler(logging.Handler):
    def emit(self, record):
        try:
            line = self.format(record)
        except Exception:
            return
        with _LOG_LOCK:
            _LOG_SEQ["n"] += 1
            _LOG_BUFFER.append((_LOG_SEQ["n"], line))


def _install_log_capture():
    # Chỉ bắt log của chính VietDubAuto (mọi module dùng logging.getLogger("vietdub.xxx")),
    # KHÔNG gắn vào root logger — tránh việc log truy cập HTTP của Flask/werkzeug (mỗi lần
    # trình duyệt tự làm mới Bảng điều khiển/Nhật ký) làm ngập khung Nhật ký trên web.
    vd_logger = logging.getLogger("vietdub")
    if any(isinstance(h, _RingBufferHandler) for h in vd_logger.handlers):
        return
    handler = _RingBufferHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S"))
    vd_logger.addHandler(handler)
    vd_logger.setLevel(logging.INFO)
    # Hạ bớt log truy cập HTTP mặc định của werkzeug xuống WARNING để cửa sổ CMD cũng đỡ rối
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Điều khiển vòng theo dõi thư mục (bật/tắt được từ web, chạy trong luồng nền)
# ---------------------------------------------------------------------------
class WatcherControl:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._thread: threading.Thread | None = None
        self._stop_event: threading.Event | None = None
        self._lock = threading.Lock()
        self.started_at: float | None = None
        self.last_error: str | None = None
        self.watcher: "Watcher | None" = None   # instance đang chạy (nếu có), để gọi clear_retry_cooldown

    @property
    def running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self, retry_failed: bool = False) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            stop_event = threading.Event()
            self._stop_event = stop_event

            def _run():
                w = Watcher(self.cfg, retry_failed=retry_failed)
                self.watcher = w
                try:
                    w.loop(stop_event=stop_event)
                except Exception as e:
                    self.last_error = str(e)
                    log.exception("Luồng theo dõi bị dừng vì lỗi")
                finally:
                    self.watcher = None

            self._thread = threading.Thread(target=_run, name="vietdub-watcher", daemon=True)
            self.started_at = time.time()
            self.last_error = None
            self._thread.start()
            return True

    def stop(self) -> bool:
        with self._lock:
            if self._stop_event is None or self._thread is None or not self._thread.is_alive():
                return False
            self._stop_event.set()
            return True

    def clear_retry_cooldown(self, video_path: Path) -> None:
        w = self.watcher
        if w is not None:
            w.clear_retry_cooldown(video_path)

    def cancel_current(self, video_path: Path, reason: str) -> bool:
        """Giết tiến trình đang xử lý video_path (nếu đúng nó đang chạy). Trả về False nếu
        watcher không chạy hoặc job đó hiện không phải job đang xử lý."""
        w = self.watcher
        if w is None:
            return False
        return w.cancel_current(video_path, reason)


# ---------------------------------------------------------------------------
# Trạng thái / tiến trình từng job (đọc từ _work/<job_id>/state.json)
# ---------------------------------------------------------------------------
STAGE_ORDER = ["probe", "script", "merge", "translate", "tts", "dub", "subs", "mux", "qc"]
STAGE_LABEL = {
    "probe": "Kiểm tra video", "script": "Đọc kịch bản", "merge": "Nhận lời thoại (OCR/ASR)",
    "translate": "Dịch", "tts": "Lồng tiếng", "dub": "Trộn âm thanh", "subs": "Làm phụ đề",
    "mux": "Ghép video", "qc": "Kiểm tra chất lượng",
}
STATUS_LABEL = {
    "new": "Mới", "running": "Đang xử lý", "waiting": "Đang chờ",
    "failed": "Lỗi", "done": "Xong", "paused": "Đã tạm dừng",
}


def _job_progress(data: dict) -> tuple[int, str | None]:
    # Không được "break" ngay khi gặp bước chưa có trong stages: bước "Đọc kịch bản" chỉ tồn
    # tại khi dùng bảng lời có sẵn, còn khi tự nhận lời thoại (OCR/ASR) thì bước đó không được
    # ghi nhận — nếu dừng tính ở đó, % sẽ bị đứng yên dù các bước sau đã chạy xong.
    if data.get("status") == "done":
        return 100, None
    stages = data.get("stages", {}) or {}
    total = len(STAGE_ORDER)
    done = sum(1 for name in STAGE_ORDER if (stages.get(name) or {}).get("status") == "done")
    current = None
    frac = 0.0
    for name in STAGE_ORDER:
        info = stages.get(name)
        if info and info.get("status") == "running":
            current = STAGE_LABEL.get(name, name)
            frac = (info.get("percent", 0) or 0) / 100
            break
    percent = round((done + frac) / total * 100)
    return min(percent, 99), current


def _display_name(job_id: str, data: dict) -> str:
    name = (data.get("stages", {}) or {}).get("probe", {}).get("name")
    if name:
        return name
    base = re.sub(r"_[0-9a-f]{8}$", "", job_id)
    return base.replace("_", " ")


def _last_update(data: dict) -> float:
    times = [s.get("time", 0) for s in (data.get("stages", {}) or {}).values()]
    times.append(data.get("created", 0) or 0)
    return max(times) if times else 0


def _output_video_name(data: dict) -> str | None:
    """Tên file video thành phẩm (nếu biết được tên gốc) — xem _display_name/pipeline.py:
    final_name = f"{video.stem}_VI.mp4"."""
    name = (data.get("stages", {}) or {}).get("probe", {}).get("name")
    if not name:
        return None
    return f"{Path(name).stem}_VI.mp4"


def list_jobs(cfg: dict) -> list[dict]:
    work_dir = cfg["work_dir"]
    jobs = []
    if not work_dir.exists():
        return jobs
    for d in sorted(work_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        sp = d / "state.json"
        if not d.is_dir() or not sp.exists():
            continue
        try:
            data = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        percent, current = _job_progress(data)
        status = data.get("status", "new")
        output_url = None
        if status == "done":
            out_name = _output_video_name(data)
            if out_name and (cfg["output_dir"] / out_name).exists():
                from urllib.parse import quote
                output_url = f"/video/{quote(out_name)}"
        jobs.append({
            "id": d.name,
            "name": _display_name(d.name, data),
            "status": status,
            "status_label": STATUS_LABEL.get(status, status),
            "percent": percent,
            "current_stage": current,
            "error": data.get("error"),
            "updated_ms": int(_last_update(data) * 1000),
            "output_url": output_url,
        })
    return jobs


# ---------------------------------------------------------------------------
# Dọn dẹp dữ liệu tạm (_work/<job_id>) — chỉ cho job đã "done"
# ---------------------------------------------------------------------------
def _dir_size(path: Path) -> int:
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += (Path(root) / f).stat().st_size
            except OSError:
                pass
    return total


def _fmt_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def list_cleanable(cfg: dict) -> list[dict]:
    work_dir = cfg["work_dir"]
    out = []
    if not work_dir.exists():
        return out
    for d in sorted(work_dir.iterdir()):
        sp = d / "state.json"
        if not d.is_dir() or not sp.exists():
            continue
        try:
            data = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("status") != "done":
            continue
        size = _dir_size(d)
        out.append({"id": d.name, "name": _display_name(d.name, data), "size": size,
                    "size_label": _fmt_size(size)})
    return out


def _safe_job_dir(cfg: dict, job_id: str, allowed_statuses: tuple[str, ...]) -> Path:
    """3 lớp an toàn trước khi xóa: id không chứa đường dẫn lạ, nằm thẳng trong _work/,
    có state.json và status phải nằm trong `allowed_statuses`. Không bao giờ đụng tới
    Video gốc / Video thành phẩm / _da_xu_ly vì những thư mục đó không nằm trong _work/."""
    work_dir = cfg["work_dir"].resolve()
    if not job_id or "/" in job_id or "\\" in job_id or job_id in (".", ".."):
        raise ValueError("Mã công việc không hợp lệ")
    target = (work_dir / job_id).resolve()
    if target.parent != work_dir:
        raise ValueError("Đường dẫn không hợp lệ")
    sp = target / "state.json"
    if not sp.exists():
        raise ValueError("Không tìm thấy công việc này trong _work/")
    data = json.loads(sp.read_text(encoding="utf-8"))
    if data.get("status") not in allowed_statuses:
        raise ValueError(f"Trạng thái hiện tại ({data.get('status')}) không cho phép thao tác này")
    return target


def delete_job_workdir(cfg: dict, job_id: str) -> None:
    target = _safe_job_dir(cfg, job_id, ("done",))
    shutil.rmtree(target)


def retry_failed_job(cfg: dict, job_id: str) -> Path | None:
    """Xóa sạch dữ liệu tạm của 1 job đang 'failed' hoặc 'running' để lần quét tới coi như
    video mới toanh, xử lý lại từ đầu. Khi job đang 'running', bên gọi (route Flask) PHẢI tự
    giết tiến trình con trước (watcher_ctl.cancel_current) rồi mới gọi hàm này — tránh xóa
    thư mục trong lúc tiến trình con vẫn còn đang mở/ghi file vào đó.
    Trả về đường dẫn video gốc (nếu biết được tên) để bên gọi xóa khoảng nghỉ (cooldown) đang
    chờ trong bộ nhớ của Watcher, giúp nút "Thử lại" có hiệu lực ngay, không phải chờ hết cooldown."""
    target = _safe_job_dir(cfg, job_id, ("failed", "running"))
    data = json.loads((target / "state.json").read_text(encoding="utf-8"))
    name = (data.get("stages", {}) or {}).get("probe", {}).get("name")
    shutil.rmtree(target)
    return (cfg["input_dir"] / name) if name else None


def video_path_of_running_job(cfg: dict, job_id: str) -> Path:
    """Chỉ đọc (không xóa gì) — trả về đường dẫn video gốc của job đang 'running', để route
    Flask gọi watcher_ctl.cancel_current() giết đúng tiến trình con tương ứng."""
    target = _safe_job_dir(cfg, job_id, ("running",))
    data = json.loads((target / "state.json").read_text(encoding="utf-8"))
    name = (data.get("stages", {}) or {}).get("probe", {}).get("name")
    if not name:
        raise ValueError("Không rõ tên video gốc của job này (chưa qua bước kiểm tra video)")
    return cfg["input_dir"] / name


def resume_paused_job(cfg: dict, job_id: str) -> Path | None:
    """Cho job đang 'paused' được quét lại — KHÔNG xóa gì, giữ nguyên các bước đã xử lý xong
    (lồng tiếng, dịch...) để chạy tiếp từ bước dang dở gần nhất, không làm lại từ đầu."""
    target = _safe_job_dir(cfg, job_id, ("paused",))
    data = json.loads((target / "state.json").read_text(encoding="utf-8"))
    name = (data.get("stages", {}) or {}).get("probe", {}).get("name")
    JobState(target).set_status("new")
    return (cfg["input_dir"] / name) if name else None


# ---------------------------------------------------------------------------
# Cài đặt nhanh — sửa thẳng config.yaml, chỉ thay giá trị, giữ nguyên chú thích
# ---------------------------------------------------------------------------
def get_settings(cfg: dict) -> dict:
    return {
        "groq_api_key": cfg["translate"].get("groq_api_key", ""),
        "provider": cfg["translate"].get("provider", "groq"),
        "voice_wav": cfg["tts"].get("voice_wav", ""),
    }


def _patch_yaml_value(text: str, key: str, value: str) -> str:
    pattern = re.compile(r'(?m)^([ \t]*' + re.escape(key) + r':[ \t]*)"[^"]*"([ \t]*(?:#.*)?)$')

    escaped = value.replace("\\", "\\\\").replace('"', '\\"')

    def repl(m):
        return f'{m.group(1)}"{escaped}"{m.group(2)}'

    new_text, n = pattern.subn(repl, text, count=1)
    if n == 0:
        raise ValueError(f"Không tìm thấy dòng cấu hình '{key}' trong config.yaml")
    return new_text


def update_settings(config_path: Path, values: dict) -> None:
    text = config_path.read_text(encoding="utf-8")
    if "groq_api_key" in values:
        text = _patch_yaml_value(text, "groq_api_key", str(values["groq_api_key"]))
    if "provider" in values and values["provider"] in ("groq", "ollama"):
        text = _patch_yaml_value(text, "provider", values["provider"])
    if "voice_wav" in values:
        text = _patch_yaml_value(text, "voice_wav", str(values["voice_wav"]))
    config_path.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------------------
# Flask app
# ---------------------------------------------------------------------------
def create_app(config_path: str | Path) -> Flask:
    config_path = Path(config_path).resolve()
    cfg = load_config(config_path)
    _install_log_capture()

    app = Flask(__name__)
    watcher_ctl = WatcherControl(cfg)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/status")
    def api_status():
        return jsonify({
            "running": watcher_ctl.running,
            "started_at": watcher_ctl.started_at,
            "last_error": watcher_ctl.last_error,
            "input_dir": str(cfg["input_dir"]),
            "output_dir": str(cfg["output_dir"]),
        })

    @app.post("/api/watcher/start")
    def api_start():
        body = request.get_json(force=True, silent=True) or {}
        ok = watcher_ctl.start(retry_failed=bool(body.get("retry_failed")))
        return jsonify({"ok": ok})

    @app.post("/api/watcher/stop")
    def api_stop():
        ok = watcher_ctl.stop()
        return jsonify({"ok": ok})

    @app.get("/api/jobs")
    def api_jobs():
        return jsonify(list_jobs(cfg))

    @app.post("/api/jobs/retry")
    def api_jobs_retry():
        body = request.get_json(force=True, silent=True) or {}
        job_id = body.get("id", "")
        try:
            # Nếu job đang chạy dở, phải giết tiến trình con TRƯỚC khi xóa thư mục tạm của nó,
            # kẻo xóa ngay trong lúc tiến trình con còn đang mở/ghi file (lại ra kiểu lỗi file-khóa).
            target = _safe_job_dir(cfg, job_id, ("failed", "running"))
            data = json.loads((target / "state.json").read_text(encoding="utf-8"))
            if data.get("status") == "running":
                name = (data.get("stages", {}) or {}).get("probe", {}).get("name")
                if name:
                    watcher_ctl.cancel_current(cfg["input_dir"] / name, "retry")
            video_path = retry_failed_job(cfg, job_id)
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        if video_path is not None:
            watcher_ctl.clear_retry_cooldown(video_path)
        return jsonify({"ok": True})

    @app.post("/api/jobs/pause")
    def api_jobs_pause():
        body = request.get_json(force=True, silent=True) or {}
        job_id = body.get("id", "")
        try:
            video_path = video_path_of_running_job(cfg, job_id)
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        ok = watcher_ctl.cancel_current(video_path, "pause")
        if not ok:
            return jsonify({"ok": False, "error": "Job này hiện không phải đang xử lý (có thể đã xong/lỗi rồi)"}), 400
        return jsonify({"ok": True})

    @app.post("/api/jobs/resume")
    def api_jobs_resume():
        body = request.get_json(force=True, silent=True) or {}
        try:
            video_path = resume_paused_job(cfg, body.get("id", ""))
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        if video_path is not None:
            watcher_ctl.clear_retry_cooldown(video_path)
        return jsonify({"ok": True})

    @app.get("/video/<path:filename>")
    def video_file(filename):
        # Chỉ phục vụ file nằm thẳng trong Video thành phẩm (không ra ngoài thư mục này được).
        out_dir = cfg["output_dir"].resolve()
        target = (out_dir / filename).resolve()
        if target.parent != out_dir or not target.exists():
            abort(404)
        return send_from_directory(str(out_dir), filename, conditional=True)

    @app.get("/api/logs")
    def api_logs():
        since = request.args.get("since", type=int, default=0)
        with _LOG_LOCK:
            items = [l for n, l in _LOG_BUFFER if n > since]
            latest = _LOG_SEQ["n"]
        return jsonify({"lines": items, "last": latest})

    @app.get("/api/settings")
    def api_settings_get():
        return jsonify(get_settings(cfg))

    @app.post("/api/settings")
    def api_settings_post():
        body = request.get_json(force=True, silent=True) or {}
        try:
            update_settings(config_path, body)
        except ValueError as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        cfg.update(load_config(config_path))
        return jsonify({"ok": True})

    @app.get("/api/cleanup/list")
    def api_cleanup_list():
        return jsonify(list_cleanable(cfg))

    @app.post("/api/cleanup/delete")
    def api_cleanup_delete():
        body = request.get_json(force=True, silent=True) or {}
        try:
            delete_job_workdir(cfg, body.get("id", ""))
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        return jsonify({"ok": True})

    @app.post("/api/cleanup/delete_all")
    def api_cleanup_delete_all():
        deleted, errors = 0, []
        for item in list_cleanable(cfg):
            try:
                delete_job_workdir(cfg, item["id"])
                deleted += 1
            except Exception as e:
                errors.append(f"{item['name']}: {e}")
        return jsonify({"ok": not errors, "deleted": deleted, "errors": errors})

    return app


def run(config_path: str | Path, host: str = "127.0.0.1", port: int = 5000,
        open_browser: bool = True):
    app = create_app(config_path)
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://{host}:{port}/")).start()
    app.run(host=host, port=port, debug=False, use_reloader=False)
