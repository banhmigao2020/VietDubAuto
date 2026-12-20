# GĐ2 — Kế hoạch (ĐÃ DUYỆT 08/12/2026 · bản sửa 08/12 chiều ĐÃ DUYỆT)

> **Sửa 08/12 chiều — đổi hướng sang dịch ngoài (ChatGPT / Claude) làm quy trình chính.** Thứ tự mới:
>
> | Phần | Nội dung | Trạng thái |
> |---|---|---|
> | 2.1 | Công cụ thử nguồn dịch (`THU_MODEL.bat`, 4 nguồn) | Đã xong (PR #2, #3); dừng ở đây, giữ để sau. Nhánh `gd2-1c-chuyen-huong` giữ nguyên |
> | **2.2** | Lượt 1 thật + `KIEM_TRA.bat`, chia 3 PR (xem mục 3, phần 2.2): **2.2a** lượt 1 thật + đo thời gian + xuất file cần dịch · **2.2b** quét chữ nhanh (đọc lại tại chỗ) + sửa nghe tiếng ra 0 câu · **2.2c** lấy phụ đề từ link | 2.2a xong (PR #4) · **2.2b đang làm** |
> | **2.3** | *(08/12 tối: fen duyệt hoãn 2.2c, làm 2.3 trước)* **2.3a** bảng câu sạch (`vietdub/core/bang_cau.py`): bỏ câu nghe được trùng chữ trên hình, mốc nói kẹp trong cửa sổ chữ ± 0,5 giây, cắt mốc chồng ở điểm giữa, gộp chữ nhấp nháy, SO_TIENG_TOI_DA (chưa có mốc nói thì ước theo số chữ Hán ÷ 4 chữ/giây, không vượt cửa sổ chữ), đếm số tiếng, chuẩn hóa lời đọc (số→chữ, bỏ ngoặc/emoji/tên người nói, bỏ từ lặp khi tiếng Trung không lặp, giữ từ láy có nghĩa) — test B01–B08 · **2.3b** (`xep_giong.py`, `hieu_chuan.py`): xếp lịch đúng thứ tự mục 9.3 (mượn sau → mượn trước ≤ 0,2 giây → tăng tốc ≤ 1,35 → cắt đuôi + giảm dần 0,15 giây + CẦN SỬA), cắt lặng đầu/cuối, dựng rãnh giọng GHI (không cộng đè) và kiểm tra từng mẫu âm thanh chỉ thuộc một câu, báo cáo `can_sua.xlsx`; hiệu chuẩn giọng 20 câu mẫu trong `KIEM_TRA.bat` (đổi giọng mẫu thì tự đo lại) — test X01–X09. Gắn vào lượt 2 ở phần 2.4 | 2.3a xong (PR #6) · **2.3b đang làm** |
> | 2.2c | Phụ đề Trung từ link | **Hoãn** (08/12): phim có phụ đề in cứng vẫn phải quét chữ để biết chỗ che; link chỉ thay được bước nghe tiếng (~3 giây/phút phim) |
> | **2.4** | **Dịch ngoài + lượt 2** *(08/12 tối, fen duyệt)*: `ban_dich.py` đọc `2. Da dich` (Excel bất kỳ tên/sheet; .txt `ID \| câu`, `ID. câu`, bảng markdown; có dòng `ID \| câu` thì chỉ nhận dạng đó để ghi chú đánh số của AI không ghi đè), nhận ra video theo mã phim → tên file → nội dung (không chắc thì không đoán, ghi `_VIETDUB_CHUA_NHAN_RA.txt`), ghép theo ID (file mới thắng), lỗi nặng → `.kiem_tra.xlsx`, thiếu câu → chờ tiếp, đủ → cất vào `_da_dung`, vào cuối hàng chờ; "Làm lại từ đầu" trả file đã dùng về. `luot2.py`: tạo giọng (đệm từng câu, chuẩn hóa lời đọc) → xếp lịch (2.3b) → trộn âm (giữ 2 kênh gốc, hạ -17 dB đoạn có thoại) → phụ đề che (subs.py cũ) → ghép → `Video thành phẩm\<tên>_VI.mp4` + `.vi.srt` + `.can_sua.xlsx`. `KIEM_TRA` mục 5: lồng tiếng thử video mẫu bằng giọng của fen. `CHAY_VIETDUB.bat` + trang trạng thái tạm (cổng 5050) — test S12, S17–S20 (S21 = L01) | **đang làm** |
> | 2.4b | *(09/12, fen duyệt sau khi phim 711 phút đứng ở "Nghe tiếng 10%" cả tiếng)* **Nghe tiếng theo đoạn ~10 phút** (`luot_1.doan_nghe_giay`, cắt ở chỗ lặng nhất trong ±20 giây): tiến độ "Nghe tiếng bằng funasr — đoạn 12/72", lưu từng đoạn (tắt ngang nghe tiếp), giữ mô hình đã nạp giữa các đoạn; đoạn đầu ra chữ không phải tiếng Trung thì đổi cách nghe ngay; nhật ký bỏ mã màu / thanh tiến độ của thư viện (TQDM_DISABLE) — test N01–N06 | xong, chờ fen thử |
> | 8.3b | *(09/12, fen duyệt — phim Vi Hảo 22.701 câu có ~160 câu watermark 黑熊影视 + quảng cáo)* **Câu `[BỎ]`**: ghi `[BỎ]` (nhận cả `[bỏ]`, `(BỎ)`, `[BO QUA]`, `[skip]`) ở TIENG_VIET = câu cố ý bỏ: tính là đã dịch, không lồng tiếng, không phụ đề, không hạ tiếng gốc; mặc định không che chữ Trung (Cài đặt "Che chữ Trung ở câu ghi [BỎ]"). Câu để TRỐNG vẫn là chưa dịch (fen gửi từng phần — trống không được tự hiểu là bỏ); fen chốt không cần nút hỏi lại. Câu lệnh mẫu + AI dịch tự động dạy ghi `[BỎ]` cho watermark / quảng cáo. Cài đặt "Chữ cần bỏ" (`ocr.chu_can_bo`): cắt khỏi câu lúc gộp câu, câu chỉ còn chữ đó thì bỏ. Nhận mã `VD0001_ten` (dính `_`) — test K01–K07 | xong, chờ fen thử |
> | 2.4c | *(10/12, fen duyệt — phim 711 phút: "Xếp lịch giọng" MemoryError 7,63 GB)* **Phim rất dài**: rãnh giọng ghi lần lượt từng câu ra file (RAM vài chục MB thay vì ~15 GB); rãnh giọng + âm thanh trộn đổi sang PCM thô `.pcm` (WAV tối đa 4 GB; phim 12 tiếng 2 kênh ~8 GB), video xếp giọng bằng bản cũ vẫn đọc `.wav`; trộn âm chỉ xét đoạn thoại chạm khối + trung bình trượt bằng tổng dồn (~15 lần nhanh hơn). Nút **"▶ Chạy tiếp"** cho video "Lỗi — cần xem": chạy lại đúng bước lỗi, giữ mọi bước đã xong (trước chỉ có "Làm lại từ đầu" — xóa hết); các lời nhắc lỗi cài đặt (ffmpeg, RapidOCR, FunASR, giọng) chỉ sang nút này — test P01–P05 | xong, chờ fen thử |
> | 2.4d | *(10/12, fen duyệt — video 1.mp4 11 tiếng: hộp đen to, góc vuông, nhiều chỗ không thuyết minh, câu "Bỏ" vẫn bị đọc, nhận nhầm chữ logo 黑熊影视)* **Hộp đen gọn**: cao xấp xỉ chữ Trung (+10%), bo 4 góc, chữ Việt tự co theo hộp (câu quá dài: co chữ trước, nhỏ quá mới xuống 2 dòng); dòng gộp 2 hàng (logo + phụ đề) chỉ che hàng dưới. **Câu bỏ**: ô ghi trơn "Bỏ" cũng là câu bỏ; câu bỏ không xếp giọng dù đã có giọng tạo trước. **Logo**: tự tìm chữ logo (lặp lại ngoài dòng phụ đề ≥ 5 phút phim), cắt khỏi câu cả khi đọc sai vài chữ (熊影视, 黑熊影倪, @抖音黑熊影視...); chọn làn phụ đề theo số câu KHÁC NHAU + vị trí phụ đề của các phút trước (logo nhấp nháy không còn bị chọn). Nút **"🔧 Sửa chỗ quét sai"** (video Xong): quét lại đúng các phút hỏng, gộp câu lại, câu cũ giữ ID (bản dịch + giọng dùng lại), chỉ câu mới cần dịch; dữ liệu cũ cất trong thư mục tạm, không xóa — test Q01–Q08. *(10/12 tối, lỗi fen gặp: file dịch cũ còn 290 dòng logo đã bị bỏ -> báo "ID không có trong phim", đứng ở Chờ bản dịch)* ID của dòng đã bị 'Sửa chỗ quét sai' bỏ đi nay bỏ qua lặng lẽ, ID lạ thật vẫn báo lỗi — test Q09. *(10/12 tối)* Dịch bằng AI: bước sửa câu lỗi lưu sau mỗi nhóm 20 câu — tắt ngang / bấm Dừng rồi chạy lại thì sửa tiếp từ nhóm đang dở (trước: sửa lại từ câu 1, trả tiền lại) — test A14 | xong, chờ fen thử |
> | 2.4e | *(11/12, fen gặp: mở VietDub báo "No module named 'flask'" — trong thư mục mới có .venv gần như trống do THU_MODEL.bat tự tạo, CHAY_VIETDUB.bat chọn nhầm)* **TIM_PYTHON.bat** dùng chung cho CHAY_VIETDUB / KIEM_TRA / THU_MODEL: thử VIETDUB_PY → .venv trong thư mục → môi trường bản cũ (VENV_CU), chỉ chọn môi trường có đủ thư viện; không cái nào đủ thì dùng tạm và cảnh báo. THU_MODEL.bat không tự tạo .venv nữa — test T01–T02 (chỉ chạy trên Windows) | xong, chờ fen thử |
> | 2.4f | *(11/12, fen hỏi cách xóa video đã xong khỏi danh sách)* Nút **"🗂 Ẩn khỏi danh sách"** (video Xong) và **"🗂 Ẩn mọi video đã xong"**: dòng biến khỏi trang chính, dữ liệu tạm dọn luôn; không đụng Video thành phẩm và Video gốc\_da_xu_ly; dòng vẫn giữ trong csdl (mã VD không dùng lại); thả lại video vào Video gốc thì hiện lại và xử lý lại — test H07 | xong, chờ fen thử |
> | 2.4g | *(11/12, fen gặp: thả phim MỚI cũng tên 1.mp4 -> VietDub tưởng là phim cũ 11 tiếng thả lại, có thể ghi đè thành phẩm)* File trùng tên video đã xong: chờ chép xong rồi so dung lượng với video gốc cũ trong Video gốc\_da_xu_ly (không còn ở đó thì so với dung lượng ghi lúc kiểm tra video) — khác thì đổi tên thành "<tên> (2).mp4" và xử lý như video mới (mã VD mới, thành phẩm "<tên> (2)_VI.mp4"); bằng nhau hoặc không có gì để so thì xử lý lại như trước. Video lỗi "Không còn thấy file gốc" có nút Ẩn khỏi danh sách; file gốc xuất hiện lại thì hiện lại — test H08–H10 | xong, chờ fen thử |
> | 2.4h | *(12/12, fen gặp: HongVu_31-43 phụ đề Việt dồn thành cục 5 dòng ở phút 28–50)* Nguyên nhân: phim ghép nhiều tập, đổi cỡ hình giữa chừng (đầu file ghi 1280x720, từ phút 28 là 1920x1080) -> cắt vùng phụ đề theo điểm ảnh cố định cắt nhầm giữa màn hình, 22 phút không đọc được phụ đề, lời lấy từ phần nghe tiếng (câu 20–50 giây). Sửa: cắt vùng phụ đề theo tỉ lệ khung hình đang đọc rồi đưa về cỡ cố định; câu chỉ nghe được dài quá cắt thành câu ≤ 5 giây / ≤ 20 chữ. Cứu video: nút Sửa chỗ quét sai tìm đúng 23 phút hỏng (thử trên dữ liệu thật) — test R01–R03 | xong, chờ fen thử |
> | 2.4i | *(13/12, fen duyệt — thuyết minh bị cắt đuôi làm sai ý)* Đo trên phim 90 phút (3.229 câu): x1.35 cắt 118 câu (97 câu mất < 0,1 giây nhưng đuôi bị giảm dần âm lượng nên nghe như nuốt chữ cuối). Sửa: tốc độ tối đa mặc định **1,5** (vẫn chỉnh trong Cài đặt); câu đã đọc nhanh tối đa mà vẫn tràn được **lấn khoảng nghỉ** trước câu sau (chừa 0,03 giây) → còn 3 câu; câu vẫn tràn thì **AI rút gọn** (nếu đã cài AI dịch), tạo lại giọng riêng câu đó, phụ đề hiện câu đã rút gọn, lưu rut_gon.json để không tốn tiền lần sau — test X05b, L01–L03 | xong, chờ fen thử |
> | 2.6 | Nghe lại giọng (mặc định tắt) | Sau 2.4 |
> | **2.5** | **Dịch bằng AI, song song với dịch thủ công** *(09/12, fen duyệt — thay thiết kế "Dịch 3 lượt + Groq")*. **2.5a+b** (`core/dich_ai.py`, `web_dich_ai.py`): thủ công vẫn là mặc định; Cài đặt → "Cách dịch cho video mới" (Thủ công / AI tự dịch), chọn AI dịch chính / sửa câu lỗi / dự phòng; nút "🤖 Dịch bằng AI", "✋ Dừng AI" trên video; trạng thái mới "Đang dịch bằng AI" (không chiếm lượt xử lý, tối đa 2 video cùng lúc). Quy trình: bỏ câu fen đã dịch → hồ sơ phim → dịch lô 60 câu (gửi lại câu thiếu, AI từ chối thì chia đôi dần) → sửa câu lỗi (quá số tiếng, sót chữ Hán) → ghi `<tên> [VDxxxx] - AI dich.xlsx` vào `2. Da dich`, nhận như file của fen. Bản của fen luôn thắng (fen thả file / sửa trên giao diện → dừng AI; file AI không đè câu fen đã dịch). Lỗi hẳn → AI dự phòng → về "Chờ bản dịch". Lưu từng lô: dừng / tắt ngang rồi dịch tiếp không tốn tiền lô cũ. Key chỉ trong `bi_mat.yaml`, nhập trên Cài đặt, chỉ hiện 4 số cuối. AI có sẵn: Claude Haiku 5.5, Claude Sonnet 5.5, GPT-6 Luna, DeepSeek Flash, Gemini 3.1 Flash-Lite, Gemini 3.5 Flash (Gemini qua cổng chuẩn OpenAI). Xưng hô: fen chốt "c" — cổ trang giữ Hán-Việt cho tước vị / xưng hô cung đình theo triều đại, lời thường Việt hóa; hiện đại xưng hô hiện đại. AI dịch xong tự lồng tiếng (fen chốt "a") — test A01–A12 (AI giả). **2.5c** công cụ dịch thử so sánh nhiều AI · **2.5d** bảng tên riêng theo bộ phim | 2.5a+b xong, chờ fen thử bằng key thật |
> | **2.7** | **Bảng nhân vật theo bộ phim + soát giới tính / xưng hô + công tắc "Tự động trọn gói"** *(18/12, fen duyệt — AI dịch còn sai xưng hô, sai giới tính: nữ bị gọi "anh", nam bị gọi "cô")*. **2.7a** (`core/bang_nhan_vat.py`, `web_bang_nhan_vat.py`): mỗi bộ phim MỘT bảng (`_work\bang_nhan_vat\<phim>.json`; tên phim lấy từ tên file, bỏ "Tập N / EP N / 第N集 / [VDxxxx]") — AI lập từ TOÀN BỘ lời thoại tập đầu (phim dài chia phần, đọc hết), tập sau dùng lại, chỉ bổ sung nhân vật / cặp xưng hô mới (không bao giờ đè mục đã có). Bảng ghi tên Trung, tên Hán-Việt, giới tính, thân phận, quan hệ, ai xưng gì / gọi ai là gì, thuật ngữ. AI dịch phải ghi người nói, người nghe, từ xưng, từ gọi cho từng câu; VietDub soát: người nghe nữ mà gọi "anh / huynh / chàng", người nói nam mà xưng "thiếp / muội", cặp có trong bảng mà gọi khác bảng, cặp chưa có mà đổi cách gọi qua lại → gửi AI sửa câu lỗi; sửa xong vẫn sai thì giữ bản cũ, đánh dấu **"Cần xem"** (cột GHI_CHU file Excel + trang của video). Trang **👥 Bảng nhân vật**: xem / sửa / thêm / xóa dòng, **Lưu và duyệt**, **Dịch lại theo bảng mới** (AI chỉ dịch lại câu dính nhân vật / cặp / thuật ngữ vừa sửa + câu còn sai xưng hô, câu fen tự dịch giữ nguyên, rồi tự lồng tiếng lại). Cài đặt: "Cách dịch cho video mới" đổi thành công tắc **Tự động trọn gói** (Tắt = thủ công như trước: bấm "Dịch bằng AI" thì tập đầu mỗi phim chờ fen duyệt bảng rồi mới dịch; Bật = không chờ, chạy tới thành phẩm, fen sửa bảng sau). Video dịch dở từ bản trước dùng lại hồ sơ cũ, không tốn tiền. Lỗi giảm nhiều nhưng không về 0 — test B01–B12. Phần tìm nguồn + theo dõi + Telegram làm ở **2.8**; cắt video cho TikTok theo độ dài phim (~15 phút/phần) làm sau | xong |
> | **2.8** | **Nguồn theo dõi + báo Telegram** *(18/12, fen duyệt)* (`core/theo_doi.py`, `core/telegram.py`, `web_nguon.py`). Trang **📡 Nguồn theo dõi**: dán link kênh / danh sách phát / video YouTube, Bilibili, hoặc gõ tên phim để tìm trên cả hai rồi chọn nguồn đúng. Lần đầu VietDub liệt kê video cũ, fen tick video muốn làm. Cứ `theo_doi.kiem_tra_moi_gio` giờ (mặc định 3) xem lại mọi nguồn, video mới tự tải (yt-dlp chạy như chương trình riêng, ≤1080p, mỗi lần một video) vào Video gốc với tên "Tên phim - Tập N.mp4" (N lấy từ 第N集 / EP N, không có thì đếm) hoặc theo tiêu đề video; file tải xong ở `_work\theo_doi` rồi mới chuyển vào nên VietDub không thấy file dở. Sau đó đi đường bình thường: Tự động trọn gói bật thì chạy tới thành phẩm, tắt thì chờ bản dịch. Tải lỗi thử lại sau 30 phút, tối đa 3 lần rồi báo. Telegram (mã bot + chat id trong `bi_mat.yaml`, giao diện chỉ hiện 4 ký tự cuối, không ghi vào nhật ký): báo có video mới, tải xong, video xong, lỗi cần xem, lỗi tải. Giới hạn: Douyin, Hồng Quả tải tay; Bilibili không đăng nhập ~480–720p; YouTube đôi khi chặn tải. Cần chạy lại `CAI_DAT.bat` một lần (thêm `yt-dlp`, `deno`) — test T01–T12 | xong, chờ fen thử |
> | **2.8a.2** | **Ẩn video đã loại bỏ khỏi danh sách** *(18/12, fen duyệt)*: video "Đã loại bỏ" có thêm nút **🗂 Ẩn khỏi danh sách**; nút dưới cùng đổi thành **🗂 Ẩn mọi video đã xong / đã loại bỏ**. Video gốc vẫn nằm trong `Video gốc\_da_loai_bo` (muốn bỏ hẳn thì tự xóa ở đó); dữ liệu tạm được dọn; kéo video về Video gốc thì hiện lại và làm từ đầu — test H08 | xong |
> | **2.8a.3** | **Video dịch xong được lồng tiếng trước video mới** *(19/12, fen duyệt — 6 tập đã dịch nằm chờ trong khi tập 7 đang nghe tiếng)*: video vừa nhận đủ bản dịch xếp trước các video chưa quét, sau các video đã dịch xong trước nó; máy vẫn quét video mới trong lúc AI dịch. Không có video mới thì về cuối hàng như cũ; nút **Ưu tiên** vẫn đưa video lên đầu — test Q01–Q04 | xong |
> | **2.8a.4** | **Luôn nghe tiếng bằng FunASR trước** *(20/12, fen duyệt — app nhớ whisper là "cách tốt" từ lần FunASR lỗi torch 18/12, nên mọi video sau đều nghe whisper trước, ~85 phút/tập)*: FunASR luôn được thử trước, whisper chỉ dự phòng cho video mà FunASR lỗi / ra 0 câu / ra chữ rác. `nghe_tieng_cach_tot.json` chỉ còn nhớ nguồn tải FunASR đúng (Hugging Face / ModelScope); file cũ ghi whisper thì bỏ qua. Chọn whisper ở Cài đặt thì vẫn dùng whisper trước — test N04, N06 | xong |
> | **2.8a.5** | **Tiếng gốc nhỏ đều cả video** *(20/12, fen duyệt mức -18 dB — trước đây chỉ hạ 17 dB ở đoạn có thoại, hết câu tiếng gốc to vọt lên)*: bước Trộn âm hạ tiếng gốc ĐỀU cả video xuống `dub.goc_db` (mặc định -18 dB), không hạ theo giọng thuyết minh nữa. Cài đặt: ô **"Mức tiếng gốc cả video (dB)"** thay cho "Hạ tiếng gốc khi có thoại". Video đã xong muốn áp mức mới: bấm **Lồng tiếng lại** — test A01–A02 | xong |
> | **2.8a.6** | **Nghi watermark + số tiếng tối đa đủ nghĩa** *(20/12, fen duyệt — video 21: chữ 墨色 hiện ~1 giây ngay dòng phụ đề bị dịch thành "Mặc Sắc"; câu 8 chữ Trung chỉ được 2 tiếng nên dịch cụt)*. (1) Chữ trên hình ≤ 4 chữ Hán mà lúc đó không ai nói (bước nghe tiếng có chạy) → ghi chú "Nghi chữ watermark", tự ghi **[BỎ]** (file Excel, bản dịch đã nhận; AI không dịch lại, không lồng tiếng); là thoại thật thì fen xóa [BỎ] rồi dịch. (2) Số tiếng tối đa = số LỚN HƠN giữa mốc nói và thời gian ước theo số chữ Hán (4 chữ/giây), vẫn không vượt lúc chữ hiện — file Excel, AI dịch và trang sửa bản dịch đều tự nhận số mới — test S01–S02, W01–W04 | xong |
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

### 2.2 — Lượt 1 thật (sửa 08/12 chiều — fen duyệt thêm 3 mục: đo thời gian, VideoSubFinder, phụ đề từ link)

Chia 3 PR:

| PR | Nội dung | Test |
|---|---|---|
| **2.2a** | Lượt 1 thật trong tiến trình xử lý: kiểm tra video → quét chữ (lưu mỗi 60 giây phim) → nghe tiếng → gộp câu → **xuất file cần dịch** (Excel 3 sheet + .txt chia phần, mục 8.2 bản mô tả) → trạng thái **"Chờ bản dịch"** (mã thoát 5, không chiếm lượt). **Đo thời gian từng bước** (`thoi_gian.json` từng video + `_work\thoi_gian_cac_buoc.csv` chung). Phân loại lỗi tiếng Việt. `KIEM_TRA.bat` (+ kéo thả video của fen vào để chạy lượt 1 và đo tốc độ). Video mẫu 10 giây `mau/video_mau_10s.mp4` | L01, L03–L10 |
| **2.2b** | *(Sửa 08/12 tối theo kết quả `KIEM_TRA` trên phim thật của fen — fen chọn phương án 1 + đề xuất B)* **Quét chữ: đọc lại tại chỗ cũ** — nền sau phụ đề chuyển động (phim AI) khiến bản 2.2a phải tìm chữ ở 1175/1354 khung (72 giây cho mỗi phút phim); nay chữ chưa đổi thì chỉ đọc lại đúng các ô chữ cũ (bỏ bước tìm chữ), bỏ bước xoay chữ. **Nghe tiếng ra 0 câu** (FunASR trên máy fen): tự thử faster-whisper như v15, ghi chẩn đoán `nghe_tieng_chan_doan.json`, `KIEM_TRA` báo CẢNH BÁO. **VideoSubFinder: chưa làm** — người dùng báo chỉ chạy CPU ~90 giây/phút phim, chậm hơn cả bản 2.2a; chỉ thử nếu 2.2b chưa đủ nhanh. **Dòng chữ ngoài phụ đề** (tiêu đề chữ to ngay trên phụ đề — câu 1 phim 大唐 bị dính 2 dòng): fen chốt **c = bỏ qua** (không dịch, không che, giữ chữ Trung). Theo dõi từng dòng chữ riêng; làn đổi câu nhiều nhất = phụ đề; dòng khác cỡ chữ (đo bằng độ rộng mỗi chữ Hán) hoặc lệch giờ thì bỏ; phụ đề xuống 2 dòng vẫn gộp. Tắt bằng `ocr.bo_chu_ngoai_phu_de: false` | L11–L17 |
| **2.2c** | **Phụ đề Trung lấy từ link** (mọi trang yt-dlp hỗ trợ): ưu tiên phụ đề người đăng → phụ đề AI → không có thì quét chữ; kiểm tra lệch giờ bằng cách quét 5 câu ngẫu nhiên. File `.srt` thả cạnh video cũng được | sau |

**Phát hiện khi làm 2.2a (đã sửa, đo trên video mẫu):**
- Bộ đọc chữ RapidOCR mặc định **phóng dải phụ đề lên ~3,4 lần** trước khi tìm chữ (1152×216 → ~3900×736):
  ~1 giây/khung. Giới hạn cạnh dài 960 điểm ảnh → **nhanh hơn ~8 lần** (video 2 phút: 53 → 7 giây) và còn đọc
  đúng hơn (hết chữ lạ). Tùy chọn `ocr.gioi_han_tim_chu` (0 = như bản cũ). Cần xác nhận trên phim thật của fen
  (phụ đề 1080p) bằng `KIEM_TRA.bat` / `SO_SANH_QUET.bat` ở 2.2b.
- Bản cũ **xếp sai thứ tự** các mảnh chữ cùng một dòng (xếp theo mép trên) → '臣有要事报。陛下，'. Đã xếp lại theo
  dòng, trái sang phải.
- Chữ sát mép vùng cắt hay bị bỏ sót đầu câu → thêm viền 3% quanh vùng cắt (`ocr.dem_vien`).
- Nghe tiếng: lưu tiến độ **cả bước** (không chia đoạn như mục 6 bản mô tả ghi), vì chia đoạn âm thanh sẽ cắt ngang
  câu nói; bước này nhanh (~4 phút cho 1 giờ phim trên CPU theo số đo của FunASR) nên làm lại cả bước không đáng kể.
- Lượt 2 (lồng tiếng, phụ đề, ghép video) **gắn ở phần 2.4**, cùng lúc với nhận bản dịch — gắn ở 2.2 rồi 2.3 viết
  lại cách xếp lịch giọng thì phí công.

**Kế hoạch ban đầu của 2.2 (giữ để đối chiếu):**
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
