from __future__ import annotations
import json
import time
from pathlib import Path


class JobState:
    """Trạng thái từng khâu của một job, lưu ra state.json để chạy lại được khi bị ngắt."""

    def __init__(self, workdir: Path):
        self.path = workdir / "state.json"
        self.data = {"status": "new", "stages": {}, "error": None, "created": time.time()}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                pass

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    @property
    def status(self) -> str:
        return self.data.get("status", "new")

    def set_status(self, status: str, error: str | None = None):
        self.data["status"] = status
        self.data["error"] = error
        self.save()

    def stage_done(self, name: str) -> bool:
        return self.data["stages"].get(name, {}).get("status") == "done"

    def mark(self, stage: str, status: str, **info):
        # tham số bước xử lý đặt tên là "stage" (không phải "name") để không đụng trường
        # "name" (tên file video) mà pipeline.py truyền vào qua **info ở bước "probe".
        self.data["stages"][stage] = {"status": status, "time": time.time(), **info}
        self.save()

    def info(self, name: str) -> dict:
        return self.data["stages"].get(name, {})
