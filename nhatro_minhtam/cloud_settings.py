"""Production configuration without credential literals or implicit local fallbacks."""
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured
from botocore.config import Config


def configure_cloud(config, environ):
    required = (
        'PUBLIC_SITE_URL', 'DJANGO_ALLOWED_HOSTS', 'CRON_SECRET',
        'CLOUDINARY_CLOUD_NAME', 'CLOUDINARY_API_KEY', 'CLOUDINARY_API_SECRET',
        'SUPABASE_S3_ENDPOINT', 'SUPABASE_S3_REGION',
        'SUPABASE_S3_ACCESS_KEY_ID', 'SUPABASE_S3_SECRET_ACCESS_KEY',
        'SUPABASE_PRIVATE_BUCKET',
    )
    missing = [key for key in required if not environ.get(key, '').strip()]
    if missing:
        raise ImproperlyConfigured('Thiếu tên cấu hình triển khai: ' + ', '.join(missing))
    site = urlsplit(config['PUBLIC_SITE_URL'])
    endpoint = urlsplit(environ['SUPABASE_S3_ENDPOINT'])
    if (site.scheme != 'https' or not site.hostname or site.path not in ('', '/')
            or site.username or site.password or site.query or site.fragment):
        raise ImproperlyConfigured('PUBLIC_SITE_URL cần là địa chỉ HTTPS gốc của website.')
    if (endpoint.scheme != 'https' or not endpoint.hostname or endpoint.username
            or endpoint.password or endpoint.query or endpoint.fragment):
        raise ImproperlyConfigured('SUPABASE_S3_ENDPOINT cần là endpoint HTTPS của Supabase Storage.')
    if '*' in config['ALLOWED_HOSTS'] or site.hostname not in config['ALLOWED_HOSTS']:
        raise ImproperlyConfigured('DJANGO_ALLOWED_HOSTS cần chứa tên miền chính xác của PUBLIC_SITE_URL.')
    # Vercel probes and deployment inspection use an additional, exact deployment hostname.
    for key in ('VERCEL_URL', 'VERCEL_PROJECT_PRODUCTION_URL'):
        host = environ.get(key, '').strip()
        if host.endswith('.vercel.app') and '/' not in host and host not in config['ALLOWED_HOSTS']:
            config['ALLOWED_HOSTS'].append(host)
    if len(config['CRON_SECRET']) < 32:
        raise ImproperlyConfigured('CRON_SECRET cần ít nhất 32 ký tự ngẫu nhiên.')
    if config['DATABASES']['default']['OPTIONS']['sslmode'] not in ('require', 'verify-ca', 'verify-full'):
        raise ImproperlyConfigured('Kết nối PostgreSQL trên server phải bật SSL.')
    if environ.get('VERCEL_ENV') == 'preview':
        raise ImproperlyConfigured('Bản Preview cần dự án dữ liệu riêng; không dùng cấu hình Production.')
    config.update(
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
        SECURE_SSL_REDIRECT=True,
        SESSION_COOKIE_SECURE=True,
        CSRF_COOKIE_SECURE=True,
        CSRF_TRUSTED_ORIGINS=[config['PUBLIC_SITE_URL']],
        SECURE_CONTENT_TYPE_NOSNIFF=True,
        SECURE_HSTS_SECONDS=31536000,
        SECURE_HSTS_INCLUDE_SUBDOMAINS=False,
        SECURE_HSTS_PRELOAD=False,
        X_FRAME_OPTIONS='DENY',
        FILE_UPLOAD_TEMP_DIR='/tmp' if environ.get('VERCEL') else None,
    )
    config['STORAGES']['default'] = {'BACKEND': 'operations.storage.CloudinaryRoomStorage'}
    config['STORAGES']['private'] = {
        'BACKEND': 'operations.storage.PrivateStorage',
        'OPTIONS': {
            'access_key': environ['SUPABASE_S3_ACCESS_KEY_ID'],
            'secret_key': environ['SUPABASE_S3_SECRET_ACCESS_KEY'],
            'bucket_name': environ['SUPABASE_PRIVATE_BUCKET'],
            'endpoint_url': environ['SUPABASE_S3_ENDPOINT'],
            'region_name': environ['SUPABASE_S3_REGION'],
            'addressing_style': 'path',
            'signature_version': 's3v4',
            'default_acl': None,
            'file_overwrite': False,
            'querystring_auth': True,
            'querystring_expire': 120,
            'custom_domain': None,
            'object_parameters': {'CacheControl': 'private, no-store'},
            'max_memory_size': 1024 * 1024,
            'client_config': Config(
                signature_version='s3v4', s3={'addressing_style': 'path'},
                connect_timeout=10, read_timeout=30, retries={'max_attempts': 2},
                request_checksum_calculation='when_required',
                response_checksum_validation='when_required',
            ),
        },
    }
