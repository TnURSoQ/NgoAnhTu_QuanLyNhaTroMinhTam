# Thanh toán hóa đơn

Giao diện có hai phương thức: **Tiền mặt** và **Chuyển khoản**. Mặc định mở form tiền mặt. Chỉ khi chọn chuyển khoản mới tải QR; không có nút tự xác nhận thanh toán thành công.

## Khi chạy trên máy tính

`SEPAY_MODE=disabled` dùng cơ sở dữ liệu chính `db.sqlite3`. QR MB Bank vẫn được tạo từ tài khoản nhận trong Cấu hình, số tiền còn nợ và nội dung hóa đơn. Không cần khóa webhook để hiển thị QR. Bản chạy cục bộ chưa nhận thông báo tiền vào từ ngân hàng, nên QR hiển thị trạng thái **Chờ ghi nhận thanh toán**.

Người thuê có thể gửi thông tin chuyển khoản nếu cần chủ trọ đối chiếu. Chỉ xác nhận sau khi kiểm tra tiền đã nhận. Đối với tiền mặt, người thuê gửi yêu cầu số tiền / ghi chú, chủ trọ thu trực tiếp rồi xác nhận. Gửi yêu cầu chưa làm giảm nợ. Người thuê có thể hủy yêu cầu tiền mặt còn chờ để đổi phương thức; yêu cầu đã xử lý không thể tự hủy. Lịch sử giữ thời điểm và người xử lý.

Khoản thu bị hủy hoặc điều chỉnh tiếp tục được lưu theo nghiệp vụ hiện có. Tải QR, kiểm tra trạng thái hoặc gửi yêu cầu không tạo khoản thu.

## Khi triển khai chuyển khoản tự động

1. Triển khai website có tên miền HTTPS, cập nhật các cấu hình Django theo README và `PUBLIC_SITE_URL`.
2. Tài khoản MB nhận tiền trong Cấu hình phải trùng tài khoản đang hoạt động trên SePay.
3. Tạo webhook nhận tiền vào trên SePay Live: JSON, gửi lại khi lỗi, xác thực HMAC-SHA256. Địa chỉ nhận là `https://<ten-mien>/thanh-toan/sepay/live/`.
4. Lưu khóa HMAC của webhook Live vào `SEPAY_WEBHOOK_SECRET`, đặt `SEPAY_MODE=live`, khởi động lại ứng dụng. Không dùng khóa của môi trường khác, không đưa khóa vào Git hoặc giao diện.
5. QR khi đó có mã `MT…` riêng cho hóa đơn và tài khoản. Webhook hợp lệ mới tạo khoản thu; thiếu tiền ghi nhận một phần, dư tiền / sai nội dung đưa vào đối soát. Giao dịch gửi lặp không thu hai lần.

Ảnh QR được tạo trên server bằng `qrcode`, không gửi thông tin tài khoản hay hóa đơn cho dịch vụ tạo ảnh bên ngoài. Trạng thái thành công dựa vào sổ thu thực tế. Nếu đã thu đủ bằng chuyển khoản, hiển thị **Chuyển khoản thành công**; nếu thu bằng tiền mặt, hiển thị đúng phương thức.

Các bài kiểm tra tự động sử dụng dữ liệu cô lập. Không tạo phòng hoặc hóa đơn kiểm tra trong cơ sở dữ liệu đang sử dụng.
