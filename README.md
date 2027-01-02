# VietDubAuto (giai đoạn 1-5)

Thả video vào `Video gốc`. Công cụ tự: đọc chữ Trung trên hình + nghe tiếng nói -> dịch sang Việt -> lồng giọng của bạn ->
phụ đề Việt che đúng chữ Trung -> xuất vào `Video thành phẩm` (kèm `.vi.srt`, `.loi_thoai.xlsx`, `.bao_cao.csv`).
Không cần bảng lời. Nếu bạn đặt sẵn `ten_phim.xlsx` cạnh video (hoặc trong `Video gốc\kich_ban`), công cụ dùng bảng đó
(câu nào trống lời Việt thì tự dịch).

## Cài đặt (Windows)
1. Cài Python 3.11 và FFmpeg (ffmpeg, ffprobe trong PATH).
2. Chạy `CAI_DAT.bat` (cài thư viện + mô hình AI).
3. Lấy API key Groq (miễn phí, dùng để dịch, không cần máy mạnh — xem mục "Dịch bằng Groq" bên dưới).
   Không có key cũng chạy được, công cụ sẽ tự chuyển qua Ollama cục bộ (xem bước 4).
4. (Dự phòng/thay thế Groq) Cài Ollama (ollama.com), mở lên, chạy: `ollama pull qwen3:8b`
5. Đặt giọng của bạn vào `Giong mau\giong.wav` (3-8 giây, sạch, không nhạc).
6. Chạy `MO_VIETDUB_AUTO.bat` (chạy nền qua CMD) hoặc `MO_GIAO_DIEN.bat` (giao diện web, xem mục bên dưới),
để cửa sổ mở, thả video vào `Video gốc`.
Lần chạy đầu sẽ tự tải mô hình (cần mạng), nên lâu.

## Nhạc nền
Bỏ file nhạc vào thư mục `Nhạc nền`, mở trang **⚙ Cài đặt → Nhạc nền**, chọn bài, kéo âm lượng, bấm **Nghe thử** rồi lưu.
Muốn đổi riêng một video (bài khác, to nhỏ khác, hoặc không nhạc): bấm tên video → **🎵 Nhạc nền của video này**. Video đã
xong thì chỉ trộn lại tiếng rồi xuất lại, không dịch hay tạo giọng lại.

## Logo kênh ở góc video
Mở trang **⚙ Cài đặt → Logo kênh ở góc video**: chọn ảnh (nên là PNG nền trong suốt), chọn góc, cỡ, độ đậm, xem thử rồi lưu.
Muốn đổi riêng một video (góc khác, cỡ khác, hoặc không logo): bấm tên video → **🏷 Logo kênh của video này**. Video đã xong
thì chỉ ghép lại hình rồi xuất lại, không dịch hay tạo giọng lại.

## Giao diện web (thay cho chạy CMD)
Chạy `MO_GIAO_DIEN.bat` — một cửa sổ CMD nhỏ sẽ mở (để yên, đừng tắt) và trình duyệt tự mở ra
`http://127.0.0.1:5000`. Giao diện có 4 khu:
- **Bảng điều khiển**: danh sách video đang/đã xử lý, trạng thái và % tiến trình, tự làm mới mỗi vài giây,
  lọc theo trạng thái + tìm theo tên. Nút **▶ Bắt đầu theo dõi / ■ Dừng theo dõi** ở góc trên thay cho việc
  tự chạy/đóng CMD. Video nào xong có nút **▶ Xem** để phát thử ngay trên trình duyệt, không cần mở file.
  Video nào lỗi (**Lỗi**) sẽ **tự động thử lại** sau khoảng 1 phút (`watch.retry_failed_after_seconds` trong
  `config.yaml`), không cần bấm gì — nếu không muốn chờ, bấm **↻ Thử lại** để thử ngay. Lỗi do sự cố nhất thời
  (mạng, file đang khóa...) thường tự qua ở lần sau; video thật sự hỏng (file lỗi, thiếu giọng mẫu...) sẽ
  cứ lỗi lại và tự thử lại mãi — không tốn gì nhiều (mỗi lần chỉ làm lại từ bước đã lỡ dở, không làm lại từ đầu)
  nhưng nếu biết chắc video đó không xử lý được, cứ kéo nó ra khỏi `Video gốc` để công cụ khỏi mất công.

  Video đang xử lý dở (**Đang xử lý**) có 2 nút:
  - **⏸ Tạm dừng**: dừng ngay (tắt tiến trình đang chạy), nhưng giữ nguyên các bước đã xong (dịch, lồng
    tiếng...). Job chuyển sang trạng thái **Đã tạm dừng** — không tự động chạy lại, chỉ chạy tiếp khi bấm
    **▶ Tiếp tục** (làm tiếp từ bước lớn gần nhất đã xong, không phải đúng y hệt chỗ đang dở — không có cách
    nào "đóng băng" chính xác khung hình/câu đang xử lý mà an toàn được).
  - **↻ Thử lại**: dừng ngay và xóa sạch dữ liệu tạm, xử lý lại từ đầu — dùng khi muốn bỏ hẳn tiến độ đang dở,
    làm lại cho chắc (ví dụ nghi ngờ kết quả dở dang có vấn đề).
