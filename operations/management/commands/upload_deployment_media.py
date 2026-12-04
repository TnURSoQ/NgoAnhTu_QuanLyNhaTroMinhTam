import hashlib
import json
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.files.storage import storages
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Chuyển tệp từ gói xuất lên Cloudinary/kho riêng Supabase; không sửa hoặc xóa tệp gốc.'

    def add_arguments(self, parser):
        parser.add_argument('folder', type=Path)
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        if not settings.CLOUD_DEPLOYMENT:
            raise CommandError('Dùng cấu hình triển khai để chọn đúng nơi lưu tệp.')
        folder = options['folder'].resolve()
        manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        files = []
        for entry in manifest['files']:
            if entry['kind'] not in ('public', 'private'):
                raise CommandError('Loại tệp trong gói không hợp lệ.')
            root = (folder / 'files' / entry['kind']).resolve()
            source = (root / entry['name']).resolve()
            if not source.is_relative_to(root) or not source.is_file():
                raise CommandError('Thiếu tệp trong gói chuyển dữ liệu.')
            content = source.read_bytes()
            if len(content) != entry['size'] or hashlib.sha256(content).hexdigest() != entry['sha256']:
                raise CommandError('Tệp trong gói không khớp mã kiểm tra. Chưa tải tệp lên dịch vụ.')
            files.append((entry, source))
        if not options['apply']:
            self.stdout.write(f'Đã kiểm tra {len(files)} tệp. Thêm --apply để bắt đầu tải lên dịch vụ.')
            return
        uploaded = skipped = 0
        for entry, source in files:
            storage = storages['default' if entry['kind'] == 'public' else 'private']
            if storage.exists(entry['name']):
                skipped += 1
                continue
            # Exact names preserve existing FileField references; no DB remapping needed.
            with source.open('rb') as stream:
                stored = storage._save(entry['name'], File(stream, name=source.name))
            if stored != entry['name'] or not storage.exists(stored):
                raise CommandError('Tên tệp trên dịch vụ không khớp. Dừng để kiểm tra trước khi tiếp tục.')
            uploaded += 1
        self.stdout.write(f'Đã tải {uploaded} tệp; {skipped} tệp đã tồn tại. Tệp trên máy được giữ nguyên.')
