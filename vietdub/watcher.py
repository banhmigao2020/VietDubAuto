from __future__ import annotations
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from .pipeline import script_sig
from .state import JobState
from .util import job_id_for

if os.name != "nt":
    import signal

log = logging.getLogger("vietdub.watcher")

_STALE_LOCK_SECONDS = 6 * 3600   # khóa cũ hơn giờ này (vd máy tắt đột ngột) thì coi là treo, tự dọn


class AlreadyWatching(Exception):
    """Đã có 1 tiến trình khác (CMD hoặc giao diện web) đang theo dõi cùng thư mục này."""


def _lock_path(cfg: dict) -> Path:
    return cfg["work_dir"] / ".dang_theo_doi.lock"


def _lock_owner_alive(pid: int) -> bool:
    """Tiến trình đã tạo khóa (ghi PID vào file lúc tạo) có còn đang chạy không — để nhận ra
    khóa rác (đóng cửa sổ CMD/web bằng nút X thay vì bấm Dừng/Ctrl+C -> không kịp dọn khóa)
    ngay lập tức, thay vì phải đợi đủ _STALE_LOCK_SECONDS mới dọn."""
    if pid <= 0:
        return True   # không đọc được PID hợp lệ -> an toàn là trên hết, coi như còn sống
    if os.name == "nt":
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"],
                                  capture_output=True, text=True, timeout=5)
            return str(pid) in out.stdout
        except Exception:
            return True   # không kiểm tra được thì coi như còn sống, khỏi dọn nhầm khóa thật
    else:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except Exception:
            return True


