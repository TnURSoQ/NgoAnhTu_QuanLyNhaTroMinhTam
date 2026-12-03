import sqlite3
from contextlib import closing
from pathlib import Path

from django.conf import settings
from django.core.management import BaseCommand, CommandError, call_command
from django.db import connections


class Command(BaseCommand):
    help = 'Tạo bản sao SQLite để thử SePay, không sửa dữ liệu gốc.'

    def handle(self, *args, **options):
        if settings.SEPAY_MODE != 'sandbox':
            raise CommandError('Đặt SEPAY_MODE=sandbox trong .env trước.')
        target = Path(settings.DATABASES['default']['NAME']).resolve()
        expected = (settings.BASE_DIR / '.backups' / 'sepay-sandbox.sqlite3').resolve()
        source = (settings.BASE_DIR / 'db.sqlite3').resolve()
        if target != expected or target == source:
            raise CommandError('Đường dẫn cơ sở dữ liệu thử nghiệm không hợp lệ.')
        if target.exists() and target.stat().st_size > 0:
            self.stdout.write('Bản thử đã có, giữ nguyên dữ liệu và cập nhật cấu trúc.')
        else:
            if not source.is_file():
                raise CommandError('Không tìm thấy db.sqlite3 để tạo bản thử.')
            target.parent.mkdir(parents=True, exist_ok=True)
            connections.close_all()
            staging = target.with_suffix('.initializing.sqlite3')
            with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as original:
                with closing(sqlite3.connect(staging)) as sandbox, sandbox:
                    original.backup(sandbox)
                    # Never display the copied live receiver as a sandbox payment QR.
                    sandbox.execute('DELETE FROM billing_bankaccount')
                    sandbox.execute('DELETE FROM django_session')
            staging.replace(target)
        call_command('migrate', interactive=False, verbosity=options['verbosity'])
        self.stdout.write(self.style.SUCCESS(
            'Đã sẵn sàng bản thử. Đăng nhập chủ trọ → Cấu hình → nhập tài khoản MB TEST từ SePay.'))
