# Triển khai trên Vercel, Supabase và Cloudinary

Ứng dụng Django chạy trên Vercel. Supabase PostgreSQL lưu dữ liệu nghiệp vụ; Cloudinary lưu ảnh phòng công khai. Ảnh giấy tờ và tài liệu hợp đồng nằm trong bucket riêng tư của Supabase, được đọc qua các trang Django có kiểm tra quyền.

Tác vụ hết hạn đặt phòng, lịch hẹn và gửi thư được Supabase Cron gọi qua HTTPS. Không phụ thuộc máy tính của chủ trọ hoặc việc có người mở website.

## 1. Tạo dịch vụ

### Supabase

1. Đăng nhập tại <https://supabase.com/dashboard>, tạo dự án riêng cho website.
2. Chọn Asia-Pacific; ưu tiên Singapore nếu có lựa chọn cụ thể. Lưu mật khẩu cơ sở dữ liệu riêng trên máy.
3. Tắt **Enable Data API** và quyền tự cấp API cho bảng mới. Bật RLS tự động nếu giao diện cho phép. Website dùng Django ORM, không dùng Supabase Auth hoặc truy vấn bảng từ trình duyệt.
4. Trong **Storage**, tạo bucket tên `private-documents`, tắt **Public bucket**, giới hạn mỗi tệp 10 MB. Không thêm chính sách cho phép mọi người đọc bucket.
5. Trong cài đặt Storage, bật S3 nếu cần và tạo **S3 Access Keys**. Lưu endpoint, region, access key ID và secret access key vào file cấu hình riêng. Đây là khóa phía server, không phải Publishable Key.
6. Mở **Connect**, lấy hai chuỗi kết nối: **Transaction pooler** cho website và **Session pooler** cho migrate/nhập dữ liệu. Direct connection cũng dùng được nếu máy có IPv6. Điền mật khẩu vào chuỗi riêng trên máy; ký tự đặc biệt trong mật khẩu phải được mã hóa URL.

### Cloudinary

1. Dùng tài khoản Cloudinary hiện có hoặc đăng ký tài khoản riêng.
2. Lấy Cloud name trong Dashboard; lấy API key và API secret tại **Settings → API Keys**.
3. Chỉ dùng Cloudinary cho ảnh phòng công khai. Không tải giấy tờ cá nhân vào Media Library công khai.

### Vercel

1. Đăng nhập bằng tài khoản GitHub đang lưu mã nguồn.
2. Kết nối đúng repository; nếu GitHub yêu cầu quyền, chỉ chọn repository cần triển khai.
3. Framework là **Django**, thư mục gốc là thư mục chứa `manage.py`; giữ cấu hình build trong `vercel.json`.
4. Lấy tên miền chính thức trong **Settings → Domains** để điền `PUBLIC_SITE_URL` và `DJANGO_ALLOWED_HOSTS`. `PUBLIC_SITE_URL` có `https://`; `DJANGO_ALLOWED_HOSTS` chỉ chứa tên miền, không có giao thức hoặc đường dẫn.
5. Cấu hình biến môi trường ở **Production**. Không cấp các khóa Production cho Preview/Development. Script `vercel-ignore.py` bỏ qua bản build Preview; cấu hình Django cũng từ chối dùng chế độ cloud trên Preview.

Không cần mua tên miền riêng để bắt đầu; có thể dùng tên miền Vercel cấp cho dự án. Kiểm tra giới hạn và điều kiện sử dụng gói dịch vụ trước khi vận hành thực tế.

## 2. Chuẩn bị cấu hình riêng trên máy

```powershell
python -m pip install -r requirements.txt
python scripts/setup-deployment.py
```

Script tạo `.env.deploy` nếu chưa có và sinh hai khóa ngẫu nhiên cho Django/tác vụ định kỳ. Script không sửa `.env` chạy cục bộ và không in giá trị khóa ra terminal. Mở `.env.deploy` trong trình soạn thảo và điền các mục còn trống.

