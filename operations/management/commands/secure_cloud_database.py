from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


class Command(BaseCommand):
    help = 'Chặn truy cập bảng Django qua Supabase Data API; không thay đổi dữ liệu nghiệp vụ.'

    def handle(self, *args, **options):
        if connection.vendor != 'postgresql':
            raise CommandError('Chỉ áp dụng cho PostgreSQL của bản triển khai.')
        tables = {model._meta.db_table for model in apps.get_models(include_auto_created=True)
                  if model._meta.managed}
        tables.add('django_migrations')
        with transaction.atomic(), connection.cursor() as cursor:
            existing = set(connection.introspection.table_names(cursor))
            cursor.execute("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
            roles = [row[0] for row in cursor.fetchall()]
            for table in sorted(tables & existing):
                quoted = connection.ops.quote_name(table)
                cursor.execute(f'ALTER TABLE {quoted} ENABLE ROW LEVEL SECURITY')
                for role in roles:
                    cursor.execute(f'REVOKE ALL PRIVILEGES ON TABLE {quoted} FROM {connection.ops.quote_name(role)}')
        self.stdout.write('Đã bảo vệ các bảng Django. Giữ Data API ở trạng thái tắt trong Supabase.')