- **Nhật ký**: xem log trực tiếp ngay trên trình duyệt, không cần nhìn cửa sổ CMD.
- **Cài đặt nhanh**: sửa API key Groq, chọn nguồn dịch (Groq/Ollama), đường dẫn giọng mẫu — lưu thẳng vào
  `config.yaml` (giữ nguyên mọi chú thích khác trong file), không cần mở Notepad.
- **Dọn dẹp dữ liệu tạm**: liệt kê dung lượng thư mục tạm (`_work`) của từng video **đã xử lý xong**, xóa từng
  video hoặc xóa tất cả để giải phóng ổ đĩa. Chỉ xóa dữ liệu tạm — không đụng tới video gốc hay video thành phẩm.

Đóng cửa sổ CMD đó (hoặc Ctrl+C) là tắt giao diện web; nếu đang bật theo dõi mà tắt giao diện thì việc theo dõi
cũng dừng theo, cần mở lại `MO_GIAO_DIEN.bat` và bấm "Bắt đầu theo dõi" lại.

**Lưu ý quan trọng**: chỉ nên chạy **MỘT** trong hai cách theo dõi tại một thời điểm — hoặc `MO_VIETDUB_AUTO.bat`
(CMD), hoặc nút "Bắt đầu theo dõi" trên giao diện web, **không chạy cả hai cùng lúc** (cả hai cùng xử lý trùng
1 video sẽ gây lỗi file). Nếu lỡ bật cả hai, công cụ sẽ tự báo "Đang có 1 tiến trình khác theo dõi thư mục này
rồi" thay vì gây lỗi khó hiểu — đóng bớt một bên là xong.

## Dịch bằng Groq (miễn phí, nhanh, khuyến nghị)
Mặc định công cụ dịch qua **Groq** (chạy trên máy chủ ngoài, rất nhanh, miễn phí nhưng giới hạn lượt gọi/phút) —
nếu Groq lỗi (chưa có key, hết mạng, vượt giới hạn...) công cụ **tự động chuyển sang Ollama cục bộ** để không bị
đứng yên, không cần fen can thiệp gì.

Lấy key miễn phí (không cần thẻ):
1. Vào `console.groq.com`, đăng ký/đăng nhập.
2. Vào mục **API Keys** → **Create API Key**, đặt tên tuỳ ý, bấm tạo.
3. Copy chuỗi key hiện ra (dạng `gsk_...`, chỉ hiện 1 lần).
4. Mở `config.yaml`, tìm dòng `groq_api_key: ""`, dán key vào giữa 2 dấu `"` → `groq_api_key: "gsk_xxxx..."`, lưu lại.

Không muốn dùng Groq (chỉ muốn chạy hoàn toàn cục bộ, không qua mạng): đổi `translate.provider` từ `"groq"`
thành `"ollama"` trong `config.yaml`.

## Luồng xử lý (mỗi bước lưu trạng thái trong `_work`, bị ngắt thì chạy tiếp được)
OCR chữ Trung (RapidOCR, bỏ watermark lệch tâm) + ASR (FunASR/Whisper) -> hợp nhất 2 mốc (CHỮ và NÓI) -> dịch Ollama
(từ điển tên riêng tự trích, ngữ cảnh trượt, rút gọn câu dài) -> VieNeu nhân bản giọng -> đặt giọng đúng mốc nói, tăng tốc
vừa phải, hạ tiếng gốc khi có thoại -> phụ đề ASS: hộp che theo tọa độ chữ Trung đo bằng OCR -> FFmpeg -> báo cáo.

Mỗi bước nặng (Quét chữ, Trích từ điển, Dịch, Lồng tiếng, Trộn âm, Ghép video) tự in tiến độ ra cửa sổ CMD mỗi khi
nhảy thêm 10%, kiểu `Dịch: 20/53 câu (38%)`, để dễ theo dõi đang xử lý tới đâu mà không cần đoán.

