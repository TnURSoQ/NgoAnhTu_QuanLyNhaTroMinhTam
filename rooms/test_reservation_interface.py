from datetime import datetime, timedelta, timezone as datetime_timezone
from unittest.mock import patch

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.models import BankAccount
from billing.sepay import receive_event
from .models import Room, RoomReservation as Booking
from . import reservations as service
from .reservation_policies import policy_sections
from .services import is_free


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    PUBLIC_SITE_URL='http://127.0.0.1:8000', SEPAY_MODE='disabled', DEFAULT_FROM_EMAIL='nhatro@example.com',
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReservationInterfaceTests(TestCase):
    def setUp(self):
        self.owner=User.objects.create_user('owner-interface',role='owner')
        self.room=Room.objects.create(room_number='501',price=2700000,max_occupants=3)
        BankAccount.objects.create(bank_name='MB',account_number='123456789',account_holder='CHU TRO')
        self.index=0

    def booking(self,room=None,**overrides):
        self.index+=1
        data=dict(guest_name=f'Khách {self.index}',phone=f'090000{self.index:04}',email='khach@gmail.com',accepted=True)
        data.update(overrides)
        return service.create_reservation(room or self.room,**data)

    def funded(self):
        booking=self.booking()
        with override_settings(SEPAY_MODE='live'):
            receive_event({'id':1000+self.index,'transferAmount':300000,'transactionDate':timezone.now().isoformat(),
                'transferType':'in','accountNumber':'123456789','referenceCode':f'BANK-{self.index}',
                'content':booking.code,'gateway':'MBBank'})
        booking.refresh_from_db()
        return booking

    def owner_url(self,booking):
        return reverse('reservation_detail',args=[booking.pk])

    def test_guest_form_wording_and_disabled_continue_until_agreement(self):
        response=self.client.get(reverse('public_room_detail',args=[self.room.pk]))
        self.assertContains(response,'Lưu ý trước khi đặt cọc')
        self.assertContains(response,'data-reservation-submit disabled>Tiếp tục</button>')
        self.assertNotContains(response,'Tiếp tục đến chuyển khoản')
        self.assertNotContains(response,'không tự chuyển thành doanh thu')
        self.assertContains(response,'reservation-policy-sections')
        self.assertContains(response,'Hoàn cọc')

    def test_guest_status_groups_times_without_claiming_an_unpaid_booking_is_held(self):
        booking = self.booking()
        response = self.client.get(reverse('reservation_status', args=[booking.token]))
        for label in ('Thời gian đặt', 'Hạn thanh toán cọc', 'Bắt đầu giữ phòng', 'Hạn nhận phòng',
                      'Giờ Việt Nam (UTC+7)'):
            self.assertContains(response, label)
        self.assertContains(response, 'Chưa giữ phòng', count=2)
        self.assertNotContains(response, 'class="reservation-time-deadline"')

    def test_guest_hold_start_uses_full_payment_time_and_all_dates_use_vietnam_time(self):
        start = datetime(2026, 12, 1, 17, 30, tzinfo=datetime_timezone.utc)
        paid = start + timedelta(minutes=10)
        with patch('django.utils.timezone.now', return_value=start):
            booking = self.booking()
        with patch('django.utils.timezone.now', return_value=paid), override_settings(SEPAY_MODE='live'):
            receive_event({'id':98765, 'transferAmount':300000, 'transactionDate':paid.isoformat(),
                'transferType':'in', 'accountNumber':'123456789', 'referenceCode':'BANK-TIME',
                'content':booking.code, 'gateway':'MBBank'})
            response = self.client.get(reverse('reservation_status', args=[booking.token]))
        self.assertContains(response, 'datetime="2026-12-02T00:30:00+07:00"')
        self.assertContains(response, 'datetime="2026-12-02T01:00:00+07:00"')
        self.assertContains(response, 'datetime="2026-12-02T00:40:00+07:00"')
        self.assertContains(response, 'datetime="2026-12-05T00:40:00+07:00"')
        self.assertContains(response, 'class="reservation-time-deadline"')
        self.assertNotContains(response, 'Chưa giữ phòng')

    def test_posting_without_consent_is_rejected_even_if_button_is_bypassed(self):
        url=reverse('reservation_create',args=[self.room.pk])
        data={'guest_name':'Khách mới','phone':'0900000999','email':'khach@gmail.com',
              'planned_arrival_at':(timezone.localtime()+timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')}
        response=self.client.post(url,data)
        self.assertEqual(response.status_code,200)
        self.assertFalse(Booking.objects.exists())
        self.assertContains(response,'data-reservation-submit disabled>Tiếp tục</button>')
        response=self.client.post(url,{**data,'accepted':'on'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(Booking.objects.count(),1)

    def test_policy_page_has_distinct_sections(self):
        response=self.client.get(reverse('public_policies'))
        for heading in ('Đặt cọc và giữ phòng','Nhận phòng và ký hợp đồng','Hủy đặt phòng','Hoàn cọc'):
            self.assertContains(response,heading)
        self.assertNotContains(response,'không tự chuyển thành doanh thu')

    def test_old_accepted_terms_keep_their_substance_without_internal_accounting_copy(self):
        booking=self.booking()
        original='Cọc đặt phòng 300.000đ. Hủy trước hạn được hoàn đủ cọc; không tự chuyển thành doanh thu.'
        booking.policy_snapshot=original
        booking.save(update_fields=['policy_snapshot'])
        response=self.client.get(reverse('reservation_status',args=[booking.token]))
        self.assertContains(response,'Hủy trước hạn được hoàn đủ cọc')
        self.assertNotContains(response,'không tự chuyển thành doanh thu')
        booking.refresh_from_db()
        self.assertEqual(booking.policy_snapshot,original)

    def test_owner_list_summaries_search_and_detail_modal(self):
        paid=self.funded()
        other=Room.objects.create(room_number='502',price=2600000)
        pending=self.booking(other)
        self.client.force_login(self.owner)
        response=self.client.get(reverse('reservation_list'))
        self.assertEqual(response.context['counts'],{'total':2,'active':1,'pending':1,'cancelled':0})
        self.assertContains(response,'data-reservation-detail',count=2)
        self.assertContains(response,'id="ownerReservationModal"')
        filtered=self.client.get(reverse('reservation_list'),{'q':pending.phone})
        self.assertEqual([item.pk for item in filtered.context['items']],[pending.pk])
        response=self.client.get(self.owner_url(paid),{'modal':'1'})
        self.assertEqual(response['X-Reservation-Detail'],'1')
        self.assertNotContains(response,'<!doctype html>')
        for value in (paid.code,paid.guest_name,paid.phone,paid.email,'2700','Hạn nhận phòng','Giao dịch cọc'):
            if value=='2700':
                self.assertContains(response,'2.700.000')
            else:
                self.assertContains(response,value)
        self.assertNotContains(response,pending.phone)
        self.assertContains(response,'data-cancel-confirm hidden')

    def test_owner_list_pagination_is_stable(self):
        for _ in range(22):
            self.booking()
        self.client.force_login(self.owner)
        first=self.client.get(reverse('reservation_list'))
        second=self.client.get(reverse('reservation_list'),{'page':2})
        self.assertEqual(len(first.context['items']),20)
        self.assertEqual(len(second.context['items']),2)
        first_ids={b.pk for b in first.context['items']}
        self.assertFalse(first_ids.intersection(b.pk for b in second.context['items']))

    def test_owner_cancel_requires_reason_and_explicit_second_confirmation(self):
        booking=self.funded()
        self.client.force_login(self.owner)
        for data in ({'action':'cancel','reason':'Bận giao phòng'},
                     {'action':'cancel','confirm_cancel':'yes','reason':'   '},
                     {'action':'cancel','confirm_cancel':'yes','reason':'x'*221}):
            response=self.client.post(self.owner_url(booking),data)
            self.assertEqual(response.status_code,200)
            booking.refresh_from_db()
            self.assertEqual(booking.status,'held')
        with self.assertRaises(ValidationError):
            service.cancel_reservation(booking.pk,actor=self.owner,reason='')

    def test_guest_cancellation_requires_checkbox_even_when_posted_directly(self):
        booking = self.funded()
        status_url = reverse('reservation_status', args=[booking.token])
        response = self.client.get(status_url)
        self.assertContains(response, 'data-reservation-cancel-submit disabled>')
        url = reverse('reservation_cancel', args=[booking.token])
        self.client.post(url, {'reason':'Thay đổi kế hoạch'})
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'held')
        self.assertFalse(is_free(self.room))
        self.assertFalse(booking.entries.filter(kind='refund').exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {'reason':'Thay đổi kế hoạch', 'confirm':'on'})
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'cancelled')
        self.assertEqual(booking.settlement, 'refund_due')
        self.assertTrue(is_free(self.room))

    def test_confirmed_owner_cancellation_frees_room_and_sends_one_email_in_local_mode(self):
        booking=self.funded()
        self.client.force_login(self.owner)
        data={'action':'cancel','reason':'Phòng cần sửa lại đường nước','confirm_cancel':'yes','return_to_list':'1'}
        with self.captureOnCommitCallbacks(execute=True):
            response=self.client.post(self.owner_url(booking),data)
        self.assertRedirects(response,reverse('reservation_list'))
        booking.refresh_from_db()
        self.assertEqual(booking.status,'cancelled')
        self.assertEqual(booking.settlement,'refund_due')
        self.assertTrue(is_free(self.room))
        self.assertEqual(service.balance(booking),300000)
        self.assertEqual(len(mail.outbox),1)
        self.assertEqual(mail.outbox[0].to,['khach@gmail.com'])
        self.assertIn(data['reason'],mail.outbox[0].body)
        self.assertIn(booking.code,mail.outbox[0].subject)
        self.assertNotIn('127.0.0.1',mail.outbox[0].body)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.owner_url(booking),data)
        service.send_reservation_emails()
        self.assertEqual(len(mail.outbox),1)

    def test_owner_can_cancel_unpaid_request_and_notify_guest(self):
        booking=self.booking()
        self.client.force_login(self.owner)
        detail=self.client.get(self.owner_url(booking),{'modal':'1'})
        self.assertContains(detail,'data-owner-cancel-open')
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.owner_url(booking),{'action':'cancel','reason':'Phòng chưa sẵn sàng','confirm_cancel':'yes'})
        booking.refresh_from_db()
        self.assertEqual(booking.status,'cancelled')
        self.assertEqual(booking.settlement,'unpaid')
        self.assertEqual(len(mail.outbox),1)

    def test_email_failure_does_not_roll_back_cancellation_and_can_retry(self):
        booking=self.booking()
        with patch('django.core.mail.send_mail',side_effect=OSError('SMTP unavailable')):
            with self.captureOnCommitCallbacks(execute=True):
                service.cancel_reservation(booking.pk,actor=self.owner,reason='Chưa giao phòng được')
        booking.refresh_from_db()
        notice=booking.events.get(title='Chủ trọ hủy đặt phòng')
        self.assertEqual(booking.status,'cancelled')
        self.assertIsNone(notice.email_sent_at)
        self.assertEqual(service.send_reservation_emails(event_ids=[notice.pk]),1)
        self.assertEqual(service.send_reservation_emails(event_ids=[notice.pk]),0)
        notice.refresh_from_db()
        self.assertIsNotNone(notice.email_sent_at)

    def test_anonymous_and_tenant_cannot_read_modal_or_cancel_orders(self):
        booking=self.booking()
        self.assertEqual(self.client.get(self.owner_url(booking),{'modal':'1'}).status_code,302)
        tenant=User.objects.create_user('tenant-interface',role='tenant')
        self.client.force_login(tenant)
        self.assertEqual(self.client.get(self.owner_url(booking),{'modal':'1'}).status_code,302)
        self.assertEqual(self.client.post(self.owner_url(booking),{'action':'cancel','reason':'Hủy','confirm_cancel':'yes'}).status_code,302)
        booking.refresh_from_db()
        self.assertEqual(booking.status,'pending')
