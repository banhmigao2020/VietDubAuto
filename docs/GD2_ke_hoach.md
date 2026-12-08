# GĐ2 — Kế hoạch (ĐÃ DUYỆT 08/12/2026 · SỬA 08/12 chiều — CHỜ FEN DUYỆT)

> **Sửa 08/12 chiều — đổi hướng sang dịch ngoài (ChatGPT / Claude) làm quy trình chính.** Thứ tự mới:
>
> | Phần | Nội dung | Trạng thái |
> |---|---|---|
> | 2.1 | Công cụ thử nguồn dịch (`THU_MODEL.bat`, 4 nguồn) | Đã xong (PR #2, #3); dừng ở đây, giữ để sau. Nhánh `gd2-1c-chuyen-huong` giữ nguyên |
> | **2.2** | Gắn đường ống thật + `KIEM_TRA.bat` (lượt 1 dừng sau khi xuất file cần dịch) | **Làm tiếp theo** |
> | **2.3** | Sửa đo thời gian / số tiếng + xếp lịch giọng (người dịch ngoài cần số tiếng tối đa đúng) | Sau 2.2 |
> | **2.4** | **Dịch ngoài**: xuất `1. Can dich` (Excel + .txt chia phần + câu lệnh mẫu), trạng thái "Chờ bản dịch", nhận `2. Da dich` (Excel / .txt, tên bất kỳ, nhiều phần), nhận ra video theo mã phim, ghép theo ID, kiểm tra — test S12, S17–S21 | Sau 2.3 — **phần chính** |
> | 2.6 | Nghe lại giọng (mặc định tắt) | Sau 2.4 |
> | 2.5 | Dịch 3 lượt tự động | **Tạm hoãn** |
>
> Chi tiết hành vi: `docs/GD0_mo_ta.md` mục 8 (viết lại). Phần dưới là kế hoạch ban đầu, giữ để đối chiếu.


> Lập ngày 08/12/2026, sau khi GĐ1 đã gộp vào nhánh chính. Chưa có dòng code nào của GĐ2.
> Căn cứ: `docs/GD0_mo_ta.md` mục 6, 8, 9, 10, 11, 13, 15.

## 1. Mục tiêu GĐ2 (theo lộ trình đã duyệt)

Gắn các bước xử lý THẬT vào lõi mới của GĐ1, kèm các sửa đổi đã chốt:
lưu tiến độ quét chữ theo đoạn · sửa gộp câu và xếp lịch giọng (chống chồng / lặp tiếng) · nhập Excel/SRT từ ngoài ·
dịch 3 lượt có hồ sơ phim · nghe lại giọng (mặc định tắt).

**Điều kiện xong GĐ2:** `KIEM_TRA.bat` ĐẠT trên máy fen; các test S01, S12–S15 ĐẠT trên Windows của GitHub.

## 2. Cách làm: chia 6 phần nhỏ

GĐ2 lớn, nên **mỗi phần là một PR riêng**, có test riêng, fen gộp xong phần này mới làm phần sau
(đúng nguyên tắc "một thay đổi một lần"). Code cũ chỉ được sửa ở những chỗ ghi rõ dưới đây.

| Phần | Nội dung | Test phải đạt | Cần fen |
|---|---|---|---|
| **2.1** | Công cụ thử chọn model Groq (Q6) | Chạy được trên máy fen | Chạy `THU_MODEL.bat`, đọc kết quả, chọn model |
| **2.2** | Gắn đường ống thật vào lõi + `KIEM_TRA.bat` | S01 (thật, bản nhẹ) | Chạy `KIEM_TRA.bat`, gửi ảnh chụp |
| **2.3** | Bảng câu + xếp lịch giọng (chống chồng / lặp) | S13 + test riêng | — |
| **2.4** | Excel chuẩn + nhập từ ngoài + "Chỉ tách lời" | S12 | — |
| **2.5** | Dịch 3 lượt + hồ sơ phim + xử lý Groq | S15 + test riêng | Chạy thử 1 phim thật |
| **2.6** | Nghe lại giọng bằng PhoWhisper (mặc định tắt) | S14, S14b | — |

## 3. Chi tiết từng phần

### 2.1 — Thử chọn model Groq (làm đầu tiên, độc lập với lõi)
- `tools/thu_model.py` + `THU_MODEL.bat`: lấy **50 câu** từ một file `.loi_thoai.xlsx` của fen, dịch bằng
  `openai/gpt-oss-120b` và `qwen/qwen3.8-27b` (nếu Groq còn cung cấp), dùng đúng prompt mục 11.5 bản mô tả.
- Kết quả ra `so_sanh_model.xlsx`: Tiếng Trung | Model A | Model B | số tiếng mỗi bản | số tiếng tối đa,
  kèm danh sách model Groq còn sống và lượt dùng còn lại.
- **API key đọc từ `config.yaml` trên máy fen — không đi qua chat, tui không bao giờ thấy key.**
- Fen đọc, chọn model → ghi vào bản mô tả mục 11.1.

### 2.2 — Gắn đường ống thật
- `worker.py` chế độ "that": gọi lại các bước của bản cũ (kiểm tra video → quét chữ → nghe tiếng → dịch →
  tạo giọng → trộn âm → phụ đề → ghép → kiểm tra chất lượng), mỗi bước có mốc "đã xong" như đường ống giả.
- **Quét chữ (OCR) lưu theo từng đoạn 60 giây phim** (sửa `ocr.py`: chia đoạn + ghi kết quả từng đoạn).
- Phân loại lỗi: thiếu ffmpeg / thiếu giọng mẫu / video hỏng / Excel sai → **cần xem**;
  mất mạng / file bị khóa / thiếu bộ nhớ tạm thời → **tạm thời** (tự thử lại 3 lần).
  Mọi thông báo theo mẫu: *chuyện gì · ở bước nào · fen nên làm gì*.
- Tiến trình xử lý bị tắt thì **tắt luôn các ffmpeg con** của nó (tránh tiến trình mồ côi giữ file).
- Bỏ việc chép/nối file video vào `_work` khi không cần (bớt một nguồn khóa file).
- `KIEM_TRA.bat`: kiểm Python, ffmpeg, Ollama, key Groq (chỉ báo có/không và còn dùng được không — không in key),
  model, giọng mẫu, các mô hình OCR/ASR/TTS, rồi chạy thử **video mẫu 10 giây** đi kèm. In ĐẠT/LỖI từng mục + phiên bản.
- Test trên GitHub: chạy trọn đường ống thật với bản nhẹ (giọng thử `test_tone`, dịch giả); mô hình nặng chỉ
  kiểm trên máy fen qua `KIEM_TRA.bat`.

### 2.3 — Bảng câu và xếp lịch giọng (mục 9, 10 bản mô tả)
- `merge.py`: không thêm câu nghe được thành dòng riêng khi nó trùng nội dung/thời gian với câu đã có;
  sửa mốc thời gian chồng nhau (cắt ở điểm giữa). → bỏ nguyên nhân "lồng 2 lần một câu".
- Chuẩn hóa chữ để đọc: số → chữ tiếng Việt, bỏ ngoặc/ký tự lạ, từ lặp liền nhau chỉ giữ khi tiếng Trung cũng lặp.
- Đếm **số tiếng**, tính `SO_TIENG_TOI_DA`; **hiệu chuẩn giọng** (đo số tiếng/giây giọng mẫu của fen, lưu lại).
- `dub.py` xếp lịch mới: mượn khoảng lặng sau (chừa 0,15 giây) → trước (tối đa 0,2 giây) → tăng tốc tối đa
  1,35 → vẫn tràn thì cắt đuôi, giảm dần âm lượng 0,15 giây cuối, ghi "CẦN SỬA" kèm số giây bị cắt.
  **Không bao giờ cộng đè hai câu.** Cắt khoảng lặng thừa đầu/cuối mỗi câu giọng.
- Kiểm tra toàn rãnh giọng sau khi trộn (phải = 0 đoạn chồng) + báo cáo `TenPhim.can_sua.xlsx`.

### 2.4 — Excel chuẩn và nhập từ ngoài (mục 8 bản mô tả)
- `script_io.py`: đọc thêm các cột mới (LOI_DOC, NHAN_VAT, SO_TIENG_TOI_DA, LONG_TIENG, THOAI_TU/THOAI_DEN),
  vẫn đọc được Excel của bản cũ.
- Bộ kiểm tra file khi nhập: lỗi nặng thì không chạy, cảnh báo thì vẫn chạy; xuất `TenPhim.kiem_tra.xlsx`
  (ô đỏ = lỗi, ô vàng = cảnh báo).
- Nhập `TenPhim.vi.srt` (cách C), đối chiếu thời gian với mốc đo trên video, lệch > 0,5 giây thì báo.
- **"Chỉ tách lời"** (cách A): giao diện có công tắc ở GĐ3. **Trong GĐ2, đề xuất bật tạm bằng file đánh dấu:**
  tạo một file rỗng `TenPhim.chi_tach_loi.txt` cạnh video → VietDub chỉ quét chữ + nghe tiếng, xuất Excel có
  `SO_TIENG_TOI_DA`, không dịch, không lồng tiếng.

### 2.5 — Dịch 3 lượt + Groq (mục 11 bản mô tả)
- Hồ sơ phim (lượt 1) → xuất `TenPhim.ho_so.xlsx`; bản fen sửa đặt trong `kich_ban` thì thắng AI.
- Âm Hán-Việt tra từ dữ liệu Unihan (chuẩn Unicode, được phép đi kèm phần mềm), AI chỉ chọn khi chữ đa âm.
- Dịch theo lô 20–30 câu, phần cố định giữ nguyên để Groq lưu đệm; kết quả JSON có kiểm tra lại.
- Soát (lượt 3) bằng code: số tiếng, xưng hô theo hồ sơ, chữ Hán sót, từ lặp.
- Groq: hỏi danh sách model còn sống; đọc lượt dùng còn lại sau mỗi lần gọi; hết lượt thì đổi model khác rồi
  sang Ollama; đang dùng Ollama thì cứ ~2 phút thử lại Groq; **đọc lại key ở mỗi lô**.
- Test S15 dùng một "Groq giả" chạy tại chỗ (không cần key thật).
- Sau phần này: fen chạy thử 1 phim thật, đọc bản dịch, góp ý prompt.

### 2.6 — Nghe lại giọng (mục 10.2 bước 3, mặc định TẮT)
- PhoWhisper bản `small` (VinAI, ~244 triệu tham số, tải về lần đầu khi bật).
- Bật bằng `nghe_lai_giong: true` trong `config.yaml` (công tắc trên giao diện ở GĐ3).
- Đo thời gian tốn thêm trên máy fen, ghi vào bản mô tả.

## 4. Chạy thử trên máy fen trong lúc làm GĐ2

Bản v15 trên máy fen **không bị đụng tới**. Khi cần chạy `THU_MODEL.bat` / `KIEM_TRA.bat`:
1. Trên GitHub: **Code → Download ZIP**, giải nén ra **một thư mục MỚI**, ví dụ `D:\VIETDUB\VietDub_thu_nghiem`.
2. Chép `config.yaml` (có key) và `Giong mau\giong.wav` từ thư mục cũ sang thư mục mới.
3. Trong thư mục mới, đặt cổng khác bản cũ: thêm `dieu_phoi: {cong: 5050}` vào `config.yaml`
   (bản cũ dùng cổng 5000).
4. Không đưa `config.yaml` có key lên GitHub (xem lưu ý về key ở cuối mục 5).

## 5. Lưu ý / điểm cần fen chốt

| # | Câu hỏi | Tui đề xuất |
|---|---|---|
| K1 | Duyệt cách chia 6 phần, mỗi phần một PR? | **Fen chốt: Có** |
| K2 | Trong GĐ2 bật "Chỉ tách lời" tạm bằng file đánh dấu `TenPhim.chi_tach_loi.txt`? | **Fen chốt: Có** (GĐ3 thay bằng công tắc) |
| K3 | Máy fen có card đồ họa NVIDIA không? (ảnh hưởng tốc độ nghe tiếng / nghe lại giọng) | **Fen trả lời: Không** → mọi mô hình chạy bằng CPU (giữ `device: cpu`); `KIEM_TRA.bat` không kiểm CUDA; thời gian các bước nặng (nghe tiếng, tạo giọng, nghe lại giọng) sẽ được đo thật trên máy fen ở 2.2 và 2.6 |
| K4 | Phiên bản Python trên máy fen? (gõ `python --version` trong CMD) | **Fen trả lời: Python 3.11.9** → khớp bản Python dùng trong test trên GitHub (3.11) |

**Lưu ý về key:** `config.yaml` trong kho GitHub hiện là bản mẫu (key trống) và VẪN được theo dõi bởi git.
Key thật chỉ nằm ở `config.yaml` trên máy fen; fen không dùng git trên máy nên không có cách nào key bị đẩy lên.
Ở GĐ4, key được chuyển hẳn sang `bi_mat.yaml` (đã nằm trong danh sách chặn).
