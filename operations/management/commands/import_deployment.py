import hashlib
import json
from pathlib import Path

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from .export_deployment import APP_LABELS


class Command(BaseCommand):
    help = 'Nhập bản sao vào PostgreSQL mới, giữ nguyên mã bản ghi và các khoản tiền.'

    def add_arguments(self, parser):
        parser.add_argument('folder', type=Path)
        parser.add_argument('--confirm-empty-target', action='store_true')

    def handle(self, *args, **options):
        if connection.vendor != 'postgresql' or not options['confirm_empty_target']:
            raise CommandError('Chỉ nhập vào PostgreSQL mới; cần --confirm-empty-target.')
        folder = options['folder'].resolve()
        try:
            manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
            fixture = folder / 'data.json'
            if hashlib.sha256(fixture.read_bytes()).hexdigest() != manifest['data_sha256']:
                raise ValueError
        except (OSError, ValueError, KeyError):
            raise CommandError('Gói dữ liệu thiếu hoặc không khớp mã kiểm tra.')
        from rooms.models import AppointmentCalendar, AppointmentEmail, Floor, PropertyInfo, ReservationEvent
        models = [model for label in APP_LABELS for model in apps.get_app_config(label).get_models()]
        with transaction.atomic():
            populated = any(model.objects.exists() for model in models if model not in (AppointmentCalendar, Floor, PropertyInfo))
            populated |= Floor.objects.exclude(number=1).exists()
            populated |= AppointmentCalendar.objects.exclude(pk=1, revision=0).exists()
            populated |= PropertyInfo.objects.exclude(
                pk=1, shared_amenities='', access_type='', fire_safety_ready__isnull=True,
                pets_allowed__isnull=True, contact_phone='', contact_zalo_phone='', contact_messenger='',
            ).exists()
            if populated:
                raise CommandError('Cơ sở dữ liệu đích đã có dữ liệu. Không nhập đè hoặc xóa dữ liệu hiện có.')
            # The floor migration seeds floor 1; the package supplies its own floors.
            Floor.objects.filter(number=1).delete()
            call_command('loaddata', str(fixture), verbosity=0)
            for label, expected in manifest['counts'].items():
                if apps.get_model(label).objects.count() != expected:
                    raise CommandError('Số lượng dữ liệu sau khi nhập không khớp; đã hủy lần nhập này.')
            # Historical messages stay in the audit trail without being sent en masse after deployment.
            AppointmentEmail.objects.exclude(status__in=['sent', 'superseded']).update(status='superseded', next_attempt_at=None)
            ReservationEvent.objects.filter(email_sent_at__isnull=True).update(email_error_code='superseded')
        self.stdout.write('Đã nhập và đối chiếu dữ liệu. Thư lịch sử chưa gửi được giữ lại, không tự gửi hàng loạt.')
