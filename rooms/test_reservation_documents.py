from datetime import timedelta

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.models import BankAccount
from billing.sepay import receive_event
from .models import Floor, ReservationEntry, Room
from . import reservations as service


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', SEPAY_MODE='disabled',
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReservationDocumentTests(TestCase):
    def setUp(self):
        Floor.objects.get_or_create(number=5)
        self.owner = User.objects.create_user('document-owner', role='owner', first_name='Chủ trọ')
        self.tenant = User.objects.create_user('document-tenant', role='tenant')
        self.room = Room.objects.create(room_number='501', floor_id=5, price=2700000)
        BankAccount.objects.create(bank_name='MB', account_number='123456789', account_holder='CHU TRO')
        self.booking = service.create_reservation(self.room, guest_name='Khách đặt phòng',
            phone='0900000001', email='guest@example.com', accepted=True)
        with override_settings(SEPAY_MODE='live'):
            self.bank = receive_event({'id':987654321, 'transferAmount':300000,
                'transactionDate':timezone.now().isoformat(), 'transferType':'in', 'accountNumber':'123456789',
                'referenceCode':'BANK-REF-001', 'content':self.booking.code, 'gateway':'MBBank',
                'accumulated':0, 'code':self.booking.code, 'description':'Nội dung <script>alert(1)</script>',
                'senderName':'NGUYEN VAN A', 'extraDetail':{'branch':'Đà Nẵng'}})
        self.booking.refresh_from_db()
        self.entry = self.booking.entries.get(kind='receive')
        self.client.force_login(self.owner)

    def urls(self, entry=None):
        entry = entry or self.entry
        return [reverse('reservation_print', args=[self.booking.pk]),
                reverse('reservation_entry_detail', args=[self.booking.pk, entry.pk]),
                reverse('reservation_entry_print', args=[self.booking.pk, entry.pk])]

    def test_booking_and_modal_have_print_and_transaction_actions(self):
        for params in ({}, {'modal':'1'}):
            response = self.client.get(reverse('reservation_detail', args=[self.booking.pk]), params)
            for url in self.urls():
                self.assertContains(response, url)
            self.assertNotContains(response, 'In đặt phòng')

    def test_booking_print_contains_customer_deadlines_ledger_and_accepted_policy(self):
        response = self.client.get(self.urls()[0])
        self.assertEqual(response.status_code, 200)
        for value in (self.booking.code, self.booking.guest_name, self.booking.phone, self.booking.email,
                      'P.501', '2.700.000', '300.000', 'Hạn nhận phòng', 'Chính sách đã đồng ý',
                      f'CDP{self.entry.pk:06d}', 'BANK-REF-001', 'In / Lưu PDF'):
            self.assertContains(response, value)
        self.assertNotContains(response, 'app-sidebar')

    def test_bank_transaction_details_and_print_keep_exact_ids_and_escape_notes(self):
        for url in self.urls()[1:]:
            response = self.client.get(url)
            for value in ('987654321', 'BANK-REF-001', '123456789', 'NGUYEN VAN A', 'CHU TRO',
                          'Tiền vào', 'MBBank', '300.000', 'Hệ thống · SePay', '0 đ', 'Đà Nẵng',
                          'Thời gian hệ thống tiếp nhận', 'Trạng thái ghi nhận'):
                self.assertContains(response, value)
            self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')
            self.assertNotContains(response, '<script>alert(1)</script>')
            self.assertIn('no-store', response.headers['Cache-Control'])
            self.assertEqual(response.headers['X-Robots-Tag'], 'noindex, nofollow')

    def test_refund_and_internal_entries_have_their_own_documents(self):
        self.booking.refund_bank = 'MB'
        self.booking.refund_account = '0000098765'
        self.booking.refund_holder = 'NGUYEN VAN A'
        self.booking.save(update_fields=['refund_bank', 'refund_account', 'refund_holder'])
        titles = {'refund':'PHIẾU HOÀN CỌC ĐẶT PHÒNG', 'apply':'PHIẾU CHUYỂN CỌC VÀO HỢP ĐỒNG',
                  'forfeit':'PHIẾU GHI NHẬN MẤT CỌC', 'restore':'PHIẾU ĐIỀU CHỈNH MẤT CỌC'}
        for kind, title in titles.items():
            entry = ReservationEntry.objects.create(reservation=self.booking, kind=kind, amount=50000,
                created_by=self.owner, reference=f'REF-{kind}', note='Nội dung đối chiếu')
            response = self.client.get(self.urls(entry)[2])
            self.assertContains(response, title)
            self.assertContains(response, f'CDP{entry.pk:06d}')
            self.assertContains(response, 'Chủ trọ')
            self.assertContains(response, f'REF-{kind}')
            self.assertNotContains(response, 'Mã giao dịch SePay')
            if kind == 'refund':
                self.assertContains(response, '0000098765')
            elif kind in ('apply', 'forfeit'):
                self.assertContains(response, 'Không phát sinh khoản thu mới.')
            else:
                self.assertContains(response, 'Chưa ghi nhận chuyển tiền hoàn.')

    def test_documents_are_owner_only_get_only_and_entry_belongs_to_booking(self):
        for url in self.urls():
            self.assertEqual(self.client.post(url).status_code, 405)
        for name in ('reservation_entry_detail', 'reservation_entry_print'):
            self.assertEqual(self.client.get(reverse(name, args=[self.booking.pk+1, self.entry.pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse(name, args=[self.booking.pk, self.entry.pk+1])).status_code, 404)
        self.client.logout()
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.tenant)
        for url in self.urls():
            self.assertRedirects(self.client.get(url), reverse('home'), fetch_redirect_response=False)

    def test_printing_and_viewing_do_not_change_an_expired_hold_or_deposit(self):
        self.booking.hold_until = timezone.now() - timedelta(minutes=1)
        self.booking.save(update_fields=['hold_until'])
        before = list(self.booking.entries.values_list('pk', 'kind', 'amount'))
        balance = service.balance(self.booking)
        with CaptureQueriesContext(connection) as queries:
            for url in self.urls():
                self.assertEqual(self.client.get(url).status_code, 200)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, 'held')
        self.assertEqual(service.balance(self.booking), balance)
        self.assertEqual(list(self.booking.entries.values_list('pk', 'kind', 'amount')), before)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE')) for q in queries))
