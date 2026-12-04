# Website quản lý nhà trọ Minh Tâm

Website hỗ trợ tìm phòng và quản lý hoạt động của một nhà trọ tại Đà Nẵng. Khách có thể xem phòng, đặt lịch xem hoặc đặt cọc giữ phòng; chủ trọ theo dõi hợp đồng, người thuê, hóa đơn và các công việc cần xử lý.

[Truy cập website](https://nhatro-minhtam.vercel.app)

## Người sử dụng

| Vai trò | Chức năng chính |
| --- | --- |
| Khách tìm phòng | Xem giá, hình ảnh, tiện ích và chính sách; đặt lịch xem, đặt phòng và tra cứu kết quả. |
| Chủ trọ | Quản lý phòng, người thuê, hợp đồng, đặt phòng, lịch hẹn, hóa đơn, sửa chữa và báo cáo. |
| Người thuê đại diện hợp đồng | Xem thông tin thuê, thanh toán, gửi yêu cầu sửa chữa, đề nghị gia hạn và thông báo dự kiến trả phòng. |

## Chức năng

- **Phòng và tiện ích:** quản lý theo tầng, tình trạng sử dụng, giá thuê, sức chứa, ảnh phòng và tiện ích riêng hoặc dùng chung.
- **Lịch xem phòng:** tiếp nhận yêu cầu, xác nhận ngày giờ, đổi hoặc hủy lịch và theo dõi kết quả trên lịch.
- **Đặt phòng:** chọn ngày nhận phòng, duyệt thời hạn, theo dõi cọc, hủy và hỗ trợ hoàn cọc theo từng trường hợp.
- **Hợp đồng và người thuê:** quản lý người ở, tiền cọc, dịch vụ, gia hạn, chuyển phòng và bàn giao phòng.
- **Hóa đơn và thanh toán:** tính tiền thuê, điện, nước, dịch vụ; hỗ trợ tiền mặt, QR chuyển khoản, thanh toán nhiều lần và tra cứu giao dịch.
- **Vận hành:** tiếp nhận sửa chữa, gửi thông báo, theo dõi công việc tại Tổng quan và xem thống kê tại Báo cáo.
- **Chứng từ:** in thông tin hợp đồng, hóa đơn, đặt phòng, giao dịch và xuất báo cáo.
- **Trang công khai:** giới thiệu nhà trọ, chính sách và nút liên hệ Zalo, Messenger, gọi điện do chủ trọ cấu hình.

## Công nghệ

| Thành phần | Công nghệ |
| --- | --- |
| Ứng dụng | Python, Django |
| Giao diện | Django Templates, Bootstrap, JavaScript, CSS |
| Cơ sở dữ liệu | SQLite khi chạy cục bộ; PostgreSQL trên Supabase khi triển khai |
| Triển khai và tệp | Vercel, Cloudinary cho ảnh phòng, Supabase Storage cho tài liệu riêng tư |
| Xử lý ảnh, mã QR và bảng tính | Pillow, qrcode, openpyxl |

Phiên bản thư viện được ghi trong [requirements.txt](requirements.txt). Django dùng nhánh 5.2 LTS; cấu hình triển khai sử dụng Python 3.12.

## Chạy trên máy tính

Mở PowerShell tại thư mục dự án và chạy:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt

if (-not (Test-Path -LiteralPath ".env")) {
    Copy-Item -LiteralPath ".env.example" -Destination ".env"
}

.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py create_owner chutro
.\venv\Scripts\python.exe manage.py runserver
```

Truy cập <http://127.0.0.1:8000/>. Khi tạo tài khoản chủ trọ mới, nhập mật khẩu theo yêu cầu trong terminal.

Sau khi đăng nhập tài khoản chủ trọ:

1. Vào **Cấu hình** để nhập thông tin nhà trọ, các kênh liên hệ, tài khoản nhận tiền, đơn giá điện nước và dịch vụ.
2. Thêm tầng, phòng, hình ảnh và các tiện ích tương ứng.
3. Tiếp nhận lịch xem, đặt phòng hoặc lập hợp đồng theo nhu cầu sử dụng.
4. Theo dõi hóa đơn, công việc cần xử lý và báo cáo từ các mục quản lý.

Để bật chức năng hỗ trợ đọc thông tin từ ảnh giấy tờ, cài thêm tài nguyên chạy trong trình duyệt:

```powershell
.\venv\Scripts\python.exe -X utf8 scripts/install-identity-ocr.py
```

## Kiểm thử

```powershell
.\venv\Scripts\python.exe manage.py test
```

## Cấu trúc dự án

```text
accounts/          Tài khoản và hồ sơ người thuê
rooms/             Phòng, hợp đồng, lịch hẹn, đặt phòng và chính sách
billing/           Hóa đơn, tiền cọc và thanh toán
reports/           Tổng quan, báo cáo và xuất dữ liệu
support/           Thông báo và yêu cầu sửa chữa
templates/         Giao diện và mẫu in
static/            CSS, JavaScript và tài nguyên giao diện
nhatro_minhtam/    Cấu hình ứng dụng và định tuyến
docs/              Tài liệu nghiệp vụ và kỹ thuật
scripts/           Công cụ cài đặt và tác vụ hỗ trợ
```

## Tài liệu nghiệp vụ

- [Lịch xem phòng và kết quả hẹn](docs/appointment-workflow.md)
- [Đặt phòng, cọc và chính sách xử lý](docs/direct-reservations.md)
- [Luồng thanh toán hóa đơn](docs/sepay-payments.md)
- [Triển khai trên Vercel, Supabase và Cloudinary](docs/deployment.md)

## Cấu hình và dữ liệu riêng

Thông tin đăng nhập dịch vụ và khóa bí mật được cấu hình riêng tại môi trường chạy. Không ghi các giá trị này trong README, mã nguồn hoặc commit.

File `.env`, cơ sở dữ liệu, ảnh tải lên, hồ sơ giấy tờ, bản sao lưu và môi trường Python được loại khỏi Git. File `.env.example` chỉ cung cấp thiết lập cơ bản để khởi động cục bộ.

Thông báo email và kết nối ngân hàng cần được cấu hình riêng khi sử dụng. Luồng xác nhận chuyển khoản tự động sẽ được kiểm chứng với dịch vụ thực tế khi triển khai. Xác thực số điện thoại bằng SMS OTP thuộc hướng phát triển.
