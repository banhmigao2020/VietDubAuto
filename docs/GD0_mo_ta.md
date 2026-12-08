# VietDubAuto — Bản mô tả GĐ0 (bản làm lại)

> **Trạng thái:** ĐÃ DUYỆT (08/12/2026). Đã chốt Q1–Q7 (mục 16).
> **Sửa 08/12 chiều — CHỜ FEN DUYỆT:** đổi sang **dịch ngoài (ChatGPT / Claude) làm quy trình chính**: mục 1, 2,
> 5 (thêm trạng thái "Chờ bản dịch"), 8 (viết lại), 11 (tạm hoãn), 12, 13, 15, 16.
> **Ngày lập:** 08/12/2026 · **Bản gốc để so sánh:** commit "Bản gốc v15".

---

## 1. Mục đích

VietDubAuto: thả video phim Trung Quốc vào thư mục `Video gốc` → công cụ **tự động** lấy lời Trung và xuất ra file
cần dịch → fen dịch bằng ChatGPT / Claude → thả file đã dịch vào → công cụ **tự động** lồng tiếng bằng giọng mẫu của
fen, che phụ đề Trung bằng phụ đề Việt → xuất vào `Video thành phẩm` (mục 8).

Bản làm lại này giữ lại các phần xử lý chính đang chạy được (quét chữ, nghe tiếng, dịch, tạo giọng, trộn âm,
phụ đề, ghép video) và **viết lại toàn bộ phần điều phối, trạng thái, hàng chờ, giao diện**, vì đó là nơi sinh ra
hầu hết lỗi ở các bản v1–v15.

## 2. Những gì đã chốt (08/12/2026)

