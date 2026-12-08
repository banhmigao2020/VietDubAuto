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
    "T21a": "Thử model: so sánh 2 model, ra file Excel (429, model đã ngừng, không lộ key)",
    "T21b": "Thử model: chưa có key thì báo rõ",
    "T21c": "Thử model: key sai thì báo rõ, không in key",
    "T21d": "Thử model: kéo-thả file từ thư mục bản cũ, không ghi vào thư mục cũ",
    "T21e": "Thử model: chạy thật THU_MODEL.bat trên Windows",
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
