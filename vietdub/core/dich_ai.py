"""Dịch bằng AI (GĐ2 phần 2.5) — chạy SONG SONG với cách dịch thủ công, không thay nó.

Quy trình cho một video (sau lượt 1, khi đang "Chờ bản dịch"):
  0. Bỏ qua các câu fen đã tự dịch (file của fen / sửa trên giao diện luôn thắng AI).
  1. Bảng nhân vật THEO BỘ PHIM (2.7, bang_nhan_vat.py): tập đầu AI đọc TOÀN BỘ lời thoại, lập bảng tên Hán-Việt,
     giới tính, thân phận, quan hệ, ai gọi ai là gì; tập sau dùng lại, chỉ bổ sung người mới. Thủ công: tập đầu chờ
     fen duyệt bảng (cho_duyet=True). Bảng dùng cho video này chép vào dich_ai/ho_so.json + bang_da_dung.json.
  2. Dịch theo lô (mặc định 60 câu), kèm hồ sơ + 5 câu trước làm ngữ cảnh. Thiếu câu thì gửi lại riêng câu thiếu.
     Lưu từng lô (dich_ai/lo_NNN.json): tắt ngang / bấm Dừng rồi dịch lại thì không tốn tiền dịch lại lô đã xong.
  3. Sửa câu lỗi (tầng 2): câu quá số tiếng tối đa, còn chữ Hán, chưa dịch được, SAI XƯNG HÔ (gọi người nghe nữ là
     "anh", đổi cách gọi qua lại, khác bảng) -> gửi riêng cho AI tầng 2. Sửa rồi vẫn sai xưng hô -> "Cần xem".
  4. Ghi '<tên> [VDxxxx] - AI dich.xlsx' vào '2. Da dich'. Từ đây bộ nhận bản dịch xử lý y như file fen tự lưu.

AI tầng 1 lỗi hẳn (key sai, hết tiền / hết lượt, không còn model) -> tự chuyển sang AI dự phòng cho phần còn lại.

KEY: chỉ nằm trong bi_mat.yaml cạnh config.yaml trên máy fen, đọc lại ở MỖI lần gọi (đổi key trên giao diện có tác
dụng ngay), chỉ gửi tới đúng nhà cung cấp, không bao giờ ghi vào nhật ký / thông báo lỗi.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

import yaml

from .bang_cau import chuan_hoa_loi_doc, dem_so_tieng, so_tieng_toi_da, toc_do_giong
from .fileops import ghi_nguyen_tu, thu_lai

# ---------------- nhà cung cấp & các AI có sẵn ----------------
NHA = {
    "anthropic": {"ten": "Anthropic (Claude)", "kieu": "anthropic", "goc": "https://api.anthropic.com/v1",
                  "khoa": "anthropic_api_key", "lay_key": "https://console.anthropic.com"},
    "openai": {"ten": "OpenAI (ChatGPT)", "kieu": "openai", "goc": "https://api.openai.com/v1",
               "khoa": "openai_api_key", "lay_key": "https://platform.openai.com/api-keys"},
    "deepseek": {"ten": "DeepSeek", "kieu": "openai", "goc": "https://api.deepseek.com",
                 "khoa": "deepseek_api_key", "lay_key": "https://platform.deepseek.com"},
    "gemini": {"ten": "Google Gemini", "kieu": "openai",
               "goc": "https://generativelanguage.googleapis.com/v1beta/openai",
               "khoa": "gemini_api_key", "lay_key": "https://aistudio.google.com/apikey"},
    "groq": {"ten": "Groq", "kieu": "openai", "goc": "https://api.groq.com/openai/v1",
             "khoa": "groq_api_key", "lay_key": "https://console.groq.com/keys"},
}
# gia = [USD / 1 triệu token gửi, USD / 1 triệu token nhận] — giá niêm yết tra ngày 09/12/2026, chỉ để ƯỚC chi phí.
# them = tham số thêm (máy chủ không nhận thì tự gửi lại không kèm).
MAU_AI = {
    # Claude tự "nghĩ" trước khi trả lời, phần nghĩ tính vào giới hạn độ dài -> cho nghĩ ít (effort low)
    "claude_haiku": {"ten": "Claude Haiku 5.5", "nha": "anthropic", "model": "claude-haiku-5-5", "gia": [0.10, 0.50],
                     "them": {"output_config": {"effort": "low"}}},
    "claude_sonnet": {"ten": "Claude Sonnet 5.5", "nha": "anthropic", "model": "claude-sonnet-5-5", "gia": [2.0, 10.0],
                      "them": {"output_config": {"effort": "low"}}},
    "gpt_luna": {"ten": "ChatGPT GPT-6 Luna", "nha": "openai", "model": "gpt-6-luna", "gia": [0.10, 0.50],
                 "them": {"reasoning_effort": "low"}},
    "deepseek_flash": {"ten": "DeepSeek Flash", "nha": "deepseek", "model": "deepseek-flash", "gia": [0.30, 1.20]},
    "gemini_flash_lite": {"ten": "Gemini 3.1 Flash-Lite", "nha": "gemini", "model": "gemini-3.1-flash-lite",
                          "gia": [0.25, 1.50], "them": {"reasoning_effort": "low"}},
    "gemini_flash": {"ten": "Gemini 3.5 Flash", "nha": "gemini", "model": "gemini-3.5-flash", "gia": [1.50, 9.00],
                     "them": {"reasoning_effort": "low"}},
}
TOI_DA_TOKEN_CLAUDE = 16000    # độ dài tối đa một câu trả lời của Claude (gồm cả phần nghĩ)
MAC_DINH = {
    "che_do": "thu_cong",       # thu_cong = như trước (fen tự dịch) · tu_dong = video mới tự gửi AI dịch
    "tang_1": "",               # mã AI dịch chính; "" = AI đầu tiên đã có key theo thứ tự UU_TIEN
    "tang_2": "",               # AI sửa câu lỗi; "" = cùng AI tầng 1 · "khong" = không sửa
    "du_phong": "",             # AI thay thế khi tầng 1 lỗi hẳn; "" = không có
    "so_cau_moi_lo": 60,        # 25/12: đoạn khoảng chừng này câu (2/3 tới 4/3), cắt ở chỗ im lặng lâu nhất
    "chot_nguoi_noi": True,     # 25/12: lượt riêng chốt ai nói với ai (theo đoạn) rồi mới dịch
    "muc_nghi_nguoi_noi": "medium",   # mức "nghĩ" của AI ở lượt chốt người nói (low / medium / high)
    "chong_cua_so": 20,         # lượt chốt người nói: mỗi đoạn hỏi lại 20 câu cuối của đoạn trước để so
    "xem_lai_nguoi_noi": True,  # 25/12 đợt 3: AI sửa câu lỗi (tầng 2) xem lại cả cảnh quanh câu nghi người nói
    "tran_xem_lai": 300,        # tối đa chừng này câu nghi mỗi video được gửi xem lại; phần vượt -> "Cần xem"
    "so_viec_cung_luc": 2,      # số video được AI dịch cùng lúc (không chiếm lượt xử lý video)
    "so_chu_moi_phan_bang": 6000,   # lập bảng nhân vật: mỗi lần gửi AI tối đa chừng này chữ Hán lời thoại
    "duyet_bang_truoc": True,   # thủ công: tập đầu của phim chờ fen duyệt bảng nhân vật rồi mới dịch
    "cho_loi_giay": [5, 15, 30, 60],   # lỗi mạng / máy chủ AI quá tải: chờ rồi thử lại
    "cac_ai": {},               # đè model / giá / tham số của từng AI: {gpt_luna: {model: "...", gia: [..]}}
    "goc_rieng": {},            # đè địa chỉ máy chủ theo nhà cung cấp (chỉ dùng để kiểm thử)
}
UU_TIEN = ["claude_haiku", "gpt_luna", "deepseek_flash", "gemini_flash_lite", "gemini_flash", "claude_sonnet"]
TEN_FILE_AI = " - AI dich"
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")

MAU_BI_MAT = """# KEY BÍ MẬT CỦA VIETDUB — KHÔNG gửi file này qua chat, KHÔNG đưa lên GitHub, KHÔNG chia sẻ cho ai.
# Nhập key trên trang Cài đặt của VietDub (mục "Dịch bằng AI") là được, không cần sửa tay file này.
"""

PROMPT_HO_SO = """Bạn là trưởng nhóm biên dịch phim Trung Quốc sang tiếng Việt để lồng tiếng.
Đọc lời thoại tiếng Trung bên dưới (toàn bộ lời thoại, hoặc phần đầu nếu phim dài) và lập BẢNG NHÂN VẬT / HỒ SƠ PHIM.
Chưa dịch câu nào.
1. boi_canh: "hiện đại" | "cổ trang" | "dân quốc" | "xuyên không" | "khác".
2. the_loai: chọn từ [cung đình, gia đấu, quyền thần, giang hồ, tiên hiệp, trùng sinh, ngôn tình, gia đình, hình sự, hài, khác]; được chọn nhiều.
3. thoi_dai: triều đại/thời kỳ + BẰNG CHỨNG là từ ngữ trong lời thoại hoặc tên phim (vd 官家 → Tống). Không đủ bằng chứng thì ghi "không rõ", không được đoán.
4. nhan_vat: [{ten_trung, ten_han_viet, ten_goi_khac, gioi_tinh, than_phan, quan_he}]. ten_han_viet BẮT BUỘC là âm
   Hán-Việt viết hoa từng chữ (vd 陈长命 → Trần Trường Mệnh, 李都督 → Lý đô đốc). TUYỆT ĐỐI không dùng phiên âm pinyin.
   ten_goi_khac: các cách người khác gọi nhân vật này bằng CHỮ TRUNG đúng như trong lời thoại, cách nhau bởi dấu phẩy
   (vd "王爷, 殿下, 沈郎"); chỉ ghi cách gọi dùng riêng cho người này, không ghi từ chung cho nhiều người.
   gioi_tinh: "nam" | "nữ" | "không rõ" — xét KỸ bằng chứng: 她/他 trong lời thoại, cách người khác gọi (姐/妹/姑娘/
   小姐/夫人/娘子 → nữ; 哥/兄/公子/少爷/夫君/相公 → nam), chức tước (公主, 皇后 → nữ; 王爷, 皇上 → nam). Không chắc
   thì ghi "không rõ", không được đoán. quan_he: quan hệ với nhân vật khác (vd "con gái của Lý Thừa tướng").
5. xung_ho: [{nguoi_noi, nguoi_nghe, tu_xung, goi_doi_phuong}] — mọi cặp nhân vật có nói chuyện với nhau; nguoi_noi /
   nguoi_nghe ghi đúng ten_han_viet (tên Việt, KHÔNG ghi chữ Hán); tu_xung / goi_doi_phuong viết bằng tiếng Việt, theo quy tắc xưng hô bên dưới,
   khớp giới tính và vai vế (người nghe là nữ thì không gọi anh / huynh / chàng...).
6. thuat_ngu: [{zh, vi}] — địa danh, chức tước, môn phái... dùng cách gọi Hán-Việt quen thuộc (vd 锦衣卫 → Cẩm Y Vệ).
QUY TẮC XƯNG HÔ: phim cổ trang giữ Hán-Việt cho tước vị, chức quan và xưng hô cung đình / quan trường đúng triều đại
(hoàng đế: trẫm; phi tần: bổn cung, thần thiếp; thời Tống gọi vua là quan gia, thời Minh/Thanh là bệ hạ); lời nói thường
ngày Việt hóa cho dễ hiểu (ta, ngươi, huynh, muội, cha, mẹ...). Phim hiện đại dùng xưng hô hiện đại (tôi, anh, em...).
Chỉ trả về một đối tượng JSON với đúng các khóa trên, không thêm chữ nào khác."""

PROMPT_BO_SUNG = """Bạn là trưởng nhóm biên dịch phim Trung Quốc sang tiếng Việt để lồng tiếng.
Đã có BẢNG NHÂN VẬT HIỆN CÓ của phim (bên dưới). Đọc tiếp phần lời thoại tiếng Trung và tìm những gì bảng CHƯA có.
Chưa dịch câu nào. KHÔNG sửa, không lặp lại mục đã có trong bảng.
Trả về JSON {"nhan_vat": [...], "xung_ho": [...], "thuat_ngu": [...]} — chỉ các mục MỚI, cùng cấu trúc với bảng:
nhan_vat {ten_trung, ten_han_viet (âm Hán-Việt, không pinyin), ten_goi_khac (các cách người khác gọi người này bằng
chữ Trung đúng như lời thoại, cách nhau dấu phẩy), gioi_tinh ("nam" | "nữ" | "không rõ", xét 她/他 và cách người khác
gọi, không chắc thì "không rõ"), than_phan, quan_he}; xung_ho {nguoi_noi, nguoi_nghe (ghi ten_han_viet, không ghi chữ
Hán), tu_xung, goi_doi_phuong} khớp giới tính và vai vế; thuat_ngu {zh, vi}. Không có gì mới thì trả các danh sách rỗng.
Chỉ trả về JSON, không thêm chữ nào khác."""

PROMPT_DICH = """Bạn là biên dịch viên lồng tiếng phim Trung Quốc cho khán giả Việt Nam.
HỒ SƠ PHIM (bắt buộc tuân theo): {ho_so}
QUY TẮC:
1. Dịch thoát ý, nói tự nhiên khi đọc thành tiếng; hạn chế tối đa ẩn dụ, điển tích — nói thẳng ý thật của câu.
2. Giọng văn và xưng hô theo BỐI CẢNH trong hồ sơ:
   - Cổ trang: giữ Hán-Việt cho tước vị, chức quan, xưng hô cung đình / quan trường, đúng triều đại (hoàng đế: trẫm;
     phi tần: bổn cung, thần thiếp; thời Tống gọi vua là quan gia). Lời nói thường ngày Việt hóa cho dễ hiểu
     (ta, ngươi, huynh, muội...). Không dùng từ hiện đại (thành phố, anh ấy, tôi, ok...).
   - Hiện đại: xưng hô hiện đại tự nhiên (tôi, anh, em, cậu, mình...), không dùng từ cổ.
   - Xuyên không / trùng sinh: theo ghi chú trong hồ sơ.