| # | Quyết định |
|---|---|
| 1 | Nút **"Loại bỏ"** chuyển video gốc sang `Video gốc\_da_loai_bo`, không bao giờ tự chạy lại |
| 2 | Lỗi thì **tự thử lại tối đa 3 lần** rồi dừng hẳn, chờ fen xem |
| 3 | **Bỏ chế độ chạy CMD**, chỉ còn một cách chạy: giao diện web |
| 4 | Dùng kho GitHub riêng tư `banhmigao2020/VietDubAuto` để lưu code và chạy test tự động trên Windows |
| 5 | Thêm tính năng **nhập file Excel đã dịch từ công cụ khác** |
| 6 | ~~Dịch bằng Groq theo 3 lượt có Hồ sơ phim~~ → **tạm hoãn** (xem #7); giữ lại thiết kế ở mục 11 cho sau |
| 7 | *(08/12 chiều)* **Dịch ngoài là quy trình chính cho MỌI video**: VietDub xuất file tiếng Trung → fen dịch bằng ChatGPT / Claude → thả file đã dịch vào → VietDub lồng tiếng + phụ đề |
| 8 | *(08/12 chiều)* Hai thư mục mới trong thư mục VietDub: **`1. Can dich`** (VietDub để file cần dịch) và **`2. Da dich`** (fen thả file đã dịch). `Video gốc\kich_ban` vẫn đọc như cũ |
| 9 | *(08/12 chiều)* Công cụ dịch ngoài fen dùng: **ChatGPT, Claude** |

## 3. Nguyên tắc làm việc (bắt buộc, áp dụng cho mọi giai đoạn)

1. **Mô tả trước, code sau.** Mọi hành vi (nút, trạng thái, hệ quả phụ) phải có trong file này và được fen duyệt.
2. **Một thay đổi một lần.** Không gộp đổi kiến trúc với thêm tính năng trong cùng một bản.
3. **Không nói "chạy được" khi chưa có test đúng tình huống đó.** Trả lời bằng kết quả chạy thật.
4. **Không gửi bản nào chưa qua bộ test tự động** (mục 13) trên máy Windows của GitHub.
5. **Fen chưa đồng ý thì không sửa gì.**
6. Mỗi bản gửi kèm: số phiên bản, danh sách thay đổi, kết quả test.
7. Trả lời ngắn: kết luận trước → fen cần làm gì → giải thích sau.

## 4. Kiến trúc mới

### 4.1 Một chương trình, một cách chạy
- Mở `VietDub.bat` → chương trình chạy giao diện web và bộ điều phối trong **cùng một tiến trình**, trình duyệt tự mở.
- **Chống chạy 2 bản:** chương trình giữ một **khóa của hệ điều hành** (Windows: mutex có tên). Mở lần 2 thấy
  khóa đã bị giữ → chỉ mở trình duyệt tới bản đang chạy rồi thoát. Hệ điều hành tự nhả khóa ngay khi chương trình
  tắt (kể cả tắt ngang), nên **không còn khóa nào có thể bị sót lại** (khác hẳn lỗi "đang có tiến trình khác theo
  dõi" của bản cũ).
  *(Sửa khi làm GĐ1: bản duyệt ban đầu ghi "giữ cổng mạng". Trên Windows, cách đó có rủi ro cổng còn bị giữ vài
  phút sau khi tắt, làm mở lại không được — nên đổi sang khóa hệ điều hành. Người dùng thấy y như cũ.)*
- Cổng mạng (mặc định 5000) bị chương trình khác chiếm → báo rõ và cho đổi số cổng (`dieu_phoi: cong:` trong
  `config.yaml`).

### 4.2 Một nơi giữ trạng thái
- Toàn bộ hàng chờ, trạng thái, số lần thử, lỗi được lưu trong **một file cơ sở dữ liệu SQLite** `_work\vietdub.db`
  (có sẵn trong Python, không cài thêm).
- **Chỉ bộ điều phối được ghi trạng thái.** Giao diện web chỉ *gửi yêu cầu* cho bộ điều phối; tiến trình xử lý
  video chỉ *báo tiến độ*. Không còn cảnh 3 nơi cùng ghi trạng thái như bản cũ.

### 4.3 Tiến trình xử lý video (worker)
- Mỗi video chạy trong **một tiến trình con riêng** để có thể dừng ngay bất cứ lúc nào.
- Tiến trình con chỉ: đọc cấu hình, làm từng bước, ghi kết quả từng bước vào `_work\<mã video>\`,
  ghi tiến độ vào `progress.json`, thoát với mã kết quả (0 = xong, 2 = lỗi tạm thời, 3 = lỗi cần người xem).
- Bộ điều phối đọc mã thoát để quyết định trạng thái tiếp theo.
- Dừng tiến trình con: tắt cả cây tiến trình (kể cả ffmpeg), **chờ thoát hẳn** rồi mới đụng tới file.

### 4.4 Những phần giữ lại / viết lại

| Giữ lại (chỉ sửa nhỏ) | Viết lại hoàn toàn |
|---|---|
| `ocr.py`, `asr.py`, `translate.py` (đổi prompt + model), `tts.py`, `dub.py` (sửa xếp lịch đặt giọng), `subs.py`, `merge.py` (sửa gộp câu trùng), `ffmpeg_tools.py`, `script_io.py` (mở rộng Excel) | `watcher.py`, `state.py`, phần điều phối trong `main.py`, phần quản lý video trong `webui.py`, giao diện bảng điều khiển |

## 5. Trạng thái video và nút bấm

### 5.1 Bảng trạng thái

| Trạng thái (hiện trên giao diện) | Ý nghĩa | Nút |
|---|---|---|
| **Đang chép vào** | File chưa chép xong (dung lượng còn thay đổi) | ✖ Loại bỏ |
| **Trong hàng chờ (#n)** | Chờ tới lượt, n = số thứ tự | ⬆ Ưu tiên · ✖ Loại bỏ |
| **Đang xử lý** (bước, %) | Đang chạy | ⏸ Tạm dừng · ✖ Loại bỏ |
| **Chờ bản dịch** (đã nhận k/n câu) | Đã xuất file cần dịch, chờ fen thả bản dịch vào `2. Da dich`. **Không chiếm lượt** | ✖ Loại bỏ · *(GĐ3: 📂 Mở file cần dịch · 📋 Chép câu lệnh · ô dán bản dịch)* |
| **Đã tạm dừng** | Đứng yên, giữ tiến độ, **không chiếm lượt** | ▶ Tiếp tục · ✖ Loại bỏ |
| **Lỗi — sẽ thử lại (lần k/3, lúc hh:mm)** | Tự thử lại sau 1, 5, 15 phút | ↻ Thử ngay · ✖ Loại bỏ |
| **Lỗi — cần xem** | Đã hết 3 lần hoặc lỗi không thể tự khỏi. Hiện lý do + cách xử lý | ↻ Làm lại từ đầu · ✖ Loại bỏ |
| **Xong** | Đã có video thành phẩm | ▶ Xem · 🗑 Dọn dữ liệu tạm |
| **Đã loại bỏ** | Video nằm trong `_da_loai_bo` | ↩ Đưa lại hàng chờ |

Không còn: "Xóa" kiểu cũ, "Thử lại khi đang chạy" (trùng chức năng), "Tạm dừng (chờ)" (gây nhầm).

### 5.2 Tác dụng chính xác của từng nút

| Nút | Làm gì | Hệ quả |
|---|---|---|
| ⬆ Ưu tiên | Đưa video lên đầu hàng chờ | Video đang xử lý **không** bị ngắt; video này chạy ngay sau |
| ⏸ Tạm dừng | Dừng tiến trình, giữ toàn bộ dữ liệu tạm | **Video kế tiếp trong hàng chờ chạy ngay** (≤ 10 giây) |
| ▶ Tiếp tục | Đưa video về **cuối** hàng chờ | Làm tiếp từ điểm đã lưu (mục 6), không làm lại từ đầu |
| ✖ Loại bỏ | Dừng nếu đang chạy → xóa dữ liệu tạm → chuyển video gốc (và bảng lời đi kèm nếu có) sang `_da_loai_bo` | Video kế tiếp chạy ngay (≤ 10 giây). **Không xóa vĩnh viễn** file gốc của fen |
| ↩ Đưa lại hàng chờ | Chuyển video từ `_da_loai_bo` về `Video gốc` | Vào cuối hàng chờ, xử lý từ đầu |
| ↻ Thử ngay | Bỏ thời gian chờ, đưa lên **đầu** hàng chờ | Làm tiếp từ điểm đã lưu |
| ↻ Làm lại từ đầu | Xóa dữ liệu tạm, đặt lại số lần thử = 0, đưa vào cuối hàng chờ | Xử lý lại toàn bộ |
| 🗑 Dọn dữ liệu tạm | Xóa `_work\<mã video>` của video đã xong | Không đụng video thành phẩm |
| 🎙 Lồng tiếng lại *(08/12)* | Video **Xong**: đưa video gốc về, giữ phần quét chữ / nghe tiếng, đọc thêm bản dịch mới trong `2. Da dich` (ghép lên bản cũ, file mới thắng — sửa vài câu chỉ cần thả file có các câu đó), làm lại tạo giọng → ghép video | Câu không đổi dùng lại giọng đã tạo; thành phẩm cũ bị thay |
| ↻ Làm lại từ đầu *(cả video Xong, 08/12)* | Như trên nhưng xóa dữ liệu tạm, chạy lại cả quét chữ; bản dịch đã dùng tự trả về `2. Da dich` | Đã "Dọn dữ liệu tạm" thì chỉ còn nút này |

Mỗi nút có hộp xác nhận ghi rõ hệ quả. Nút bấm khi trạng thái đã đổi (ví dụ video vừa xong) → báo
"Trạng thái đã thay đổi, không làm gì" thay vì làm sai.

### 5.3 Quy tắc hàng chờ
- **Mỗi lúc chỉ một video đang xử lý** (máy 16 GB RAM).
- Video mới được thêm vào **cuối** hàng chờ theo thời điểm phát hiện, **không** theo ngày sửa file.
- Video được coi là "chép xong" khi dung lượng không đổi qua 2 lần quét liên tiếp (5 giây/lần).
- Video vừa thả vào **hiện ngay** trên bảng (trạng thái "Đang chép vào"), không phải chờ tới lượt mới hiện.
- Tắt ngang chương trình khi đang xử lý → lần mở sau, video đó về **đầu** hàng chờ và làm tiếp từ điểm đã lưu.
- Video thả lại `Video gốc` kèm bảng lời đã sửa (đã có kết quả cũ) → vào hàng chờ, chỉ làm lại phần thay đổi
  (giữ hành vi tốt của bản cũ).
- **Mỗi video chạy 2 lượt** (mục 8): lượt 1 = kiểm tra video, quét chữ, nghe tiếng, xuất file cần dịch → "Chờ bản
  dịch". Lượt 2 (khi đã nhận đủ bản dịch) = vào **cuối** hàng chờ → lồng tiếng, phụ đề, ghép video. Lượt 2 không làm
  lại các bước của lượt 1 (đã lưu tiến độ).

### 5.4 Thử lại khi lỗi
- **Lỗi tạm thời** (file đang bị khóa, mất mạng, hết bộ nhớ tạm thời…): tự thử lại sau **1 → 5 → 15 phút**.
  Hết 3 lần → "Lỗi — cần xem".
- **Lỗi không thể tự khỏi** (file video hỏng, thiếu giọng mẫu, thiếu ffmpeg, Excel sai cấu trúc…):
  chuyển thẳng "Lỗi — cần xem", **không** thử lại vô ích.
- *(Khi dịch tự động được bật lại sau này)* Lỗi của nguồn dịch (sai key, hết lượt) **không** làm video lỗi: tự
  chuyển model khác / Ollama (mục 11).
- Mọi thông báo lỗi bằng tiếng Việt, gồm: chuyện gì xảy ra · ở bước nào · fen nên làm gì.

## 6. Lưu tiến độ (để Tạm dừng / tắt ngang không mất công)

| Bước | Điểm lưu |
|---|---|
| Kiểm tra video | Cả bước (nhanh) |
| Quét chữ Trung (OCR) | **Mỗi đoạn 60 giây phim** (bản cũ: dừng là quét lại từ đầu) |
| Nghe tiếng (ASR) | Cả bước *(sửa 08/12: chia đoạn âm thanh sẽ cắt ngang câu nói; bước này nhanh ~4 phút/giờ phim)* |
| Xuất file cần dịch | Cả bước (nhanh) |
| Nhận bản dịch | Từng file đã nhận; ghép theo ID |
| Tạo giọng | Từng câu (đã có) |
| Trộn âm, ghép video | Làm lại cả bước (nhanh, an toàn hơn lưu dở) |

## 7. An toàn file trên Windows (nguyên nhân lỗi WinError 32 cũ)
1. Chỉ di chuyển / xóa file khi **mọi** tiến trình có thể đang mở nó đã thoát hẳn.
2. Gặp "file đang được tiến trình khác dùng" → chờ 2 giây, thử lại tối đa 5 lần, rồi mới báo lỗi tạm thời.
3. Mọi file đang ghi dở dùng tên tạm (`*.dang_ghi`), ghi xong mới đổi tên → không bao giờ có file nửa vời.
4. Chỉ xóa bên trong `_work\`. Không bao giờ xóa trong `Video gốc`, `Video thành phẩm` (chỉ di chuyển).
5. Đường dẫn có dấu tiếng Việt và khoảng trắng phải chạy được (có test riêng).

## 8. Dịch ngoài bằng ChatGPT / Claude (QUY TRÌNH CHÍNH — sửa 08/12 chiều)

### 8.1 Quy trình
1. Fen thả video vào `Video gốc`.
2. VietDub (lượt 1) quét chữ + nghe tiếng, **không dịch**, xuất vào `1. Can dich\`:
   - `TenPhim [VD0007].xlsx` — file cần dịch (mục 8.2). `VD0007` là **mã phim** do VietDub đặt, dùng để nhận ra
     bản dịch trả về là của video nào, kể cả khi AI đổi tên file.
   - `TenPhim [VD0007].txt` — cùng nội dung dạng chữ, chia sẵn từng phần 150 câu để dán vào khung chat.
   Video chuyển sang **"Chờ bản dịch"** (không chiếm lượt, video khác vẫn chạy).
3. Fen mở ChatGPT hoặc Claude, gửi file Excel (hoặc dán từng phần của file .txt) kèm **câu lệnh mẫu** (mục 8.4 — có
   sẵn trong sheet HUONG_DAN của file Excel).
4. Fen lưu bản dịch vào `2. Da dich\` — **tên gì cũng được**:
   - AI trả file Excel → tải về, lưu vào `2. Da dich\`.
   - AI trả chữ → mở Notepad, dán vào, lưu thành file `.txt` trong `2. Da dich\`. Phim dài thì mỗi phần một file,
     hoặc dán nối tiếp vào cùng một file.
5. VietDub tự thấy file mới → nhận ra của video nào (mục 8.3) → ghép theo ID → kiểm tra (mục 8.6):
   - Đủ câu, không lỗi nặng → video vào **cuối** hàng chờ → lượt 2: lồng tiếng, phụ đề, ghép video → `Video thành
     phẩm`. File bản dịch đã dùng được cất vào `2. Da dich\_da_dung\`.
   - Chưa đủ câu → vẫn "Chờ bản dịch", hiện "đã nhận 300/750 câu, còn thiếu ID 301–750".
   - Có lỗi nặng → vẫn "Chờ bản dịch", xuất `TenPhim [VD0007].kiem_tra.xlsx` vào `2. Da dich\` chỉ rõ từng dòng sai.

**Thời gian, hộp che, mốc nói luôn lấy từ chính VietDub đo trên video.** Từ file trả về, VietDub chỉ lấy **ID** và
**tiếng Việt** — AI có làm lệch cột thời gian hay sửa cột tiếng Trung cũng không ảnh hưởng.

### 8.2 File cần dịch (VietDub xuất ra)
Sheet `DICH`:

| Cột | Nội dung |
|---|---|
| ID | Số thứ tự câu (không được đổi) |
| THOI_GIAN | Lúc câu xuất hiện, để fen dò khi cần |
| TIENG_TRUNG | Lời Trung (từ quét chữ / nghe tiếng — **có thể sai chữ**) |
| SO_TIENG_TOI_DA | Số tiếng Việt tối đa để đọc kịp (mục 9) |
| TIENG_VIET | **Để trống — chỗ điền bản dịch** |
| GHI_CHU | Tùy ý, VietDub bỏ qua |

Sheet `HUONG_DAN`: các bước 3–4 ở trên + **câu lệnh mẫu** (mục 8.4) đã điền sẵn mã phim và tên phim, chỉ việc chép.
Sheet `THONG_TIN`: mã phim, tên video, số câu, ngày xuất.

### 8.3 Nhận ra bản dịch là của video nào
*(Sửa 08/12 tối, sau khi fen chạy thử)* Mã phim trong file **không thuộc video nào VietDub đang có** (vd `VD9000` của file
xuất từ `KIEM_TRA`) → bỏ qua mã, xét tiếp tên file rồi nội dung. Mã của một video **đang có nhưng chưa tới lượt chờ
bản dịch** → chờ, không gán sang video khác.
Theo thứ tự: (1) **mã phim** `[VD0007]` có trong tên file hoặc trong nội dung; (2) tên file trùng tên phim;
(3) so nội dung: bộ ID và lời Trung (nếu có) khớp với đúng một video đang "Chờ bản dịch". Không nhận ra được, hoặc
khớp nhiều video → báo trên giao diện + nhật ký, **không đoán bừa**.

Định dạng nhận được:
- **Excel** (bất kỳ tên, sheet nào có cột `ID` và `TIENG_VIET`; cũng nhận tiêu đề "Tiếng Việt", "Bản dịch").
- **Chữ (.txt)**: mỗi dòng `ID | câu tiếng Việt` (cũng nhận `ID. câu`, `ID: câu`, `ID<Tab>câu`). Dòng không bắt đầu
  bằng số thì bỏ qua (lời chào, giải thích của AI...).
- **Nhiều file / nhiều phần** cho cùng một video → ghép theo ID; cùng một ID có ở nhiều file thì lấy file mới nhất.
- *(08/12 tối)* File có dòng dạng `ID | câu` thì **chỉ** nhận các dòng dạng đó (lời ghi chú đánh số của AI như
  "1. Tôi đã giữ xưng hô…" không được ghi đè câu 1). Nhận cả bảng markdown `| 12 | câu |`.
- File chưa nhận ra / hỏng: liệt kê trong `2. Da dich\_VIETDUB_CHUA_NHAN_RA.txt` (tự xóa khi hết vấn đề) và trên
  trang trạng thái. "Làm lại từ đầu" một video đã xong lượt 2 → các file bản dịch đã dùng tự trả về `2. Da dich`.
- Thành phẩm: `Video thành phẩm\<tên>_VI.mp4` + `<tên>.vi.srt` + `<tên>.can_sua.xlsx` (nếu có câu cần sửa).
- Chạy chương trình: `CHAY_VIETDUB.bat` → trang trạng thái tạm `http://127.0.0.1:5050` (giao diện đầy đủ ở GĐ3).

### 8.4 Câu lệnh mẫu cho ChatGPT / Claude
(Có sẵn trong sheet `HUONG_DAN`, đã điền mã phim, tên phim.)
```
Bạn là biên dịch viên lồng tiếng phim Trung Quốc cho khán giả Việt Nam.
Mã phim: [VD0007] · Tên phim: {tên phim}
Tôi gửi lời thoại tiếng Trung của phim (file Excel, hoặc dán từng phần). Mỗi câu gồm: ID, lời Trung, số tiếng tối đa.

TRƯỚC KHI DỊCH (không cần in ra): đọc hết lời thoại, tự xác định thể loại, thời đại, các nhân vật và ai xưng hô với
ai thế nào; giữ nhất quán suốt phim.

QUY TẮC:
1. Dịch thoát ý, nói tự nhiên khi đọc thành tiếng; hạn chế tối đa ẩn dụ, điển tích — nói thẳng ý thật.
2. Giọng văn đúng thể loại và thời đại. Phim cổ trang: không dùng từ hiện đại (thành phố, anh ấy, tôi, ok...).
   Phim hiện đại: không dùng từ cổ.
3. Xưng hô đúng thân phận và quan hệ người nói – người nghe, giữ nhất quán (vd vua: trẫm – khanh; quan: thần – bệ hạ).
4. Tên người, địa danh, chức tước dùng âm Hán-Việt (陈长命 → Trần Trường Mệnh, 锦衣卫 → Cẩm Y Vệ). Không dùng pinyin.
5. Mỗi câu KHÔNG vượt số tiếng tối đa (số tiếng = số chữ cách nhau bởi dấu cách). Thiếu chỗ thì bỏ từ đệm, giữ ý chính.
6. Viết để máy đọc: số viết bằng chữ (5万 → năm vạn), không ngoặc, không chú thích, không viết tắt, không ghi tên
   người nói, không emoji.
7. Từ lặp (好好好, 走走走) dịch một lần, trừ khi lặp có nghĩa.
8. Lời Trung do máy nhận dạng nên CÓ THỂ SAI chữ: suy theo ngữ cảnh mà dịch đúng ý (vd 既往不各 thực ra là 既往不咎).
9. Không gộp, không tách, không bỏ câu nào. Giữ nguyên ID.

CÁCH TRẢ LỜI:
- Nếu bạn tạo được file Excel: trả lại đúng file đó, điền cột TIENG_VIET, giữ nguyên các cột khác.
- Nếu không: trả lời bằng chữ, dòng đầu ghi đúng [VD0007], sau đó mỗi dòng: ID | câu tiếng Việt
- Phim dài: dịch lần lượt từng phần 150 câu, hết mỗi phần thì dừng, chờ tôi nhắn "tiếp".
```
Câu lệnh có thể chỉnh sau khi fen chạy thử vài phim thật.

### 8.5 Quy tắc viết lời Việt (máy đọc nguyên văn từng chữ)
- Một dòng = một người nói. Hai người trong một dòng → tách thành hai dòng.
- Không ngoặc, không "(cười)", không "A:" đầu câu, không emoji, không viết tắt.
- Số viết bằng chữ: "ba trăm lượng", "năm Thiên Bảo thứ mười".
- Kết câu bằng `.` `?` `!`; dấu `...` chỉ dùng khi thật sự ngập ngừng.
- Từ lặp trong tiếng Trung (好好好, 对对对) dịch **một lần**, trừ khi lặp mang nghĩa.
- Không vượt SO_TIENG_TOI_DA.
- Phụ đề: tối đa 42 ký tự/dòng, 2 dòng, tối đa 17 ký tự/giây (theo chuẩn phụ đề tiếng Việt của Netflix).

### 8.6 Bộ kiểm tra bản dịch
- **Lỗi nặng → chưa chạy lượt 2, báo từng dòng:** ID lạ (không có trong file cần dịch), ID trùng trong cùng một
  file mà nội dung khác nhau, file đang mở trong Excel (bị khóa — chờ rồi đọc lại), file hỏng không đọc được.
- **Chưa đủ câu** → không phải lỗi: tiếp tục chờ, hiện số câu còn thiếu.
- **Cảnh báo → vẫn chạy, ghi báo cáo:** quá số tiếng, còn chữ Hán, có ngoặc / ký tự lạ / emoji, chữ số chưa viết
  thành chữ, câu trống.
- Câu quá số tiếng vẫn được lồng theo mục 9.3 (rút gọn không được thì tăng tốc tối đa 1,35, cắt đuôi + "CẦN SỬA").

### 8.7 Cách phụ (giữ từ bản trước)
- Đặt `TenPhim.xlsx` theo **Excel chuẩn** (bảng dưới) vào `Video gốc\kich_ban\` trước khi thả video → bỏ qua lượt
  chờ bản dịch, lồng tiếng luôn (thời gian lấy từ file, đối chiếu với mốc đo trên video, lệch > 0,5 giây thì báo).
- `TenPhim.vi.srt` tiếng Việt cạnh video → đổi sang Excel chuẩn rồi xử lý như trên.

Excel chuẩn (sheet `LOI_THOAI`, dòng 1 là tiêu đề):

| Cột | Bắt buộc | Định dạng / ý nghĩa |
|---|---|---|
| ID | Có | Số nguyên, không trùng |
| BAT_DAU / KET_THUC | Có | `00:01:23,450` (giờ:phút:giây,mili), KET_THUC > BAT_DAU |
| TIENG_TRUNG | Nên có | Đối chiếu, chống lặp, che phụ đề |
| TIENG_VIET | Có | Chữ hiện trên phụ đề |
| LOI_DOC | Không | Câu để lồng tiếng nếu muốn khác phụ đề. Trống = đọc TIENG_VIET |
| NHAN_VAT | Nên có | Người nói (tên Hán-Việt) |
| THOAI_TU / THOAI_DEN | Không | Lúc miệng bắt đầu / thôi nói. Trống = VietDub tự đo |
| LONG_TIENG | Không | `KHONG` = chỉ hiện phụ đề, không đọc (biển hiệu, bài hát) |
| GHI_CHU | Không | VietDub bỏ qua |

Các cột của bản cũ (`BAT_DAU_GIAY`, `KET_THUC_GIAY`, `BBOX_*`, `NGUON`, `CO_CHE`…) vẫn đọc được.

## 9. Khớp thời gian tiếng Việt với tiếng Trung

### 9.1 Đo bằng số tiếng, không đếm ký tự
Một chữ Hán = một âm tiết; tiếng Việt cũng đơn âm tiết. Vì vậy **"số tiếng"** (số chữ cách nhau bởi dấu cách)
là thước đo chính. Bản cũ đếm ký tự (18 ký tự/giây) → sai nhiều ("nghiêng" 7 ký tự nhưng chỉ 1 tiếng).

### 9.2 Công thức
`SO_TIENG_TOI_DA = làm tròn xuống( thời lượng nói × tốc độ giọng fen × 1,1 )`
- **Thời lượng nói** = THOAI_DEN − THOAI_TU (lúc miệng nói), không dùng lúc chữ hiện trên hình.
  *(Sửa 08/12 tối)* Câu chưa có mốc nói (bộ nghe tiếng không bắt được) → **ước** = số chữ Hán ÷ 4 chữ/giây.
  Kết quả luôn kẹp trong lúc chữ hiện trên hình, tối thiểu 2 tiếng.
- **Tốc độ giọng fen** đo thật **một lần** ("Hiệu chuẩn giọng" trong Cài đặt): tạo 20 câu mẫu bằng giọng mẫu,
  đo số tiếng/giây trung bình. Đổi giọng mẫu → tự đo lại.

### 9.3 Khi câu Việt dài hơn chỗ trống — xử lý theo thứ tự
1. **Rút gọn chữ trước khi tạo giọng** (nhờ AI, kèm con số tiếng cụ thể).
2. **Mượn khoảng im lặng phía sau**, chừa tối thiểu 0,15 giây trước câu kế tiếp.
3. **Mượn tối đa 0,2 giây phía trước** nếu chỗ đó im lặng.
4. **Tăng tốc**, tối đa **1,35 lần** (Q1), giữ nguyên cao độ. Mức tối đa chỉnh được trong Cài đặt.
5. Vẫn không vừa → **không bao giờ chồng tiếng** (Q2 = a): câu được đọc ở tốc độ tối đa 1,35; phần còn tràn
   quá "cửa sổ" (tới trước câu sau 0,15 giây) bị **cắt, có giảm dần âm lượng trong 0,15 giây cuối** để không nghe cụt.
   Câu đó vẫn bị đánh dấu "CẦN SỬA" trong báo cáo, ghi rõ số giây bị cắt, kèm gợi ý câu ngắn hơn
   (phần bị cắt có thể mất vài chữ cuối — fen sửa chữ rồi bấm "Tạo lại câu này").
- **Không làm chậm hình** (phá nhịp phim và hộp che phụ đề).
- **Câu ngắn hơn chỗ trống:** giữ tốc độ tự nhiên, căn đầu câu theo lúc miệng bắt đầu nói. Không kéo chậm giọng.

## 10. Chống chồng tiếng và lặp tiếng

### 10.1 Bốn nguyên nhân tìm thấy trong code v15
1. `merge.py`: câu nghe được mà không khớp chữ trên hình bị thêm thành **dòng riêng** → một câu nói bị lồng 2 lần.
2. `dub.py`: câu tràn vẫn được **cộng đè** lên câu sau → chồng tiếng.
3. Không có bước **nghe lại** giọng đã tạo → máy đọc thừa/lặp từ cũng không ai biết.
4. Khoảng thời gian nói của hai câu liền nhau có thể **gối lên nhau**.

### 10.2 Quy trình 7 bước
1. **Làm sạch bảng câu:** gộp/loại dòng trùng nội dung mà thời gian chồng hoặc cách nhau < 0,5 giây;
   sửa mốc thời gian chồng nhau (cắt ở điểm giữa).
2. **Chuẩn hóa chữ để đọc:** số → chữ, bỏ ngoặc và ký tự lạ; từ lặp liền nhau (ví dụ "được được") chỉ giữ khi
   câu tiếng Trung cũng lặp.
3. **Tạo giọng rồi nghe lại:** mỗi câu tạo xong → PhoWhisper (bộ nhận dạng tiếng Việt mã nguồn mở của VinAI)
   nghe lại → so với chữ. Thừa, lặp, thiếu từ, hoặc thời lượng bất thường → tạo lại, tối đa 3 lần, chọn bản đúng nhất.
   Câu vẫn sai sau 3 lần → "CẦN SỬA".
   **Mặc định TẮT (Q4).** Fen tự bật/tắt bằng công tắc "Nghe lại kiểm tra giọng" trong Cài đặt; có tác dụng từ
   video bắt đầu xử lý sau khi bật. Khi tắt: bước 3 bỏ qua (nhanh hơn), các bước 1, 2, 4–7 vẫn chạy — vẫn chặn
   được lồng 2 lần cùng một câu và chồng tiếng, nhưng **không** bắt được lỗi máy đọc tự lặp/thừa từ trong một câu.
   Thời gian tốn thêm khi bật sẽ được đo thật ở GĐ2 và ghi cạnh công tắc.
4. **Cắt khoảng lặng thừa** ở đầu và cuối mỗi câu giọng.
5. **Xếp lịch đặt giọng:** mỗi câu chỉ được nằm trong "cửa sổ" từ lúc bắt đầu tới trước câu sau 0,15 giây;
   tràn → xử lý theo mục 9.3. Không có ngoại lệ.
6. **Kiểm tra toàn rãnh giọng sau khi trộn:** tìm đoạn hai giọng chồng nhau (phải = 0), chỗ cuối câu trước
   lặp đầu câu sau.
7. **Báo cáo:** liệt kê câu cần xem + lý do; trên giao diện fen **nghe thử từng câu, sửa chữ, bấm "Tạo lại câu này"**
   → chỉ tạo lại và ghép lại câu đó, không chạy lại cả phim.

## 11. Dịch bằng Groq — TẠM HOÃN (08/12 chiều)

> **09/12: thay bằng "Dịch bằng AI, song song với dịch thủ công" (GĐ2 phần 2.5, xem `docs/GD2_ke_hoach.md`).**
> Dịch thủ công vẫn là cách mặc định; AI (Claude / ChatGPT / DeepSeek / Gemini) là lựa chọn thêm, fen bật cho từng
> video hoặc cho mọi video mới. Phần dưới giữ để đối chiếu.

> Dịch ngoài (mục 8) là quy trình chính. Thiết kế dưới đây giữ lại để làm sau, khi muốn VietDub tự dịch. Công cụ
> thử nguồn dịch (`THU_MODEL.bat`, 4 nguồn) và nhánh `gd2-1c-chuyen-huong` (tự chuyển model khi quá tải) giữ nguyên
> để phát triển tiếp.

### 11.1 Model
- Chính: **`openai/gpt-oss-120b`** (chính thức). Dự phòng trong Groq: **`openai/gpt-oss-20b`**.
  Tùy chọn thử: `qwen/qwen3.8-27b` (bản xem trước, có thể bị Groq ngừng bất cứ lúc nào).
- Model đang cài ở v15 (`llama-3.1-8b-instant`) bị Groq ghi là ngừng từ 16/08/2026 → **bỏ**.
- Tên model **không gắn chết trong code**: mỗi lần chạy, VietDub hỏi Groq danh sách model còn sống, chọn theo
  thứ tự ưu tiên trong cấu hình.
- Trước GĐ2: thử 2 model trên 50 câu thật của fen, fen đọc rồi chọn (Q6 = có).

### 11.2 Lượt 1 — Hồ sơ phim (mỗi phim một lần)
- AI đọc toàn bộ lời Trung → lập hồ sơ: thể loại · thời đại **kèm bằng chứng** (không đủ bằng chứng thì ghi
  "không rõ") · nhân vật (tên Trung, Hán-Việt, giới tính, thân phận, tuổi tương đối) · **bảng xưng hô ai gọi ai**
  · địa danh · chức tước · thuật ngữ.
- **Tên riêng:** âm Hán-Việt tra bằng máy từ dữ liệu chuẩn Unicode (Unihan); AI chỉ chọn khi chữ có nhiều âm
  → không bịa tên.
- Xuất `TenPhim.ho_so.xlsx` (4 sheet: TONG_QUAN, NHAN_VAT, XUNG_HO, THUAT_NGU) vào `Video thành phẩm`.
  Fen sửa rồi đặt vào `Video gốc\kich_ban\` → lần sau dùng bản của fen. **Bản fen sửa luôn thắng AI.**
- File `TenPhim.boi_canh.txt` của bản cũ vẫn dùng được (ghi chú tự do, ví dụ "Thời Tống").
- Lập hồ sơ xong → **dịch luôn** (Q3 = a, tự động hoàn toàn). Fen sửa hồ sơ sau, đặt vào `kich_ban` rồi bấm
  "Dịch lại theo hồ sơ mới" → chỉ dịch lại và lồng lại những câu bị ảnh hưởng.

### 11.3 Lượt 2 — Dịch theo lô 20–30 câu
- Mỗi lần gửi = **phần cố định** (quy tắc + hồ sơ phim, giữ nguyên từng chữ để Groq lưu đệm — phần lưu đệm
  không tính vào giới hạn lượt dùng) + **phần thay đổi** (khoảng 5 câu đã dịch trước đó + các câu cần dịch kèm
  số tiếng tối đa + nhân vật nếu biết).
- Kết quả bắt buộc dạng JSON; code luôn tự kiểm tra lại, sai thì gửi lại.
- `reasoning_effort` để mức thấp để tiết kiệm token.

### 11.4 Lượt 3 — Soát (code làm, không đoán)
- Đếm số tiếng → câu vượt gửi lại riêng kèm con số cụ thể.
- Đối chiếu xưng hô với bảng XUNG_HO của hồ sơ (theo người nói / người nghe AI đã ghi ra).
- Bắt chữ Hán còn sót, từ lặp, ngoặc, chữ số.

### 11.5 Prompt

**Prompt 1 — Hồ sơ phim**
```
Bạn là trưởng nhóm biên dịch phim Trung Quốc sang tiếng Việt để lồng tiếng.
Đọc toàn bộ lời thoại tiếng Trung bên dưới và lập HỒ SƠ PHIM. Chưa dịch câu nào.
1. the_loai: chọn từ [hiện đại, cung đình, gia đấu, quyền thần, giang hồ, tiên hiệp, xuyên không, dân quốc, khác]; được chọn nhiều.
2. thoi_dai: triều đại/thời kỳ + BẰNG CHỨNG là từ ngữ trong lời thoại (vd 官家 → Tống). Không đủ bằng chứng thì ghi "không rõ", không được đoán.
3. nhan_vat: ten_trung, ten_han_viet (chọn đúng âm trong BẢNG ÂM HÁN-VIỆT kèm theo), gioi_tinh, than_phan, tuoi_tuong_doi.
4. xung_ho: [{nguoi_noi, nguoi_nghe, tu_xung, goi_doi_phuong, bang_chung}].
5. dia_danh, chuc_tuoc, thuat_ngu: [{zh, vi}].
Chỉ trả về JSON đúng khuôn, không thêm chữ nào khác.
```

**Prompt 2 — Dịch (phần cố định)**
```
Bạn là biên dịch viên lồng tiếng phim Trung Quốc cho khán giả Việt Nam.
HỒ SƠ PHIM (bắt buộc tuân theo): {ho_so_phim}
QUY TẮC:
1. Dịch thoát ý, nói tự nhiên khi đọc thành tiếng; hạn chế ẩn dụ, điển tích — nói thẳng ý thật.
2. Giọng văn đúng thể loại/thời đại trong hồ sơ: hiện đại không dùng từ cổ; cổ trang không dùng từ hiện đại;
   xuyên không làm theo ghi chú trong hồ sơ.
3. Xác định người nói và người nghe từ ngữ cảnh, dùng đúng bảng xung_ho. Cặp chưa có trong bảng:
   suy theo thân phận và tuổi, rồi giữ nhất quán.
4. Tên người, địa danh, chức tước: viết ĐÚNG như hồ sơ.
5. Mỗi câu không vượt so_tieng_toi_da (số chữ cách nhau bởi dấu cách); thiếu chỗ thì bỏ từ đệm, giữ ý chính.
6. Từ lặp trong tiếng Trung (好好好, 对对对): dịch một lần, trừ khi lặp mang nghĩa.
7. Viết cho máy đọc: số viết bằng chữ, không ngoặc, không chú thích, không viết tắt, không ghi tên người nói.
8. Không sót chữ Hán. Đủ mọi id, đúng thứ tự, không gộp hay tách câu.
Chỉ trả về JSON: {"lines":[{"id":"","nguoi_noi":"","nguoi_nghe":"","vi":""}]}
```
Phần thay đổi mỗi lô: các câu đã dịch ngay trước (ngữ cảnh) + `[{id, zh, so_tieng_toi_da, nhan_vat}]`.

**Prompt 3 — Rút gọn**
```
Câu id {id} đang {n} tiếng, tối đa {m} tiếng. Viết lại không quá {m} tiếng, giữ ý chính, giữ tên riêng và xưng hô.
Chỉ trả về JSON: {"id":"","vi":""}
```
Prompt 2 cũng dùng được với công cụ dịch bên ngoài (cách A, mục 8.1): dán prompt + file Excel.

### 11.6 Bảng xưng hô mặc định theo thể loại (hồ sơ từng phim luôn được ưu tiên)

| Thể loại | Xưng hô thường gặp |
|---|---|
| Cung đình | Vua: trẫm – khanh/ái phi · Quan: thần – bệ hạ/hoàng thượng · Hậu/phi với người dưới: bổn cung · Phi với vua: thần thiếp · Hầu hạ: nô tài/nô tì · Vương gia: bổn vương |
| Riêng nhà Tống | Vua thường được gọi "quan gia" (官家) |
| Quyền thần/triều chính | Hạ quan – đại nhân · Thừa tướng: bổn tướng/lão phu |
| Gia đình cổ trang | Phụ thân/mẫu thân – con/nhi tử/nữ nhi · Phu quân/tướng công – nương tử · Huynh/đệ/tỷ/muội |
| Giang hồ | Tại hạ – các hạ/huynh đài/cô nương · Tiền bối – vãn bối |
| Tiên hiệp | Sư tôn/sư phụ – đồ nhi · Đạo hữu · Bổn tọa |
| Dân quốc | Thiếu soái, đốc quân, tiểu thư, thiếu gia · Tôi – anh/cô |
| Hiện đại | Tôi/anh/em/cậu/mày–tao theo tuổi và mức thân · Cấp trên: sếp, hoặc chức danh + họ |
| Xuyên không | Độc thoại/suy nghĩ: kiểu hiện đại · Đối thoại: kiểu cổ trang · Giữ chỗ phim cố ý chêm từ hiện đại để gây cười |

### 11.7 Giới hạn miễn phí và xử lý
- Groq miễn phí (gpt-oss-120b): 30 lượt/phút, 1.000 lượt/ngày, 8.000 token/phút, 200.000 token/ngày.
- VietDub đọc thông số còn lại Groq trả về sau mỗi lần gọi: sắp chạm giới hạn phút → tự chờ; hết lượt ngày →
  chuyển `gpt-oss-20b` → hết nữa → Ollama.
- **API key được đọc lại ở mỗi lô** → lưu key trên giao diện có tác dụng ngay, kể cả video đang chạy.
- Đang dùng Ollama vì Groq lỗi → cứ khoảng 2 phút thử lại Groq, được thì quay về.
- Giao diện luôn hiện: **"Đang dịch bằng: Groq gpt-oss-120b"** hoặc **"Đang dùng Ollama vì: key sai (401)"**.

## 12. Giao diện

- **Góc trên:** số phiên bản · nút mở thư mục `Video gốc`, `1. Can dich`, `2. Da dich`.
- **Bảng điều khiển:** mọi video (kể cả đang chép, trong hàng chờ, đã loại bỏ), cột: số thứ tự, tên, trạng thái,
  bước hiện tại + %, thời gian còn lại ước tính, nút (mục 5).
- **Chi tiết video:** từng bước, nhật ký riêng của video đó, bảng "câu cần sửa" (nghe thử, sửa chữ,
  "Tạo lại câu này"), tải Excel lời thoại.
  *(GĐ3a — làm trước, 08/12 tối, fen duyệt)* Trang `/video/<id>`: bảng mọi câu (Trung, Việt sửa trực tiếp, số tiếng /
  tối đa tự đếm khi gõ, đỏ = bị cắt đuôi, vàng = đọc nhanh), nghe tiếng gốc / giọng lồng từng câu, lọc câu cần sửa,
  xem thành phẩm, tải Excel. "Lưu và lồng tiếng lại" chỉ tạo giọng lại các câu đã sửa. Video "Chờ bản dịch": ô dán
  nguyên câu trả lời của ChatGPT / Claude, và gõ thẳng câu còn thiếu.
- **Video "Chờ bản dịch":** 📂 mở file cần dịch · 📋 chép câu lệnh mẫu (mục 8.4) · **ô dán bản dịch** (dán thẳng câu
  trả lời của ChatGPT / Claude, khỏi phải lưu file .txt) · số câu đã nhận / còn thiếu · kết quả kiểm tra.
- **Nhật ký chung:** như bản cũ.
- **Cài đặt:** hiệu chuẩn giọng · tốc độ tối đa (mặc định 1,35) · công tắc "Nghe lại kiểm tra giọng" (mặc định
  tắt) · cổng mạng. *(Phần API key / chọn model chỉ cần khi dịch tự động được bật lại — mục 11.)*
- **Dọn dẹp:** như bản cũ.

*(GĐ3b — 08/12, fen duyệt)* Đã làm: trang chính có số phiên bản + 4 nút mở thư mục (thêm `Video thành phẩm`), cột
bước + % + thanh tiến độ + "còn ~N phút" (ước từ `_work/thoi_gian_cac_buoc.csv` trên máy fen, trung bình 10 lần gần
nhất, bỏ video mẫu < 30 giây; chưa có số đo thì dùng số mặc định), hộp xác nhận giải thích hệ quả từng nút, nút "Dọn
dữ liệu tạm của mọi video đã xong". Trang `/nhat_ky` (nhật ký chung, mới nhất trên cùng). Trang chi tiết thêm mục "Các
bước xử lý và nhật ký" (thời gian + ghi chú từng bước, nhật ký riêng của video). Trang `/cai_dat`: giọng mẫu + kết quả
đo, nút **Đo lại giọng** (chạy nền, hiện câu x/20), và các mục: tốc độ tối đa, khoảng nghỉ, hạ tiếng gốc, cỡ chữ,
đệm hộp che, vùng quét chữ, giới hạn tìm chữ, đọc lại tại chỗ, bỏ chữ ngoài phụ đề, số câu mỗi phần .txt, cổng.
Cài đặt lưu vào **`cai_dat.yaml`** cạnh `config.yaml` (chỉ ghi mục đã đổi; không đụng `config.yaml`; xóa file = về
mặc định); áp dụng cho video bắt đầu xử lý sau đó, đổi cổng phải mở lại. "Nghe lại giọng" để phần 2.6.

## 13. Kiểm thử

### 13.1 Test tự động trên GitHub (máy Windows của GitHub, mỗi lần sửa code)
Dùng video mẫu 10 giây đi kèm + giọng giả. Không cần API key.

| # | Kịch bản | Kết quả phải đạt |
|---|---|---|
| S1 | Chạy trọn 1 video mới tinh | Có video thành phẩm, phụ đề, Excel, báo cáo |
| S2 | Thả 3 video | Hiện ngay 3 dòng, chạy lần lượt đúng thứ tự thả |
| S3 | Tạm dừng video đang chạy | Video kế chạy trong ≤ 10 giây; video dừng giữ tiến độ |
| S4 | Tiếp tục video đã dừng | Làm tiếp từ điểm lưu, không làm lại bước đã xong |
| S5 | Loại bỏ video đang chạy | Video gốc nằm trong `_da_loai_bo`; video kế chạy ≤ 10 giây; `_work` của nó bị xóa |
| S6 | Ưu tiên video cuối hàng chờ | Chạy ngay sau video đang xử lý |
| S7 | Tắt ngang chương trình giữa chừng rồi mở lại | Không báo lỗi khóa; video đó làm tiếp từ điểm lưu |
| S8 | Mở chương trình lần 2 | Không chạy bản 2, chỉ mở trình duyệt |
| S9 | Video hỏng | "Lỗi — cần xem" ngay, không thử lại |
| S10 | Lỗi tạm thời giả lập 3 lần | Thử lại 3 lần đúng khoảng cách rồi "Lỗi — cần xem" |
| S11 | File đang bị khóa khi di chuyển | Chờ và thử lại, không văng lỗi |
| S12 | Nhập bản dịch có lỗi (ID lạ, ID trùng khác nội dung, file hỏng, file đang mở) | Báo đúng từng dòng, chưa chạy lượt 2 |
| S17 | Khứ hồi trọn vẹn: thả video → xuất file cần dịch → "Chờ bản dịch" → thả Excel đã dịch **bị AI đổi tên** | Nhận đúng video theo mã phim, lồng tiếng xong; file đã dùng vào `_da_dung` |
| S18 | Bản dịch dạng chữ (.txt), chia **nhiều phần** ở nhiều file, lẫn lời chào của AI | Ghép đủ theo ID, bỏ qua dòng thừa |
| S19 | Bản dịch thiếu câu | Vẫn "Chờ bản dịch", báo đúng các ID còn thiếu; thả phần còn lại thì chạy tiếp |
| S20 | File không nhận ra của video nào / khớp 2 video | Báo rõ, không đoán bừa, không chạy |
| S21 | Video "Chờ bản dịch" không chiếm lượt | Video khác vẫn chạy bình thường trong lúc chờ |
| S13 | Câu dài hơn chỗ trống | Không có đoạn chồng tiếng nào trong rãnh giọng; câu bị cắt có giảm dần âm lượng và nằm trong báo cáo "CẦN SỬA" |
| S14 | Giọng giả cố tình đọc lặp từ, công tắc nghe lại BẬT | Bị phát hiện và tạo lại |
| S14b | Như S14, công tắc TẮT | Không chạy bước nghe lại; video vẫn xuất bình thường |
| S15 | *(Hoãn cùng mục 11)* Lưu key giữa chừng | Lô dịch kế tiếp dùng key mới |
| S16 | Đường dẫn có dấu tiếng Việt và khoảng trắng | Chạy bình thường |

### 13.2 `KIEM_TRA.bat` trên máy fen
Sau mỗi lần cập nhật, fen chạy một lần: in **ĐẠT / LỖI** từng mục (Python, ffmpeg, thư viện, bộ đọc chữ, bộ nghe
tiếng, các thư mục, giọng mẫu, chạy thử video mẫu 10 giây) + số phiên bản. Fen chụp màn hình gửi tui (hoặc gửi
file `kiem_tra_ket_qua.txt`). *(Sửa 08/12: bỏ mục Ollama / key Groq vì dịch tự động đã hoãn.)*
**Kéo thả một video vào `KIEM_TRA.bat`** → chạy luôn lượt 1 trên video đó: xuất file cần dịch vào `1. Can dich` và in
thời gian từng bước (giây xử lý cho mỗi phút phim). Chưa có `.venv` trong thư mục thì dùng tạm môi trường Python của
bản cũ `D:\VIETDUB\VietDubAuto\.venv` (chỉ đọc, không sửa bản cũ).

## 14. Cập nhật và cấu hình
- Bản mới đăng ở mục **Releases** trên GitHub dạng zip; fen tải về, chạy `CAP_NHAT.bat`.
- `CAP_NHAT.bat` chỉ chép đè phần code. **Không bao giờ** đụng `config.yaml` của fen, `bi_mat.yaml`,
  `Giong mau`, `Video gốc`, `Video thành phẩm`, `_work`.
- Cấu hình mới: tự thêm mục còn thiếu, giữ nguyên mục fen đã sửa.
- **API key chuyển sang `bi_mat.yaml`** riêng (không bao giờ lên GitHub). Lần cập nhật đầu tự chuyển key từ
  `config.yaml` sang và xóa khỏi `config.yaml`.

## 15. Lộ trình

| GĐ | Nội dung | Fen nhận được | Điều kiện qua GĐ sau |
|---|---|---|---|
| **GĐ0** | Bản mô tả này | File này | Fen duyệt + chốt các mục ở 16 |
| **GĐ1** | Lõi mới: một cách chạy, SQLite, hàng chờ, điều phối, tiến trình con, thử lại, an toàn file — chạy với **đường ống giả** | Bảng kết quả test S2–S11, S16 trên Windows của GitHub | Tất cả ĐẠT |
| **GĐ2** | Gắn lại các bước thật; lưu tiến độ OCR; sửa gộp câu + xếp lịch giọng; **dịch ngoài (xuất / nhận / ghép / kiểm tra bản dịch, trạng thái "Chờ bản dịch")**; nghe lại giọng. *(Dịch 3 lượt tự động: hoãn)* | `KIEM_TRA.bat` + video mẫu | ĐẠT trên máy fen; S1, S12–S14, S17–S21 ĐẠT |
| **GĐ3** | Giao diện mới (mục 12) | Bản dùng thật | Fen chạy 2–3 phim thật theo danh sách kiểm tra |
| **GĐ4** | `CAP_NHAT.bat`, chuyển dữ liệu bản cũ, chuyển key sang `bi_mat.yaml` | Bản phát hành chính thức | Cập nhật từ v15 không mất gì |

Mỗi GĐ: xong → fen kiểm trên máy → mới qua GĐ sau.

## 16. Các điểm đã chốt (08/12/2026)

| # | Câu hỏi | Fen chốt |
|---|---|---|
| Q1 | Tăng tốc giọng tối đa | **1,35 lần** (chỉnh được trong Cài đặt) |
| Q2 | Câu vẫn không vừa sau mọi bước | **(a)** đọc ở tốc độ tối đa + cắt đuôi có giảm dần âm lượng, ghi "CẦN SỬA" |
| Q3 | Hồ sơ phim lập xong | **(a)** dịch luôn |
| Q4 | Nghe lại giọng (PhoWhisper) | **Mặc định tắt**, fen tự bật bằng công tắc trong Cài đặt |
| Q5 | Phụ đề hiện bản nào | **TIENG_VIET đầy đủ** |
| Q6 | Thử 2 model Groq trên 50 câu thật trước GĐ2 | **Có** |
| Q7 | Nhiều giọng theo nhân vật | **Để sau GĐ4** |

**Đổi hướng 08/12 chiều** (chờ fen duyệt phần sửa của bản mô tả):

| # | Câu hỏi | Fen chốt |
|---|---|---|
| D1 | Mọi video mặc định đi đường dịch ngoài? | **Đúng** |
| D2 | Hai thư mục `1. Can dich` / `2. Da dich`? | **Ok** |
| D3 | Công cụ dịch ngoài | **ChatGPT, Claude** |
| D4 | Nhánh `gd2-1c-chuyen-huong` (tự chuyển model khi quá tải) | **Giữ nguyên**, để phát triển tiếp |
| D5 | *(08/12 tối)* Dòng chữ trên hình ngoài phụ đề (tiêu đề chữ to ngay trên phụ đề)? | **c — bỏ qua**: không dịch, không che, không lồng tiếng |
| Q3, Q6 | (Hồ sơ phim dịch luôn; thử model Groq) | Không còn áp dụng cho quy trình chính — đi cùng mục 11 |
