"""Giai đoạn 3: dịch Trung -> Việt bằng Ollama (chạy cục bộ), có từ điển tên riêng, ngữ cảnh trượt và rút gọn câu."""
from __future__ import annotations
import hashlib
import json
import logging
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .script_io import Line
from .util import make_progress_logger

log = logging.getLogger("vietdub.translate")
_CJK = re.compile(r"[\u3400-\u9fff]")
_THINK = re.compile(r"<think>.*?</think>", re.S)


class OllamaUnavailable(Exception):
    pass


class Ollama:
    def __init__(self, tc: dict):
        self.url = tc["ollama_url"].rstrip("/")
        self.model = tc["model"]
        self.temp = tc["temperature"]
        self.num_ctx = tc["num_ctx"]

    def _post(self, path: str, body: dict, timeout: int = 900) -> dict:
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            raise OllamaUnavailable(f"Không nối được Ollama tại {self.url} ({e})") from e

    def check(self):
        try:
            with urllib.request.urlopen(self.url + "/api/tags", timeout=10) as r:
                tags = json.loads(r.read().decode("utf-8"))
        except Exception as e:
            raise OllamaUnavailable(f"Chưa bật Ollama ({self.url}). Mở ứng dụng Ollama rồi thử lại. ({e})") from e
        names = {m.get("name", "") for m in tags.get("models", [])}
        base = {n.split(":")[0] for n in names}
        if self.model not in names and self.model.split(":")[0] not in base:
            raise OllamaUnavailable(f"Ollama chưa có mô hình '{self.model}'. Chạy: ollama pull {self.model}")

    def chat(self, system: str, user: str) -> str:
        out = self._post("/api/chat", {
            "model": self.model, "stream": False, "format": "json", "think": False, "keep_alive": "20m",
            "options": {"temperature": self.temp, "num_ctx": self.num_ctx},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        return _THINK.sub("", out.get("message", {}).get("content", "")).strip()

    def unload(self):
        try:
            self._post("/api/generate", {"model": self.model, "keep_alive": 0}, timeout=30)
        except Exception:
            pass


class Groq:
    """Gọi Groq (https://groq.com) qua API tương thích OpenAI — nhanh, miễn phí (có giới hạn lượt gọi/phút)."""
    BASE = "https://api.groq.com/openai/v1"

    def __init__(self, tc: dict):
        self.key = (tc.get("groq_api_key") or "").strip()
        self.model = tc.get("groq_model") or "llama-3.1-8b-instant"
        self.temp = tc["temperature"]

    def _headers(self) -> dict:
        return {"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"}

    def check(self):
        if not self.key:
            raise OllamaUnavailable(
                "Chưa có API key Groq. Lấy key miễn phí tại console.groq.com rồi điền vào "
                "translate.groq_api_key trong config.yaml.")
        req = urllib.request.Request(self.BASE + "/models", headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                r.read()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise OllamaUnavailable("API key Groq không hợp lệ hoặc đã hết hạn.") from e
            raise OllamaUnavailable(f"Groq lỗi ({e.code}).") from e
        except Exception as e:
            raise OllamaUnavailable(f"Không nối được Groq ({e}).") from e

    def chat(self, system: str, user: str) -> str:
        body = {"model": self.model, "temperature": self.temp, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        req = urllib.request.Request(self.BASE + "/chat/completions", data=json.dumps(body).encode("utf-8"),
                                     headers=self._headers())
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    out = json.loads(r.read().decode("utf-8"))
                return _THINK.sub("", out["choices"][0]["message"]["content"]).strip()
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 3:                      # vượt giới hạn lượt gọi/phút: chờ rồi thử lại
                    wait = int(e.headers.get("Retry-After", 5)) if e.headers else 5
                    log.warning("Groq giới hạn lượt gọi (429), chờ %ds rồi thử lại...", wait)
                    time.sleep(max(1, wait))
                    continue
                if e.code in (401, 403):
                    raise OllamaUnavailable("API key Groq không hợp lệ hoặc đã hết hạn.") from e
                raise OllamaUnavailable(f"Groq lỗi ({e.code}).") from e
            except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
                raise OllamaUnavailable(f"Không nối được Groq ({e}).") from e
        raise OllamaUnavailable("Groq liên tục báo vượt giới hạn lượt gọi (429).")

    def unload(self):
        pass    # model chạy trên máy chủ Groq, không cần giải phóng


class DualClient:
    """Tự động chuyển sang provider dự phòng (vd Ollama cục bộ) khi provider chính (vd Groq) không gọi được."""

    def __init__(self, primary, fallback=None, fallback_name: str = ""):
        self.primary = primary
        self.fallback = fallback
        self.fallback_name = fallback_name
        self.active = primary

    def check(self):
        try:
            self.primary.check()
            self.active = self.primary
        except OllamaUnavailable as e:
            if not self.fallback:
                raise
            log.warning("Dịch: provider chính lỗi (%s) -> chuyển sang dự phòng %s", e, self.fallback_name)
            self.fallback.check()
            self.active = self.fallback

    def chat(self, system: str, user: str) -> str:
        try:
            return self.active.chat(system, user)
        except OllamaUnavailable:
            if self.active is self.fallback or not self.fallback:
                raise
            log.warning("Dịch: provider chính lỗi khi dịch -> chuyển sang dự phòng %s", self.fallback_name)
            self.active = self.fallback
            self.active.check()
            return self.active.chat(system, user)

    def unload(self):
        self.active.unload()


def _make_client(tc: dict):
    provider = (tc.get("provider") or "ollama").strip().lower()
    fb_name = (tc.get("fallback_provider") or "").strip().lower()
    builders = {"ollama": Ollama, "groq": Groq}
    primary = builders.get(provider, Ollama)(tc)
    fallback = builders[fb_name](tc) if fb_name and fb_name in builders and fb_name != provider else None
    return DualClient(primary, fallback, fallback_name=fb_name)


def _json_from(text: str):
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"[\[{].*[\]}]", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            return None
    return None


def _items(obj, key: str) -> list[dict]:
    if isinstance(obj, dict):
        for k in (key, "lines", "items", "result", "terms"):
            if isinstance(obj.get(k), list):
                return [x for x in obj[k] if isinstance(x, dict)]
        return []
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    return []


def _dur(l: Line) -> float:
    if l.speak_start is not None and l.speak_end is not None and l.speak_end > l.speak_start:
        return l.speak_end - l.speak_start
    return max(0.3, l.end - l.start)


def max_chars(l: Line, cps: float) -> int:
    return max(8, int((_dur(l) + 0.4) * cps))


def _system_prompt(tc: dict, era_context: str = "") -> str:
    rules = "\n".join(f"- {r}" for r in tc["style_rules"])
    era = (f"\nBỐI CẢNH DO NGƯỜI DÙNG CUNG CẤP (bắt buộc tuân theo, ưu tiên cao hơn mọi quy tắc khác):\n"
          f"{era_context.strip()}\n") if era_context.strip() else ""
    return ("Bạn là biên dịch viên phim cổ trang Trung Quốc sang tiếng Việt, dịch lời thoại để LỒNG TIẾNG "
            "cho người xem Việt Nam.\nQuy tắc:\n" + rules + "\n"
            "- QUAN TRỌNG: xưng hô triều đình (hoàng đế, hoàng hậu, quan lại...) KHÁC NHAU theo từng triều đại "
            "Trung Quốc (ví dụ nhà Tống hay dùng 官家=Quan gia, 官人=Quan nhân; nhà Minh/Thanh hay dùng 陛下=Bệ hạ, "
            "臣=Thần). Đừng mặc định một triều đại cố định: suy ra xưng hô đúng từ chính chữ Hán trong lời thoại "
            "và bối cảnh phim, giữ xưng hô đó nhất quán suốt phim.\n"
            "- Giữ nhất quán tên riêng, chức tước, xưng hô theo bảng thuật ngữ.\n"
            "- Câu ngắn gọn, tự nhiên khi đọc thành tiếng; không vượt số ký tự gợi ý (max_chars).\n"
            "- Chỉ dịch lời thoại, không giải thích, không ghi chú, không để sót chữ Hán.\n"
            'Trả về DUY NHẤT một JSON dạng {"lines":[{"id":"...","vi":"..."}]}, đủ mọi id, đúng thứ tự.' + era)


def _extract_glossary(client: Ollama, lines: list[Line], tc: dict, era_context: str, progress) -> dict[str, str]:
    era = (f"\nBối cảnh do người dùng cung cấp (ưu tiên cao nhất khi suy đoán triều đại): {era_context.strip()}\n"
          if era_context.strip() else "")
    sysmsg = ("Bạn trích thuật ngữ từ lời thoại phim cổ trang Trung Quốc để dùng xuyên suốt cả phim. Liệt kê:\n"
              "1) TÊN NGƯỜI, địa danh, chức tước (dùng âm Hán-Việt).\n"
              "2) XƯNG HÔ TRIỀU ĐÌNH/HOÀNG TỘC xuất hiện trong lời thoại (cách gọi hoàng đế, hoàng hậu, cách quan "
              "lại/người hầu tự xưng...). Trước tiên đoán triều đại của phim từ các chữ Hán và tên riêng xuất "
              "hiện (ví dụ 官家 là cách gọi vua đặc trưng thời Tống, 陛下/万岁爷 phổ biến hơn ở Minh-Thanh), rồi dịch "
              "đúng theo lối xưng hô của triều đại đó, không mặc định một triều đại.\n" + era +
              'Trả về JSON {"terms":[{"zh":"...","vi":"..."}]}; không có thì trả {"terms":[]}.')
    gl: dict[str, str] = {}
    texts = [l.zh for l in lines if l.zh.strip()]
    n_chunks = max(1, (len(texts) + 79) // 80)
    log.info("Trích từ điển: %d câu (%d lô), đang gọi Ollama...", len(texts), n_chunks)
    for ci, i in enumerate(range(0, len(texts), 80), start=1):
        chunk = "\n".join(texts[i:i + 80])
        try:
            obj = _json_from(client.chat(sysmsg, chunk))
        except OllamaUnavailable:
            raise
        except Exception as e:
            log.warning("Trích từ điển lỗi: %s", e)
            continue
        for it in _items(obj, "terms"):
            zh, vi = str(it.get("zh", "")).strip(), str(it.get("vi", "")).strip()
            if zh and vi and _CJK.search(zh) and not _CJK.search(vi):
                gl.setdefault(zh, vi)
        if progress:
            progress(min(99, int(ci / n_chunks * 100)))
        log.info("Trích từ điển: lô %d/%d (%d mục đã trích)", ci, n_chunks, len(gl))
        if len(gl) >= 80:
            break
    return gl


def _translate_batch(client: Ollama, tc: dict, batch: list[Line], glossary: dict[str, str],
                     ctx: list[Line], era_context: str) -> dict[str, str]:
    terms = {zh: vi for zh, vi in glossary.items() if any(zh in l.zh for l in batch + ctx)}
    parts = []
    if terms:
        parts.append("Bảng thuật ngữ (dùng đúng các cách gọi này, kể cả xưng hô triều đình):\n" +
                     "\n".join(f"{k} = {v}" for k, v in terms.items()))
    done = [l for l in ctx if l.vi]
    if done:
        parts.append("Ngữ cảnh các câu ngay trước (đã dịch, chỉ để tham khảo):\n" +
                     "\n".join(f"{l.zh} => {l.vi}" for l in done))
    payload = {"lines": [{"id": l.id, "zh": l.zh, "max_chars": max_chars(l, tc["max_cps"])} for l in batch]}
    parts.append("Dịch các câu sau:\n" + json.dumps(payload, ensure_ascii=False))
    obj = _json_from(client.chat(_system_prompt(tc, era_context), "\n\n".join(parts)))
    items = _items(obj, "lines")
    out: dict[str, str] = {}
    for it in items:
        lid, vi = str(it.get("id", "")).strip(), str(it.get("vi", "")).strip()
        if lid and vi:
            out[lid] = vi
    if not out and len(items) == len(batch):                      # model bỏ id: ghép theo thứ tự
        out = {l.id: str(it.get("vi", "")).strip() for l, it in zip(batch, items)}
    return out


def _bad(l: Line, vi: str | None) -> bool:
    return not vi or _CJK.search(vi) is not None or vi.strip() == l.zh.strip()


def translate_lines(lines: list[Line], cfg: dict, workdir: Path, glossary_file: Path | None = None,
                    era_context: str = "", progress: Callable[[int], None] | None = None) -> dict:
    """Điền line.vi tại chỗ cho những câu còn trống. Lưu đệm theo câu để chạy lại không dịch lại.
    era_context: mô tả bối cảnh/triều đại do người dùng ghi trong file <tên phim>.boi_canh.txt (có thể để trống,
    khi đó bộ dịch tự suy đoán xưng hô từ chính chữ Hán trong lời thoại)."""
    tc = cfg["translate"]
    todo = [l for l in lines if not l.vi.strip() and l.zh.strip() and not l.no_speech]
    stats = {"translated": 0, "failed": 0, "shortened": 0}
    if not todo:
        return stats
    client = _make_client(tc)
    client.check()
    cache_path = workdir / "tr_cache.json"
    cache: dict[str, str] = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
    key = lambda l: hashlib.sha1(l.zh.strip().encode("utf-8")).hexdigest()[:16]

    glossary = dict(tc.get("glossary") or {})
    if glossary_file and glossary_file.exists():
        try:
            override = (load_glossary_xlsx(glossary_file) if glossary_file.suffix.lower() == ".xlsx"
                       else json.loads(glossary_file.read_text(encoding="utf-8")))
            glossary.update(override)
        except Exception as e:
            log.warning("Đọc %s lỗi: %s", glossary_file.name, e)
    gl_cache = workdir / "glossary.json"
    if tc["auto_glossary"]:
        if gl_cache.exists():
            auto = json.loads(gl_cache.read_text(encoding="utf-8"))
        else:
            auto = _extract_glossary(client, lines, tc, era_context, progress)
            gl_cache.write_text(json.dumps(auto, ensure_ascii=False, indent=1), encoding="utf-8")
        for k, v in auto.items():
            glossary.setdefault(k, v)                              # từ điển của bạn (glossary_file) luôn thắng
    log.info("Từ điển: %d mục%s", len(glossary), " (có bối cảnh riêng)" if era_context.strip() else "")

    for l in todo:
        if key(l) in cache:
            l.vi = cache[key(l)]
    pending = [l for l in todo if not l.vi]
    bs, nctx = int(tc["batch_size"]), int(tc["context_lines"])
    index = {l.id: i for i, l in enumerate(lines)}
    log_p = make_progress_logger(log, "Dịch", "câu")
    for b in range(0, len(pending), bs):
        batch = pending[b:b + bs]
        first = index[batch[0].id]
        ctx = lines[max(0, first - nctx):first]
        got: dict[str, str] = {}
        for attempt in range(3):
            try:
                got = _translate_batch(client, tc, batch, glossary, ctx, era_context)
            except OllamaUnavailable:
                raise
            except Exception as e:
                log.warning("Lô %d-%d lỗi (lần %d): %s", b, b + len(batch), attempt + 1, e)
                continue
            if all(not _bad(l, got.get(l.id)) for l in batch):
                break
        for l in batch:                                           # câu còn thiếu/hỏng: dịch riêng từng câu
            if _bad(l, got.get(l.id)):
                try:
                    got.update(_translate_batch(client, tc, [l], glossary, ctx, era_context))
                except OllamaUnavailable:
                    raise
                except Exception:
                    pass
            vi = got.get(l.id)
            if _bad(l, vi):
                stats["failed"] += 1
                log.warning("Không dịch được câu %s: %s", l.id, l.zh)
                continue
            l.vi = vi
            cache[key(l)] = vi
            stats["translated"] += 1
        cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        done_n = b + len(batch)
        if progress:
            progress(min(99, int(done_n / max(1, len(pending)) * 100)))
        log_p(done_n, len(pending))

    if tc["shorten"]:
        stats["shortened"] = _shorten(client, tc, lines, glossary)
    client.unload()
    stats["glossary"] = glossary
    return stats


def save_glossary_xlsx(glossary: dict[str, str], path: Path):
    """Xuất từ điển (tên riêng + xưng hô triều đình đã dùng) để bạn xem/sửa, kể cả khi phim không cần sửa gì.
    Sửa xong, lưu lại thành '<tên phim>.tu_dien.xlsx' cạnh video hoặc trong kich_ban để lần sau dùng bản đã sửa."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TU_DIEN"
    ws.append(["TIENG_TRUNG", "TIENG_VIET"])
    for zh, vi in glossary.items():
        ws.append([zh, vi])
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 32
    wb.save(path)


def load_glossary_xlsx(path: Path) -> dict[str, str]:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    out = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row and row[0] and len(row) > 1 and row[1]:
            out[str(row[0]).strip()] = str(row[1]).strip()
    wb.close()
    return out


def _shorten(client: Ollama, tc: dict, lines: list[Line], glossary: dict[str, str]) -> int:
    longs = [l for l in lines if l.vi and len(l.vi) > max_chars(l, tc["max_cps"]) * 1.2]
    if not longs:
        return 0
    sysmsg = ("Rút gọn các câu thoại tiếng Việt sau để đọc kịp thời lượng, GIỮ NGUYÊN ý chính, tên riêng và xưng hô. "
              "Mỗi câu không vượt max_chars ký tự. " +
              'Trả về DUY NHẤT JSON {"lines":[{"id":"...","vi":"..."}]}.')
    n = 0
    for b in range(0, len(longs), 12):
        batch = longs[b:b + 12]
        payload = {"lines": [{"id": l.id, "vi": l.vi, "max_chars": max_chars(l, tc["max_cps"])} for l in batch]}
        try:
            obj = _json_from(client.chat(sysmsg, json.dumps(payload, ensure_ascii=False)))
        except OllamaUnavailable:
            raise
        except Exception as e:
            log.warning("Rút gọn lỗi: %s", e)
            continue
        by_id = {str(i.get("id")): str(i.get("vi", "")).strip() for i in _items(obj, "lines")}
        for l in batch:
            new = by_id.get(l.id, "")
            if new and len(new) < len(l.vi) and not _CJK.search(new):
                l.vi, n = new, n + 1
    return n
