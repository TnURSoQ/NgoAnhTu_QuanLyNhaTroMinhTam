import io
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from PIL import Image


class Command(BaseCommand):
    help = 'Kiểm tra cấu hình triển khai; --probe kiểm tra kết nối kho tệp bằng tệp nhỏ rồi xóa.'

    def add_arguments(self, parser):
        parser.add_argument('--probe', action='store_true')

    def handle(self, *args, **options):
        if not settings.CLOUD_DEPLOYMENT:
            raise CommandError('Dùng python scripts/cloud-manage.py check_cloud với .env.deploy.')
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        self.stdout.write('Kết nối PostgreSQL: thành công.')
        from rooms.appointment_emails import configuration_problem, preview_mode
        problem = configuration_problem()
        if problem or preview_mode():
            self.stdout.write('Email: cần hoàn tất cấu hình gửi thư trước khi bật tác vụ email.')
        else:
            self.stdout.write('Email: đủ cấu hình; chưa gửi thư hoặc xác minh đăng nhập dịch vụ.')
        self.stdout.write('SePay: chưa bật.' if settings.SEPAY_MODE != 'live' else
                          'SePay: đã chọn live; cần đối chiếu webhook và tài khoản nhận tiền trên dịch vụ.')
        if not options['probe']:
            self.stdout.write('Chưa truy cập kho tệp. Thêm --probe để kiểm tra đọc/ghi và tính riêng tư của bucket.')
            return
        from operations.uploads import private_client
        client, bucket = private_client()
        key = '_checks/' + uuid.uuid4().hex + '.txt'
        try:
            client.put_object(Bucket=bucket, Key=key, Body=b'private-storage-check', ContentType='text/plain')
            body = client.get_object(Bucket=bucket, Key=key)['Body']
            try:
                if body.read() != b'private-storage-check':
                    raise CommandError('Kiểm tra đọc/ghi kho riêng chưa đạt.')
            finally:
                body.close()
            endpoint = settings.STORAGES['private']['OPTIONS']['endpoint_url']
            parts = urlsplit(endpoint)
            # The S3-specific hostname is not the public Storage REST endpoint.
            host = parts.netloc.replace('.storage.supabase.co', '.supabase.co')
            public_url = f'{parts.scheme}://{host}/storage/v1/object/public/{quote(bucket)}/{key}'
            try:
                with urlopen(Request(public_url, method='GET'), timeout=15):
                    raise CommandError('Bucket đang cho đọc công khai. Tắt Public bucket trước khi chuyển giấy tờ.')
            except HTTPError as error:
                if error.code not in (400, 401, 403, 404):
                    raise CommandError('Chưa xác minh được tính riêng tư của bucket; kiểm tra lại kết nối.')
            signed = client.generate_presigned_url('put_object', Params={
                'Bucket': bucket, 'Key': key, 'ContentType': 'text/plain',
                'ContentLength': len(b'private-storage-check'),
            }, ExpiresIn=60)
            with urlopen(Request(signed, data=b'private-storage-check', method='PUT',
                                 headers={'Content-Type': 'text/plain'}), timeout=15):
                pass
            preflight = Request(signed, method='OPTIONS', headers={
                'Origin': settings.PUBLIC_SITE_URL, 'Access-Control-Request-Method': 'PUT',
                'Access-Control-Request-Headers': 'content-type',
            })
            with urlopen(preflight, timeout=15) as response:
                if (response.headers.get('Access-Control-Allow-Origin') not in ('*', settings.PUBLIC_SITE_URL)
                        or not ({'PUT', '*'} & set(response.headers.get('Access-Control-Allow-Methods', '').replace(' ', '').split(',')))):
                    raise CommandError('Supabase chưa cho phép trình duyệt tải tệp từ tên miền website.')
        finally:
            client.delete_object(Bucket=bucket, Key=key)
        self.stdout.write('Supabase Storage: đọc/ghi, URL tải có chữ ký và CORS đạt; không cho truy cập công khai.')
        image = io.BytesIO()
        Image.new('RGB', (4, 4), '#ffffff').save(image, format='PNG')
        name = 'rooms/_checks/' + uuid.uuid4().hex + '.png'
        storage = storages['default']
        try:
            storage._save(name, ContentFile(image.getvalue(), name='check.png'))
            if not storage.exists(name):
                raise CommandError('Chưa xác minh được ảnh trên Cloudinary.')
        finally:
            storage.delete(name)
        self.stdout.write('Cloudinary: tải và đọc được ảnh. Đã xóa các tệp kiểm tra.')