def acquire_watch_lock(cfg: dict) -> Path:
    """Tạo khóa dùng chung giữa CMD (`watch`) và giao diện web, tránh 2 bên cùng xử lý
    trùng 1 video (từng gây lỗi kiểu WinError 32 'file đang được tiến trình khác dùng').
    Ném AlreadyWatching nếu đã có bên khác giữ khóa (và khóa đó còn "sống")."""
    path = _lock_path(cfg)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode("ascii"))
        os.close(fd)
        return path
    except FileExistsError:
        try:
            owner_pid = int(path.read_text(encoding="ascii").strip())
        except Exception:
            owner_pid = -1
        if not _lock_owner_alive(owner_pid):
            log.warning("Khóa theo dõi thuộc tiến trình #%d không còn chạy nữa (chắc do đóng cửa sổ "
                        "CMD/giao diện web bằng nút X thay vì bấm Dừng) — tự dọn và theo dõi tiếp.", owner_pid)
            path.unlink(missing_ok=True)
            return acquire_watch_lock(cfg)
        try:
            age = time.time() - path.stat().st_mtime
        except OSError:
            age = _STALE_LOCK_SECONDS + 1
        if age > _STALE_LOCK_SECONDS:
            log.warning("Khóa theo dõi cũ (%d giờ) có vẻ bị treo, tự dọn và theo dõi tiếp.", int(age // 3600))
            path.unlink(missing_ok=True)
            return acquire_watch_lock(cfg)
        raise AlreadyWatching(
            "Đang có 1 tiến trình khác theo dõi thư mục này rồi (cửa sổ CMD khác hoặc giao diện web) "
            "— đóng/dừng bên đó trước, tránh xử lý trùng 1 video gây lỗi file.")


def release_watch_lock(cfg: dict):
    _lock_path(cfg).unlink(missing_ok=True)


def list_candidates(cfg: dict) -> list[Path]:
    exts = {e.lower() for e in cfg["watch"]["extensions"]}
    vids = [p for p in cfg["input_dir"].iterdir()
            if p.is_file() and p.suffix.lower() in exts and not p.name.startswith(("~", "."))]
    return sorted(vids, key=lambda p: p.stat().st_mtime)


class Watcher:
    """Quét thư mục "Video gốc" theo chu kỳ (không phụ thuộc thư viện ngoài, chạy ổn trên Windows).
    Mỗi lần chỉ xử lý MỘT video vì máy 16 GB RAM."""

    def __init__(self, cfg: dict, retry_failed: bool = False):
        self.cfg = cfg
        self.retry_failed = retry_failed
        self._sizes: dict[Path, tuple[int, int]] = {}   # path -> (size, số lần liên tiếp không đổi)
        self._warned: set[tuple[Path, str]] = set()
        self._retry_at: dict[Path, float] = {}
        # Mỗi video được xử lý trong 1 TIẾN TRÌNH CON riêng (python -m vietdub.main once ...)
        # thay vì gọi process() thẳng trong luồng này — để giao diện web có thể "giết" nó bất cứ
        # lúc nào (nút Tạm dừng / Thử lại / Xóa khi đang chạy dở) mà không cần chen ngang giữa
        # một hàm Python đang thực thi (không an toàn, dễ lặp lại kiểu lỗi WinError 32 cũ).
        self._proc: subprocess.Popen | None = None
        self._current_video: Path | None = None
        self._cancel_reason: str | None = None
        self._proc_lock = threading.Lock()

    def _is_stable(self, p: Path) -> bool:
        size = p.stat().st_size
        last, n = self._sizes.get(p, (-1, 0))
        n = n + 1 if size == last else 0
        self._sizes[p] = (size, n)
        return n >= self.cfg["watch"]["stable_checks"]

    def _should_run(self, p: Path) -> bool:
        if time.time() < self._retry_at.get(p, 0):
            return False
        state = JobState(self.cfg["work_dir"] / job_id_for(p))
        if state.status == "done":
            # video quay lại thư mục gốc kèm bảng lời đã sửa -> làm lại; không đổi gì thì bỏ qua
            return script_sig(p, self.cfg) != state.data.get("script_sig", "")
        if state.status == "paused":
            # người dùng chủ động bấm "Tạm dừng" -> chỉ chạy lại khi bấm "Tiếp tục", không tự ý
            return False
        # "failed" giờ cũng TỰ xử lý lại (không còn bị bỏ qua vĩnh viễn) — khoảng nghỉ ở
        # kiểm tra _retry_at phía trên đã đủ để không thử lại dồn dập; đúng tinh thần công
        # cụ "tự động", không bắt bấm tay. Cờ --retry-failed (CLI) vẫn hoạt động như cũ,
        # chỉ là giờ không còn cần thiết để job được thử lại nữa.
        return True

    def clear_retry_cooldown(self, video: Path) -> None:
        """Bỏ khoảng nghỉ đang chờ (nếu có) cho 1 video — dùng khi người dùng bấm "Thử lại"
        thủ công trên giao diện web, để lệnh có hiệu lực ngay, không phải chờ hết cooldown."""
        self._retry_at.pop(video, None)

    def cancel_current(self, video: Path, reason: str) -> bool:
        """Giết tiến trình con đang xử lý `video` (nếu đúng nó đang chạy) — dùng cho các nút
        Tạm dừng / Thử lại / Xóa trên giao diện web khi job đang ở trạng thái "Đang xử lý".
        Chờ tới khi tiến trình thoát hẳn rồi mới trả về, để API gọi hàm này có thể yên tâm xóa
        dữ liệu tạm ngay sau đó mà không đụng phải file tiến trình con vẫn đang mở dở."""
        with self._proc_lock:
            proc = self._proc
            if proc is None or self._current_video != video or proc.poll() is not None:
                return False
            self._cancel_reason = reason
        log.warning("Đang dừng tiến trình xử lý '%s' theo yêu cầu (%s)...", video.name, reason)
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
            else:
                os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            log.exception("Không giết được tiến trình xử lý '%s'", video.name)
        try:
            proc.wait(timeout=15)
        except Exception:
            log.warning("Tiến trình xử lý '%s' không thoát sau 15 giây chờ.", video.name)
        return True

    def run_one(self, video: Path) -> bool:
        jid = job_id_for(video)
        workdir = self.cfg["work_dir"] / jid
        cfg_path = self.cfg["_config_path"]
        cmd = [sys.executable, "-m", "vietdub.main", "--config", str(cfg_path), "once", str(video)]
        extra = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" \
            else {"start_new_session": True}
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", **extra)
        except Exception as e:
            log.exception("Không khởi chạy được tiến trình xử lý cho %s", video.name)
            JobState(workdir).set_status("failed", error=str(e))
            cooldown = self.cfg["watch"].get("retry_failed_after_seconds", 60)
            self._retry_at[video] = time.time() + cooldown
            return False

        with self._proc_lock:
            self._proc = proc
            self._current_video = video
            self._cancel_reason = None

        if proc.stdout is not None:
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line:
                    log.info("%s", line)
        proc.wait()

        with self._proc_lock:
            reason = self._cancel_reason
            self._proc = None
            self._current_video = None
            self._cancel_reason = None

        if reason is not None:
            # Người dùng chủ động dừng qua giao diện web (Tạm dừng/Thử lại/Xóa) — không phải
            # lỗi tự nhiên của pipeline. Việc xóa dữ liệu tạm / xóa cooldown đã do endpoint web
            # tương ứng lo; ở đây chỉ cần cập nhật trạng thái cho đúng khi là "Tạm dừng".
            if reason == "pause":
                JobState(workdir).set_status("paused")
            return False

        # Đọc lại trạng thái tiến trình con vừa ghi (main.py "once" / pipeline.py tự ghi state.json)
        state = JobState(workdir)
        if state.status == "done":
            log.info("XONG: %s", video.name)
            return True
        if state.status == "waiting":
            err = state.data.get("error", "")
            if (video, err) not in self._warned:
                log.warning("Tạm dừng '%s': %s (sẽ thử lại sau 30 giây)", video.name, err)
                self._warned.add((video, err))
            self._retry_at[video] = time.time() + 30
            return False
        if state.status == "failed":
            cooldown = self.cfg["watch"].get("retry_failed_after_seconds", 60)
            log.warning("Sẽ tự động thử lại '%s' sau %d giây.", video.name, cooldown)
            self._retry_at[video] = time.time() + cooldown
            return False
        # Tiến trình con thoát mà chưa kịp ghi trạng thái nào (vd crash khi nạp thư viện) ->
        # vẫn phải đánh dấu lỗi, kẻo job biến mất khỏi Dashboard trong im lặng.
        log.error("Tiến trình xử lý '%s' dừng bất thường (mã %s), không rõ lý do.", video.name, proc.returncode)
        state.set_status("failed", error=f"Tiến trình con dừng bất thường (mã {proc.returncode})")
        cooldown = self.cfg["watch"].get("retry_failed_after_seconds", 60)
        self._retry_at[video] = time.time() + cooldown
        return False

    def scan_once(self) -> int:
        n = 0
        for v in list_candidates(self.cfg):
            if not self._should_run(v) or not self._is_stable(v):
                continue
            if self.run_one(v):
                n += 1
            break   # xử lý từng video một, quay lại quét sau
        return n

    def loop(self, stop_event=None):
        """Vòng quét vô tận. Nếu truyền `stop_event` (threading.Event), vòng lặp sẽ dừng êm
        ngay khi cờ này được set (dùng cho nút Dừng trên giao diện web); không truyền thì
        chạy như cũ, chỉ dừng bằng Ctrl+C (dùng khi chạy qua CMD)."""
        acquire_watch_lock(self.cfg)   # ném AlreadyWatching nếu CMD/web bên kia đang theo dõi rồi
        try:
            log.info("Đang theo dõi: %s", self.cfg["input_dir"])
            log.info("Kết quả ra: %s  (Ctrl+C để dừng)", self.cfg["output_dir"])
            while True:
                if stop_event is not None and stop_event.is_set():
                    log.info("Đã dừng theo dõi theo yêu cầu.")
                    return
                try:
                    self.scan_once()
                except KeyboardInterrupt:
                    raise
                except Exception:
                    log.exception("Lỗi vòng quét")
                if stop_event is not None:
                    if stop_event.wait(self.cfg["watch"]["poll_seconds"]):
                        log.info("Đã dừng theo dõi theo yêu cầu.")
                        return
                else:
                    time.sleep(self.cfg["watch"]["poll_seconds"])
        finally:
            release_watch_lock(self.cfg)
