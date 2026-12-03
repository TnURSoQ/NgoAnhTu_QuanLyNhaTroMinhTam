from django.core.management.base import BaseCommand
from rooms.reservations import expire_reservations, send_reservation_emails


class Command(BaseCommand):
    help='Đóng đặt phòng quá hạn và gửi thông báo đã xếp hàng. Chạy mỗi phút trên máy chủ.'

    def add_arguments(self,parser):
        parser.add_argument('--no-email',action='store_true')

    def handle(self,*args,**options):
        expired=expire_reservations()
        sent=0 if options['no_email'] else send_reservation_emails()
        self.stdout.write(f'Đã đóng {expired} yêu cầu quá hạn; gửi {sent} thông báo đặt phòng.')
