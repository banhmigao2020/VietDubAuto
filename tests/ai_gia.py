"""AI GIẢ để kiểm thử phần dịch bằng AI (2.5) — không cần key thật, không ra mạng.

Một máy chủ HTTP nhỏ trên 127.0.0.1 nói 2 kiểu: kiểu OpenAI (/openai/chat/completions — dùng cho ChatGPT, DeepSeek,
Gemini) và kiểu Anthropic (/anthropic/messages — Claude). Cách cư xử chọn theo KEY (phần trước dấu '-'):
  dung    trả đúng                       sai     401 (key sai)
  het     429 hết tiền (billing)         cham    mỗi lần gọi chờ 'cham_giay' rồi mới trả
  thieu   lần đầu mỗi lô bỏ sót 1 câu    dai     lần đầu câu 3 dài quá (để bước sửa câu lỗi sửa)
  daihet  câu nào dịch ra cũng dài quá (cả phim phải sửa câu lỗi, nhiều nhóm)
  loi500  2 lần đầu trả 500              tuchoi  từ chối dịch lô có câu 2
2.7 (bảng nhân vật): ai.ho_so / ai.bo_sung = bảng AI trả về khi lập / bổ sung bảng; ai.ghi_de["dich" | "sua"][id] =
các trường trả về cho câu đó (dict, hoặc danh sách dict: lần gọi thứ n lấy phần tử thứ n, hết thì lấy phần tử cuối).
Câu trả lời hỏng (sửa lỗi bảng trống khi dùng Claude Haiku):
  ai.hong[(kieu, loai)] = ["cat" | "rac" | None, ...]: lần gọi thứ n của kiểu/loại đó trả câu trả lời bị cắt vì quá
      dài (stop_reason max_tokens / finish_reason length), chữ không phải JSON, hoặc bình thường (None / hết danh sách).
  ai.cat_khi[loai] = n: loại ho_so / bo_sung có lời thoại dài hơn n chữ, hoặc lô dich nhiều hơn n câu -> bị cắt.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HO_SO = {"boi_canh": "cổ trang", "the_loai": ["cung đình"], "thoi_dai": "không rõ",
         "nhan_vat": [{"ten_trung": "陛下", "ten_han_viet": "Bệ hạ", "gioi_tinh": "nam", "than_phan": "hoàng đế"}],
         "xung_ho": [], "thuat_ngu": []}


class AIGia:
    def __init__(self, vi: dict[int, str], cham_giay: float = 1.5):
        self.vi = vi
        self.cham_giay = cham_giay
        self.cac_lan: list[dict] = []          # mọi lần gọi: kiểu, key, loại yêu cầu, ids
        self._khoa = threading.Lock()
        self._da_thieu: set = set()
        self._da_dai = False
        self._dem: dict[str, int] = {}
        self.ho_so = HO_SO
        self.bo_sung: dict = {"nhan_vat": [], "xung_ho": [], "thuat_ngu": []}
        self.ghi_de: dict[str, dict] = {"dich": {}, "sua": {}, "nguoi_noi": {}, "xem_lai": {}}
        self.hong: dict[tuple[str, str], list] = {}
        self.cat_khi: dict[str, int] = {}
        ai = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                if self.path.endswith("/messages"):
                    kieu, key = "anthropic", self.headers.get("x-api-key", "")
                    he_thong, nguoi = body.get("system", ""), body["messages"][0]["content"]
                else:
                    kieu = "openai"
                    key = (self.headers.get("Authorization") or "").replace("Bearer ", "")
                    he_thong, nguoi = body["messages"][0]["content"], body["messages"][1]["content"]
                ma, noi = ai.tra_loi(kieu, key, body.get("model", ""), he_thong, nguoi)
                with ai._khoa:
                    ai.cac_lan[-1]["body"] = {k: v for k, v in body.items() if k not in ("messages", "system")}
                if isinstance(noi, dict) and noi.get("__hong__"):
                    cat = noi["__hong__"] == "cat"
                    text = '{"nhan_vat": [{"ten_trung": "林' if cat else "Xin lỗi, tôi cần thêm thông tin để lập bảng."
                    if kieu == "anthropic":
                        d = {"content": [{"type": "text", "text": text}],
                             "stop_reason": "max_tokens" if cat else "end_turn",
                             "usage": {"input_tokens": 1000, "output_tokens": 16000 if cat else 20}}
                    else:
                        d = {"choices": [{"message": {"content": text}, "finish_reason": "length" if cat else "stop"}],
                             "usage": {"prompt_tokens": 1000, "completion_tokens": 16000 if cat else 20}}
                    noi = d
                    data = json.dumps(d, ensure_ascii=False).encode("utf-8")
                elif isinstance(noi, str):                                  # lỗi HTTP
                    data = json.dumps({"error": {"message": noi}}).encode("utf-8")
                elif noi.get("__tu_choi__"):
                    d = ({"content": [], "stop_reason": "refusal", "usage": {"input_tokens": 500, "output_tokens": 0}}
                         if kieu == "anthropic" else
                         {"choices": [{"message": {"content": None, "refusal": "Không thể giúp"},
                                       "finish_reason": "stop"}], "usage": {"prompt_tokens": 500,
                                                                            "completion_tokens": 0}})
                    data = json.dumps(d, ensure_ascii=False).encode("utf-8")
                else:
                    text = json.dumps(noi, ensure_ascii=False)
                    if kieu == "anthropic":
                        d = {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
                             "usage": {"input_tokens": 1000, "output_tokens": 400}}
                    else:
                        d = {"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                             "usage": {"prompt_tokens": 1000, "completion_tokens": 400}}
                    data = json.dumps(d, ensure_ascii=False).encode("utf-8")
                self.send_response(ma)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                if ma == 429:
                    self.send_header("Retry-After", "0")
                self.end_headers()
                self.wfile.write(data)

        self.may_chu = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.may_chu.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.may_chu.server_address[1]}"

    def dong(self) -> None:
        self.may_chu.shutdown()

    def goc_rieng(self) -> dict:
        return {"anthropic": self.url + "/anthropic", "openai": self.url + "/openai",
                "deepseek": self.url + "/openai", "gemini": self.url + "/openai", "groq": self.url + "/openai"}

    def lan(self, loai: str | None = None, key: str | None = None) -> list[dict]:
        """Các lần gọi AI. loai=None: mọi loại TRỪ lượt chốt người nói (test cũ không tính lượt này);
        muốn xem lượt đó thì gọi lan("nguoi_noi")."""
        with self._khoa:
            return [x for x in self.cac_lan if (x["loai"] == loai if loai else x["loai"] != "nguoi_noi")
                    and (key is None or x["key"] == key)]

    def tra_loi(self, kieu: str, key: str, model: str, he_thong: str, nguoi: str):
        hv = key.split("-")[0]
        if "CẦN XÁC ĐỊNH NGƯỜI NÓI:" in nguoi:              # 25/12: lượt chốt người nói (đợt 2)
            loai = "nguoi_noi"
            ids = [int(x["id"]) for x in json.loads(nguoi.split("CẦN XÁC ĐỊNH NGƯỜI NÓI:", 1)[1])]
        elif "BẢNG NHÂN VẬT HIỆN CÓ" in nguoi:              # 2.7: bổ sung bảng nhân vật (tập sau / phần sau)
            loai, ids = "bo_sung", []
        elif "Chưa dịch câu nào" in he_thong:
            loai, ids = "ho_so", []
        elif "CẦN RÚT GỌN:" in nguoi:                      # 13/12: rút gọn câu bị cắt đuôi
            loai = "rut_gon"
            muc = json.loads(nguoi.split("CẦN RÚT GỌN:", 1)[1])
            ids = [str(x["id"]) for x in muc]
        elif "CẦN XEM LẠI:" in nguoi:                       # 25/12 đợt 3: xem lại cả cảnh quanh câu nghi người nói
            loai = "xem_lai"
            muc_xl = json.loads(nguoi.split("CẦN XEM LẠI:", 1)[1])
            ids = [int(x["id"]) for x in muc_xl]
        elif "CẦN SỬA:" in nguoi:
            loai = "sua"
            ids = [int(x["id"]) for x in json.loads(nguoi.split("CẦN SỬA:", 1)[1])]
        elif "CẦN DỊCH:" in nguoi:
            loai = "dich"
            muc = json.loads(nguoi.split("CẦN DỊCH:", 1)[1])
            ids = [int(x["id"]) for x in muc]
            # đợt 2: câu đã chốt người nói thì AI giả (như AI thật) ghi lại đúng người nói đó
            da_chot = {int(x["id"]): {k: x[k] for k in ("nguoi_noi", "nguoi_nghe")} for x in muc if x.get("nguoi_noi")}
        else:
            loai, ids = "thu", []
        with self._khoa:
            self.cac_lan.append({"kieu": kieu, "key": key, "model": model, "loai": loai, "ids": ids,
                                 "he_thong": he_thong, "nguoi": nguoi})
            self._dem[key] = self._dem.get(key, 0) + 1
            dem = self._dem[key]
        if hv == "sai":
            return 401, "Invalid API key provided"
        if hv == "het":
            return 429, "You exceeded your current quota, please check your plan and billing details."
        if hv == "loi500" and dem <= 2:
            return 500, "internal error"
        if hv == "cham":
            time.sleep(self.cham_giay)
        with self._khoa:
            ds = self.hong.get((kieu, loai))
            hong = ds.pop(0) if ds else None
        if hong:
            return 200, {"__hong__": hong}
        n = self.cat_khi.get(loai)
        if n is not None:
            phan = nguoi.split("LỜI THOẠI", 1)[-1]
            if (len(ids) if loai == "dich" else len(phan)) > n:
                return 200, {"__hong__": "cat"}
        if loai == "ho_so":
            return 200, self.ho_so
        if loai == "bo_sung":
            return 200, self.bo_sung
        if loai == "thu":
            return 200, {"vi": "Bệ hạ, thần có việc gấp cần bẩm báo."}
        if loai == "rut_gon":                              # giữ đúng số tiếng tối đa: lấy các chữ đầu
            return 200, {"lines": [{"id": str(x["id"]),
                                    "vi": " ".join(x["vi"].split()[:max(1, int(x["so_tieng_toi_da"]))])}
                                   for x in muc]}
        if loai == "xem_lai":                             # mặc định: xác nhận nguyên như cũ
            out = []
            for x in muc_xl:
                dong = {k: x.get(k, "") for k in ("id", "nguoi_noi", "nguoi_nghe", "vi")}
                gd = self.ghi_de["xem_lai"].get(int(x["id"]))
                if isinstance(gd, dict):
                    dong.update(gd)
                out.append(dong)
            return 200, {"lines": out}
        if loai == "nguoi_noi":
            out = []
            for i in ids:
                dong = {"id": i, "nguoi_noi": "Đại thần", "nguoi_nghe": "Hoàng đế", "chac": "cao"}
                # không ghi đè riêng: lượt chốt người nói đồng ý với người nói mà lượt dịch giả sẽ trả về
                gd_dich = self.ghi_de["dich"].get(i)
                gd_dich = gd_dich[0] if isinstance(gd_dich, list) else gd_dich
                if isinstance(gd_dich, dict):
                    dong.update({k: gd_dich[k] for k in ("nguoi_noi", "nguoi_nghe") if k in gd_dich})
                gd = self.ghi_de["nguoi_noi"].get(i)
                if isinstance(gd, list):
                    with self._khoa:
                        gd = gd.pop(0) if len(gd) > 1 else gd[0]
                if isinstance(gd, dict):
                    dong.update(gd)
                out.append(dong)
            return 200, {"lines": out}
        if hv == "tuchoi" and loai == "dich" and 2 in ids:
            return 200, {"__tu_choi__": True}
        out = []
        for i in ids:
            if loai == "dich" and hv == "thieu" and len(ids) > 1 and i == ids[-1] and (key, tuple(ids)) not in self._da_thieu:
                self._da_thieu.add((key, tuple(ids)))
                continue
            vi = self.vi.get(i, f"Câu số {i} đã dịch xong")
            if loai == "dich" and hv == "daihet":          # câu nào cũng dài quá -> cả phim phải sửa câu lỗi
                vi = ("Chuyện này vô cùng hệ trọng, tuyệt đối không được để cho bất kỳ ai ở bên ngoài cung điện "
                      "biết được dù chỉ một chút xíu nào cả nhé các ngươi")
            if loai == "dich" and hv == "dai" and i == 3 and not self._da_dai:
                self._da_dai = True
                vi = ("Chuyện này vô cùng hệ trọng, tuyệt đối không được để cho bất kỳ ai ở bên ngoài cung điện "
                      "biết được dù chỉ một chút xíu nào cả nhé các ngươi")
            dong = {"id": i, "nguoi_noi": "Đại thần", "nguoi_nghe": "Hoàng đế", "vi": vi}
            if loai == "dich":
                dong.update(da_chot.get(i) or {})
            gd = (self.ghi_de.get(loai) or {}).get(i)
            if isinstance(gd, list):
                with self._khoa:
                    gd = gd.pop(0) if len(gd) > 1 else gd[0]
            if isinstance(gd, dict):
                dong.update(gd)
            out.append(dong)
        return 200, {"lines": out}
