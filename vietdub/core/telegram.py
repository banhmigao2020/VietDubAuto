"""Phần 2.8 — báo cho fen qua Telegram: có video mới, tải xong, video làm xong, lỗi cần xem.

Mã bot và chat id chỉ nằm trong bi_mat.yaml trên máy fen (cùng chỗ với key AI), đọc lại ở mỗi lần gửi.
Giao diện chỉ thấy 4 ký tự cuối của mã bot. Mã bot KHÔNG BAO GIỜ được ghi vào nhật ký: mọi thông báo lỗi
đều được che mã trước khi ghi.

Gửi tin không bao giờ làm chậm việc khác: NguoiBao gửi trong luồng riêng, lỗi mạng chỉ ghi nhật ký.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import threading
import urllib.error
import urllib.request

import yaml

from .dich_ai import MAU_BI_MAT, che_key, doc_bi_mat, f_bi_mat

log = logging.getLogger("vietdub.telegram")

KHOA_TOKEN = "telegram_token"
KHOA_CHAT = "telegram_chat_id"
API_MAC_DINH = "https://api.telegram.org"
_KHOA_GHI = threading.Lock()


class LoiTelegram(Exception):
    def __init__(self, thong_bao: str):
        super().__init__(thong_bao)
        self.thong_bao = thong_bao


def lay(cfg: dict) -> tuple[str, str]:
    bm = doc_bi_mat(cfg)
    return str(bm.get(KHOA_TOKEN) or "").strip(), str(bm.get(KHOA_CHAT) or "").strip()


def san_sang(cfg: dict) -> bool:
    token, chat = lay(cfg)
    return bool(token and chat)


def trang_thai(cfg: dict) -> dict:
    token, chat = lay(cfg)
    return {"token": che_key(token), "chat_id": chat, "san_sang": bool(token and chat)}


def hop_le_token(token: str) -> bool:
    return bool(re.fullmatch(r"\d{5,15}:[A-Za-z0-9_-]{20,80}", token or ""))


def hop_le_chat(chat: str) -> bool:
    return bool(re.fullmatch(r"-?\d{1,20}", chat or ""))


def ghi(cfg: dict, **gia_tri: str) -> None:
    """Ghi / xóa (giá trị rỗng) mã bot, chat id vào bi_mat.yaml; giữ nguyên các key khác."""
    with _KHOA_GHI:
        d = doc_bi_mat(cfg)
        for k, v in gia_tri.items():
            if k not in (KHOA_TOKEN, KHOA_CHAT):
                raise ValueError(k)
            v = re.sub(r"\s+", "", str(v or ""))
            if v:
                d[k] = v
            else:
                d.pop(k, None)
        p = f_bi_mat(cfg)
        tam = p.with_name(p.name + ".dang_ghi")
        tam.write_text(MAU_BI_MAT + yaml.safe_dump(d, allow_unicode=True, sort_keys=True), encoding="utf-8")
        os.replace(tam, p)


def _api(cfg: dict) -> str:
    return str((cfg.get("theo_doi") or {}).get("telegram_api") or API_MAC_DINH).rstrip("/")


def _che(text: str, token: str) -> str:
    text = str(text)
    if token:
        text = text.replace(token, "••••" + token[-4:])
    return re.sub(r"bot\d{5,15}:[A-Za-z0-9_-]{20,80}", "bot••••", text)


def _goi(cfg: dict, phuong_thuc: str, du_lieu: dict | None = None, token: str | None = None,
         cho: float = 20) -> object:
    token = token if token is not None else lay(cfg)[0]
    if not token:
        raise LoiTelegram("Chưa nhập mã bot Telegram")
    url = f"{_api(cfg)}/bot{token}/{phuong_thuc}"
    body = json.dumps(du_lieu or {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=cho) as r:
            kq = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            mo_ta = json.loads(e.read().decode("utf-8")).get("description") or ""
        except Exception:
            mo_ta = ""
        if e.code == 401:
            raise LoiTelegram("Mã bot không đúng (Telegram từ chối). Lấy lại mã ở @BotFather rồi dán lại.") from None
        if e.code in (400, 403) and "chat" in mo_ta.lower():
            raise LoiTelegram("Bot chưa nhắn được cho fen: mở bot trong Telegram, bấm Start, rồi bấm "
                              "'Tìm chat id' lại.") from None
        raise LoiTelegram(_che(f"Telegram báo lỗi {e.code}: {mo_ta}", token)) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise LoiTelegram(_che(f"Không kết nối được Telegram: {e}", token)) from None
    if not isinstance(kq, dict) or not kq.get("ok"):
        raise LoiTelegram(_che(f"Telegram báo lỗi: {(kq or {}).get('description', '')}", token))
    return kq.get("result")


def gui(cfg: dict, text: str) -> None:
    token, chat = lay(cfg)
    if not chat:
        raise LoiTelegram("Chưa có chat id — bấm 'Tìm chat id' sau khi nhắn cho bot")
    _goi(cfg, "sendMessage", {"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True}, token)


def tim_chat(cfg: dict) -> dict:
    """Tìm chat id: fen nhắn một tin bất kỳ cho bot trước, rồi đọc tin mới nhất bot nhận được (chat riêng)."""
    kq = _goi(cfg, "getUpdates", {"timeout": 0, "allowed_updates": ["message"]})
    for u in reversed(kq if isinstance(kq, list) else []):
        chat = ((u or {}).get("message") or {}).get("chat") or {}
        if chat.get("type") == "private" and chat.get("id") is not None:
            ten = " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("username") or ""
            return {"chat_id": str(chat["id"]), "ten": str(ten)[:60]}
    raise LoiTelegram("Bot chưa nhận được tin nào của fen. Mở bot trong Telegram, bấm Start (hoặc gửi một tin "
                      "bất kỳ), đợi vài giây rồi bấm lại.")


class NguoiBao(threading.Thread):
    """Gửi tin trong luồng riêng. Chưa nhập mã bot / chat id thì bỏ qua lặng lẽ."""

    def __init__(self, cfg: dict):
        super().__init__(name="vietdub-telegram", daemon=True)
        self.cfg = cfg
        self._hang: queue.Queue = queue.Queue(maxsize=200)
        self._dung = threading.Event()

    def bao(self, text: str) -> None:
        if not san_sang(self.cfg):
            return
        try:
            self._hang.put_nowait(str(text))
        except queue.Full:
            log.warning("Telegram: hàng chờ tin đầy, bỏ qua một tin")

    def dung(self) -> None:
        self._dung.set()

    def run(self) -> None:
        while not self._dung.is_set():
            try:
                text = self._hang.get(timeout=0.5)
            except queue.Empty:
                continue
            for lan in range(3):
                try:
                    gui(self.cfg, text)
                    break
                except LoiTelegram as e:
                    if lan == 2:
                        log.warning("Telegram: không gửi được tin (%s)", e.thong_bao)
                    elif self._dung.wait(5):
                        return