## Lệnh hữu ích
- Xem thử hộp che trên 1 khung: `python -m vietdub.main preview "Video gốc\ten.mp4" --grid` (chỉ cho video có bảng lời)
- Chạy 1 video: `python -m vietdub.main once "Video gốc\ten.mp4"`
- Chạy lại job từng lỗi: `python -m vietdub.main watch --retry-failed`
- Sửa lời rồi làm lại: mở `Video thành phẩm\ten.loi_thoai.xlsx`, sửa cột TIENG_VIET, lưu vào `Video gốc\kich_ban\ten.xlsx`,
  đưa video lại `Video gốc`. Công cụ tự nhận ra bảng lời đã đổi và làm lại (giọng đã tạo được dùng lại nếu câu không đổi).
- Chỉ muốn phụ đề, giữ tiếng gốc: `tts.engine: none`.

## Xưng hô đúng triều đại (Tống/Minh/Thanh...) và từ điển thuật ngữ
Công cụ tự suy đoán triều đại của phim từ chính chữ Hán trong lời thoại để dùng đúng xưng hô triều đình
(vd: thời Tống hoàng đế = "Quan gia", thời Minh/Thanh = "Bệ hạ", thần tự xưng "thần"...), không còn mặc định
cố định theo một triều đại như trước. Nếu muốn chắc chắn hơn hoặc phim thuộc triều đại ít gặp, có 2 cách:

1. **Ghi rõ bối cảnh cho từng phim (tùy chọn)**: tạo file văn bản thường tên `ten_phim.boi_canh.txt`, đặt cạnh
   video (hoặc trong `Video gốc\kich_ban`), nội dung ví dụ:
   ```
   Phim bối cảnh thời nhà Tống. Hoàng đế xưng hô là "Quan gia", phi tần tự xưng "thần thiếp".
   ```
   Nội dung này được ưu tiên cao nhất, kể cả khi chữ Hán trong phim không rõ ràng.
2. **Xem và sửa từ điển sau khi dịch**: mỗi lần dịch xong, công cụ xuất file `ten_phim.tu_dien.xlsx` vào
   `Video thành phẩm` (cột TIENG_TRUNG / TIENG_VIET), gồm cả tên riêng lẫn các xưng hô triều đình đã dùng.
   Nếu thấy sai, sửa cột TIENG_VIET rồi lưu đè file này vào `Video gốc\kich_ban\ten_phim.tu_dien.xlsx` (hoặc
   cạnh video), chạy lại — công cụ sẽ dùng đúng bản bạn đã sửa thay vì tự đoán lại, và xưng hô sẽ nhất quán
   suốt phim.

## Đã kiểm chứng (chạy thật trong môi trường thử, video giả)
OCR chữ Trung bằng RapidOCR thật (bỏ watermark, bắt được cả câu 2 chữ, dùng lại kết quả khi khung không đổi) · hợp nhất mốc ·
điều phối dịch với máy chủ Ollama giả (tự thử lại khi model trả JSON hỏng, từ điển, lưu đệm, rút gọn) · đặt giọng theo mốc,
tăng tốc, trộn và hạ tiếng nền · hộp che theo tọa độ OCR, câu không có chữ trên hình không vẽ hộp · ghép video · báo cáo ·
xuất Excel · các trạng thái chờ khi chưa bật Ollama / thiếu giọng mẫu.

## CHƯA kiểm chứng (cần bạn thử trên phim thật)
- FunASR / Whisper nhận dạng thật, chất lượng dịch thật của Qwen, giọng VieNeu thật (chỉ thử bằng giọng bíp giả).
- `dub.bed: separate` (audio-separator), bộ mã hóa phần cứng, mọi thứ trên Windows và hiệu năng trên máy 16 GB/iGPU.
- Cách gọi FunASR/VieNeu viết theo tài liệu hiện hành; nếu bản mới đổi API, lỗi sẽ hiện trong nhật ký (VieNeu thiếu -> chờ,
  FunASR lỗi -> tự dùng Whisper).

## Giới hạn đã biết
- Chữ Trung nhiều dòng hoặc đổi vị trí giữa chừng: hộp che theo vùng OCR thấy được; chữ nằm ngoài `ocr.region_y` sẽ bị bỏ sót.
- Một giọng cho mọi nhân vật. Chưa tách giọng gốc khỏi tiếng nền theo mặc định (đang hạ âm lượng).
- Giấy phép mô hình: gói vieneu hiện ghi Apache 2.0, nhưng hãy xem trang mô hình bạn dùng nếu đăng kiếm tiền.
