"""Create a private deployment worksheet without touching local .env or data."""
from pathlib import Path
import secrets

root = Path(__file__).resolve().parents[1]
path = root / '.env.deploy'
if path.exists():
    raise SystemExit('.env.deploy đã có; giữ nguyên cấu hình hiện tại.')
content = '\n'.join([
    '# Chỉ lưu trên máy. Không gửi file này, chụp màn hình hoặc đưa lên GitHub.',
    '# Điền thông tin từng dịch vụ vào bên phải dấu =. Không dùng dấu ngoặc mẫu.',
    'DEPLOYMENT_MODE=cloud', 'DJANGO_DEBUG=0',
    'DJANGO_SECRET_KEY=' + secrets.token_urlsafe(64),
    'CRON_SECRET=' + secrets.token_urlsafe(48),
    'PUBLIC_SITE_URL=', 'DJANGO_ALLOWED_HOSTS=',
    '# Database: Transaction pooler cho website; Session pooler/Direct cho migrate.',
    'DATABASE_URL=', 'MIGRATION_DATABASE_URL=',
    '# Cloudinary: chỉ dùng cho ảnh phòng công khai.',
    'CLOUDINARY_CLOUD_NAME=', 'CLOUDINARY_API_KEY=', 'CLOUDINARY_API_SECRET=',
    '# Supabase Storage: S3 Access Keys, không phải Publishable Key.',
    'SUPABASE_S3_ENDPOINT=', 'SUPABASE_S3_REGION=',
    'SUPABASE_S3_ACCESS_KEY_ID=', 'SUPABASE_S3_SECRET_ACCESS_KEY=',
    'SUPABASE_PRIVATE_BUCKET=private-documents',
    '# Email: điền riêng trong file này hoặc trực tiếp trong Vercel.',
    'EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend',
    'EMAIL_HOST=', 'EMAIL_PORT=587', 'EMAIL_HOST_USER=', 'EMAIL_HOST_PASSWORD=',
    'EMAIL_USE_TLS=1', 'EMAIL_USE_SSL=0', 'DEFAULT_FROM_EMAIL=', 'EMAIL_REPLY_TO=',
    '# Chỉ bật live sau khi cấu hình đúng webhook và tài khoản nhận tiền.',
    'SEPAY_MODE=disabled', 'SEPAY_WEBHOOK_SECRET=', '',
])
with path.open('x', encoding='utf-8', newline='\n') as output:
    output.write(content)
print('Đã tạo .env.deploy và khóa riêng. Mở file trên máy để điền các cấu hình còn trống.')
