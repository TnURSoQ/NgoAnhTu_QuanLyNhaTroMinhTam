from datetime import datetime, timedelta
from unittest.mock import patch
from io import StringIO

from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.models import BankAccount
from billing.sepay import receive_event
from .models import Room, RoomReservation, ViewingAppointment
from .appointment_calendar import calendar_context
from .appointment_schedule import validate_start
from .reservation_forms import ReservationForm
from . import reservations as service
from .services import is_free


@override_settings(SEPAY_MODE='live', SEPAY_WEBHOOK_SECRET='arrival-test-key',
    PUBLIC_SITE_URL='https://nhatro.example', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='owner@example.com', PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReservationArrivalTests(TestCase):
    def setUp(self):
        self.now = timezone.make_aware(datetime(2026,12,3,8))
        self.clock = patch('django.utils.timezone.now', return_value=self.now)
        self.time_mock = self.clock.start()
        self.addCleanup(self.clock.stop)
        self.owner = User.objects.create_user('arrival-owner', role='owner')
        self.tenant = User.objects.create_user('arrival-tenant', role='tenant')
        self.room = Room.objects.create(room_number='103', price=2700000)
        BankAccount.objects.create(bank_name='MB', account_number='123456789', account_holder='CHU TRO')
        self.index = 0

    def booking(self, days=2, **changes):
        self.index += 1
        data = dict(guest_name=f'Khách {self.index}', phone=f'090000{self.index:04}', email='guest@gmail.com',
                    accepted=True, planned_arrival_at=self.now+timedelta(days=days))
        data.update(changes)
        return service.create_reservation(self.room, **data)

    def pay(self, booking, amount=300000, **changes):
        self.index += 1
        data = dict(id=self.index+1000, transferAmount=amount, transactionDate=timezone.now().isoformat(),
                    transferType='in', accountNumber='123456789', referenceCode=f'BANK-{self.index}',
                    content=booking.code, gateway='MBBank')
        data.update(changes)
        result = receive_event(data)
        booking.refresh_from_db()
        return result

    def owner_url(self, booking):
        return reverse('reservation_detail', args=[booking.pk])

    def test_public_form_requires_future_arrival_with_a_seven_day_limit(self):
        data = dict(guest_name='Khách mới', phone='0900000123', email='guest@gmail.com', accepted='on')
        for when in (None, self.now-timedelta(minutes=1), self.now+timedelta(days=7,minutes=1)):
            values = dict(data)
            if when:
                values['planned_arrival_at'] = when.strftime('%Y-%m-%dT%H:%M')
            self.assertFalse(ReservationForm(values).is_valid())
        for days in (1, 3, 7):
            values = {**data, 'planned_arrival_at':(self.now+timedelta(days=days)).strftime('%Y-%m-%dT%H:%M')}
            self.assertTrue(ReservationForm(values).is_valid())
        response = self.client.get(reverse('public_room_detail', args=[self.room.pk]))
        for term in ('Dự kiến nhận phòng', '24 giờ', '30 phút', 'Đổi ngày nhận phòng',
                     '7 ngày', 'Trong lúc chờ duyệt', 'data-reservation-submit disabled'):
            self.assertContains(response, term)
        self.assertNotContains(response, 'Giữ phòng 72 giờ')

    def test_three_day_request_opens_payment_but_only_verified_money_holds_to_chosen_time(self):
        booking = self.booking(3)
        self.assertEqual(booking.status, 'pending')
        self.assertEqual(booking.payment_deadline, self.now+timedelta(minutes=30))
        self.assertTrue(is_free(self.room))
        self.pay(booking, 150000)
        self.assertEqual(booking.status, 'pending')
        self.assertIsNone(booking.hold_until)
        self.time_mock.return_value = self.now+timedelta(minutes=5)
        self.pay(booking, 150000)
        self.assertEqual(booking.status, 'held')
        self.assertEqual(booking.hold_until, self.now+timedelta(days=3))
        self.assertEqual(booking.paid_at, self.now+timedelta(minutes=5))

    def test_long_request_waits_for_owner_before_qr_or_payment_deadline(self):
        booking = self.booking(7)
        self.assertEqual(booking.status, 'awaiting')
        self.assertIsNone(booking.payment_deadline)
        self.assertEqual(booking.approval_deadline, self.now+timedelta(hours=24))
        self.assertTrue(is_free(self.room))
        response = self.client.get(reverse('reservation_status', args=[booking.token]))
        self.assertFalse(response.context['payment_ready'])
        self.assertContains(response, 'Chưa chuyển tiền')
        self.assertContains(response, 'Sau khi được duyệt')
        self.assertEqual(self.client.get(reverse('reservation_qr', args=[booking.token])).status_code, 404)
        with self.assertRaises(ValidationError):
            service.approve_arrival(booking.pk, self.tenant)

    def test_approval_sends_payment_instructions_to_guest_once_and_opens_thirty_minutes(self):
        booking = self.booking(6)
        self.time_mock.return_value = self.now+timedelta(hours=1)
        with self.captureOnCommitCallbacks(execute=True):
            service.approve_arrival(booking.pk, self.owner)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'pending')
        self.assertEqual(booking.approved_by, self.owner)
        self.assertEqual(booking.payment_deadline, timezone.now()+timedelta(minutes=30))
        self.assertTrue(is_free(self.room))
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        for text in ('Hướng dẫn chuyển cọc', booking.code, '123456789', 'CHU TRO', 'QR', 'Hạn thanh toán',
                     'https://nhatro.example'+reverse('reservation_status', args=[booking.token])):
            self.assertIn(text, email.body)
        self.assertEqual(service.send_reservation_emails(), 0)
        with self.assertRaises(ValidationError):
            service.approve_arrival(booking.pk, self.owner)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(SEPAY_MODE='disabled', PUBLIC_SITE_URL='http://127.0.0.1:8000')
    def test_local_approval_email_has_guidance_without_inviting_an_unavailable_real_transfer(self):
        booking = self.booking(5)
        with self.captureOnCommitCallbacks(execute=True):
            service.approve_arrival(booking.pk, self.owner)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Hướng dẫn chuyển cọc', mail.outbox[0].body)
        self.assertIn('chưa mở', mail.outbox[0].body)
        self.assertNotIn('123456789', mail.outbox[0].body)
        self.assertNotIn('127.0.0.1', mail.outbox[0].body)

    def test_approval_mail_failure_is_retryable_without_reversing_the_decision(self):
        booking = self.booking(4)
        with patch('django.core.mail.send_mail', side_effect=OSError('connection')), self.captureOnCommitCallbacks(execute=True):
            service.approve_arrival(booking.pk, self.owner)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'pending')
        with patch('django.core.mail.send_mail', return_value=1) as send:
            self.assertEqual(service.send_reservation_emails(), 1)
            self.assertEqual(service.send_reservation_emails(), 0)
        self.assertEqual(send.call_count, 1)

    def test_late_approval_email_does_not_send_expired_transfer_instructions(self):
        booking = self.booking(5)
        service.approve_arrival(booking.pk, self.owner)
        self.time_mock.return_value = self.now+timedelta(hours=1)
        self.assertEqual(service.send_reservation_emails(), 0)

    def test_twenty_four_hour_timeout_closes_request_and_notifies_without_holding(self):
        booking = self.booking(5)
        self.time_mock.return_value = self.now+timedelta(hours=24)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(service.expire_reservations(), 1)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'expired')
        self.assertEqual(booking.close_reason, 'approval_timeout')
        self.assertTrue(is_free(self.room))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Hết hạn duyệt', mail.outbox[0].subject)
        self.assertEqual(service.expire_reservations(), 0)
        with self.assertRaises(ValidationError):
            service.approve_arrival(booking.pk, self.owner)

    def test_unapproved_or_preapproval_bank_money_is_refundable_and_never_holds(self):
        booking = self.booking(5)
        self.pay(booking)
        self.assertEqual(booking.status, 'cancelled')
        self.assertEqual(booking.settlement, 'refund_due')
        self.assertTrue(is_free(self.room))
        second = self.booking(5)
        self.time_mock.return_value = self.now+timedelta(hours=1)
        service.approve_arrival(second.pk, self.owner)
        self.pay(second, transactionDate=self.now.isoformat())
        self.assertEqual(second.status, 'cancelled')
        self.assertEqual(second.settlement, 'refund_due')

    def test_room_taken_during_review_cannot_be_approved_and_late_payer_cannot_double_hold(self):
        long = self.booking(5)
        short = self.booking(2)
        self.pay(short)
        with self.assertRaises(ValidationError):
            service.approve_arrival(long.pk, self.owner)
        self.pay(long)
        self.assertEqual(long.settlement, 'refund_due')
        self.assertEqual(RoomReservation.objects.filter(status='held').count(), 1)

    def test_guest_cannot_submit_another_or_overlong_change_and_pending_change_keeps_old_deadline(self):
        booking = self.booking(2)
        self.pay(booking)
        old = booking.hold_until
        for date in (self.now-timedelta(minutes=1), self.now+timedelta(days=8), old):
            with self.assertRaises(ValidationError):
                service.request_arrival_change(booking.pk, change_arrival_at=date, reason='Bận việc')
        service.request_arrival_change(booking.pk, change_arrival_at=self.now+timedelta(days=7), reason='Đổi chuyến xe')
        booking.refresh_from_db()
        self.assertEqual(booking.hold_until, old)
        self.assertEqual(booking.change_status, 'requested')
        with self.assertRaises(ValidationError):
            service.request_arrival_change(booking.pk, change_arrival_at=self.now+timedelta(days=6), reason='Đổi tiếp')
        service.decide_arrival_change(booking.pk, self.owner, approve=True)
        booking.refresh_from_db()
        self.assertEqual(booking.hold_until, self.now+timedelta(days=7))
        self.assertEqual(booking.planned_arrival_at, booking.hold_until)
        self.assertEqual(service.balance(booking), 300000)
        self.assertEqual(booking.entries.count(), 1)

    def test_rejection_requires_reason_and_request_does_not_prevent_original_expiry(self):
        booking = self.booking(2)
        self.pay(booking)
        service.request_arrival_change(booking.pk, change_arrival_at=self.now+timedelta(days=6), reason='Bận việc')
        with self.assertRaises(ValidationError):
            service.decide_arrival_change(booking.pk, self.owner, approve=False)
        service.decide_arrival_change(booking.pk, self.owner, approve=False, note='Phòng có lịch bàn giao')
        booking.refresh_from_db()
        self.assertEqual(booking.hold_until, self.now+timedelta(days=2))
        self.time_mock.return_value = booking.hold_until
        service.expire_reservations()
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'expired')
        self.assertEqual(booking.settlement, 'review')
        self.assertFalse(booking.entries.filter(kind='forfeit').exists())

    def test_a_change_waiting_at_the_old_deadline_is_closed_and_cannot_be_approved(self):
        booking = self.booking(1)
        self.pay(booking)
        service.request_arrival_change(booking.pk, change_arrival_at=self.now+timedelta(days=5), reason='Bận việc')
        self.time_mock.return_value = booking.hold_until
        service.expire_reservations()
        booking.refresh_from_db()
        self.assertEqual(booking.change_status, 'closed')
        with self.assertRaises(ValidationError):
            service.decide_arrival_change(booking.pk, self.owner, approve=True)

    def test_calendar_shows_tentative_arrival_without_a_viewing_slot_and_moves_only_after_approval(self):
        booking = self.booking(4)
        context = calendar_context({'calendar_date':'2026-12-07'})
        arrival = context['calendar_items'][0]
        self.assertTrue(arrival.is_arrival)
        self.assertEqual(arrival.calendar_label, 'Chờ duyệt thời hạn')
        self.assertEqual(arrival.detail_url, self.owner_url(booking))
        self.assertEqual(ViewingAppointment.objects.count(), 0)
        service.approve_arrival(booking.pk, self.owner)
        self.pay(booking)
        service.request_arrival_change(booking.pk, change_arrival_at=self.now+timedelta(days=7), reason='Bận việc')
        self.assertEqual(len(calendar_context({'calendar_date':'2026-12-07'})['calendar_items']), 1)
        service.decide_arrival_change(booking.pk, self.owner, approve=True)
        self.assertFalse(calendar_context({'calendar_date':'2026-12-07'})['calendar_items'])
        self.assertEqual(len(calendar_context({'calendar_date':'2026-12-10'})['calendar_items']), 1)
        self.client.force_login(self.owner)
        response = self.client.get(reverse('appointment_list'), {'calendar_date':'2026-12-10', 'status':'arrival'})
        self.assertContains(response, 'Nhận phòng')
        self.assertContains(response, self.owner_url(booking))
        printed = self.client.get(reverse('appointments_print'), {'date':'2026-12-10'})
        self.assertContains(printed, booking.code)

    def test_owner_approve_and_guest_change_routes_validate_permissions_and_confirmation(self):
        booking = self.booking(5)
        self.assertEqual(self.client.post(self.owner_url(booking), {'action':'approve'}).status_code, 302)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(self.owner_url(booking), {'modal':'1'}), 'value="approve"')
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.owner_url(booking), {'action':'approve'})
        self.pay(booking)
        self.client.logout()
        url = reverse('reservation_arrival_change', args=[booking.token])
        data = {'change_arrival_at':'2026-12-09T08:00', 'reason':'Bận việc'}
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, data).status_code, 200)
        booking.refresh_from_db()
        self.assertIsNone(booking.change_requested_at)
        self.assertEqual(self.client.post(url, {**data,'confirm':'on'}).status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.change_status, 'requested')