3. NGƯỜI NÓI, NGƯỜI NGHE: xét cả mạch hội thoại, không đoán từng câu riêng lẻ.
   - Mỗi câu có "luc" (thời điểm trong phim), "cach_truoc" (số giây im lặng tính từ câu trước) và "nguon" ("chữ" = phụ
     đề trên hình, "nghe" = chỉ nghe được). cach_truoc lớn (từ 4 giây trở lên) thường là sang cảnh khác, người nói có
     thể đổi hẳn. Hai câu liền nhau, một câu hỏi một câu đáp, thường là hai người khác nhau.
   - NGỮ CẢNH ghi người nói → người nghe của các câu trước: nối tiếp cuộc nói chuyện đó. CÂU SAU cho biết mạch chuyện
     phía sau (không dịch).
   - Người được gọi trong câu (tên, chức tước, ten_goi_khac trong hồ sơ) thường là người nghe, không phải người nói.
   - nguoi_noi / nguoi_nghe ghi ĐÚNG ten_han_viet trong hồ sơ, bằng chữ Việt, KHÔNG ghi chữ Hán. Câu nào cũng phải
     có nguoi_noi; nhân vật không có trong hồ sơ thì ghi vai (vd "lính canh", "thái giám"); thật sự không đoán được
     mới để "". Dùng đúng bảng xung_ho; cặp chưa có thì suy theo thân phận, giữ nhất quán suốt phim.
   GIỚI TÍNH theo hồ sơ: người nghe là nữ thì KHÔNG gọi anh / huynh / chàng / công tử; là nam thì KHÔNG gọi cô / chị /
   nàng / muội / cô nương. Người nói là nam thì không tự xưng muội / thần thiếp / tiểu nữ; là nữ thì không xưng huynh /
   đệ / tại hạ.
   Ghi "xung" = từ tự xưng có trong câu vi (vd "ta", "muội"), "goi" = từ gọi người nghe có trong câu vi (vd "huynh",
   "cô nương"); câu không có thì để "".
4. Tên người, địa danh, chức tước: viết ĐÚNG như hồ sơ, bằng âm Hán-Việt, không dùng pinyin.
5. Mỗi câu KHÔNG vượt so_tieng_toi_da (số chữ cách nhau bởi dấu cách); thiếu chỗ thì bỏ từ đệm, giữ ý chính.
6. Từ lặp (好好好, 走走走): dịch một lần, trừ khi lặp có nghĩa.
7. Viết cho máy đọc: số viết bằng chữ (5万 → năm vạn), không ngoặc, không chú thích, không viết tắt, không emoji,
   không ghi tên người nói.
8. Lời Trung do máy nhận dạng nên CÓ THỂ SAI chữ: suy theo ngữ cảnh mà dịch đúng ý.
9. Không sót chữ Hán. Đủ mọi id, không gộp hay tách câu.
10. Câu KHÔNG phải lời thoại (chữ watermark / logo kênh, quảng cáo chèn giữa phim, chữ máy đọc nhầm): vi ghi đúng
    "[BỎ]" — máy sẽ không lồng tiếng câu đó. Câu lẫn chữ watermark thì bỏ phần watermark, chỉ dịch lời thoại.
11. Câu có sẵn nguoi_noi / nguoi_nghe trong mục CẦN DỊCH: đã được xác định ở bước trước, DÙNG ĐÚNG như vậy để chọn
    xưng hô và ghi lại y nguyên. Chỉ khi lời thoại cho thấy CHẮC CHẮN là người khác nói thì mới ghi người khác.
Chỉ trả về JSON: {{"lines":[{{"id":0,"nguoi_noi":"","nguoi_nghe":"","xung":"","goi":"","vi":""}}]}}"""

PROMPT_NGUOI_NOI = """Bạn là trợ lý biên tập phim Trung Quốc. Việc DUY NHẤT của bạn: xác định AI NÓI và nói VỚI AI ở
từng câu thoại trong mục CẦN XÁC ĐỊNH NGƯỜI NÓI. Không dịch.
DANH SÁCH NHÂN VẬT (tên Hán-Việt, tên Trung, tên gọi khác, giới tính, thân phận, quan hệ): {nhan_vat}
CÁCH XÉT:
- Đọc cả đoạn như một cảnh phim, theo dõi cuộc nói chuyện từ đầu tới cuối, không đoán từng câu riêng lẻ.
- "luc" là thời điểm trong phim, "cach_truoc" là số giây im lặng tính từ câu trước. Im lặng từ 4 giây trở lên thường
  là sang cảnh khác, người nói có thể đổi hẳn. "nguon": "chữ" = phụ đề trên hình, "nghe" = chỉ nghe được (chữ có thể sai).
- Câu hỏi và câu đáp liền nhau thường là hai người khác nhau. Người được gọi trong câu (tên, chức tước, tên gọi khác)
  thường là NGƯỜI NGHE, không phải người nói. Cách tự xưng (本王, 朕, 臣妾, 奴婢, 在下...) cho biết thân phận người nói.
- NGỮ CẢNH TRƯỚC ghi ai nói với ai ở các câu ngay trước: nối tiếp từ đó. CÂU SAU chỉ để biết mạch chuyện.
- nguoi_noi / nguoi_nghe ghi ĐÚNG tên Hán-Việt trong danh sách, bằng chữ Việt, KHÔNG ghi chữ Hán. Người không có
  trong danh sách thì ghi vai (vd "lính canh", "thái giám", "mọi người"). Thật sự không biết thì để "".
