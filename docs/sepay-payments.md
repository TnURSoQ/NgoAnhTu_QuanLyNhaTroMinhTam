# Thanh toán hóa đơn

## Căn cứ tính điện

Kỳ mới chốt chỉ số công tơ bằng số nguyên kWh: ghi phần nguyên, không làm tròn lên. Công tơ 1.611,9 được nhập là 1.611; điện tiêu thụ bằng chỉ số cuối trừ đầu kỳ. Biểu mẫu không nhận phần thập phân. Nếu kỳ trước hoặc chỉ số nhận phòng đang lưu phần lẻ, kỳ mới lấy phần nguyên của số đó làm đầu kỳ.

Hóa đơn đã phát hành, khoản thanh toán và chỉ số làm căn cứ của chúng được giữ nguyên. Các bản in và báo cáo vẫn hiển thị đúng số lẻ khi xem chứng từ cũ. Nháp chưa phát hành được chuyển về phần nguyên, lưu lại số gốc để đối chiếu và tăng phiên bản để yêu cầu chủ trọ tải lại trước khi chốt. Tệp Excel hiển thị chỉ số mới không có đuôi `,0`, đồng thời giữ phần lẻ của dữ liệu cũ.

Trước khi triển khai mã mới, chạy migration `rooms.0030` và `billing.0021` sau khi sao lưu. Migration chỉ bổ sung quy tắc cho chỉ số mới và chuẩn hóa nháp chưa phát hành; không tính lại tiền của hóa đơn cũ. Khi triển khai cloud, dùng `python scripts/cloud-manage.py migrate`, sau đó `python scripts/cloud-manage.py secure_cloud_database` trước khi đưa bản ứng dụng mới vào sử dụng.

## Phương thức thanh toán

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
