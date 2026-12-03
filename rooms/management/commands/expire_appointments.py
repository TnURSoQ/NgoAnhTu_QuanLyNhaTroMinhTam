from django.core.management.base import BaseCommand, CommandError

from rooms.appointment_services import expire_pending_appointments


class Command(BaseCommand):
    help = 'Đóng yêu cầu xem phòng hết buổi nhưng chưa xác nhận; không tự kết luận khách không đến.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=200)

    def handle(self, *args, **options):
        if not 1 <= options['limit'] <= 1000:
            raise CommandError('--limit phải nằm trong khoảng 1..1000.')
        count = expire_pending_appointments(limit=options['limit'])
        self.stdout.write(f'Đã đóng {count} yêu cầu hết hạn xác nhận.')
