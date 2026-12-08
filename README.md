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

## Yêu cầu cài đặt

- **Python 3.12**, tương ứng với phiên bản trong [.python-version](.python-version).
- **Git** để tải mã nguồn và cập nhật dự án. Có thể tải ZIP từ GitHub nếu chỉ cần chạy trên máy.
- Trình duyệt hiện đại như Chrome, Edge hoặc Firefox.
- Kết nối Internet để tải thư viện và tài nguyên giao diện.

Các bước bên dưới sử dụng **PowerShell trên Windows**, chạy tại thư mục chứa `manage.py`. Bản cài đặt trên máy sử dụng SQLite nên không cần cài riêng máy chủ cơ sở dữ liệu.

## Hướng dẫn cài đặt trên Windows

### 1. Tải mã nguồn

Trên GitHub, chọn **Code → HTTPS** và sao chép địa chỉ repository. Thay `URL_REPOSITORY` trong lệnh dưới đây bằng địa chỉ vừa sao chép:

```powershell
git clone "URL_REPOSITORY" nhatro-minhtam
cd nhatro-minhtam
```

Nếu tải bằng **Download ZIP**, giải nén và mở PowerShell tại thư mục chứa `manage.py`. Nếu đã có mã nguồn trên máy, sử dụng thư mục hiện có.

### 2. Kiểm tra Python và tạo môi trường chạy

```powershell
py -3.12 --version
py -3.12 -m venv .venv
```

Thư mục `.venv` lưu Python và thư viện dành riêng cho dự án. Các lệnh tiếp theo gọi trực tiếp Python trong thư mục này nên không cần kích hoạt môi trường bằng `Activate.ps1`.

Nếu máy không có lệnh `py`, kiểm tra `python --version`. Khi kết quả là Python 3.12, có thể dùng `python -m venv .venv`.

### 3. Cài đặt thư viện

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Chờ quá trình cài đặt hoàn tất trước khi chạy bước tiếp theo.

### 4. Chuẩn bị thiết lập chạy trên máy

Tạo file `.env` từ file mẫu nếu chưa có:

```powershell
if (-not (Test-Path -LiteralPath ".env")) {
    Copy-Item -LiteralPath ".env.example" -Destination ".env"
}
```

File mẫu đã có các thiết lập cơ bản để mở website tại `http://127.0.0.1:8000/`. Lệnh trên giữ nguyên file `.env` nếu file đã tồn tại.

Với cách cài đặt này, nội dung email được hiển thị trong PowerShell thay vì gửi đến hộp thư; xác nhận chuyển khoản qua SePay chưa được bật. Các chức năng này cần kết nối dịch vụ tương ứng khi triển khai. Không cần tài khoản Supabase hoặc Cloudinary để chạy website bằng SQLite và lưu tệp trên máy.

### 5. Tạo cơ sở dữ liệu

```powershell
.\.venv\Scripts\python.exe manage.py migrate
```

Lệnh tạo các bảng cần thiết trong `db.sqlite3`. Trên bản cài đặt mới, cần tự nhập thông tin nhà trọ, phòng và người thuê; mã nguồn không kèm sẵn dữ liệu hoạt động.

### 6. Tạo tài khoản chủ trọ

```powershell
.\.venv\Scripts\python.exe manage.py create_owner chutro --name "Chủ trọ"
```

`chutro` là tên đăng nhập ví dụ, có thể thay bằng tên mong muốn. Nhập mật khẩu và nhập lại khi được yêu cầu; PowerShell không hiển thị ký tự trong lúc nhập.

Nếu tên đăng nhập đã tồn tại, lệnh gán vai trò chủ trọ cho tài khoản đó và giữ nguyên mật khẩu. Dùng tên chưa tồn tại khi muốn tạo tài khoản mới.

### 7. Kiểm tra và khởi động website

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py runserver
```

Mở trình duyệt tại:

- **Trang chủ:** <http://127.0.0.1:8000/>
- **Đăng nhập:** <http://127.0.0.1:8000/dang-nhap/>

Đăng nhập bằng tài khoản vừa tạo để vào trang quản lý. Giữ cửa sổ PowerShell đang chạy; nhấn **Ctrl + C** khi muốn dừng website.

### 8. Cài chức năng đọc thông tin giấy tờ, nếu sử dụng

Chức năng nhận dạng chữ trên ảnh giấy tờ cần tải thêm tài nguyên:

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/install-identity-ocr.py
```

Lệnh tải thư viện và dữ liệu nhận dạng tiếng Việt, không cần cài Node.js. Sau khi cài, tải lại trang nhập hồ sơ. Kết quả nhận dạng hỗ trợ điền thông tin; người nhập cần kiểm tra trước khi lưu.

## Cài đặt trên macOS hoặc Linux

