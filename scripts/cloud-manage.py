"""Run cloud management commands using an ignored file; never print its values."""
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
config = ROOT / '.env.deploy'
if not config.is_file():
    raise SystemExit('Chưa có .env.deploy. Chạy python scripts/setup-deployment.py trước.')
load_dotenv(config, override=True)
if os.environ.get('DEPLOYMENT_MODE') != 'cloud':
    raise SystemExit('.env.deploy cần có DEPLOYMENT_MODE=cloud.')
if len(sys.argv) < 2:
    raise SystemExit('Cần chỉ định lệnh quản lý Django.')
command = sys.argv[1]
if command in {'flush', 'shell', 'dbshell', 'loaddata', 'runserver', 'send_appointment_emails', 'process_reservations'}:
    raise SystemExit('Dùng lệnh triển khai chuyên dụng để tránh thay đổi dữ liệu ngoài dự kiến.')
if command in {'migrate', 'secure_cloud_database', 'import_deployment', 'configure_cloud_cron'}:
    migration_url = os.environ.get('MIGRATION_DATABASE_URL', '')
    if not migration_url:
        raise SystemExit('Cần MIGRATION_DATABASE_URL dùng Direct connection hoặc Session pooler để chạy lệnh này.')
    os.environ['DATABASE_URL'] = migration_url
sys.path.insert(0, str(ROOT))
os.environ['DJANGO_SETTINGS_MODULE'] = 'nhatro_minhtam.settings'
from django.core.management import execute_from_command_line

try:
    execute_from_command_line([sys.argv[0], *sys.argv[1:]])
except Exception as error:
    # Connection errors may include addresses and usernames; keep the terminal safe to share.
    from django.core.management.base import CommandError
    from django.core.exceptions import ImproperlyConfigured
    if isinstance(error, (CommandError, ImproperlyConfigured)):
        raise SystemExit(str(error))
    raise SystemExit(f'Lệnh chưa hoàn tất ({type(error).__name__}). Kiểm tra cấu hình hoặc kết nối dịch vụ.')