- "chac": "cao" khi lời thoại / ngữ cảnh cho thấy rõ; "thấp" khi phải đoán.
Chỉ trả về JSON: {{"lines":[{{"id":0,"nguoi_noi":"","nguoi_nghe":"","chac":"cao"}}]}} — đủ mọi id trong CẦN XÁC ĐỊNH NGƯỜI NÓI."""

PROMPT_XEM_LAI = """Bạn là biên tập viên lồng tiếng phim Trung Quốc sang tiếng Việt, xem lại các câu NGHI GHI NHẦM
NGƯỜI NÓI. HỒ SƠ PHIM: {ho_so}
Mục CẢNH là cả đoạn phim quanh các câu nghi, mỗi dòng: id, thời điểm, (người nói → người nghe đang ghi), lời Trung
=> lời Việt. Đọc cả cảnh như xem phim: theo dõi ai đang nói chuyện với ai, câu hỏi - câu đáp, ai được gọi tên.
Với từng câu trong mục CẦN XEM LẠI (trường ly_do cho biết vì sao nghi):
- Xác định lại nguoi_noi / nguoi_nghe cho đúng (ghi đúng ten_han_viet trong hồ sơ, chữ Việt, không chữ Hán).
- Nếu người nói / người nghe đổi thì viết lại câu vi cho xưng hô khớp người nói thật; nếu không đổi thì giữ nguyên vi.
- Câu vi KHÔNG vượt so_tieng_toi_da, không chữ Hán, số viết bằng chữ, không ngoặc / chú thích.
"xung" = từ tự xưng có trong câu vi, "goi" = từ gọi người nghe có trong câu vi (không có thì "").
Chỉ trả về JSON: {{"lines":[{{"id":0,"nguoi_noi":"","nguoi_nghe":"","xung":"","goi":"","vi":""}}]}}"""

PROMPT_SUA = """Bạn là biên tập viên lồng tiếng phim Trung Quốc sang tiếng Việt.
HỒ SƠ PHIM: {ho_so}
Các câu trong mục CẦN SỬA bị lỗi (ghi ở trường loi): quá số tiếng tối đa, còn chữ Hán, chưa có bản dịch, hoặc SAI
XƯNG HÔ (gọi sai giới tính người nghe, tự xưng sai giới tính người nói, gọi khác bảng xung_ho, đổi cách gọi qua lại).
Câu SAI XƯNG HÔ: TRƯỚC HẾT xem lại nguoi_noi / nguoi_nghe đã ghi có đúng không, dựa vào NGỮ CẢNH (ghi rõ ai nói với
ai ở các câu trước và sau) và lời Trung. Lỗi thường gặp nhất là GHI NHẦM NGƯỜI NÓI chứ không phải dịch sai: nếu người
nói / người nghe ghi nhầm thì sửa nguoi_noi / nguoi_nghe cho đúng, và GIỮ NGUYÊN câu vi nếu câu vi đã đúng với người
nói thật. Chỉ viết lại câu vi khi người nói / người nghe đã đúng mà câu vi xưng hô sai.
Viết lại từng câu (câu cần viết lại): giữ ý chính, dịch thoát ý, xưng hô đúng hồ sơ và đúng giới tính trong bảng nhan_vat, KHÔNG vượt
so_tieng_toi_da (số chữ cách nhau bởi dấu cách), không chữ Hán, số viết bằng chữ, không ngoặc / chú thích.
Mục NGỮ CẢNH chỉ để tham khảo, không sửa. nguoi_noi / nguoi_nghe ghi đúng ten_han_viet; "xung" = từ tự xưng có trong
câu vi, "goi" = từ gọi người nghe có trong câu vi (không có thì "").
Chỉ trả về JSON: {{"lines":[{{"id":0,"nguoi_noi":"","nguoi_nghe":"","xung":"","goi":"","vi":""}}]}}"""


class LoiAI(Exception):
    """loai: key | het_luot | model | mang | tu_choi | bi_cat | bang_trong | khac | dung

    bi_cat = câu trả lời bị cắt vì quá dài (vẫn tốn tiền: vao/ra = số token đã dùng)."""

    def __init__(self, thong_bao: str, loai: str = "khac", vao: int = 0, ra: int = 0):
        super().__init__(thong_bao)
        self.thong_bao, self.loai, self.vao, self.ra = thong_bao, loai, vao, ra


# ---------------- cấu hình, key ----------------
def cau_hinh(cfg: dict) -> dict:
    return {**MAC_DINH, **(cfg.get("dich_ai") or {})}


def f_bi_mat(cfg: dict) -> Path:
    return Path(cfg["_root"]) / "bi_mat.yaml"


def doc_bi_mat(cfg: dict) -> dict:
    try:
        d = yaml.safe_load(f_bi_mat(cfg).read_text(encoding="utf-8")) or {}
        return d if isinstance(d, dict) else {}
    except (OSError, yaml.YAMLError):
        return {}


def lay_key(cfg: dict, nha: str) -> str:
    return str(doc_bi_mat(cfg).get(NHA[nha]["khoa"]) or "").strip()


def che_key(key: str) -> str:
    key = (key or "").strip()
    return ("••••" + key[-4:]) if len(key) >= 8 else ("••••" if key else "")


def ghi_key(cfg: dict, nha: str, key: str) -> None:
    """Ghi / xóa (key rỗng) key của một nhà cung cấp vào bi_mat.yaml; giữ nguyên các key khác."""
    if nha not in NHA:
        raise ValueError(f"Không có nhà cung cấp '{nha}'")
    key = re.sub(r"\s+", "", key or "")
    d = doc_bi_mat(cfg)
    if key:
        d[NHA[nha]["khoa"]] = key
    else:
        d.pop(NHA[nha]["khoa"], None)
    p = f_bi_mat(cfg)
    tam = p.with_name(p.name + ".dang_ghi")
    tam.write_text(MAU_BI_MAT + yaml.safe_dump(d, allow_unicode=True, sort_keys=True), encoding="utf-8")
    os.replace(tam, p)


def thong_tin_ai(cfg: dict, ma: str) -> dict:
    """Thông tin một AI (mẫu có sẵn + phần fen đè trong cấu hình)."""
    ch = cau_hinh(cfg)
    if ma not in MAU_AI and ma not in (ch.get("cac_ai") or {}):
        raise LoiAI(f"Không có AI '{ma}' trong danh sách", "khac")
    tt = {**MAU_AI.get(ma, {}), **((ch.get("cac_ai") or {}).get(ma) or {})}
    tt["ma"] = ma
    return tt


def ds_ai(cfg: dict) -> list[str]:
    ch = cau_hinh(cfg)
    return list(MAU_AI) + [m for m in (ch.get("cac_ai") or {}) if m not in MAU_AI]


def co_key(cfg: dict, ma: str) -> bool:
    try:
        return bool(lay_key(cfg, thong_tin_ai(cfg, ma)["nha"]))
    except (LoiAI, KeyError):
        return False


def chon_ai(cfg: dict) -> dict:
    """{'tang_1', 'tang_2' (hoặc None), 'du_phong' (hoặc None), 'loi'} — loi khác rỗng = chưa dịch AI được."""
    ch = cau_hinh(cfg)
    t1 = ch.get("tang_1") or next((m for m in UU_TIEN if co_key(cfg, m)), "")
    if not t1:
        return {"tang_1": None, "tang_2": None, "du_phong": None,
                "loi": "Chưa có key AI nào — vào Cài đặt → Dịch bằng AI để nhập key."}
    if not co_key(cfg, t1):
        return {"tang_1": None, "tang_2": None, "du_phong": None,
                "loi": f"AI dịch chính ({thong_tin_ai(cfg, t1).get('ten', t1)}) chưa có key — vào Cài đặt để nhập."}
    t2 = ch.get("tang_2") or t1
    t2 = None if t2 == "khong" else (t2 if co_key(cfg, t2) else t1)
    dp = ch.get("du_phong") or None
    dp = dp if dp and dp != t1 and co_key(cfg, dp) else None
    return {"tang_1": t1, "tang_2": t2, "du_phong": dp, "loi": ""}


# ---------------- gọi AI qua mạng ----------------
def _thong_bao_http(e: urllib.error.HTTPError) -> str:
    try:
        noi = e.read().decode("utf-8", "replace")
        try:
            obj = json.loads(noi)
            if isinstance(obj, list) and obj:
                obj = obj[0]
            if isinstance(obj, dict):
                er = obj.get("error")
                noi = (er.get("message") if isinstance(er, dict) else er) or obj.get("message") or noi
        except ValueError:
            pass
    except Exception:
        noi = ""
    return re.sub(r"\s+", " ", str(noi))[:300]


def _post(url: str, headers: dict, body: dict, cho: float) -> dict:
    """POST JSON. cho = số giây chờ tối đa cho một lần gọi."""
    req = urllib.request.Request(url, method="POST", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": "VietDubAuto", **headers})
    with urllib.request.urlopen(req, timeout=cho) as r:
        return json.loads(r.read().decode("utf-8"))


# hết tiền / hết lượt trong ngày (khác với chạm giới hạn lượt/phút — cái đó chờ là hết)
_HET_LUOT = ("insufficient", "balance", "credit", "billing", "per day", "perday", "daily", "payment")


class MayAI:
    """Một AI cụ thể. goi() trả (chữ trả về, token gửi, token nhận); lỗi -> LoiAI (key không bao giờ lọt ra ngoài)."""

    def __init__(self, cfg: dict, ma: str, dung: threading.Event | None = None,
                 ghi: Callable[[str], None] | None = None):
        self.cfg, self.ma = cfg, ma
        self.tt = thong_tin_ai(cfg, ma)
        self.nha = NHA[self.tt["nha"]]
        ch = cau_hinh(cfg)
        self.goc = str((ch.get("goc_rieng") or {}).get(self.tt["nha"]) or self.nha["goc"]).rstrip("/")
        self.cho_loi = [float(x) for x in (ch.get("cho_loi_giay") or [5])]
        self.dung = dung or threading.Event()
        self.ghi = ghi or (lambda s: None)
        self.cho_toi_da = 300.0

    @property
    def ten(self) -> str:
        return self.tt.get("ten") or self.ma

    def _cho(self, giay: float) -> None:
        if self.dung.wait(max(0.0, giay)):
            raise LoiAI("Đã dừng", "dung")

    def _gui(self, key: str, he_thong: str, nguoi: str, them: dict, json_mode: bool) -> tuple[str, int, int]:
        model = self.tt["model"]
        if self.nha["kieu"] == "anthropic":
            body = {"model": model, "max_tokens": TOI_DA_TOKEN_CLAUDE, "system": he_thong,
                    "messages": [{"role": "user", "content": nguoi}], **them}
            d = _post(self.goc + "/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"}, body,
                      self.cho_toi_da)
            if d.get("stop_reason") == "refusal":
                raise LoiAI("AI từ chối dịch đoạn này", "tu_choi")
            text = "".join(b.get("text", "") for b in d.get("content") or [] if b.get("type") == "text")
            u = d.get("usage") or {}
            vao, ra = int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
            if d.get("stop_reason") == "max_tokens":
                raise LoiAI(f"{self.ten}: câu trả lời bị cắt vì quá dài ({ra:,} token)", "bi_cat", vao, ra)
            return text, vao, ra
        body = {"model": model, "messages": [{"role": "system", "content": he_thong},
                                             {"role": "user", "content": nguoi}], **them}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        d = _post(self.goc + "/chat/completions", {"Authorization": f"Bearer {key}"}, body, self.cho_toi_da)
        ch = (d.get("choices") or [{}])[0]
        msg = ch.get("message") or {}
        if msg.get("refusal") or (ch.get("finish_reason") == "content_filter" and not msg.get("content")):
            raise LoiAI("AI từ chối dịch đoạn này", "tu_choi")
        u = d.get("usage") or {}
        vao, ra = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
        if ch.get("finish_reason") == "length":
            raise LoiAI(f"{self.ten}: câu trả lời bị cắt vì quá dài ({ra:,} token)", "bi_cat", vao, ra)
        return str(msg.get("content") or ""), vao, ra

    def goi(self, he_thong: str, nguoi: str, json_mode: bool = True, muc_nghi: str | None = None
            ) -> tuple[str, int, int]:
        them = json.loads(json.dumps(self.tt.get("them") or {}))
        if muc_nghi:                                         # 25/12: lượt chốt người nói cho AI nghĩ kỹ hơn
            if isinstance(them.get("output_config"), dict) and "effort" in them["output_config"]:
                them["output_config"]["effort"] = muc_nghi
            if "reasoning_effort" in them:
                them["reasoning_effort"] = muc_nghi
        loi_cuoi, n_loi, n_429 = "", 0, 0
        while True:
            if self.dung.is_set():
                raise LoiAI("Đã dừng", "dung")
            key = lay_key(self.cfg, self.tt["nha"])          # đọc lại mỗi lần: đổi key trên giao diện có tác dụng ngay
            if not key:
                raise LoiAI(f"Chưa có key {self.nha['ten']} (Cài đặt → Dịch bằng AI)", "key")

            def sach(s: str) -> str:                         # không bao giờ để key lọt vào thông báo
                return s.replace(key, "••••") if key else s
            try:
                return self._gui(key, he_thong, nguoi, them, json_mode)
            except urllib.error.HTTPError as e:
                tb = sach(_thong_bao_http(e))
                loi_cuoi = f"HTTP {e.code}: {tb}"
                t = tb.lower()
                if e.code in (401, 403) or "api key" in t and ("invalid" in t or "not valid" in t) \
                        or "api_key_invalid" in t:
                    raise LoiAI(f"Key {self.nha['ten']} sai, hết hạn hoặc không có quyền dùng {self.tt['model']} "
                                f"({loi_cuoi})", "key")
                if e.code == 402 or (e.code in (400, 429) and any(x in t for x in _HET_LUOT)):
                    raise LoiAI(f"{self.ten}: hết tiền / hết lượt dùng ({loi_cuoi})", "het_luot")
                if e.code == 404:
                    raise LoiAI(f"{self.nha['ten']} không còn model {self.tt['model']} ({loi_cuoi})", "model")
                if e.code == 429:
                    n_429 += 1
                    if n_429 > 6:
                        raise LoiAI(f"{self.ten}: chạm giới hạn lượt dùng quá nhiều lần ({loi_cuoi})", "het_luot")
                    m = re.search(r"retry in ([\d.]+)\s*s", t)
                    try:
                        cho = float(e.headers.get("retry-after") or (m.group(1) if m else 0) or
                                    self.cho_loi[min(n_429, len(self.cho_loi)) - 1])
                    except (TypeError, ValueError):
                        cho = self.cho_loi[-1]
                    self.ghi(f"{self.ten}: chạm giới hạn lượt/phút — chờ {cho:.0f} giây rồi gửi lại")
                    self._cho(min(cho, 90.0))
                    continue
                if e.code == 400 and them:
                    self.ghi(f"{self.ten}: máy chủ không nhận tham số {', '.join(them)} — gửi lại không kèm")
                    them = {}
                    continue
                if e.code == 400 and json_mode and self.nha["kieu"] == "openai":
                    self.ghi(f"{self.ten}: máy chủ không nhận chế độ JSON — gửi lại không kèm")
                    json_mode = False
                    continue
                if e.code >= 500 and n_loi < len(self.cho_loi):
                    self.ghi(f"{self.ten}: máy chủ AI lỗi {e.code} — chờ {self.cho_loi[n_loi]:.0f} giây rồi thử lại")
                    self._cho(self.cho_loi[n_loi])
                    n_loi += 1
                    continue
                raise LoiAI(f"{self.ten}: {loi_cuoi}", "mang" if e.code >= 500 else "khac")
            except LoiAI:
                raise
            except (urllib.error.URLError, OSError, ValueError) as e:
                loi_cuoi = sach(f"lỗi mạng: {e}")
                if n_loi < len(self.cho_loi):
                    self.ghi(f"{self.ten}: {loi_cuoi} — chờ {self.cho_loi[n_loi]:.0f} giây rồi thử lại")
                    self._cho(self.cho_loi[n_loi])
                    n_loi += 1
                    continue
                raise LoiAI(f"{self.ten}: {loi_cuoi}", "mang")


def thu_ket_noi(cfg: dict, ma: str) -> dict:
    """Nút 'Thử kết nối' trên Cài đặt: gửi một câu ngắn."""
    may = MayAI(cfg, ma)
    may.cho_loi, may.cho_toi_da = may.cho_loi[:1], 60.0
    t0 = time.time()
    try:
        text, vao, ra = may.goi('Dịch câu tiếng Trung sang tiếng Việt. Chỉ trả về JSON {"vi": "<bản dịch>"}.',
                                "陛下，臣有要事禀报。", json_mode=True)
    except LoiAI as e:
        return {"ok": False, "loi": e.thong_bao}
    obj = _json_tu(text)
    vi = str(obj.get("vi") if isinstance(obj, dict) else text).strip()[:200]
    return {"ok": True, "tra_loi": vi, "giay": round(time.time() - t0, 1), "token_gui": vao, "token_nhan": ra}


TOI_THIEU_CHU_CHIA = 300      # phần lời thoại ngắn hơn thế thì không chia đôi nữa


def _bang_trong(bang: dict) -> bool:
    """Bảng chưa có nhân vật nào và fen chưa duyệt (fen đã duyệt bảng trống thì để nguyên)."""
    return not bang.get("nhan_vat") and bang.get("trang_thai") != "da_duyet"


def _ly_do_hong(text: str) -> str:
    """Mô tả ngắn câu trả lời không đọc được, để ghi Nhật ký."""
    t = re.sub(r"\s+", " ", text or "").strip()
    if not t:
        return "trả về rỗng"
    return f"trả về {len(text):,} ký tự không đọc được, mở đầu: «{t[:60]}»"


def _json_tu(text: str):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    for thu in (text, (re.search(r"\{.*\}", text, re.S) or [None])[0]):
        if thu:
            try:
                return json.loads(thu)
            except ValueError:
                continue
    return None


def _dong_tra_ve(obj) -> dict[int, dict]:
    out: dict[int, dict] = {}
    ds = obj.get("lines") if isinstance(obj, dict) else obj if isinstance(obj, list) else None
    for it in ds or []:
        if not isinstance(it, dict):
            continue
        try:
            i = int(str(it.get("id", "")).strip())
        except ValueError:
            continue
        vi = re.sub(r"\s+", " ", str(it.get("vi") or "")).strip()
        if vi:
            out[i] = {"vi": vi, "nguoi_noi": str(it.get("nguoi_noi") or "").strip(),
                      "nguoi_nghe": str(it.get("nguoi_nghe") or "").strip(),
                      "xung": str(it.get("xung") or "").strip(), "goi": str(it.get("goi") or "").strip()}
    return out


_KHOA_PHIM: dict[str, threading.Lock] = {}
_KHOA_PHIM_CHUNG = threading.Lock()


def _khoa_phim(khoa: str) -> threading.Lock:
    with _KHOA_PHIM_CHUNG:
        return _KHOA_PHIM.setdefault(khoa, threading.Lock())


def la_file_ai(ten: str) -> bool:
    return TEN_FILE_AI.lower() in str(ten or "").lower()


def _doc_json(p: Path, mac_dinh):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return mac_dinh


def nap_ket_qua_ai(d: Path) -> dict[int, dict]:
    """Bản dịch AI hiện có của một video: các lô + câu đã sửa + câu đã xem lại người nói + câu dịch lại (de.json)."""
    ket_qua: dict[int, dict] = {}
    for f in sorted(Path(d).glob("lo_*.json")):
        ket_qua.update({int(i): x for i, x in ((_doc_json(f, {}) or {}).get("ket_qua") or {}).items()})
    for k, x in ((_doc_json(Path(d) / "sua.json", {}) or {}).get("da_sua") or {}).items():
        moi = x if isinstance(x, dict) else {"vi": x}
        ket_qua[int(k)] = {**ket_qua.get(int(k), {}), **moi, "da_sua": True}
    for k, x in ((_doc_json(Path(d) / "xem_lai.json", {}) or {}).get("ket_qua") or {}).items():   # đợt 3
        if isinstance(x, dict):
            ket_qua[int(k)] = {**ket_qua.get(int(k), {}), **x}
    for i, x in (_doc_json(Path(d) / "de.json", {}) or {}).items():
        if isinstance(x, dict) and x.get("vi"):
            ket_qua[int(i)] = {**ket_qua.get(int(i), {}), **x}
    return ket_qua


def cau_can_dich_lai(tm: Path, bang: dict) -> list[int]:
    """Câu AI đã dịch của video (thư mục tạm tm) cần dịch lại khi bảng nhân vật thành 'bang': câu dính nhân vật /
    cặp xưng hô / thuật ngữ đã đổi so với bảng lúc dịch, và câu còn sai xưng hô theo bảng mới. Câu fen tự dịch: bỏ."""
    from . import bang_nhan_vat as bnv
    d = Path(tm) / "dich_ai"
    if not any(d.glob("lo_*.json")):
        return []
    nhan = _doc_json(Path(tm) / "ban_dich_nhan.json", {}) or {}
    cua_fen = {int(k) for k, x in (nhan.get("cau") or {}).items() if x.get("vi") and not la_file_ai(x.get("file", ""))}
    ai = {i: x for i, x in nap_ket_qua_ai(d).items() if i not in cua_fen}
    zh = {int(c["id"]): str(c.get("zh") or "") for c in (_doc_json(Path(tm) / "cau.json", []) or [])}
    cu = _doc_json(d / "bang_da_dung.json", None) or bnv.bang_moi("")
    moi = bnv.ho_so(bang)
    ids = set(bnv.cau_bi_anh_huong(cu, moi, ai, zh)) | set(bnv.kiem_xung_ho(moi, ai))
    ids |= {int(i) for i in (_doc_json(d / "dich_lai_doan.json", {}) or {})}    # đợt 3: đoạn fen chọn lại người nói
    return sorted(ids & set(ai) & set(zh))


def nguoi_noi_fen_chon(tm: Path) -> dict[int, dict]:
    """Người nói / người nghe fen chọn trên trang video (Cần xem theo đoạn), chờ AI dịch lại."""
    d = _doc_json(Path(tm) / "dich_ai" / "dich_lai_doan.json", {}) or {}
    return {int(i): x for i, x in d.items() if isinstance(x, dict)}


def ghi_nguoi_noi_fen_chon(tm: Path, chon: dict[int, dict]) -> int:
    """Lưu lựa chọn của fen (thêm vào phần đang chờ). Trả số câu đang chờ dịch lại."""
    d = Path(tm) / "dich_ai"
    d.mkdir(parents=True, exist_ok=True)
    cu = {str(i): x for i, x in nguoi_noi_fen_chon(tm).items()}
    for i, x in chon.items():
        noi = re.sub(r"\s+", " ", str((x or {}).get("nguoi_noi") or "")).strip()[:60]
        nghe = re.sub(r"\s+", " ", str((x or {}).get("nguoi_nghe") or "")).strip()[:60]
        if noi:
            cu[str(int(i))] = {"nguoi_noi": noi, "nguoi_nghe": nghe}
    ghi_nguyen_tu(d / "dich_lai_doan.json", json.dumps(cu, ensure_ascii=False, indent=1))
    return len(cu)


# ---------------- bộ máy dịch một video ----------------
class DichAI:
    def __init__(self, cfg: dict, thu_muc: Path, ten_video: str, ma: str, dung: threading.Event | None = None,
                 bao: Callable[[str, int], None] | None = None, ghi_log: Callable[[str], None] | None = None,
                 cho_duyet: bool = False):
        """cho_duyet=True (chế độ thủ công): bảng nhân vật của phim chưa được fen duyệt thì lập bảng rồi DỪNG, chờ duyệt."""
        self.cfg, self.tm, self.ten_video, self.ma = cfg, Path(thu_muc), ten_video, ma
        self.cho_duyet = cho_duyet
        self.dung = dung or threading.Event()
        self.bao = bao or (lambda s, p: None)
        self._log = ghi_log or (lambda s: None)
        self.ch = cau_hinh(cfg)
        self.d = self.tm / "dich_ai"
        self.d.mkdir(parents=True, exist_ok=True)
        self.token: dict[str, list[int]] = {}
        self.ho_so: dict = {}
        self.bang: dict = {}
        self.bang_trong = False      # chế độ trọn gói: không lập được bảng nhân vật, vẫn dịch tiếp
        self.ma_vua_goi = ""
        self._ket_qua_truoc: dict[int, dict] = {}    # kết quả các lô trước (ngữ cảnh có ghi người nói)
        self._chot: dict[int, dict] = {}             # 25/12 đợt 2: người nói / người nghe đã chốt trước khi dịch

    # -- tiện ích --
    def _kiem_dung(self) -> None:
        """Fen bấm Dừng AI / bản dịch của fen tới: không làm tiếp, KHÔNG ghi file bản dịch (phần đã trả tiền vẫn lưu)."""
        if self.dung.is_set():
            raise LoiAI("Đã dừng", "dung")

    def ghi(self, s: str) -> None:
        dong = f"[{time.strftime('%H:%M:%S')}] {s}"
        try:
            with open(self.d / "nhat_ky.txt", "a", encoding="utf-8") as f:
                f.write(dong + "\n")
            with open(self.tm / "nhat_ky.txt", "a", encoding="utf-8") as f:
                f.write(dong + "\n")
        except OSError:
            pass
        self._log(s)

    def _doc(self, p: Path, mac_dinh):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return mac_dinh

    def _ghi_json(self, p: Path, d) -> None:
        ghi_nguyen_tu(p, json.dumps(d, ensure_ascii=False, indent=1))

    def _tinh_token(self, ma: str, vao: int, ra: int) -> None:
        if not (vao or ra) and ma not in self.token:      # lỗi không tốn token: không ghi AI này vào danh sách đã dùng
            return
        t = self.token.setdefault(ma, [0, 0])
        t[0] += vao
        t[1] += ra

    def chi_phi(self, token: dict | None = None) -> float:
        tong = 0.0
        for ma, (vao, ra) in (token or self.token).items():
            try:
                g = thong_tin_ai(self.cfg, ma).get("gia") or [0, 0]
            except LoiAI:
                g = [0, 0]
            tong += vao / 1e6 * float(g[0]) + ra / 1e6 * float(g[1])
        return tong

    # -- chọn AI, chuyển dự phòng --
    def _chuan_bi_ai(self) -> None:
        c = chon_ai(self.cfg)
        if c["loi"]:
            raise LoiAI(c["loi"], "key")
        self.ds = [c["tang_1"]] + ([c["du_phong"]] if c["du_phong"] else [])
        self.i = 0
        self.tang_2 = c["tang_2"]
        self.may = {m: MayAI(self.cfg, m, self.dung, self.ghi) for m in set(self.ds + [self.tang_2] if self.tang_2
                                                                          else self.ds)}

    @property
    def ai_dang_dung(self) -> str:
        return self.ds[self.i]

    def _goi_dich(self, he_thong: str, nguoi: str, muc_nghi: str | None = None) -> str:
        """Gọi AI dịch chính; lỗi hẳn thì chuyển sang AI dự phòng (nếu có) cho phần còn lại."""
        while True:
            ma = self.ai_dang_dung
            self.ma_vua_goi = ma
            try:
                text, vao, ra = self.may[ma].goi(he_thong, nguoi, muc_nghi=muc_nghi)
                self._tinh_token(ma, vao, ra)
                return text
            except LoiAI as e:
                self._tinh_token(ma, e.vao, e.ra)                # câu trả lời bị cắt vẫn tính tiền
                if e.loai in ("dung", "tu_choi", "bi_cat") or self.i + 1 >= len(self.ds):
                    raise
                self.i += 1
                self.ghi(f"{self.may[ma].ten} lỗi ({e.thong_bao}) — chuyển sang AI dự phòng "
                         f"{self.may[self.ai_dang_dung].ten}")

    def _goi_ai_khac(self, he_thong: str, nguoi: str, tru: str) -> tuple[str, str] | None:
        """Nhờ AI khác (dự phòng, AI sửa câu lỗi) làm lại một yêu cầu mà AI `tru` trả về hỏng.
        Trả (câu trả lời, mã AI) hoặc None nếu không còn AI nào làm được."""
        for ma in dict.fromkeys(self.ds + ([self.tang_2] if self.tang_2 else [])):
            if ma == tru:
                continue
            self.ghi(f"Nhờ {self.may[ma].ten} làm lại phần này")
            try:
                text, vao, ra = self.may[ma].goi(he_thong, nguoi)
                self._tinh_token(ma, vao, ra)
            except LoiAI as e:
                self._tinh_token(ma, e.vao, e.ra)
                if e.loai == "dung":
                    raise
                self.ghi(f"{self.may[ma].ten} cũng không làm được ({e.thong_bao})")
                continue
            return text, ma
        return None

    # -- các bước --
    def _phan_loi_thoai(self, cau: list[dict]) -> list[str]:
        """Toàn bộ lời thoại, chia phần (mỗi phần tối đa so_chu_moi_phan_bang chữ)."""
        toi_da = max(500, int(self.ch.get("so_chu_moi_phan_bang") or 6000))
        out, phan, n = [], [], 0
        for c in cau:
            zh = str(c.get("zh") or "").strip()
            if not zh:
                continue
            if phan and n + len(zh) > toi_da:
                out.append("\n".join(phan))
                phan, n = [], 0
            phan.append(zh)
            n += len(zh)
        if phan:
            out.append("\n".join(phan))
        return out

    def _lap_bang(self, cau: list[dict]) -> bool:
        """Bảng nhân vật của bộ phim: chưa có thì lập từ toàn bộ lời thoại tập này; có rồi mà tập này chưa đọc thì
        bổ sung nhân vật / cặp xưng hô mới. Trả True nếu phải dừng chờ fen duyệt bảng."""
        from . import bang_nhan_vat as bnv
        ten = bnv.ten_phim(self.ten_video)
        khoa = bnv.khoa_phim(ten)
        with _khoa_phim(khoa):                                # 2 tập cùng phim dịch cùng lúc: tập sau chờ tập đầu lập xong
            with bnv.KHOA_GHI:
                bang = bnv.doc(self.cfg, khoa)
            if bang is not None and _bang_trong(bang):
                self.ghi(f"Bảng nhân vật phim '{ten}' đang trống — lập lại từ lời thoại tập này")
                bang = None
            if bang is None or self.ma not in (bang.get("da_doc") or []):
                tam = bnv.bang_moi(ten)
                if bang is None:
                    cu = self._doc(self.d / "ho_so.json", None)   # video dịch dở từ bản trước: dùng hồ sơ cũ, không tốn tiền
                    if isinstance(cu, dict) and cu and "khoa" not in cu:
                        bnv.tron(tam, cu, False)
                        self.ghi("Dùng hồ sơ phim đã lập ở lần dịch trước làm bảng nhân vật")
                    else:
                        self._doc_loi_thoai_vao_bang(tam, cau, None)
                else:
                    self._doc_loi_thoai_vao_bang(tam, cau, bang)
                with bnv.KHOA_GHI:
                    dia = bnv.doc(self.cfg, khoa)
                    if dia is None or _bang_trong(dia):
                        bang = {**tam, "da_doc": [self.ma],
                                "phien_ban": int((dia or {}).get("phien_ban") or 0) + 1}
                        bnv.ghi(self.cfg, bang)
                        self.ghi(f"Lập bảng nhân vật phim '{ten}': {len(bang['nhan_vat'])} nhân vật, "
                                 f"{len(bang['xung_ho'])} cặp xưng hô")
                    else:
                        bang = dia
                        them = bnv.tron(bang, tam, bang.get("trang_thai") == "da_duyet")
                        bang["da_doc"] = list(dict.fromkeys((bang.get("da_doc") or []) + [self.ma]))
                        bang["phien_ban"] = int(bang.get("phien_ban") or 0) + (1 if them else 0)
                        bnv.ghi(self.cfg, bang)
                        self.ghi(f"Bảng nhân vật phim '{ten}': " + (f"thêm {them} mục mới từ tập này" if them
                                                                     else "tập này không có nhân vật mới"))
        self.bang = bang
        if bang.get("xung_ho") and bnv.chuan_ten_xung_ho(bang):     # 25/12: tên chữ Hán trong bảng xưng hô -> Hán-Việt
            with bnv.KHOA_GHI:
                dia = bnv.doc(self.cfg, khoa)
                if dia is not None and bnv.chuan_ten_xung_ho(dia):
                    bnv.ghi(self.cfg, dia)
            self.ghi(f"Bảng nhân vật phim '{ten}': đổi tên chữ Hán trong bảng xưng hô về tên Hán-Việt")
        if _bang_trong(bang):
            if self.cho_duyet:
                raise LoiAI(f"Không lập được bảng nhân vật phim '{ten}' (AI trả về không đọc được — xem Nhật ký). "
                            "Bấm 'Dịch bằng AI' để thử lại, hoặc đổi AI dịch chính trong Cài đặt.", "bang_trong")
            self.bang_trong = True
            self.ghi(f"⚠ Không lập được bảng nhân vật phim '{ten}' — vẫn dịch tiếp nhưng không có bảng. Mở trang "
                     "👥 Bảng nhân vật, bấm 'Lập lại bảng' rồi 'Dịch lại theo bảng mới'.")
        if self.cho_duyet and bang.get("trang_thai") != "da_duyet":
            ghi_nguyen_tu(self.d / "cho_duyet_bang", khoa)
            self.ghi(f"Chờ fen duyệt bảng nhân vật phim '{ten}' rồi mới dịch")
            return True
        (self.d / "cho_duyet_bang").unlink(missing_ok=True)
        self.ho_so = bnv.ho_so(bang)
        self._ghi_json(self.d / "ho_so.json", {**self.ho_so, "khoa": khoa, "ten_phim": ten,
                                               "phien_ban": bang.get("phien_ban")})
        return False

    def _doc_loi_thoai_vao_bang(self, tam: dict, cau: list[dict], bang: dict | None) -> None:
        cac_phan = self._phan_loi_thoai(cau)
        for k, phan in enumerate(cac_phan):
            self._kiem_dung()
            self.bao(f"Dịch bằng AI: lập bảng nhân vật ({k + 1}/{len(cac_phan)})", 2)
            self._doc_phan_bang(tam, phan, bang, f"{k + 1}")

    def _doc_phan_bang(self, tam: dict, phan: str, bang: dict | None, nhan: str) -> None:
        """Đọc một phần lời thoại vào bảng tạm. Câu trả lời bị cắt -> chia đôi phần đó; trả về hỏng -> nhờ AI khác."""
        from . import bang_nhan_vat as bnv
        ten_file = f"Tên file phim (gợi ý bối cảnh): {Path(self.ten_video).stem}\n\n"
        if bang is None and not tam["nhan_vat"]:
            he_thong, nguoi = PROMPT_HO_SO, ten_file + "LỜI THOẠI:\n" + phan
        else:
            hien = bnv.ho_so(bang) if bang is not None else {}
            hien = {**hien, "nhan_vat": (hien.get("nhan_vat") or []) + tam["nhan_vat"],
                    "xung_ho": (hien.get("xung_ho") or []) + tam["xung_ho"],
                    "thuat_ngu": (hien.get("thuat_ngu") or []) + tam["thuat_ngu"]}
            he_thong = PROMPT_BO_SUNG
            nguoi = (ten_file + "BẢNG NHÂN VẬT HIỆN CÓ:\n" + json.dumps(hien, ensure_ascii=False)
                     + "\n\nLỜI THOẠI (phần tiếp):\n" + phan)
        try:
            text = self._goi_dich(he_thong, nguoi)
        except LoiAI as e:
            if e.loai not in ("bi_cat", "tu_choi"):
                raise
            dong = phan.split("\n")
            if len(dong) >= 2 and len(phan) > TOI_THIEU_CHU_CHIA:
                self.ghi(f"Bảng nhân vật phần {nhan}: {e.thong_bao} — chia đôi phần này để gửi lại")
                giua = len(dong) // 2
                self._doc_phan_bang(tam, "\n".join(dong[:giua]), bang, nhan + "a")
                self._doc_phan_bang(tam, "\n".join(dong[giua:]), bang, nhan + "b")
                return
            self.ghi(f"Bảng nhân vật phần {nhan}: {e.thong_bao}")
            text = None
        obj = _json_tu(text) if text is not None else None
        if text is not None and not isinstance(obj, dict):
            self.ghi(f"Bảng nhân vật phần {nhan}: {self.may[self.ma_vua_goi].ten} {_ly_do_hong(text)}")
        if not isinstance(obj, dict):
            lai = self._goi_ai_khac(he_thong, nguoi, self.ma_vua_goi)
            obj = _json_tu(lai[0]) if lai else None
            if lai and not isinstance(obj, dict):
                self.ghi(f"Bảng nhân vật phần {nhan}: {self.may[lai[1]].ten} {_ly_do_hong(lai[0])}")
        if not isinstance(obj, dict):
            self.ghi(f"Bảng nhân vật phần {nhan}: không AI nào đọc được — bỏ qua phần này")
            return
        bnv.tron(tam, obj, False)

    def _ho_so_gui(self, ten: set[str] | None = None) -> str:
        """Hồ sơ gửi AI. ten = các nhân vật có mặt trong lô (đợt 2): chỉ gửi cặp xưng hô của họ (và danh sách nhân vật
        gọn lại nếu phim đông người), không gửi cả bảng."""
        if not ten:
            return json.dumps(self.ho_so, ensure_ascii=False)
        from .bang_nhan_vat import cung_nguoi
        co = lambda t: any(cung_nguoi(t, x) or str(t or "").strip() == x for x in ten)   # noqa: E731
        hs = dict(self.ho_so)
        hs["xung_ho"] = [x for x in self.ho_so.get("xung_ho") or [] if co(x.get("nguoi_noi")) and co(x.get("nguoi_nghe"))]
        if len(self.ho_so.get("nhan_vat") or []) > 30:
            hs["nhan_vat"] = [x for x in self.ho_so.get("nhan_vat") or [] if co(x.get("ten_han_viet"))]
        return json.dumps(hs, ensure_ascii=False)

    # -- 25/12 đợt 2: lượt riêng chốt ai nói với ai, theo đoạn --
    def _chia_doan(self, cau: list[dict]) -> list[tuple[int, int]]:
        from .canh import chia_doan
        muc = max(1, int(self.ch.get("so_cau_moi_lo") or 60))
        return chia_doan(cau, muc, max(1, muc * 2 // 3), max(1, muc * 4 // 3))

    def _hoi_nguoi_noi(self, he_thong: str, cau: list[dict], a: int, b: int, chot: dict[int, dict]) -> dict[int, dict]:
        """Hỏi AI người nói / người nghe của các câu cau[a:b]. Trả {id: {nguoi_noi, nguoi_nghe, chac}}."""
        from .bang_nhan_vat import doi_ve_ten_bang
        con = cau[a:b]
        ids = {int(c["id"]) for c in con}
        truoc = []
        for c in cau[max(0, a - 10):a]:
            x = chot.get(int(c["id"]))
            ai = self._ai_noi(x)
            truoc.append(f"{int(c['id'])}. [{self._luc(c)}] " + (f"{ai}: " if ai else "") + c["zh"])
        sau = [f"{int(c['id'])}. [{self._luc(c)}] {c['zh']}" for c in cau[b:b + 10]]
        vi_tri = {int(c["id"]): k for k, c in enumerate(cau)}

        def muc(c: dict) -> dict:
            m = {"id": int(c["id"]), "luc": self._luc(c)}
            ct = self._cach_truoc(cau, vi_tri[int(c["id"])])
            if ct is not None:
                m["cach_truoc"] = ct
            m["nguon"] = "nghe" if c.get("src") == "asr" else "chữ"
            m["zh"] = c["zh"]
            return m

        def gui(ds: list[dict]) -> str:
            phan = []
            if truoc:
                phan.append("NGỮ CẢNH TRƯỚC (đã xác định, chỉ để tham khảo):\n" + "\n".join(truoc))
            if sau:
                phan.append("CÂU SAU (chỉ để biết mạch chuyện):\n" + "\n".join(sau))
            phan.append("CẦN XÁC ĐỊNH NGƯỜI NÓI:\n" + json.dumps([muc(c) for c in ds], ensure_ascii=False))
            return self._goi_dich(he_thong, "\n\n".join(phan), muc_nghi=str(self.ch.get("muc_nghi_nguoi_noi") or "")
                                  or None)

        out: dict[int, dict] = {}
        con_lai = list(con)
        for lan in range(2):
            try:
                text = gui(con_lai)
            except LoiAI as e:
                if e.loai not in ("tu_choi", "bi_cat"):
                    raise
                if len(con_lai) > 1:                          # chia đôi đoạn rồi hỏi lại từng nửa
                    giua = len(con_lai) // 2
                    k0 = vi_tri[int(con_lai[0]["id"])]
                    out.update(self._hoi_nguoi_noi(he_thong, cau, k0, k0 + giua, {**chot, **out}))
                    out.update(self._hoi_nguoi_noi(he_thong, cau, k0 + giua, vi_tri[int(con_lai[-1]["id"])] + 1,
                                                   {**chot, **out}))
                return out
            obj = _json_tu(text)
            ds = obj.get("lines") if isinstance(obj, dict) else obj if isinstance(obj, list) else None
            for it in ds or []:
                if not isinstance(it, dict):
                    continue
                try:
                    i = int(str(it.get("id", "")).strip())
                except ValueError:
                    continue
                if i not in ids:
                    continue
                x = {"nguoi_noi": "", "nguoi_nghe": "", "chac": "thấp" if "th" in str(it.get("chac") or "").lower()
                     else "cao"}
                nghi = False
                for k in ("nguoi_noi", "nguoi_nghe"):
                    ten, ng = doi_ve_ten_bang(self.bang, str(it.get(k) or "")) if self.bang else \
                        (re.sub(r"\s+", " ", str(it.get(k) or "")).strip(), False)
                    x[k] = ten
                    nghi = nghi or (ng and not ten)
                if nghi:
                    x["nghi_noi"] = "AI ghi tên không có trong bảng nhân vật"
                out[i] = x
            if not out and text is not None:
                self._luu_goc(f"nguoi_noi_{con[0]['id']}-{con[-1]['id']}", text)
            con_lai = [c for c in con if int(c["id"]) not in out]
            if not con_lai:
                break
        return out

    def _chot_nguoi_noi(self, cau: list[dict]) -> dict[int, dict]:
        """Chốt người nói / người nghe cho cả video trước khi dịch. Mỗi đoạn (cắt ở chỗ im lặng lâu nhất) hỏi thêm
        `chong_cua_so` câu cuối của đoạn trước: hai lần trả lời khác nhau thì đánh dấu nghi. Lưu từng đoạn
        (nguoi_noi_NNN.json): dừng rồi chạy tiếp không hỏi lại đoạn đã xong."""
        f_tong = self.d / "nguoi_noi.json"
        cu = self._doc(f_tong, None)
        if isinstance(cu, dict) and cu:
            return {int(i): x for i, x in cu.items()}
        nv = [{k: x.get(k) for k in ("ten_han_viet", "ten_trung", "ten_goi_khac", "gioi_tinh", "than_phan", "quan_he")
               if x.get(k)} for x in (self.bang or {}).get("nhan_vat") or []]
        he_thong = PROMPT_NGUOI_NOI.format(nhan_vat=json.dumps(
            {"boi_canh": (self.bang or {}).get("boi_canh", ""), "nhan_vat": nv}, ensure_ascii=False))
        chong = max(0, int(self.ch.get("chong_cua_so") or 0))
        doan = self._chia_doan(cau)
        tra_loi: dict[int, list[dict]] = {}
        chot: dict[int, dict] = {}
        for k, (a, b) in enumerate(doan):
            a2 = max(0, a - chong) if k else a
            ids = [int(c["id"]) for c in cau[a2:b]]
            f = self.d / f"nguoi_noi_{k:03d}.json"
            cu = self._doc(f, {})
            if cu.get("ids") == ids:
                tra = {int(i): x for i, x in (cu.get("ket_qua") or {}).items()}
            else:
                self._kiem_dung()
                self.bao(f"Dịch bằng AI: xác định người nói, đoạn {k + 1}/{len(doan)}", 3 + int(25 * k / len(doan)))
                tra = self._hoi_nguoi_noi(he_thong, cau, a2, b, chot)
                self._ghi_json(f, {"ids": ids, "ket_qua": {str(i): x for i, x in tra.items()}})
                self._ghi_json(self.d / "token.json", self.token)
            for i, x in tra.items():
                tra_loi.setdefault(i, []).append(x)
                chot.setdefault(i, x)
        from .bang_nhan_vat import _n
        out: dict[int, dict] = {}
        for i, ds in tra_loi.items():
            x = dict(ds[0])
            if len(ds) > 1:
                y = ds[-1]
                if (_n(x.get("nguoi_noi")), _n(x.get("nguoi_nghe"))) != (_n(y.get("nguoi_noi")), _n(y.get("nguoi_nghe"))):
                    if y.get("chac") == "cao" and x.get("chac") != "cao":
                        x = dict(y)
                    x["nghi_noi"] = "hai lần xác định người nói khác nhau"
            if x.get("chac") == "thấp" and not x.get("nghi_noi"):
                x["nghi_noi"] = "AI không chắc người nói"
            out[i] = x
        self._ghi_json(f_tong, {str(i): x for i, x in out.items()})
        n_nghi = sum(1 for x in out.values() if x.get("nghi_noi"))
        self.ghi(f"Xác định người nói: {len(out)} câu, {n_nghi} câu còn nghi")
        return out

    # -- 25/12 (chống nhầm người nói, đợt 1): thông tin thời gian, ngữ cảnh có người nói, lưu câu trả lời gốc --
    SO_CAU_TRUOC = 15        # ngữ cảnh: số câu phía trước (ghi rõ ai nói với ai)
    SO_CAU_SAU = 5           # số câu phía sau lô (chỉ chữ Trung, để AI biết mạch chuyện)

    @staticmethod
    def _luc(c: dict) -> str:
        try:
            t = max(0, int(float(c.get("start") or 0)))
        except (TypeError, ValueError):
            return ""
        return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"

    @staticmethod
    def _cach_truoc(cau: list[dict], k: int) -> float | None:
        if k <= 0:
            return None
        try:
            return round(max(0.0, float(cau[k]["start"]) - float(cau[k - 1]["end"])), 1)
        except (KeyError, TypeError, ValueError):
            return None

    def _ai_noi(self, x: dict | None) -> str:
        x = x or {}
        return " → ".join(t for t in (x.get("nguoi_noi"), x.get("nguoi_nghe")) if t)

    def _chuan_ten(self, x: dict) -> None:
        """Người nói / người nghe AI ghi -> đúng tên Hán-Việt trong bảng (tên chữ Hán không nhận ra thì bỏ trống)."""
        from .bang_nhan_vat import doi_ve_ten_bang
        if not self.bang:
            return
        for k in ("nguoi_noi", "nguoi_nghe"):
            if x.get(k):
                x[k] = doi_ve_ten_bang(self.bang, x[k])[0]

    def _luu_goc(self, nhan: str, text: str | None) -> None:
        """Lưu nguyên câu trả lời của AI khi lô hỏng / trống người nói, để tra nguyên nhân (không có key trong đó)."""
        try:
            d = self.d / "goc"
            d.mkdir(exist_ok=True)
            n = 1
            while (d / f"{nhan}_{n}.txt").exists():
                n += 1
            (d / f"{nhan}_{n}.txt").write_text(f"AI: {self.ma_vua_goi}\n\n{text or ''}", encoding="utf-8")
        except OSError:
            pass

    def _dich_lo(self, lo: list[dict], ket_qua: dict[int, dict], cau: list[dict], toi_da: dict[int, int],
                 da_co: dict[int, str], hoi_lai_nguoi_noi: bool = True) -> None:
        from .ban_dich import la_cau_bo
        from .bang_nhan_vat import _n, doi_ve_ten_bang
        vi_tri = {int(c["id"]): k for k, c in enumerate(cau)}
        chot: dict[int, dict] = {}                   # đợt 2: người nói đã chốt (tên còn đúng với bảng hiện tại)
        for c in lo:
            x = self._chot.get(int(c["id"]))
            if x and x.get("nguoi_noi"):
                noi = doi_ve_ten_bang(self.bang, x["nguoi_noi"])[0] if self.bang else x["nguoi_noi"]
                nghe = doi_ve_ten_bang(self.bang, x.get("nguoi_nghe") or "")[0] if self.bang else x.get("nguoi_nghe")
                if noi:
                    chot[int(c["id"])] = {"nguoi_noi": noi, "nguoi_nghe": nghe or "", "nghi_noi": x.get("nghi_noi"),
                                          "fen": bool(x.get("fen"))}
        ten_lo = {t for x in chot.values() for t in (x["nguoi_noi"], x["nguoi_nghe"]) if t}
        he_thong = PROMPT_DICH.format(ho_so=self._ho_so_gui(ten_lo if chot else None))
        dau = vi_tri[int(lo[0]["id"])]
        cuoi = vi_tri[int(lo[-1]["id"])]
        ids_lo = {int(c["id"]) for c in lo}
        truoc = []
        for c in cau[max(0, dau - self.SO_CAU_TRUOC):dau]:
            j = int(c["id"])
            x = ket_qua.get(j) or (self._ket_qua_truoc or {}).get(j) or {}
            vi = x.get("vi") or da_co.get(j)
            ai = self._ai_noi(x)
            truoc.append(f"{j}. [{self._luc(c)}] " + (f"{ai}: " if ai else "") + c["zh"] + (f" => {vi}" if vi else ""))
        sau = [f"{int(c['id'])}. [{self._luc(c)}] {c['zh']}" for c in cau[cuoi + 1:cuoi + 1 + self.SO_CAU_SAU]
               if int(c["id"]) not in ids_lo]

        def muc(c: dict) -> dict:
            k = vi_tri[int(c["id"])]
            m = {"id": int(c["id"]), "luc": self._luc(c)}
            ct = self._cach_truoc(cau, k)
            if ct is not None:
                m["cach_truoc"] = ct
            m["nguon"] = "nghe" if c.get("src") == "asr" else "chữ"
            m["zh"] = c["zh"]
            m["so_tieng_toi_da"] = toi_da[int(c["id"])]
            x = chot.get(int(c["id"]))
            if x:
                m["nguoi_noi"], m["nguoi_nghe"] = x["nguoi_noi"], x["nguoi_nghe"]
            return m

        def gui(con: list[dict]) -> str:
            phan = []
            if truoc:
                phan.append("NGỮ CẢNH (các câu trước, ghi người nói → người nghe; chỉ để tham khảo):\n" + "\n".join(truoc))
            if sau:
                phan.append("CÂU SAU (chỉ để biết mạch chuyện, KHÔNG dịch):\n" + "\n".join(sau))
            phan.append("CẦN DỊCH:\n" + json.dumps([muc(c) for c in con], ensure_ascii=False))
            return self._goi_dich(he_thong, "\n\n".join(phan))

        con = list(lo)
        for lan in range(3):
            try:
                text = gui(con)
            except LoiAI as e:
                if e.loai not in ("tu_choi", "bi_cat"):
                    raise
                ly_do = "AI từ chối dịch" if e.loai == "tu_choi" else "Câu trả lời bị cắt vì quá dài khi dịch"
                if len(con) > 1:                             # chia đôi dần: chỉ mất đúng câu bị từ chối / quá dài
                    self.ghi(f"{ly_do} câu {con[0]['id']}–{con[-1]['id']} — chia nhỏ để dịch")
                    giua = len(con) // 2
                    self._dich_lo(con[:giua], ket_qua, cau, toi_da, da_co, hoi_lai_nguoi_noi)
                    self._dich_lo(con[giua:], ket_qua, cau, toi_da, da_co, hoi_lai_nguoi_noi)
                    return
                self.ghi(f"{ly_do} câu {con[0]['id']}–{con[-1]['id']} — để trống cho fen dịch tay")
                return
            moi = _dong_tra_ve(_json_tu(text))
            ids = {int(c["id"]) for c in con}
            moi = {i: x for i, x in moi.items() if i in ids}
            for i, x in moi.items():
                self._chuan_ten(x)
                ch = chot.get(i)
                if ch:                                       # đợt 2: giữ người nói đã chốt, AI dịch khác ý thì ghi nghi
                    if ch.get("fen"):
                        x.pop("nghi_noi", None)
                    elif x.get("nguoi_noi") and _n(x["nguoi_noi"]) != _n(ch["nguoi_noi"]):
                        x["nghi_noi"] = f"AI dịch cho là {x['nguoi_noi']} nói"
                    elif ch.get("nghi_noi"):
                        x["nghi_noi"] = ch["nghi_noi"]
                    x["nguoi_noi"], x["nguoi_nghe"] = ch["nguoi_noi"], ch["nguoi_nghe"] or x.get("nguoi_nghe", "")
            if not moi:
                self.ghi(f"Lô câu {con[0]['id']}–{con[-1]['id']}: {self.may[self.ma_vua_goi].ten} "
                         f"{_ly_do_hong(text)}")
                self._luu_goc(f"lo_{con[0]['id']}-{con[-1]['id']}", text)
            else:
                trong = sum(1 for x in moi.values() if not x.get("nguoi_noi") and not la_cau_bo(x["vi"]))
                if trong * 2 > len(moi):
                    self.ghi(f"Lô câu {con[0]['id']}–{con[-1]['id']}: {trong}/{len(moi)} câu AI không ghi người nói "
                             "— đã lưu câu trả lời gốc vào dich_ai\\goc")
                    self._luu_goc(f"lo_{con[0]['id']}-{con[-1]['id']}", text)
            ket_qua.update(moi)
            con = [c for c in con if int(c["id"]) not in ket_qua]
            if not con:
                break
            if lan < 2:
                self.ghi(f"Lô câu {lo[0]['id']}–{lo[-1]['id']}: thiếu {len(con)} câu — gửi lại riêng các câu thiếu")
        # 25/12: câu có lời thoại mà thiếu người nói -> hỏi lại MỘT lần; vẫn thiếu thì đánh dấu "Cần xem"
        thieu = [c for c in lo if int(c["id"]) in ket_qua and not ket_qua[int(c["id"])].get("nguoi_noi")
                 and not la_cau_bo(ket_qua[int(c["id"])]["vi"])]
        if thieu and hoi_lai_nguoi_noi:
            self.ghi(f"Lô câu {lo[0]['id']}–{lo[-1]['id']}: {len(thieu)} câu chưa có người nói — hỏi lại AI")
            try:
                text = gui(thieu)
            except LoiAI as e:
                if e.loai not in ("tu_choi", "bi_cat"):
                    raise
                text = ""
            for i, x in _dong_tra_ve(_json_tu(text)).items():
                if i in {int(c["id"]) for c in thieu}:
                    self._chuan_ten(x)
                    if x.get("nguoi_noi"):
                        ket_qua[i] = x
            thieu = [c for c in thieu if not ket_qua[int(c["id"])].get("nguoi_noi")]
        for c in thieu:
            ket_qua[int(c["id"])]["nghi"] = "chưa rõ người nói"

    def _loi_cau(self, i: int, vi: str, zh: str, toi_da: int) -> str:
        from .ban_dich import la_cau_bo
        if not vi:
            return "chưa có bản dịch"
        if la_cau_bo(vi):
            return ""
        if _HAN.search(vi):
            return "còn chữ Hán"
        doc, _ = chuan_hoa_loi_doc(vi, zh)
        n = dem_so_tieng(doc)
        if toi_da and n > toi_da:
            return f"{n} tiếng, quá số tiếng tối đa {toi_da}"
        return ""

    def _loi_xh(self, ket_qua: dict[int, dict]) -> dict[int, str]:
        from .bang_nhan_vat import kiem_xung_ho
        return kiem_xung_ho(self.bang, ket_qua) if self.bang else {}

    @staticmethod
    def _nap_da_sua(ket_qua: dict[int, dict], da_sua: dict) -> None:
        for k, x in da_sua.items():
            moi = x if isinstance(x, dict) else {"vi": x}
            ket_qua[int(k)] = {**ket_qua.get(int(k), {}), **moi, "da_sua": True}

    def _sua(self, can: list[dict], ket_qua: dict[int, dict], cau: list[dict], toi_da: dict[int, int],
             da_co: dict[int, str], ten: str = "sua", chi_ids: set[int] | None = None) -> int:
        f = self.d / f"{ten}.json"
        if f.exists():
            da = self._doc(f, {}).get("da_sua", {})
            self._nap_da_sua(ket_qua, da)
            return len(da)
        # 10/12: lưu sau MỖI nhóm 20 câu (sua_tam.json) — tắt ngang / bấm Dừng rồi chạy lại thì sửa tiếp từ nhóm đang
        # dở, không gửi lại (không trả tiền lại) các nhóm đã sửa
        f_tam = self.d / f"{ten}_tam.json"
        tam = self._doc(f_tam, {}) or {}
        if tam.get("loi"):
            loi = {int(i): l for i, l in tam["loi"].items()}
            da_sua: dict[str, dict | str] = dict(tam.get("da_sua") or {})
            bat_dau = int(tam.get("xong_den") or 0)
            self._nap_da_sua(ket_qua, da_sua)
        else:
            loi_xh = self._loi_xh(ket_qua)
            loi = {}
            for c in can:
                i = int(c["id"])
                if chi_ids is not None and i not in chi_ids:
                    continue
                l = self._loi_cau(i, (ket_qua.get(i) or {}).get("vi", ""), c["zh"], toi_da[i])
                if i in loi_xh:
                    l = (l + "; " if l else "") + loi_xh[i]
                if l:
                    loi[i] = l
            if loi_xh:
                self.ghi(f"Soát xưng hô theo bảng nhân vật: {sum(1 for i in loi_xh if i in loi)} câu nghi sai")
            da_sua, bat_dau = {}, 0
        if loi and self.tang_2:
            may = self.may[self.tang_2]
            he_thong = PROMPT_SUA.format(ho_so=self._ho_so_gui())
            vi_tri = {int(c["id"]): k for k, c in enumerate(cau)}
            ids = sorted(loi)
            self.ghi(f"Sửa {len(ids)} câu lỗi bằng {may.ten}"
                     + (f" — sửa tiếp từ câu thứ {bat_dau + 1} (đã sửa xong {bat_dau} câu ở lần trước)" if bat_dau else ""))
            for k in range(bat_dau, len(ids), 20):
                self._kiem_dung()
                # mốc: các nhóm trước câu thứ k đã sửa xong (ghi trước khi gửi nhóm k)
                self._ghi_json(f_tam, {"loi": {str(i): l for i, l in loi.items()}, "xong_den": k, "da_sua": da_sua})
                self._ghi_json(self.d / "token.json", self.token)
                nhom = ids[k:k + 20]
                self.bao(f"Dịch bằng AI: sửa câu lỗi {k + 1}–{k + len(nhom)}/{len(ids)}", 90)
                ngu_canh = []
                for i in nhom:
                    for c in cau[max(0, vi_tri[i] - 6):vi_tri[i] + 7]:     # 25/12: ±6 câu (trước ±3)
                        j = int(c["id"])
                        if j not in loi:
                            x = ket_qua.get(j) or {}
                            vi = x.get("vi") or da_co.get(j, "")
                            ai_noi = " → ".join(t for t in (x.get("nguoi_noi"), x.get("nguoi_nghe")) if t)
                            ngu_canh.append(f"{j}. {c['zh']} => {vi}" + (f" ({ai_noi})" if ai_noi else ""))
                yc = [{"id": i, "zh": cau[vi_tri[i]]["zh"], "ban_dich_cu": (ket_qua.get(i) or {}).get("vi", ""),
                       "nguoi_noi": (ket_qua.get(i) or {}).get("nguoi_noi", ""),
                       "nguoi_nghe": (ket_qua.get(i) or {}).get("nguoi_nghe", ""),
                       "loi": loi[i], "so_tieng_toi_da": toi_da[i]} for i in nhom]
                try:
                    text, vao, ra = may.goi(he_thong, "NGỮ CẢNH:\n" + "\n".join(dict.fromkeys(ngu_canh)) +
                                            "\n\nCẦN SỬA:\n" + json.dumps(yc, ensure_ascii=False))
                    self._tinh_token(self.tang_2, vao, ra)
                except LoiAI as e:
                    if e.loai == "dung":
                        raise
                    self.ghi(f"Không sửa được nhóm câu {nhom[0]}–{nhom[-1]} ({e.thong_bao}) — giữ bản dịch tầng 1")
                    continue
                for i, x in _dong_tra_ve(_json_tu(text)).items():
                    if i in loi:
                        self._chuan_ten(x)
                        c = cau[vi_tri[i]]
                        cu = (ket_qua.get(i) or {}).get("vi", "")
                        moi_x = {**(ket_qua.get(i) or {}), "vi": x["vi"], "xung": x.get("xung", ""),
                                 "goi": x.get("goi", "")}
                        for kk in ("nguoi_noi", "nguoi_nghe"):
                            if x.get(kk):
                                moi_x[kk] = x[kk]
                        moi_loi = self._loi_cau(i, x["vi"], c["zh"], toi_da[i])
                        xh = self._loi_xh({**ket_qua, i: moi_x}).get(i, "") if self.bang else ""
                        # chỉ nhận khi bản sửa hết lỗi, hoặc ít nhất không tệ hơn bản cũ
                        if (not moi_loi and not xh) or not cu or (
                                not xh and "sai xưng hô" not in loi[i] and not _HAN.search(x["vi"])
                                and dem_so_tieng(x["vi"]) < dem_so_tieng(cu)):
                            moi_x.pop("da_sua", None)
                            ket_qua[i] = {**moi_x, "da_sua": True}
                            da_sua[str(i)] = {k2: moi_x.get(k2, "") for k2 in
                                              ("vi", "nguoi_noi", "nguoi_nghe", "xung", "goi")}
        self._ghi_json(f, {"da_sua": da_sua, "loi_truoc_khi_sua": {str(i): l for i, l in loi.items()}})
        f_tam.unlink(missing_ok=True)
        return len(da_sua)

    # -- 25/12 đợt 3: AI tầng 2 xem lại cả cảnh quanh các câu nghi người nói --
    def _nhom_xem_lai(self, cau: list[dict], ids: list[int]) -> list[tuple[int, int, list[int]]]:
        """Gom các câu nghi thành nhóm (a, b, ids): cảnh cau[a:b] = ±8 câu quanh mỗi câu nghi, nhập các cảnh chồng
        nhau; mỗi nhóm tối đa 25 câu nghi."""
        vi_tri = {int(c["id"]): k for k, c in enumerate(cau)}
        out: list[tuple[int, int, list[int]]] = []
        for i in sorted(ids, key=lambda j: vi_tri[j]):
            a, b = max(0, vi_tri[i] - 8), min(len(cau), vi_tri[i] + 9)
            if out and a <= out[-1][1] and len(out[-1][2]) < 25:
                out[-1] = (out[-1][0], max(out[-1][1], b), out[-1][2] + [i])
            else:
                out.append((a, b, [i]))
        return out

    def _xem_lai(self, can: list[dict], ket_qua: dict[int, dict], cau: list[dict], toi_da: dict[int, int],
                 da_co: dict[int, str]) -> int:
        """Câu nghi ghi nhầm người nói (nghi_noi): gửi cả cảnh cho AI tầng 2 xem lại. Bản xem lại hết lỗi thì nhận và
        bỏ dấu nghi; còn lỗi thì giữ bản cũ, ghi 'Cần xem'. Quá `tran_xem_lai` câu thì phần sau ghi 'Cần xem' luôn.
        Lưu sau mỗi nhóm (xem_lai_tam.json): dừng rồi chạy lại không gửi lại nhóm đã xong."""
        f = self.d / "xem_lai.json"
        if f.exists():
            for k, x in (self._doc(f, {}).get("ket_qua") or {}).items():
                if int(k) in ket_qua:
                    ket_qua[int(k)] = {**ket_qua[int(k)], **x}
            return int(self._doc(f, {}).get("so_da_xem") or 0)
        can_ids = {int(c["id"]) for c in can}
        nghi = [i for i in sorted(ket_qua) if i in can_ids and (ket_qua[i] or {}).get("nghi_noi")]
        if not nghi or not self.tang_2 or not self.ch.get("xem_lai_nguoi_noi", True):
            return 0
        tran = max(0, int(self.ch.get("tran_xem_lai") or 0))
        xem, qua_tran = nghi[:tran], nghi[tran:]
        doi: dict[str, dict] = {}
        for i in qua_tran:
            doi[str(i)] = {"can_xem_noi": f"nghi người nói ({ket_qua[i]['nghi_noi']}), chưa xem lại vì quá "
                                          f"{tran} câu mỗi video"}
        nhom = self._nhom_xem_lai(cau, xem)
        f_tam = self.d / "xem_lai_tam.json"
        tam = self._doc(f_tam, {}) or {}
        bat_dau = int(tam.get("xong_nhom") or 0) if tam.get("ids") == xem else 0
        if bat_dau:
            doi.update(tam.get("ket_qua") or {})
        may = self.may[self.tang_2]
        he_thong = PROMPT_XEM_LAI.format(ho_so=self._ho_so_gui())
        self.ghi(f"Xem lại người nói bằng {may.ten}: {len(xem)} câu nghi trong {len(nhom)} cảnh"
                 + (f" ({len(qua_tran)} câu quá trần {tran} câu: đánh dấu 'Cần xem')" if qua_tran else ""))
        so_da_xem = 0
        for k in range(bat_dau, len(nhom)):
            self._kiem_dung()
            self._ghi_json(f_tam, {"ids": xem, "xong_nhom": k, "ket_qua": doi})
            self._ghi_json(self.d / "token.json", self.token)
            a, b, ids = nhom[k]
            self.bao(f"Dịch bằng AI: xem lại người nói, cảnh {k + 1}/{len(nhom)}", 93)
            canh = []
            for c in cau[a:b]:
                j = int(c["id"])
                x = {**(ket_qua.get(j) or {}), **(doi.get(str(j)) or {})}
                vi = x.get("vi") or da_co.get(j, "")
                ai = self._ai_noi(x)
                canh.append(f"{j}. [{self._luc(c)}] " + (f"({ai}) " if ai else "") + c["zh"] + (f" => {vi}" if vi else ""))
            vi_tri = {int(c["id"]): kk for kk, c in enumerate(cau)}
            yc = [{"id": i, "zh": cau[vi_tri[i]]["zh"], "vi": ket_qua[i].get("vi", ""),
                   "nguoi_noi": ket_qua[i].get("nguoi_noi", ""), "nguoi_nghe": ket_qua[i].get("nguoi_nghe", ""),
                   "ly_do": ket_qua[i].get("nghi_noi", ""), "so_tieng_toi_da": toi_da[i]} for i in ids]
            try:
                text, vao, ra = may.goi(he_thong, "CẢNH:\n" + "\n".join(canh) + "\n\nCẦN XEM LẠI:\n"
                                        + json.dumps(yc, ensure_ascii=False))
                self._tinh_token(self.tang_2, vao, ra)
            except LoiAI as e:
                self._tinh_token(self.tang_2, e.vao, e.ra)
                if e.loai == "dung":
                    raise
                self.ghi(f"Không xem lại được cảnh câu {ids[0]}–{ids[-1]} ({e.thong_bao}) — đánh dấu 'Cần xem'")
                for i in ids:
                    doi[str(i)] = {"can_xem_noi": f"nghi người nói ({ket_qua[i]['nghi_noi']})"}
                continue
            tra = _dong_tra_ve(_json_tu(text))
            for i in ids:
                x = tra.get(i)
                if x:
                    self._chuan_ten(x)
                    moi_x = {**ket_qua[i], **{kk: x.get(kk, "") for kk in ("vi", "xung", "goi")}}
                    for kk in ("nguoi_noi", "nguoi_nghe"):
                        if x.get(kk):
                            moi_x[kk] = x[kk]
                    l = self._loi_cau(i, moi_x["vi"], cau[vi_tri[i]]["zh"], toi_da[i])
                    xh = self._loi_xh({**ket_qua, i: moi_x}).get(i, "") if self.bang else ""
                    # nhận khi hết lỗi xưng hô và không thêm lỗi mới (lời giữ nguyên thì lỗi cũ như quá số tiếng không tính)
                    if moi_x.get("nguoi_noi") and not xh and (not l or moi_x["vi"] == ket_qua[i].get("vi")):
                        doi[str(i)] = {kk: moi_x.get(kk, "") for kk in ("vi", "nguoi_noi", "nguoi_nghe", "xung", "goi")}
                        doi[str(i)].update({"nghi_noi": "", "da_xem_lai": True})
                        so_da_xem += 1
                        continue
                doi[str(i)] = {"can_xem_noi": f"nghi người nói ({ket_qua[i]['nghi_noi']}), xem lại vẫn chưa ổn"}
        for k, x in doi.items():
            ket_qua[int(k)] = {**ket_qua[int(k)], **x}
        so_da_xem = sum(1 for x in doi.values() if x.get("da_xem_lai"))
        self._ghi_json(f, {"ket_qua": doi, "so_da_xem": so_da_xem})
        f_tam.unlink(missing_ok=True)
        self.ghi(f"Xem lại người nói: sửa / xác nhận {so_da_xem} câu, "
                 f"{sum(1 for x in doi.values() if x.get('can_xem_noi'))} câu để fen xem")
        return so_da_xem

    def _ghi_excel(self, cau: list[dict], ket_qua: dict[int, dict], toi_da: dict[int, int],
                   can_xem: dict[int, str] | None = None) -> Path:
        import openpyxl
        from openpyxl.styles import Font
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "DICH"
        ws.append(["ID", "TIENG_TRUNG", "TIENG_VIET", "SO_TIENG_TOI_DA", "NGUOI_NOI", "GHI_CHU"])
        for c in ws[1]:
            c.font = Font(bold=True)
        for c in cau:
            i = int(c["id"])
            x = ket_qua.get(i)
            if not x:
                continue
            nn = " → ".join(s for s in (x.get("nguoi_noi"), x.get("nguoi_nghe")) if s)
            if x.get("nguoi_nghe") and not x.get("nguoi_noi"):
                nn = "? → " + x["nguoi_nghe"]                 # 25/12: không để người nghe trông như người nói
            gc = f"Cần xem: {(can_xem or {})[i]}" if i in (can_xem or {}) else (
                f"Nghi người nói: {x['nghi_noi']}" if x.get("nghi_noi") else "đã sửa câu lỗi" if x.get("da_sua") else "")
            ws.append([i, c["zh"], x["vi"], toi_da[i], nn, gc])
        for col, w in zip("ABCDEF", (6, 40, 50, 10, 30, 40)):
            ws.column_dimensions[col].width = w
        tt = wb.create_sheet("THONG_TIN")
        dung = ", ".join(f"{thong_tin_ai(self.cfg, m).get('ten', m)}" for m in self.token)
        for r in (["Mã phim", f"[{self.ma}]"], ["Video", self.ten_video], ["Dịch bằng", dung],
                  ["Ngày", time.strftime("%d/%m/%Y %H:%M")],
                  ["Ghi chú", "File do VietDub tạo bằng AI. Sửa câu nào thì sửa thẳng ở đây hoặc trên trang video."]):
            tt.append(r)
        ten = f"{Path(self.ten_video).stem} [{self.ma}]{TEN_FILE_AI}.xlsx"
        tam = self.d / "_dang_ghi.xlsx"
        wb.save(tam)
        dich = Path(self.cfg["da_dich_dir"]) / ten
        dich.parent.mkdir(parents=True, exist_ok=True)

        def _chuyen():
            try:
                os.replace(tam, dich)
            except OSError as e:
                if getattr(e, "errno", None) == 18:          # khác ổ đĩa
                    shutil.copy2(tam, dich)
                    tam.unlink(missing_ok=True)
                else:
                    raise
        thu_lai(_chuyen, 5, 2.0)
        return dich

    # -- dịch lại theo bảng nhân vật mới --
    _TRUONG = ("vi", "nguoi_noi", "nguoi_nghe", "xung", "goi", "nghi", "nghi_noi", "can_xem_noi")

    def _nap_de(self, ket_qua: dict[int, dict]) -> None:
        for i, x in (self._doc(self.d / "de.json", {}) or {}).items():
            if isinstance(x, dict) and x.get("vi"):
                ket_qua[int(i)] = {**ket_qua.get(int(i), {}), **x}

    def _dich_lai_bang(self, cau: list[dict], can: list[dict], toi_da: dict[int, int],
                       da_co: dict[int, str]) -> tuple[dict[int, dict], int]:
        """Chỉ dịch lại các câu dính tới nhân vật / cặp xưng hô / thuật ngữ fen vừa sửa trong bảng (và câu còn sai
        xưng hô theo bảng mới). Các câu khác giữ nguyên — không tốn tiền, giọng đọc cũ dùng lại."""
        ket_qua = nap_ket_qua_ai(self.d)
        self._chot = {int(i): x for i, x in (self._doc(self.d / "nguoi_noi.json", {}) or {}).items()}
        fen_chon = nguoi_noi_fen_chon(self.tm)                 # đợt 3: người nói fen chọn thắng mọi thứ
        for i, x in fen_chon.items():
            self._chot[i] = {**x, "chac": "cao", "fen": True}
        ids = set(cau_can_dich_lai(self.tm, self.bang)) & {int(c["id"]) for c in can}
        f_tam = self.d / "dich_lai_tam.json"
        if ids:
            self.ghi(f"Dịch lại theo bảng nhân vật mới: {len(ids)} câu bị ảnh hưởng")
            lo_can = [c for c in can if int(c["id"]) in ids]
            tam = self._doc(f_tam, {}) or {}
            moi: dict[int, dict] = {int(i): x for i, x in (tam.get("ket_qua") or {}).items()} \
                if sorted(tam.get("ids") or []) == sorted(ids) else {}
            giu = {**da_co, **{i: x["vi"] for i, x in ket_qua.items() if i not in ids and x.get("vi")}}
            n = max(1, int(self.ch.get("so_cau_moi_lo") or 60))
            cac_lo = [lo_can[k:k + n] for k in range(0, len(lo_can), n)]
            for k, lo in enumerate(cac_lo):
                if all(int(c["id"]) in moi for c in lo):
                    continue
                self._kiem_dung()
                self.bao(f"Dịch bằng AI: dịch lại theo bảng mới, lô {k + 1}/{len(cac_lo)}",
                         5 + int(80 * k / len(cac_lo)))
                self._ket_qua_truoc = {**ket_qua, **moi}
                self._dich_lo(lo, moi, cau, toi_da, giu)
                self._ghi_json(f_tam, {"ids": sorted(ids), "ket_qua": {str(i): x for i, x in moi.items()}})
                self._ghi_json(self.d / "token.json", self.token)
            for i in ids:
                if i in moi:
                    ket_qua[i] = moi[i]
            self._kiem_dung()
            self._sua(lo_can, ket_qua, cau, toi_da, da_co, ten="sua_lai", chi_ids=ids)
            de = self._doc(self.d / "de.json", {}) or {}
            de.update({str(i): {k: ket_qua[i].get(k, "") for k in self._TRUONG} for i in ids if i in ket_qua})
            self._ghi_json(self.d / "de.json", de)
            if fen_chon:                                       # nhớ lựa chọn của fen cho các lần dịch lại sau
                self._ghi_json(self.d / "nguoi_noi.json", {str(i): x for i, x in self._chot.items()})
                (self.d / "dich_lai_doan.json").unlink(missing_ok=True)
            for f in (f_tam, self.d / "sua_lai.json", self.d / "sua_lai_tam.json"):
                f.unlink(missing_ok=True)
        else:
            self.ghi("Dịch lại theo bảng nhân vật mới: không câu nào bị ảnh hưởng")
        self._ghi_json(self.d / "bang_da_dung.json", self.ho_so)
        return ket_qua, len(ids)

    def _can_xem(self, can: list[dict], ket_qua: dict[int, dict], toi_da: dict[int, int]) -> dict[int, str]:
        """Câu AI đã dịch + đã sửa mà vẫn còn sai xưng hô / còn chữ Hán / chưa rõ người nói: đánh dấu 'Cần xem'."""
        loi_xh = self._loi_xh(ket_qua)
        out: dict[int, str] = {}
        for c in can:
            i = int(c["id"])
            x = ket_qua.get(i)
            if not x:
                continue
            ds = [l for l in (self._loi_cau(i, x.get("vi", ""), c["zh"], toi_da[i]), loi_xh.get(i, ""))
                  if l and ("xưng hô" in l or "chữ Hán" in l)]
            if x.get("nghi") and not x.get("nguoi_noi"):
                ds.append(x["nghi"])
            if x.get("can_xem_noi"):                         # đợt 3: nghi người nói mà chưa xem lại được
                ds.append(x["can_xem_noi"])
            if ds:
                out[i] = "; ".join(ds)
        return out

    # -- chạy cả video --
    def chay(self) -> dict:
        cau = self._doc(self.tm / "cau.json", None)
        if not cau:
            raise LoiAI("Video chưa có bảng câu (lượt 1 chưa xong)", "khac")
        cau = [c for c in cau if str(c.get("zh") or "").strip()]
        nhan = self._doc(self.tm / "ban_dich_nhan.json", {}) or {}
        da_co = {int(k): x["vi"] for k, x in (nhan.get("cau") or {}).items()
                 if x.get("vi") and not la_file_ai(x.get("file", ""))}     # fen đã dịch: AI không dịch lại
        toc = toc_do_giong(self.cfg)[0]
        toi_da = {int(c["id"]): so_tieng_toi_da(c, self.cfg, toc) for c in cau}
        can = [c for c in cau if int(c["id"]) not in da_co]
        if not can:
            (self.d / "dich_lai_bang").unlink(missing_ok=True)
            self.ghi("Fen đã dịch đủ mọi câu — AI không cần dịch")
            return {"khong_can": True, "so_cau": 0}
        self._chuan_bi_ai()
        self.token = {k: list(v) for k, v in (self._doc(self.d / "token.json", {}) or {}).items()}
        t0 = time.time()
        self.ghi(f"Bắt đầu dịch bằng AI: {len(can)} câu"
                 + (f" (bỏ qua {len(da_co)} câu fen đã dịch)" if da_co else "")
                 + f" — AI chính {self.may[self.ai_dang_dung].ten}"
                 + (f", dự phòng {self.may[self.ds[1]].ten}" if len(self.ds) > 1 else "")
                 + (f", sửa câu lỗi bằng {self.may[self.tang_2].ten}" if self.tang_2 else ", không sửa câu lỗi"))
        f_dich_lai = self.d / "dich_lai_bang"
        so_dich_lai = None
        try:
            if self._lap_bang(cau):
                tien = self.chi_phi()
                return {"cho_duyet_bang": True, "ten_phim": self.bang.get("ten_phim", ""),
                        "khoa": self.bang.get("khoa", ""), "so_cau": len(can), "chi_phi_usd": round(tien, 4),
                        "token": self.token}
            if f_dich_lai.exists() and any(self.d.glob("lo_*.json")):
                ket_qua, so_dich_lai = self._dich_lai_bang(cau, can, toi_da, da_co)
                so_sua = so_xem_lai = 0
            else:
                if not any(self.d.glob("lo_*.json")):        # bảng dùng để dịch video này (để sau so khi fen sửa bảng)
                    self._ghi_json(self.d / "bang_da_dung.json", self.ho_so)
                n = max(1, int(self.ch.get("so_cau_moi_lo") or 60))
                f_cach = self.d / "cach_chia.json"
                cach = (self._doc(f_cach, {}) or {}).get("cach")
                if any(self.d.glob("lo_*.json")) and cach != "doan":
                    # video đang dịch dở theo cách cũ (lô cứng, chưa chốt người nói): chạy nốt theo cách cũ
                    cac_lo = [can[k:k + n] for k in range(0, len(can), n)]
                else:
                    self._ghi_json(f_cach, {"cach": "doan", "chot_nguoi_noi": bool(self.ch.get("chot_nguoi_noi", True))})
                    if self.ch.get("chot_nguoi_noi", True):
                        self._chot = self._chot_nguoi_noi(cau)
                    can_ids = {int(c["id"]) for c in can}
                    cac_lo = [lo for lo in ([c for c in cau[a:b] if int(c["id"]) in can_ids]
                                            for a, b in self._chia_doan(cau)) if lo]
                ket_qua: dict[int, dict] = {}
                for k, lo in enumerate(cac_lo):
                    f = self.d / f"lo_{k:03d}.json"
                    ids = [int(c["id"]) for c in lo]
                    cu = self._doc(f, {})
                    if cu.get("ids") == ids:                      # lô đã dịch ở lần trước
                        ket_qua.update({int(i): x for i, x in cu.get("ket_qua", {}).items()})
                        continue
                    self.bao(f"Dịch bằng AI: lô {k + 1}/{len(cac_lo)} ({self.may[self.ai_dang_dung].ten})",
                             30 + int(55 * k / len(cac_lo)))
                    moi: dict[int, dict] = {}
                    self._ket_qua_truoc = ket_qua
                    self._dich_lo(lo, moi, cau, toi_da, {**da_co, **{i: x["vi"] for i, x in ket_qua.items()}})
                    ket_qua.update(moi)
                    self._ghi_json(f, {"ids": ids, "ai": self.ai_dang_dung,
                                       "ket_qua": {str(i): x for i, x in moi.items()}})
                    self._ghi_json(self.d / "token.json", self.token)
                    self._kiem_dung()
                self._kiem_dung()
                so_sua = self._sua(can, ket_qua, cau, toi_da, da_co)
                so_xem_lai = self._xem_lai(can, ket_qua, cau, toi_da, da_co)
                self._nap_de(ket_qua)
            self._kiem_dung()
            f_dich_lai.unlink(missing_ok=True)
            self._ghi_json(self.d / "token.json", self.token)
            can_xem = self._can_xem(can, ket_qua, toi_da)
            self._ghi_json(self.d / "can_xem.json", {str(i): l for i, l in can_xem.items()})
            if can_xem:
                self.ghi(f"Còn {len(can_xem)} câu nghi sai xưng hô / còn chữ Hán sau khi sửa — đánh dấu 'Cần xem'")
            thieu = [int(c["id"]) for c in can if int(c["id"]) not in ket_qua]
            self.bao("Dịch bằng AI: ghi file bản dịch", 97)
            file = self._ghi_excel(cau, ket_qua, toi_da, can_xem) if ket_qua else None
        finally:
            self._ghi_json(self.d / "token.json", self.token)
        tien = self.chi_phi()
        kq = {"so_cau": len(can), "da_dich": len(ket_qua), "thieu": thieu, "da_sua": so_sua,
              "file": file.name if file else "", "chi_phi_usd": round(tien, 4), "giay": round(time.time() - t0, 1),
              "token": self.token, "ai": [thong_tin_ai(self.cfg, m).get("ten", m) for m in self.token],
              "can_xem": len(can_xem), "da_xem_lai": so_xem_lai, "ten_phim": self.bang.get("ten_phim", ""), "khoa": self.bang.get("khoa", "")}
        if self.bang_trong:
            kq["bang_trong"] = True
        if so_dich_lai is not None:
            kq["dich_lai_bang"] = True
            kq["so_cau_dich_lai"] = so_dich_lai
        self._ghi_json(self.d / "ket_qua.json", kq)
        self.ghi(f"Xong dịch bằng AI: {len(ket_qua)}/{len(can)} câu, sửa {so_sua} câu lỗi, "
                 f"{sum(v[0] for v in self.token.values()):,} token gửi / {sum(v[1] for v in self.token.values()):,} "
                 f"token nhận, chi phí ước {tien:.4f} USD" + (f", còn thiếu {len(thieu)} câu" if thieu else ""))
        return kq
