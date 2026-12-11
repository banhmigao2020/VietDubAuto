"""Đọc kết quả pytest (JUnit XML) và in bảng kết quả bằng tiếng Việt (Markdown) cho trang tóm tắt GitHub."""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET

MO_TA = {
    "S01": "Chạy trọn 1 video mới tinh",
    "S02": "Thả 3 video: hiện ngay, chạy đúng thứ tự thả",
    "S03": "Tạm dừng: video kế chạy trong ≤ 10 giây, giữ tiến độ",
    "S04": "Tiếp tục: làm tiếp từ điểm đã lưu, không làm lại bước đã xong",
    "S05": "Loại bỏ video đang chạy (+ Đưa lại hàng chờ)",
    "S06": "Ưu tiên video cuối hàng chờ",
    "S07": "Tắt ngang chương trình rồi mở lại: không lỗi khóa, làm tiếp",
    "S08": "Mở chương trình lần 2: không chạy bản thứ hai",
    "S08b": "Cổng mạng bị chương trình khác chiếm: báo rõ ràng",
    "S09": "Video hỏng: 'Lỗi — cần xem' ngay, không thử lại",
    "S10": "Lỗi tạm thời: thử lại 3 lần đúng khoảng cách rồi dừng",
    "S10b": "Lỗi tạm thời 2 lần rồi qua: xong bình thường",
    "S11a": "File gốc bị khóa một lúc: chờ rồi chuyển được",
    "S11b": "File gốc bị khóa lâu: báo, rồi tự chuyển khi hết khóa",
    "S11c": "Loại bỏ khi dữ liệu tạm có file đang mở: không bị kẹt",
    "S16": "Đường dẫn có dấu tiếng Việt và khoảng trắng",
    "S12": "Bản dịch có lỗi (ID lạ, ID trùng khác nội dung, file hỏng): báo từng dòng, chưa chạy lượt 2; sửa xong chạy tiếp",
    "S17": "Khứ hồi trọn vẹn: file cần dịch → AI đổi tên file → nhận đúng theo nội dung → lồng tiếng, phụ đề, ghép video",
    "S18": "Bản dịch dạng chữ, 2 phần ở 2 file, lẫn lời chào / ghi chú đánh số của AI, dạng bảng",
    "S19": "Bản dịch thiếu câu: báo ID còn thiếu, thả phần còn lại thì chạy tiếp",
    "S20": "File khớp 2 video: không đoán bừa, báo rõ; đổi tên có tên phim thì nhận đúng",
    "S22": "ffmpeg in rất nhiều dòng (debug): không treo (lỗi ghép video treo 77% trên Windows)",
    "S23": "File dịch từ bản KIEM_TRA (mã lạ VD9000), tên trùng video: nhận theo tên file (lỗi '1.xlsx' của fen)",
    "S24": "Mã phim của video chưa tới lượt: chờ, không gán sang video khác",
    "R01": "Lồng tiếng lại video đã xong với câu sửa: không quét chữ lại, câu khác giữ nguyên",
    "R02": "Làm lại từ đầu video đã xong: tự đưa video gốc về, tự trả bản dịch, chạy xong lại",
    "R03": "Đã dọn dữ liệu tạm: chỉ còn nút Làm lại từ đầu",
    "T21a": "Thử nguồn dịch: 4 nguồn ra file Excel (429, gợi ý tên phim, mức suy luận, mẫu Hunyuan, không lộ key)",
    "T21b": "Thử nguồn dịch: không có key, Ollama chưa mở -> báo rõ từng nguồn, tự tạo bi_mat.yaml mẫu",
    "T21c": "Thử nguồn dịch: key sai (cả kiểu báo lỗi 400 của Google) -> báo rõ, không in key",
    "T21d": "Thử nguồn dịch: kéo-thả file từ thư mục bản cũ, không ghi vào thư mục cũ",
    "T21e": "Thử nguồn dịch: chạy thật THU_MODEL.bat trên Windows",
    "T21f": "Thử nguồn dịch: một nguồn hỏng mãi -> ghi rõ lý do, các nguồn khác vẫn chạy",
    "T21g": "Thử nguồn dịch: máy chưa tải Hunyuan -> chỉ lệnh ollama pull",
    "T21h": "Thử nguồn dịch: đọc key Gemini từ bi_mat.yaml",
    "L01": "Lượt 1 thật (S01 bản nhẹ, S21): 2 video → quét chữ → file cần dịch → 'Chờ bản dịch', không chiếm lượt",
    "L03": "Tạm dừng giữa lúc quét chữ: không còn khóa file gốc; tiếp tục thì không quét lại đoạn đã xong",
    "L04": "Video hỏng (thật): 'Lỗi — cần xem' ngay, báo đúng bước, không thử lại",
    "L05": "Loại bỏ khi 'Chờ bản dịch': cất video + file cần dịch vào _da_loai_bo",
    "L06": "Mất video gốc khi 'Chờ bản dịch': báo lỗi rõ ràng",
    "L07": "Quét chữ theo đoạn 60 giây: câu vắt qua ranh giới được nối lại",
    "L08": "Xếp mảnh chữ cùng dòng theo trái → phải",
    "L09": "KIEM_TRA: chạy được, video mẫu đọc đúng ≥ 3/4 câu, in thời gian từng bước",
    "L10": "KIEM_TRA.bat chạy thật trên Windows, kéo thả video tên có dấu",
    "L11": "Nền chuyển động sau phụ đề: đọc lại tại chỗ cũ, tìm chữ ít hơn hẳn, kết quả y hệt cách cũ",
    "L12": "Câu mới hiện ngay chỗ câu cũ: vẫn nhận ra câu đã đổi",
    "L13": "FunASR nghe ra 0 câu: tự thử faster-whisper, ghi chẩn đoán",
    "L14": "Cả hai bộ nghe tiếng ra 0 câu: đi tiếp nhưng ghi CẢNH BÁO",
    "L15": "Chưa cài bộ nghe tiếng: 'Lỗi — cần xem', chỉ cách cài",
    "L16": "Dòng tiêu đề chữ to ngay trên phụ đề (như phim của fen): bỏ tiêu đề, phụ đề 2 dòng vẫn gộp",
    "L17": "Chia câu: chữ trên hình lệch giờ thì bỏ, phụ đề đặt chỗ khác thì giữ",
    "L18": "Tách âm thanh: kênh phải đảo sóng âm (lỗi phim 大唐) / luồng đầu câm → bộ nghe tiếng vẫn nhận được tiếng",
    "L19": "Âm thanh video im lặng: báo rõ, không chạy bộ nghe tiếng vô ích",
    "L20": "FunASR nghe ra chữ Latin (mô hình lệch, máy fen): coi là hỏng, thử ModelScope, nhớ cách đúng",
    "B01": "Câu nghe được trùng chữ trên hình: không thêm dòng riêng (hết lồng 2 lần một câu)",
    "B02": "Câu chỉ nghe được (không có chữ trên hình) vẫn giữ, có ghi chú",
    "B03": "Câu nói dài vắt qua 2 dòng phụ đề: mốc nói không tràn sang câu sau",
    "B04": "Mốc chồng nhau cắt ở điểm giữa; chữ nhấp nháy gộp làm một",
    "B05": "Số tiếng tối đa: không còn quá rộng ('不能去' 9 → ≤ 5), không vượt cửa sổ chữ",
    "B06": "Đếm số tiếng (không đếm ký tự)",
    "B07": "Số thành chữ tiếng Việt (mốt, lăm, tư, linh, nghìn, triệu, tỷ)",
    "B08": "Chuẩn hóa lời đọc: 'được được' → 'được', giữ từ láy, bỏ ngoặc/emoji/tên người nói",
    "X01": "Giọng vừa chỗ: đặt đúng lúc miệng nói, tốc độ tự nhiên",
    "X02": "Giọng dài hơn mốc nói: mượn khoảng lặng phía sau",
    "X03": "Mượn tối đa 0,2 giây phía trước",
    "X04": "Mượn không đủ: tăng tốc (≤ 1,35), ghi vào báo cáo",
    "X05": "Vẫn tràn: đọc 1,35 lần, cắt đuôi, CẦN SỬA, không chồng câu sau",
    "X06": "200 phim ngẫu nhiên: không bao giờ chồng tiếng, không vượt 1,35 lần",
    "X07": "Dựng rãnh giọng thật: cắt lặng đầu/cuối, đuôi cắt giảm dần, giữa hai câu im lặng",
    "X08": "Bộ kiểm tra chồng tiếng bắt được lỗi",
    "X09": "Hiệu chuẩn giọng: đo tiếng/giây, dùng cho số tiếng tối đa; đổi giọng mẫu thì đo lại",
    "G01": "Màn hình sửa bản dịch: bảng câu, nghe tiếng gốc / giọng lồng từng câu, xem thành phẩm, tải Excel",
    "G02": "Sửa 1 câu trên giao diện → lồng tiếng lại, chỉ tạo giọng lại đúng câu đó",
    "G03": "Dán nguyên câu trả lời của ChatGPT (lẫn lời chào) → nhận đủ → lồng tiếng",
    "G04": "Bản dịch thiếu câu → gõ câu còn thiếu trên giao diện → chạy tiếp",
    "G05": "Không sửa được khi đang xử lý; ID lạ bị từ chối",
    "H01": "Trang chính đầy đủ + 4 nút mở thư mục",
    "H02": "Cài đặt lưu vào cai_dat.yaml, không đụng config.yaml, giữ sau khi mở lại",
    "H03": "Trang nhật ký chung",
    "H04": "Ước thời gian còn lại theo số đo trên máy",
    "H05": "Chi tiết các bước + nhật ký video; dọn tạm mọi video đã xong",
    "H06": "Nút Đo lại giọng chạy nền, hiện kết quả trên Cài đặt",
    "H07": "Ẩn video đã xong khỏi danh sách (từng video / tất cả), không đụng thành phẩm; thả lại thì hiện lại",
    "H08": "Phim mới trùng tên phim đã xong: đổi tên (2), xử lý như video mới, không đè thành phẩm cũ",
    "H09": "Chỉ video lỗi mất file gốc mới ẩn được",
    "H10": "Phim mới trùng tên khi video gốc cũ đã bị chuyển đi: so với dung lượng ghi lúc kiểm tra",
    "A01": "AI dịch đủ câu, ghi file, tính tiền; dịch lại không tốn tiền lô cũ",
    "A02": "AI sót câu thì gửi lại riêng câu sót; câu quá dài được AI tầng 2 sửa",
    "A03": "AI chính lỗi key / hết tiền thì chuyển AI dự phòng; không lộ key",
    "A04": "Câu fen đã dịch thì AI không dịch lại",
    "A05": "Máy chủ AI lỗi tạm thì thử lại; AI từ chối thì chỉ mất đúng câu đó",
    "A06": "Chọn AI, lưu / xóa key, thử kết nối",
    "A07": "AI tự dịch rồi tự lồng tiếng",
    "A08": "Mặc định thủ công; bấm Dịch bằng AI mới dịch",
    "A09": "Bản dịch của fen thắng AI đang dịch",
    "A10": "Dừng AI rồi dịch tiếp không dịch lại lô cũ",
    "A11": "Cài đặt dịch AI + key trên giao diện",
    "A12": "Tắt ngang khi AI đang dịch, mở lại dịch tiếp",
    "A13": "Trang web lạ không đổi được key",
    "A14": "Tắt ngang lúc AI đang sửa câu lỗi: mở lại sửa tiếp từ nhóm đang dở, không sửa lại từ đầu",
    "N01": "Nghe tiếng: chia đoạn 10 phút, cắt đúng chỗ lặng",
    "N02": "Nghe tiếng theo đoạn có tiến độ thật",
    "N03": "Tắt ngang khi đang nghe tiếng: nghe tiếp, không nghe lại đoạn cũ",
    "N04": "Đoạn đầu ra chữ rác thì đổi cách nghe ngay",
    "N05": "Nhật ký sạch mã màu; ước thời gian còn lại đúng khi nghe theo đoạn",
    "N06": "Mốc giờ câu nói cộng đúng vị trí đoạn",
    "K01": "Nhận ký hiệu [BỎ]; câu để trống vẫn là chưa dịch",
    "K02": "Nhận mã phim kiểu VD0001_ten_file",
    "K03": "Chữ cần bỏ (watermark) bị cắt / bỏ lúc gộp câu",
    "K04": "Phụ đề: câu [BỎ] không có chữ, chỉ che khi fen bật",
    "K05": "Lồng tiếng thật với câu [BỎ]",
    "K06": "AI dịch ghi [BỎ] không bị coi là câu lỗi",
    "K07": "Cài đặt chữ cần bỏ, che chữ Trung ở câu bỏ",
    "P01": "Phim dài: dựng rãnh giọng ghi từng câu ra file, RAM nhỏ",
    "P02": "Rãnh giọng: chồng tiếng vẫn bị bắt; .pcm giống .wav",
    "P03": "Trộn âm: trung bình trượt nhanh cho kết quả như cũ",
    "P04": "Âm thanh quá 4 GB không ghi WAV hỏng",
    "P05": "Nút Chạy tiếp: chạy lại đúng bước lỗi, giữ các bước đã xong",
    "Q01": "Cắt chữ logo đọc sai (黑熊影视, 熊影视, @抖音黑熊影倪...) khỏi câu thoại",
    "Q02": "Tự tìm chữ logo, không nhận nhầm câu thoại hay lặp lại",
    "Q03": "Gộp câu: bỏ / cắt chữ logo, dòng gộp 2 hàng chỉ che hàng dưới",
    "Q04": "Logo nhấp nháy không bị chọn nhầm làm dòng phụ đề",
    "Q05": "Hộp đen gọn: cao xấp xỉ chữ Trung, bo góc, chữ Việt co theo hộp",
    "Q06": "Ô ghi trơn \"Bỏ\": không lồng tiếng dù đã có giọng tạo từ trước",
    "Q07": "Tìm phút quét hỏng, cất dữ liệu cũ (không xóa), giữ ID câu cũ",
    "Q08": "Nút Sửa chỗ quét sai chạy thật: quét lại phút hỏng, giữ bản dịch + giọng cũ",
    "Q09": "Sau Sửa chỗ quét sai: file dịch cũ còn dòng logo đã bỏ -> không báo lỗi, lồng tiếng luôn",
    "T01": "Chọn môi trường Python: bỏ qua môi trường trống / thiếu thư viện (lỗi No module named flask)",
    "T02": "Các file chạy dùng chung TIM_PYTHON.bat, không tự tạo môi trường mới",
    "P1": "File đang chép thì chưa xử lý",
    "P2": "Bấm nút khi trạng thái đã đổi: không làm gì",
    "P3": "Nút Thử ngay",
    "P4": "Nút Làm lại từ đầu",
    "P5": "Nút Dọn dữ liệu tạm",
    "P6": "Thả lại video đã xong: xử lý lại",
    "P7": "Xóa file gốc khi đang chờ: báo lỗi rõ ràng",
}


def main(duong_dan: str) -> int:
    goc = ET.parse(duong_dan).getroot()
    dong, dat, khong, bo_qua = [], 0, 0, 0
    for tc in goc.iter("testcase"):
        ten = tc.get("name", "")
        ma = ten.split("_")[1] if ten.startswith("test_") else ten
        if tc.find("failure") is not None or tc.find("error") is not None:
            kq, khong = "❌ LỖI", khong + 1
        elif tc.find("skipped") is not None:
            kq, bo_qua = "⏭ Bỏ qua", bo_qua + 1
        else:
            kq, dat = "✅ ĐẠT", dat + 1
        dong.append(f"| {ma} | {MO_TA.get(ma, ten)} | {kq} | {float(tc.get('time', 0)):.1f}s |")
    print("## Kết quả kiểm thử VietDubAuto\n")
    print(f"**{dat} đạt · {khong} lỗi · {bo_qua} bỏ qua**\n")
    print("| Mã | Kịch bản | Kết quả | Thời gian |")
    print("|---|---|---|---|")
    print("\n".join(dong))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
