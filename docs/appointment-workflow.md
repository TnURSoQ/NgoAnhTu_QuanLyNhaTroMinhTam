# Lịch xem phòng và kết quả hẹn

Lịch xem của nhà trọ là các lượt 30 phút, dùng chung lịch dẫn khách giữa tất cả các phòng. Các thanh trong lịch tháng chỉ biểu diễn một lượt xem, không phải nhiều ngày lưu trú. Yêu cầu đang chờ chưa giữ giờ và không giữ riêng phòng.

| Tình huống | Xử lý |
| --- | --- |
| Khách gửi ngày và buổi | Chờ xác nhận. Chủ trọ chọn giờ cụ thể còn trống trong buổi. |
| Hết buổi nhưng chưa xác nhận | Hết hạn xác nhận; hệ thống lưu thời điểm và lý do. Không tự chuyển thành hủy hoặc khách không đến. |
| Đã xác nhận, chưa kết thúc lượt | Giữ lịch đã chốt. Chỉ chủ trọ ghi nhận khách đã xem khi đã tới giờ. |
| Đã kết thúc lượt nhưng chưa có kết quả | Vẫn giữ trạng thái đã xác nhận, kèm nhãn Chờ cập nhật kết quả. Không tự kết luận vắng mặt. |
| Chủ trọ xác minh khách không đến | Chọn Khách không đến, nhập ghi chú / kết quả liên hệ. Lưu người và thời điểm ghi nhận. |
| Khách thực tế đã xem nhưng chủ trọ quên cập nhật | Chủ trọ chọn Khách đã xem phòng sau khi kiểm tra. |
| Hai bên đổi ngày khi lịch còn mở | Đổi sang ngày / giờ tương lai; kiểm tra lịch trùng. Giờ cũ được giải phóng, thông báo đổi lịch chứa lịch cũ và mới. |
| Muốn hẹn lại sau khi hết hạn / không đến / hủy | Giữ lịch cũ; đặt một yêu cầu mới tại trang phòng. |
| Chốt thuê | Lập hợp đồng thực tế; không đổi trực tiếp trạng thái thành đã chốt. |

Buổi sáng kết thúc 11:30, buổi chiều 17:00, buổi tối 20:00 theo múi giờ website (Việt Nam). Lịch cũ đã xác nhận mà chưa có giờ cụ thể chỉ được coi là đã kết thúc sau khi hết buổi, không phỏng đoán một giờ hẹn.

Trang chủ trọ và trang tra cứu kiểm tra yêu cầu hết hạn khi mở. Tác vụ gửi email cũng kiểm tra mỗi lần chạy, nên khách không cần chờ chủ trọ mở trang. Email hết hạn nêu rõ lý do và hướng dẫn đặt lịch mới; mỗi lần hết hạn chỉ tạo một email. Lỗi gửi thư không làm mất lịch, hệ thống lưu để gửi lại. Địa chỉ dành cho dữ liệu mẫu như `example.com` được giữ nguyên trong hồ sơ nhưng không gửi ra máy chủ SMTP bên ngoài.

Khách hủy lịch xác nhận trước giờ: lưu trạng thái hủy ngay trong giao dịch dữ liệu. Khung giờ được giải phóng lập tức và có thể xác nhận cho khách khác, kể cả xem phòng khác. Yêu cầu đang chờ chưa giữ khung giờ nên hủy không ảnh hưởng các giờ trống. Gửi email lỗi không cản việc giải phóng giờ. Lịch xác nhận quá giờ xuất hiện trong Tổng quan để chủ trọ cập nhật kết quả; không tự ghi khách vắng mặt.

Để đóng yêu cầu liên tục khi không có người mở trang, chạy định kỳ (ví dụ mỗi 5 phút):

```powershell
python -X utf8 manage.py expire_appointments --limit 200
```

Lệnh gửi lại email lịch hẹn hiện có cũng đóng yêu cầu hết hạn trước khi chọn email cần gửi:

```powershell
python -X utf8 manage.py send_appointment_emails --limit 20
```

Email xác nhận / đổi lịch cũ không được gửi mời khách đến một giờ đã qua. Trên Windows, `scripts/install-appointment-email-task.ps1` đăng ký tác vụ `MinhTam-AppointmentEmails` mỗi 5 phút, chạy khi người dùng đã đăng nhập. Máy cần bật và có mạng để gửi thư. Trên server, đặt lịch chạy lệnh gửi email mỗi 5 phút. Khi triển khai, cập nhật `PUBLIC_SITE_URL` để liên kết trong email dùng tên miền công khai.