Sau khi tải mã nguồn và mở terminal tại thư mục dự án:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
if [ ! -f .env ]; then cp .env.example .env; fi
.venv/bin/python manage.py migrate
.venv/bin/python manage.py create_owner chutro --name "Chủ trọ"
.venv/bin/python manage.py check
.venv/bin/python manage.py runserver
```

Truy cập `http://127.0.0.1:8000/`. Để cài tài nguyên nhận dạng giấy tờ, chạy `.venv/bin/python scripts/install-identity-ocr.py`.

## Bắt đầu sử dụng

### Dành cho chủ trọ

1. **Nhập thông tin nhà trọ:** mở mục **Cấu hình**, bổ sung thông tin liên hệ, tiện ích chung, đơn giá điện nước, dịch vụ và thông tin nhận tiền phù hợp.
2. **Thêm tầng và phòng:** nhập số phòng, giá thuê, diện tích, sức chứa, tình trạng sử dụng, tiện ích và hình ảnh.
3. **Tiếp nhận khách:** theo dõi yêu cầu xem phòng tại **Lịch hẹn** và yêu cầu đặt phòng tại **Đặt phòng**. Kiểm tra thông tin trước khi xác nhận hoặc xử lý hủy.
4. **Quản lý hồ sơ thuê:** thêm người thuê, lập hợp đồng, chọn người đại diện, ghi nhận cọc và các dịch vụ sử dụng.
5. **Lập hóa đơn:** chọn kỳ thu, nhập chỉ số điện, kiểm tra số người tính nước, tiền phòng và dịch vụ trước khi chốt hóa đơn.
6. **Theo dõi thanh toán:** kiểm tra yêu cầu tiền mặt và các khoản chuyển khoản; tra cứu số tiền đã thanh toán và số còn phải trả của từng hóa đơn.
7. **Xử lý công việc:** tiếp nhận yêu cầu sửa chữa, đăng thông báo, theo dõi gia hạn hoặc trả phòng.
8. **Xem báo cáo và in:** chọn khoảng thời gian, kiểm tra doanh thu, công nợ, xuất Excel hoặc in chứng từ cần thiết.

Tài khoản người thuê được tự tạo khi người đó được chọn làm đại diện hợp đồng. Chủ trọ cung cấp thông tin đăng nhập cho người thuê; việc thêm hồ sơ một thành viên ở cùng không đồng nghĩa với tạo tài khoản đăng nhập.

### Dành cho khách tìm phòng

1. Mở **Xem phòng**, sử dụng bộ lọc và xem chi tiết phòng phù hợp.
2. Chọn **Đặt lịch xem phòng** để gửi thông tin liên hệ, ngày và buổi muốn đến xem; lưu mã lịch hẹn để tra cứu trạng thái và giờ đã xác nhận.
3. Nếu muốn đặt phòng trực tiếp, chọn **Đặt phòng ngay**, nhập thông tin, chọn thời gian nhận phòng và đọc chính sách trước khi xác nhận đồng ý.
4. Thực hiện chuyển cọc theo thông tin hiển thị, sau đó tra cứu trạng thái và thời gian giữ phòng.

Gửi lịch xem chưa giữ riêng phòng cho khách. Việc giữ phòng phụ thuộc vào trạng thái đặt phòng và khoản cọc hợp lệ theo chính sách công bố trên website.

### Dành cho người thuê

1. Đăng nhập bằng tài khoản được cấp và đổi mật khẩu khi cần.
2. Xem thông tin phòng, hợp đồng, thành viên và các hóa đơn liên quan.
3. Chọn tiền mặt để gửi yêu cầu cho chủ trọ hoặc chọn chuyển khoản để xem QR và thông tin nhận tiền.
4. Gửi yêu cầu sửa chữa, theo dõi phản hồi và đọc thông báo từ chủ trọ.
5. Gửi đề nghị gia hạn hoặc dự kiến trả phòng theo các chức năng được cấp quyền.

Tiền mặt được ghi nhận sau khi chủ trọ xác nhận đã nhận tiền. Với chuyển khoản, quét QR chỉ giúp điền thông tin chuyển tiền; hóa đơn hoàn tất khi hệ thống ghi nhận các khoản thanh toán hợp lệ đủ số phải thu.

## Chạy lại và cập nhật dự án

Sau khi tắt máy, mở PowerShell tại thư mục dự án và chạy:

```powershell
.\.venv\Scripts\python.exe manage.py runserver
```

Không cần cài lại thư viện, tạo lại cơ sở dữ liệu hoặc tạo lại tài khoản sau mỗi lần khởi động.

Khi nhận phiên bản mã nguồn mới từ GitHub, lưu các thay đổi đang làm và sao lưu dữ liệu cần giữ trước khi cập nhật:

```powershell
git pull
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py runserver
```

Các lệnh này cập nhật bản chạy trên máy. Việc cập nhật website đã triển khai thực hiện theo quy trình triển khai của dự án.

