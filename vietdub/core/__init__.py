"""Lõi mới của VietDubAuto (bản làm lại, xem docs/GD0_mo_ta.md).

- csdl.py      : nơi DUY NHẤT lưu trạng thái (SQLite), chỉ bộ điều phối được ghi
- dieuphoi.py  : bộ điều phối — hàng chờ, chạy/dừng tiến trình xử lý, thử lại khi lỗi
- worker.py    : tiến trình con xử lý MỘT video (GĐ1: chỉ có đường ống giả để test)
- fileops.py   : thao tác file an toàn trên Windows (chờ + thử lại khi file bị khóa)
- tientrinh.py : chạy / tắt cả cây tiến trình con
- mot_ban.py   : chống chạy 2 bản cùng lúc
"""

PHIEN_BAN = "2.0.0-gd25ab.10"
