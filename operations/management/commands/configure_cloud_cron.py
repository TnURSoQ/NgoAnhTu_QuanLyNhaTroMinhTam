from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


SCHEDULES = {
    'deadlines': '* * * * *',
    'emails': '* * * * *',
    'monthly': '5 17 * * *',  # 00:05 Asia/Ho_Chi_Minh, daily, fills only missing drafts.
    'uploads': '23 * * * *',
}


class Command(BaseCommand):
    help = 'Cài tác vụ Supabase Cron; lưu khóa trong Vault, không đưa khóa vào câu lệnh cron.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--disable', action='store_true')

    def handle(self, *args, **options):
        if not settings.CLOUD_DEPLOYMENT or connection.vendor != 'postgresql':
            raise CommandError('Chỉ chạy với cấu hình Supabase PostgreSQL của website.')
        if not options['apply']:
            self.stdout.write('Tác vụ: hạn đặt phòng/lịch hẹn và email mỗi phút; hóa đơn nháp mỗi ngày; dọn tệp mỗi giờ.')
            self.stdout.write('Thêm --apply để cài; --disable --apply để ngừng các tác vụ của website.')
            return
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('CREATE EXTENSION IF NOT EXISTS pg_cron')
            cursor.execute('CREATE EXTENSION IF NOT EXISTS pg_net WITH SCHEMA extensions')
            cursor.execute("SELECT jobid FROM cron.job WHERE jobname LIKE 'minhtam-%'")
            for (job_id,) in cursor.fetchall():
                cursor.execute('SELECT cron.unschedule(%s)', [job_id])
            if not options['disable']:
                for name, value in (('minhtam_cron_secret', settings.CRON_SECRET),
                                    ('minhtam_site_url', settings.PUBLIC_SITE_URL)):
                    cursor.execute('SELECT id FROM vault.secrets WHERE name = %s', [name])
                    existing = cursor.fetchone()
                    if existing:
                        cursor.execute('SELECT vault.update_secret(%s, %s, %s)', [existing[0], value, name])
                    else:
                        cursor.execute('SELECT vault.create_secret(%s, %s)', [value, name])
                for name, schedule in SCHEDULES.items():
                    # Only fixed names enter SQL text. All credentials remain in Vault.
                    command = f"""SELECT net.http_post(
                        url := (SELECT decrypted_secret FROM vault.decrypted_secrets WHERE name = 'minhtam_site_url')
                               || '/he-thong/tac-vu/{name}/',
                        headers := jsonb_build_object('Content-Type', 'application/json', 'Authorization',
                            'Bearer ' || (SELECT decrypted_secret FROM vault.decrypted_secrets WHERE name = 'minhtam_cron_secret')),
                        body := '{{}}'::jsonb, timeout_milliseconds := 290000
                    );"""
                    cursor.execute('SELECT cron.schedule(%s, %s, %s)', ['minhtam-' + name, schedule, command])
        self.stdout.write('Đã ngừng các tác vụ.' if options['disable'] else 'Đã cài bốn tác vụ; kiểm tra kết quả HTTP trong Supabase sau khi website hoạt động.')