## Kiểm tra và kiểm thử

Kiểm tra thiết lập Django:

```powershell
.\.venv\Scripts\python.exe manage.py check
```

Chạy bộ kiểm thử tự động:

```powershell
.\.venv\Scripts\python.exe manage.py test
```

Có thể chạy riêng một nhóm, ví dụ phần hóa đơn và thanh toán:

```powershell
.\.venv\Scripts\python.exe manage.py test billing
```

Kiểm thử tự động kiểm tra các trường hợp được xây dựng trong mã nguồn. Kết nối email, tiếp nhận giao dịch ngân hàng và hoạt động trên môi trường triển khai cần được kiểm tra thêm với dịch vụ thực tế.

## Tác vụ định kỳ

Các lệnh sau hỗ trợ xử lý thời hạn, gửi thông báo và chuẩn bị hóa đơn ngay cả khi không có người mở trang quản lý:

| Công việc | Lệnh sau đường dẫn Python |
| --- | --- |
| Xử lý đặt phòng quá hạn và gửi thông báo đặt phòng | `manage.py process_reservations` |
| Đóng lịch xem đã hết hạn xác nhận | `manage.py expire_appointments` |
| Gửi hoặc gửi lại email lịch hẹn đang chờ | `manage.py send_appointment_emails` |
| Tạo hóa đơn nháp của tháng hiện tại | `manage.py generate_monthly_invoice_drafts` |

Ví dụ tạo hóa đơn nháp trên Windows:

```powershell
.\.venv\Scripts\python.exe manage.py generate_monthly_invoice_drafts
```

Lệnh tạo nháp không tự chốt hóa đơn. Chủ trọ vẫn cần nhập, kiểm tra và xác nhận các khoản thu. Muốn chạy tự động, đặt lịch bằng Task Scheduler trên Windows hoặc công cụ lập lịch của máy chủ; máy chạy tác vụ phải đang hoạt động. Gửi email đến hộp thư cần có kết nối dịch vụ gửi thư.

## Một số lỗi thường gặp

| Hiện tượng | Cách xử lý |
| --- | --- |
| Không nhận diện lệnh `py` hoặc `python` | Kiểm tra đã cài Python 3.12 và thêm Python vào PATH, sau đó mở lại PowerShell. |
| Báo thiếu Django hoặc thư viện khác | Cài lại `requirements.txt` bằng Python trong `.venv` và dùng đúng đường dẫn Python ở hướng dẫn. |
| Báo thiếu bảng cơ sở dữ liệu | Chạy `manage.py migrate` bằng Python trong `.venv` trước khi khởi động. |
| Cổng 8000 đang được sử dụng | Chạy `manage.py runserver 8001` và truy cập `http://127.0.0.1:8001/`; cập nhật `PUBLIC_SITE_URL` trong `.env` nếu cần tạo liên kết email theo cổng mới. |
| Không đăng nhập được bằng tài khoản người thuê | Kiểm tra hồ sơ đã được chọn làm đại diện hợp đồng, tài khoản còn hoạt động và thông tin đăng nhập đúng. |
| Không nhận được email khi chạy trên máy | File mẫu sử dụng cách hiển thị email trong PowerShell; muốn gửi đến hộp thư cần kết nối dịch vụ email. |
| Chuyển khoản chưa tự cập nhật hóa đơn | Kiểm tra kết nối SePay, địa chỉ nhận thông báo giao dịch, tài khoản nhận tiền, nội dung và số tiền chuyển. Cài đặt cơ bản trên máy chưa bật kết nối này. |
| Chức năng đọc giấy tờ chưa hoạt động | Chạy `scripts/install-identity-ocr.py`, kiểm tra kết nối Internet khi tải tài nguyên và tải lại trang. |

## Triển khai website

Dự án hỗ trợ triển khai ứng dụng trên **Vercel**, sử dụng **PostgreSQL của Supabase**, **Cloudinary** cho ảnh và **Supabase Storage** cho tài liệu cần giới hạn quyền truy cập. Kết nối email và thanh toán được thiết lập tại môi trường triển khai.

Hướng dẫn chuẩn bị dịch vụ, triển khai và kiểm tra sau triển khai được trình bày trong [Hướng dẫn triển khai](docs/deployment.md). Sử dụng địa chỉ HTTPS công khai để tiếp nhận thông báo thanh toán từ SePay; lệnh `runserver` ở trên phục vụ chạy trên máy.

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

## Tài liệu chức năng

- [Lịch xem phòng](docs/appointment-workflow.md)
- [Đặt phòng và xử lý cọc](docs/direct-reservations.md)
- [Lập hóa đơn theo tháng](docs/monthly-billing.md)
- [Thanh toán hóa đơn](docs/sepay-payments.md)
- [Yêu cầu và thiết kế hệ thống](docs/requirements-and-design.md)