| Nhóm | Tên cấu hình |
| --- | --- |
| Website | `DEPLOYMENT_MODE`, `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `PUBLIC_SITE_URL`, `DJANGO_ALLOWED_HOSTS` |
| PostgreSQL | `DATABASE_URL`, `MIGRATION_DATABASE_URL` |
| Ảnh phòng | `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` |
| Kho riêng tư | `SUPABASE_S3_ENDPOINT`, `SUPABASE_S3_REGION`, `SUPABASE_S3_ACCESS_KEY_ID`, `SUPABASE_S3_SECRET_ACCESS_KEY`, `SUPABASE_PRIVATE_BUCKET` |
| Tác vụ định kỳ | `CRON_SECRET` |
| Gửi thư | `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL`, `DEFAULT_FROM_EMAIL`, `EMAIL_REPLY_TO` |
| Ngân hàng | `SEPAY_MODE`, `SEPAY_WEBHOOK_SECRET` |

`DEPLOYMENT_MODE` dùng `cloud`, `DJANGO_DEBUG` dùng `0`. Giữ `SEPAY_MODE=disabled` cho đến khi hoàn tất kết nối ngân hàng và webhook.

Đưa các cấu hình cần chạy website vào Vercel bằng giao diện Environment Variables, chọn Production. **Không đưa `MIGRATION_DATABASE_URL` lên Vercel**; chuỗi này chỉ dùng cho công cụ quản trị trên máy. Không đưa nội dung file cấu hình vào README, issue, ảnh chụp hoặc commit. `.env.deploy`, `.env.*`, cơ sở dữ liệu, media và `.backups` đều được loại khỏi Git và gói tải Vercel.

PostgreSQL trên cloud dùng SSL, tắt prepared statements và server-side cursors để tương thích Transaction pooler. Kết nối không được giữ giữa các request.

HSTS được bật cho tên miền hiện tại. Hai tùy chọn áp dụng HSTS cho toàn bộ tên miền con và đăng ký preload được giữ tắt; `check --deploy` có thể nhắc về chúng. Chỉ thay đổi sau khi quản lý tên miền riêng và kiểm tra HTTPS của các tên miền con.

## 3. Chuyển dữ liệu đang có

Dừng việc sửa dữ liệu cục bộ trong lúc xuất để các tệp ảnh khớp với cơ sở dữ liệu. Không thêm dữ liệu trên server cho đến khi hoàn tất nhập và kiểm tra.

```powershell
python manage.py export_deployment
```

Lệnh tạo một thư mục riêng trong `.backups/deployment-…`, gồm bản sao SQLite, dữ liệu JSON, bản sao các tệp đang được tham chiếu và manifest kiểm tra. Không gửi thư, không xóa dữ liệu gốc, không tự tải dữ liệu lên dịch vụ. Nếu có tệp bị thiếu, lệnh dừng và chưa tạo manifest hoàn chỉnh.

Sau khi điền đủ cấu hình, chạy các lệnh dưới đây. Thay `DUONG_DAN_GOI` bằng đường dẫn thư mục vừa xuất; giữ dấu ngoặc kép nếu đường dẫn có dấu cách.

```powershell
python scripts/cloud-manage.py check --deploy
python scripts/cloud-manage.py check_cloud --probe
python scripts/cloud-manage.py migrate
python scripts/cloud-manage.py secure_cloud_database
python scripts/cloud-manage.py upload_deployment_media "DUONG_DAN_GOI"
python scripts/cloud-manage.py upload_deployment_media "DUONG_DAN_GOI" --apply
python scripts/cloud-manage.py import_deployment "DUONG_DAN_GOI" --confirm-empty-target
```

Lệnh probe dùng tệp nhỏ để kiểm tra quyền đọc/ghi rồi xóa, không gửi thư hoặc tạo giao dịch tiền. Lệnh tải tệp kiểm tra mã băm trước khi bắt đầu; giữ nguyên tên để các bản ghi ảnh và tài liệu tiếp tục khớp. Ảnh phòng vào Cloudinary, giấy tờ/tài liệu vào Supabase riêng tư.

Lệnh nhập chỉ chấp nhận PostgreSQL chưa có dữ liệu nghiệp vụ. Nếu có dữ liệu sẵn, lệnh dừng; không tự xóa hoặc nhập đè. Số lượng bản ghi được đối chiếu trong cùng giao dịch; nếu lệch, hủy lần nhập. Tài khoản và mật khẩu băm được giữ nguyên. Thư cũ chưa gửi được giữ trong lịch sử nhưng không tự gửi hàng loạt khi bật hệ thống.

## 4. Build và kiểm tra website

Vercel cài các thư viện từ `requirements.txt`, dùng Python trong `.python-version`, chạy script build để tải tài nguyên OCR đã kiểm tra mã băm và chạy `collectstatic`. Không chạy migrate hoặc gửi thư trong build. Việc thiếu cấu hình hoặc tải tài nguyên lỗi sẽ làm build dừng.

Giữ `includeFiles: "templates/**"` cho function Django trong `vercel.json`. Các template HTML và email cần có trong gói chạy, ngoài phần static được CDN phục vụ. Nếu thiếu, build có thể thành công nhưng trang trả lỗi `TemplateDoesNotExist` khi truy cập.

Chỉ deploy lại sau khi database/tệp đã được chuyển xong. Truy cập:

- `/he-thong/suc-khoe/`: kết quả `{"status":"ok"}` khi ứng dụng kết nối được PostgreSQL.
- Trang chủ, danh sách phòng và một phòng có nhiều ảnh.
- Tài khoản chủ trọ/người thuê đã có; kiểm tra giá, dịch vụ, hợp đồng, hóa đơn và sổ cọc.
- Ảnh giấy tờ khi đăng nhập đúng quyền; đăng xuất hoặc dùng người thuê khác phải bị chặn.
- Tải ảnh phòng, hồ sơ căn cước, PDF tài liệu ký và tải lại để kiểm tra quyền/dung lượng.

Trình duyệt tải tệp trực tiếp vào vị trí tạm trong bucket riêng bằng URL có chữ ký, hạn 10 phút. Ticket chỉ được dùng một lần bởi đúng tài khoản và đúng biểu mẫu. Django đọc lại tệp, kiểm tra dung lượng và dùng các bộ kiểm tra ảnh/tài liệu hiện có trước khi lưu. Tệp lớn không đi trong body gửi vào Vercel; nhiều ảnh vẫn dùng biểu mẫu hiện tại. Tệp tạm được xóa sau xử lý; tác vụ dọn tệp thu hồi các phiên bỏ dở. Kiểm tra tải tệp trong trình duyệt thực tế để xác minh CORS của dự án Supabase.

## 5. Bật tác vụ định kỳ

Hoàn tất cấu hình email Production và xác minh gửi thư đến hộp thư do người vận hành kiểm soát trước khi bật lịch. Nếu đã cài tác vụ Windows trên máy, ngừng tác vụ cũ khi chuyển sang server.

```powershell
python scripts/cloud-manage.py configure_cloud_cron
python scripts/cloud-manage.py configure_cloud_cron --apply
```

Lệnh dùng kết nối quản trị để cài `pg_cron`, `pg_net`, lưu URL/khóa trong Supabase Vault và đăng ký:

| Tác vụ | Lịch chạy | Công việc |
| --- | --- | --- |
| `minhtam-deadlines` | Mỗi phút | Xử lý thời hạn đặt phòng và lịch xem chưa xác nhận |
| `minhtam-emails` | Mỗi phút | Gửi/gửi lại thông báo còn chờ |
| `minhtam-monthly` | 00:05 giờ Việt Nam mỗi ngày | Bổ sung hóa đơn nháp còn thiếu cho tháng hiện tại, không phát hành |
| `minhtam-uploads` | Mỗi giờ | Xóa tệp tạm quá hạn |

Đường dẫn tác vụ chỉ nhận POST có Bearer secret phù hợp. Khóa không nằm trong URL hoặc mã nguồn. Mỗi loại tác vụ có khóa thuê trên database để tránh chạy trùng khi nhiều Vercel instances nhận request cùng lúc; nếu tiến trình dừng giữa chừng, khóa hết hạn sau 6 phút.

Trong Supabase, theo dõi **Integrations → Cron** và phản hồi HTTP, không chỉ nhìn việc đã gửi request:

```sql
select status_code, timed_out, error_msg, created
from net._http_response
order by created desc
limit 20;
```

Nếu HTTP 401, kiểm tra khóa Cron trên Vercel và Vault có cùng giá trị; nếu 503, kiểm tra Runtime Logs của website. Không chụp hoặc chia sẻ hàng đợi chứa header Authorization.

Để ngừng lịch của website:

```powershell
python scripts/cloud-manage.py configure_cloud_cron --disable --apply
```

## 6. Kết nối SePay

1. Xác nhận tài khoản MB nhận tiền đang hoạt động trên SePay và trùng tài khoản đã cấu hình trong website.
2. Tạo webhook Live trỏ đến tên miền chính thức, đường dẫn `/thanh-toan/sepay/live/`.
3. Chọn giao dịch tiền vào, body JSON, xác thực **HMAC-SHA256**. Điền khóa vào Environment Variables Production, không đưa vào giao diện hoặc mã nguồn.
4. Bật tùy chọn gửi lại khi server trả mã HTTP ngoài 200–299. Không đặt bộ lọc chỉ nhận một loại mã: website dùng cả tiền tố `MT` cho hóa đơn và `DP` cho đặt phòng.
5. Đặt `SEPAY_MODE=live`, deploy lại. Kiểm tra log giao webhook và đối chiếu kết quả trước khi công bố thanh toán hoạt động.

Website kiểm tra chữ ký, tài khoản nhận, chiều tiền, mã tham chiếu và giao dịch trùng. Các trường hợp thiếu, dư hoặc sai nội dung được xử lý theo luồng đối soát hiện có. Không tự gửi tiền hoàn hoặc trừ tiền tài khoản ngân hàng. Việc kiểm chứng giao dịch ngân hàng thực tế chỉ thực hiện riêng sau khi chủ tài khoản đã cấu hình đầy đủ.

## 7. Vận hành và sao lưu

- Kiểm tra việc sao lưu/khôi phục PostgreSQL và kho tài liệu theo gói Supabase đang dùng; giữ bản sao xuất cục bộ cho đến khi đối chiếu xong.
- Không dùng SQLite, `media/` hoặc `private-media/` trên filesystem Vercel để lưu dữ liệu lâu dài.
- Khi cập nhật schema: sao lưu trước, chạy migrate qua Session pooler/Direct, chạy lại `secure_cloud_database`, rồi kiểm tra phiên bản mới trước khi bật sử dụng.
- Khi thay khóa Cron, cập nhật Vercel và chạy lại lệnh cài Cron để Vault dùng cùng khóa. Khi thay tên miền, cập nhật URL/hosts/CSRF và URL webhook SePay, rồi cài lại Cron.
- Không mở lại Data API hoặc đặt bucket giấy tờ thành public để xử lý lỗi quyền truy cập.

## Tài liệu chính thức

- [Django trên Vercel](https://vercel.com/docs/frameworks/full-stack/django)
- [Giới hạn Vercel Functions](https://vercel.com/docs/functions/limitations)
- [Kết nối PostgreSQL Supabase](https://supabase.com/docs/guides/database/connecting-to-postgres)
- [Bảo vệ Data API](https://supabase.com/docs/guides/api/securing-your-api)
- [Supabase Storage S3](https://supabase.com/docs/guides/storage/s3/authentication)
- [Supabase Cron](https://supabase.com/docs/guides/cron)
- [Xác thực webhook SePay](https://developer.sepay.vn/vi/sepay-webhooks/xac-thuc)
