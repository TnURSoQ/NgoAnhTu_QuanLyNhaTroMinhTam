import hashlib
import json
from pathlib import Path
import sqlite3

from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone


APP_LABELS = ('accounts', 'rooms', 'billing', 'reports', 'support')


class Command(BaseCommand):
    help = 'Xuất bản sao dữ liệu và danh mục tệp vào .backups để chuyển lên server; không sửa dữ liệu gốc.'

    def handle(self, *args, **options):
        if settings.CLOUD_DEPLOYMENT or connection.vendor != 'sqlite':
            raise CommandError('Chạy bằng cấu hình SQLite cục bộ và dừng website trước khi xuất.')
        folder = settings.BASE_DIR / '.backups' / ('deployment-' + timezone.now().strftime('%Y%m%d-%H%M%S-%f'))
        folder.mkdir(parents=True, exist_ok=False)
        # Export from a consistent backup, so concurrent local reads cannot change the package halfway through.
        backup = folder / 'source.sqlite3'
        with sqlite3.connect(backup) as destination:
            connection.ensure_connection()
            connection.connection.backup(destination)
        alias = 'deployment_export'
        from copy import deepcopy
        from django.db import connections
        connections.databases[alias] = deepcopy(connections.databases['default'])
        connections.databases[alias]['NAME'] = backup
        try:
            fixture = folder / 'data.json'
            call_command('dumpdata', *APP_LABELS, 'auth.Group', database=alias,
                         natural_foreign=True, natural_primary=False, indent=2, output=str(fixture), verbosity=0)
            manifest = {'version': 1, 'data_sha256': hashlib.sha256(fixture.read_bytes()).hexdigest(),
                        'counts': {}, 'files': []}
            for label in APP_LABELS:
                for model in apps.get_app_config(label).get_models():
                    manifest['counts'][model._meta.label_lower] = model.objects.using(alias).count()
            from accounts.models import IdentityDocument
            from rooms.models import ContractDocument, RoomPhoto
            seen = set()
            for model, fields, kind, base in (
                (RoomPhoto, ('image',), 'public', settings.MEDIA_ROOT),
                (IdentityDocument, ('front', 'back'), 'private', settings.PRIVATE_MEDIA_ROOT),
                (ContractDocument, ('file',), 'private', settings.PRIVATE_MEDIA_ROOT),
            ):
                for item in model.objects.using(alias).iterator():
                    for field in fields:
                        name = getattr(item, field).name
                        if not name or (kind, name) in seen:
                            continue
                        seen.add((kind, name))
                        base = Path(base).resolve()
                        path = (base / name).resolve()
                        if not path.is_relative_to(base) or not path.is_file():
                            raise CommandError('Có tệp bị thiếu hoặc đường dẫn không hợp lệ. Chưa tạo được gói chuyển dữ liệu hoàn chỉnh.')
                        relative = Path(kind) / name
                        copied = folder / 'files' / relative
                        copied.parent.mkdir(parents=True, exist_ok=True)
                        import shutil
                        shutil.copyfile(path, copied)
                        content = copied.read_bytes()
                        manifest['files'].append({'kind': kind, 'name': name, 'size': len(content),
                                                  'sha256': hashlib.sha256(content).hexdigest()})
            (folder / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        finally:
            connections[alias].close()
        self.stdout.write(f'Đã xuất gói riêng tư: {folder}. Không đưa thư mục này lên GitHub.')
