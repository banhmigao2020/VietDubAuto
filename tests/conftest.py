"""Hạ tầng test: mỗi test dựng một thư mục cài đặt riêng (đường dẫn CÓ DẤU tiếng Việt và khoảng trắng),
rồi chạy ứng dụng THẬT như một tiến trình riêng — giống hệt cách fen chạy trên máy."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import yaml

GOC_REPO = Path(__file__).resolve().parents[1]
LA_WINDOWS = os.name == "nt"


def cong_trong() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def con_song(pid: int) -> bool:
    if not pid:
        return False
    if LA_WINDOWS:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        h = k32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        ma = ctypes.c_ulong()
        k32.GetExitCodeProcess(h, ctypes.byref(ma))
        k32.CloseHandle(h)
        return ma.value == 259                           # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                                 # tiến trình zombie coi như đã chết
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return True


def giet_cung(p: subprocess.Popen, ca_cay: bool) -> None:
    if p.poll() is not None:
        return
    if LA_WINDOWS:
        subprocess.run(["taskkill", "/F"] + (["/T"] if ca_cay else []) + ["/PID", str(p.pid)], capture_output=True)
    else:
        import signal
        os.kill(p.pid, signal.SIGKILL)
    try:
        p.wait(timeout=15)
    except subprocess.TimeoutExpired:
        pass


class MoiTruong:
    def __init__(self, goc: Path, them: dict | None = None):
        self.goc = goc
        goc.mkdir(parents=True, exist_ok=True)
        self.cong = cong_trong()
        cfg = {
            "paths": {"input_dir": "Video gốc", "output_dir": "Video thành phẩm", "work_dir": "_work"},
            "watch": {"extensions": [".mp4"]},
            "dieu_phoi": {"quet_moi_giay": 0.3, "so_lan_on_dinh": 2, "thu_lai_sau_giay": [1, 2, 3],
                          "cong": self.cong, "che_do": "gia", "thu_chuyen_file_lan": 5,
                          "thu_chuyen_file_cho_giay": 2, "nhip_tim_cu_giay": 3},
        }
        for k, v in (them or {}).items():
            cfg[k] = {**cfg.get(k, {}), **v} if isinstance(v, dict) else v
        (goc / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
        self.vgoc = goc / "Video gốc"
        self.ra = goc / "Video thành phẩm"
        self.tam = goc / "_work"
        self.procs: list[subprocess.Popen] = []

    # ---------- chạy ứng dụng ----------
    def mo(self, cho_san_sang: bool = True) -> subprocess.Popen:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(GOC_REPO)
        env["PYTHONIOENCODING"] = "utf-8"
        env["VIETDUB_KHONG_MO_THU_MUC"] = "1"            # nút mở thư mục: không bật cửa sổ Explorer khi chạy thử
        kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if LA_WINDOWS else {}
        log = open(self.goc / f"ung_dung_{len(self.procs)}.log", "wb")
        p = subprocess.Popen([sys.executable, "-m", "vietdub.app", "--config", str(self.goc / "config.yaml"),
                              "--khong-mo-trinh-duyet"], cwd=str(self.goc), env=env, stdout=log,
                             stderr=subprocess.STDOUT, **kw)
        log.close()
        self.procs.append(p)
        if cho_san_sang:
            self.cho(lambda: self.ping() is not None, 30, "ứng dụng không khởi động được")
        return p

    def dong(self) -> None:
        for p in self.procs:
            giet_cung(p, ca_cay=True)

    # ---------- gọi API ----------
    def _url(self, duong: str) -> str:
        return f"http://127.0.0.1:{self.cong}{duong}"

    def ping(self):
        try:
            with urllib.request.urlopen(self._url("/api/ping"), timeout=2) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            return None

    def ds(self) -> dict[str, dict]:
        with urllib.request.urlopen(self._url("/api/video"), timeout=10) as r:
            return {v["ten_file"]: v for v in json.loads(r.read().decode("utf-8"))["danh_sach"]}

    def v(self, ten: str) -> dict | None:
        return self.ds().get(ten)

    def tt(self, ten: str) -> str | None:
        x = self.v(ten)
        return x["trang_thai"] if x else None

    def bam(self, ten: str, hanh_dong: str, trang_thai: str | None = None) -> tuple[int, dict]:
        vid = self.v(ten)["id"]
        body = json.dumps({"trang_thai": trang_thai} if trang_thai else {}).encode("utf-8")
        req = urllib.request.Request(self._url(f"/api/video/{vid}/{hanh_dong}"), data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    # ---------- thả video giả ----------
    def tha(self, ten: str, **chi_thi) -> Path:
        """Thả video giả vào Video gốc. Nội dung file = chỉ dẫn cho đường ống giả. Ghi ở ngoài rồi mới
        chuyển vào (giống chép xong một lần)."""
        ngoai = self.goc / "_ngoai"
        ngoai.mkdir(exist_ok=True)
        f = ngoai / ten
        f.write_text(json.dumps(chi_thi, ensure_ascii=False), encoding="utf-8")
        dich = self.vgoc / ten
        os.replace(f, dich)
        return dich

    # ---------- tiện ích ----------
    def cho(self, dieu_kien, giay: float, thong_bao: str):
        han = time.time() + giay
        while time.time() < han:
            try:
                kq = dieu_kien()
                if kq:
                    return kq
            except Exception:
                pass
            time.sleep(0.1)
        try:
            hien_tai = {k: (x["trang_thai"], x["loi"], x["ghi_chu"]) for k, x in self.ds().items()}
        except Exception as e:
            hien_tai = f"(không đọc được: {e})"
        raise AssertionError(f"{thong_bao} (chờ {giay}s). Trạng thái hiện tại: {hien_tai}")

    def cho_tt(self, ten: str, trang_thai: str | tuple, giay: float = 30) -> dict:
        ds = (trang_thai,) if isinstance(trang_thai, str) else trang_thai
        return self.cho(lambda: (self.v(ten) if self.tt(ten) in ds else None), giay,
                        f"'{ten}' không chuyển sang {ds}")

    def thu_muc_cua(self, ten: str) -> Path:
        return self.tam / self.v(ten)["thu_muc_tam"]

    def chay_log(self, thu_muc: Path) -> list[tuple[float, str]]:
        p = thu_muc / "chay.log"
        if not p.exists():
            return []
        out = []
        for dong in p.read_text(encoding="utf-8").splitlines():
            t, _, noi_dung = dong.partition(" ")
            out.append((float(t), noi_dung))
        return out

    def nhat_ky_ung_dung(self) -> str:
        out = []
        for f in sorted(self.goc.glob("ung_dung_*.log")):
            out.append(f"===== {f.name} =====\n" + f.read_text(encoding="utf-8", errors="replace"))
        chung = self.tam / "nhat_ky_chung.txt"
        if chung.exists():
            out.append("===== nhat_ky_chung.txt =====\n" + chung.read_text(encoding="utf-8", errors="replace"))
        if self.tam.exists():                      # nhật ký của từng tiến trình xử lý video
            for d in sorted(p for p in self.tam.iterdir() if p.is_dir()):
                for ten in ("nhat_ky.txt", "chay.log", "tien_do.json"):
                    f = d / ten
                    if f.exists():
                        out.append(f"===== {d.name}/{ten} =====\n"
                                   + f.read_text(encoding="utf-8", errors="replace")[-4000:])
        return "\n".join(out)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    kq = yield
    rep = kq.get_result()
    setattr(item, "rep_" + rep.when, rep)


@pytest.fixture
def mt(request, tmp_path):
    m = MoiTruong(tmp_path / "Thư mục thử có dấu")
    yield m
    m.dong()
    rep = getattr(request.node, "rep_call", None)
    if rep is not None and rep.failed:
        print("\n" + m.nhat_ky_ung_dung())


@pytest.fixture
def tao_mt(request, tmp_path):
    """Dùng khi test cần cấu hình riêng: tao_mt({"dieu_phoi": {...}})."""
    ds: list[MoiTruong] = []

    def _tao(them: dict | None = None) -> MoiTruong:
        m = MoiTruong(tmp_path / f"Thư mục thử có dấu {len(ds)}", them)
        ds.append(m)
        return m

    yield _tao
    for m in ds:
        m.dong()
    rep = getattr(request.node, "rep_call", None)
    if rep is not None and rep.failed:
        for m in ds:
            print("\n" + m.nhat_ky_ung_dung())
