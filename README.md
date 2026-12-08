# Website quản lý nhà trọ Minh Tâm

Website quản lý nhà trọ Minh Tâm hỗ trợ tìm kiếm phòng và quản lý hoạt động cho thuê tại Đà Nẵng. Hệ thống phục vụ khách tìm phòng, chủ trọ và người thuê, từ đặt lịch xem, đặt phòng đến quản lý hợp đồng, hóa đơn và các yêu cầu trong quá trình thuê.

[Truy cập website](https://nhatro-minhtam.vercel.app)

## Người sử dụng

| Vai trò | Chức năng chính |
| --- | --- |
| Khách tìm phòng | Xem giá, hình ảnh, tiện ích và chính sách; đặt lịch xem, đặt phòng và tra cứu kết quả. |
| Chủ trọ | Quản lý phòng, người thuê, hợp đồng, đặt phòng, lịch hẹn, hóa đơn, sửa chữa và báo cáo. |
| Người thuê | Xem thông tin phòng, hợp đồng, hóa đơn và thông báo; thanh toán, gửi yêu cầu sửa chữa, đề nghị gia hạn hoặc trả phòng theo quyền của tài khoản. |

## Chức năng chính

### Tìm phòng và đặt phòng

- Tìm kiếm, lọc và xem thông tin phòng, hình ảnh, giá thuê, sức chứa và tiện ích.
- Đặt lịch xem phòng, nhận thông báo qua email và tra cứu bằng mã lịch hẹn.
- Xác nhận, đổi hoặc hủy lịch; theo dõi lịch xem và thời gian dự kiến nhận phòng trên bảng lịch.
- Đặt phòng trực tiếp, chọn ngày giờ nhận phòng và thanh toán cọc bằng chuyển khoản QR.
- Theo dõi thời hạn thanh toán, thời gian giữ phòng, trạng thái đặt phòng và việc xử lý cọc theo chính sách.
- Xem giới thiệu nhà trọ, chính sách và các kênh liên hệ.

### Quản lý cho thuê

- Quản lý tầng, phòng, tình trạng sử dụng, hình ảnh và tiện ích riêng hoặc dùng chung.
- Quản lý hồ sơ người thuê, thành viên ở cùng và hợp đồng thuê phòng.
- Theo dõi tiền cọc, dịch vụ đã đăng ký, gia hạn hợp đồng, chuyển phòng và trả phòng.
- Nhập chỉ số điện, tính tiền nước và các khoản dịch vụ để lập hóa đơn theo kỳ.
- Tiếp nhận yêu cầu thanh toán tiền mặt và xác nhận sau khi chủ trọ nhận tiền.
- Hiển thị QR chuyển khoản và cập nhật hóa đơn khi hệ thống ghi nhận đủ số tiền thanh toán hợp lệ.
- Quản lý yêu cầu sửa chữa, hình ảnh sự cố, tiến độ xử lý và thông báo cho người thuê.

### Tổng quan, báo cáo và in ấn

- Theo dõi tình trạng phòng, lịch hẹn, đặt phòng và công việc cần xử lý tại trang Tổng quan.
- Xem doanh thu, công nợ, tình trạng phòng và biểu đồ theo khoảng thời gian tại trang Báo cáo.
- Lọc danh sách hợp đồng, hóa đơn và yêu cầu sửa chữa để thuận tiện tra cứu.
- In hợp đồng, hóa đơn, thông tin đặt phòng, giao dịch cọc và các báo cáo.
- Xuất báo cáo Excel để tổng hợp và đối chiếu.

## Công nghệ sử dụng

| Thành phần | Công nghệ |
| --- | --- |
| Ứng dụng | Python, Django |
| Giao diện | Django Templates, Bootstrap, JavaScript, CSS |
| Cơ sở dữ liệu | SQLite, PostgreSQL, Supabase |
| Triển khai | Vercel |
| Lưu trữ tệp | Cloudinary, Supabase Storage |
| Thanh toán chuyển khoản | VietQR, SePay |
| Xử lý ảnh, mã QR và bảng tính | Pillow, qrcode, openpyxl |

Danh sách thư viện và phiên bản được ghi trong [requirements.txt](requirements.txt).

## Cấu trúc dự án

```text
accounts/          Tài khoản và hồ sơ người thuê
rooms/             Phòng, hợp đồng, lịch hẹn, đặt phòng và chính sách
billing/           Hóa đơn, tiền cọc và thanh toán
reports/           Tổng quan, báo cáo và xuất dữ liệu
support/           Thông báo và yêu cầu sửa chữa
operations/        Tác vụ định kỳ
templates/         Giao diện và mẫu in
static/            CSS, JavaScript và tài nguyên giao diện
nhatro_minhtam/    Cấu hình ứng dụng và định tuyến
docs/              Tài liệu nghiệp vụ và kỹ thuật
scripts/           Công cụ cài đặt và tác vụ hỗ trợ
```
