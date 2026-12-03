from datetime import timedelta
import smtplib
from unittest.mock import patch
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from accounts.models import User
from billing.models import BankAccount
from billing.sepay import receive_event
from .models import Room, ReservationEvent
from . import reservations as service
from . import reservation_settlement as settlement
from .reservation_followup import followup_context
from .reservation_mail import retry_email


@override_settings(SEPAY_MODE='live',SEPAY_WEBHOOK_SECRET='followup-key',PUBLIC_SITE_URL='https://nhatro.example',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',DEFAULT_FROM_EMAIL='owner@example.com',
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReservationFollowupTests(TestCase):
    def setUp(self):
        self.owner=User.objects.create_user('followup-owner',role='owner')
        self.other=User.objects.create_user('followup-tenant',role='tenant')
        self.room=Room.objects.create(room_number='F01',price=2700000)
        BankAccount.objects.create(bank_name='MB',account_number='123456789',account_holder='CHU TRO')
        self.booking=service.create_reservation(self.room,guest_name='Khách nhận phòng',phone='0901234567',
            email='guest@gmail.com',accepted=True,planned_arrival_at=timezone.now()+timedelta(days=2))
        receive_event({'id':9001,'transferAmount':300000,'transactionDate':timezone.now().isoformat(),
            'transferType':'in','accountNumber':'123456789','referenceCode':'FOLLOW-9001','content':self.booking.code,'gateway':'MBBank'})
        self.booking.refresh_from_db()

    def account(self):
        self.booking.refund_bank='MB'
        self.booking.refund_account='0000123456'
        self.booking.refund_holder='KHACH NHAN PHONG'
        self.booking.save(update_fields=['refund_bank','refund_account','refund_holder'])

    def exception(self):
        service.cancel_reservation(self.booking.pk,category='exception',reason='Đối chiếu nguyên nhân')
        self.booking.refresh_from_db()

    def test_arrived_followup_never_expires_or_decides_deposit_and_disappears_when_closed(self):
        service.mark_arrived(self.booking.pk,self.owner)
        arrived=timezone.now()-timedelta(hours=25)
        type(self.booking).objects.filter(pk=self.booking.pk).update(arrived_at=arrived)
        self.booking.refresh_from_db()
        self.assertTrue(followup_context(self.booking)['contract_followup_late'])
        self.assertEqual(service.expire_reservations(),0)
        self.assertEqual(service.balance(self.booking),300000)
        self.client.force_login(self.owner)
        response=self.client.get(reverse('owner_dashboard'))
        task=next(t for t in response.context['tasks'] if t['title']=='Hoàn tất hợp đồng đặt phòng')
        self.assertEqual(task['badge_tone'],'danger')
        self.assertContains(self.client.get(reverse('reservation_detail',args=[self.booking.pk])),'Đã chờ hơn 24 giờ')
        service.cancel_reservation(self.booking.pk,actor=self.owner,category='guest_request',reason='Không tiếp tục thuê')
        tasks=self.client.get(reverse('owner_dashboard')).context['tasks']
        self.assertNotIn('Hoàn tất hợp đồng đặt phòng',[t['title'] for t in tasks])

    def test_review_has_48_hour_reply_deadline_and_waiting_for_guest_is_not_owner_overdue(self):
        self.exception()
        self.assertEqual(self.booking.review_due_at-self.booking.review_opened_at,timedelta(hours=48))
        old_due=self.booking.review_due_at
        with patch('django.utils.timezone.now',return_value=old_due+timedelta(seconds=1)):
            self.assertTrue(followup_context(self.booking)['review_overdue'])
        settlement.propose_resolution(self.booking.pk,self.owner,resolution='proposal',refund_amount=150000,note='Đề xuất hoàn một phần')
        self.booking.refresh_from_db()
        self.assertIsNone(followup_context(self.booking)['review_deadline'])
        settlement.respond_resolution(self.booking.pk,accept=False,note='Cần trao đổi thêm')
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.review_due_at-self.booking.review_responded_at,timedelta(hours=48))

    def test_payout_clock_waits_for_account_and_cannot_restart_on_account_change_or_partial_refund(self):
        self.exception()
        settlement.propose_resolution(self.booking.pk,self.owner,resolution='refund_full',note='Hoàn đủ')
        self.booking.refresh_from_db()
        self.assertIsNotNone(self.booking.payout_approved_at)
        self.assertIsNone(self.booking.payout_due_at)
        self.assertTrue(followup_context(self.booking)['payout_needs_account'])
        url=reverse('reservation_deposit_response',args=[self.booking.token])
        before=timezone.now()
        self.client.post(url,{'action':'refund_account','refund_bank':'MB','refund_account':'0000123456','refund_holder':'KHACH','confirm':'on'})
        self.booking.refresh_from_db()
        deadline=self.booking.payout_due_at
        self.assertGreaterEqual(deadline,before+timedelta(hours=72))
        self.client.post(url,{'action':'refund_account','refund_bank':'MB','refund_account':'0000987654','refund_holder':'KHACH','confirm':'on'})
        service.refund(self.booking.pk,owner=self.owner,amount=100000,reference='PART-1',note='Hoàn phần đầu')
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.payout_due_at,deadline)
        self.assertEqual(service.balance(self.booking),200000)
        service.refund(self.booking.pk,owner=self.owner,amount=200000,reference='PART-2',note='Hoàn phần còn lại')
        self.booking.refresh_from_db()
        self.assertIsNone(followup_context(self.booking)['payout_deadline'])

    def test_owner_penalty_remains_due_after_principal_refund(self):
        self.account()
        service.cancel_reservation(self.booking.pk,actor=self.owner,category='owner_fault',reason='Không giao phòng')
        self.booking.refresh_from_db()
        deadline=self.booking.payout_due_at
        self.assertIsNotNone(deadline)
        service.refund(self.booking.pk,owner=self.owner,amount=300000,reference='OWNER-REF',note='Hoàn cọc')
        self.booking.refresh_from_db()
        self.assertEqual(followup_context(self.booking)['payout_deadline'],deadline)
        settlement.record_compensation(self.booking.pk,self.owner,amount=300000,reference='OWNER-PEN',note='Phạt cọc')
        self.booking.refresh_from_db()
        self.assertIsNone(followup_context(self.booking)['payout_deadline'])

    def test_failed_email_tracks_safe_reason_and_can_retry_once_after_cooldown(self):
        notice=self.booking.events.get(title='Đã giữ phòng')
        with patch('django.core.mail.send_mail',side_effect=smtplib.SMTPAuthenticationError(535,b'private credential detail')):
            self.assertEqual(service.send_reservation_emails(event_ids=[notice.pk]),0)
        notice.refresh_from_db()
        self.assertEqual((notice.delivery_state,notice.email_error_code),('failed','authentication'))
        self.assertNotIn('private',notice.delivery_error)
        with self.assertRaises(ValidationError):retry_email(self.booking.pk,notice.pk,self.owner)
        ReservationEvent.objects.filter(pk=notice.pk).update(email_attempted_at=timezone.now()-timedelta(minutes=2),email_attempts=10)
        with self.captureOnCommitCallbacks(execute=True):retry_email(self.booking.pk,notice.pk,self.owner)
        notice.refresh_from_db()
        self.assertEqual(notice.delivery_state,'sent')
        self.assertEqual(len(mail.outbox),1)
        with self.assertRaises(ValidationError):retry_email(self.booking.pk,notice.pk,self.owner)

    def test_retry_rejects_wrong_booking_unauthorized_user_and_obsolete_payment_instructions(self):
        notice=self.booking.events.get(title='Đã giữ phòng')
        with self.assertRaises(ValidationError):retry_email(self.booking.pk,notice.pk,self.other)
        with self.assertRaises(ValidationError):retry_email(self.booking.pk+100,notice.pk,self.owner)
        service.cancel_reservation(self.booking.pk,category='exception',reason='Kiểm tra tiền cọc')
        with self.assertRaises(ValidationError):retry_email(self.booking.pk,notice.pk,self.owner)
        self.assertEqual(service.send_reservation_emails(event_ids=[notice.pk]),0)
        notice.refresh_from_db()
        self.assertEqual(notice.delivery_state,'superseded')

    def test_retry_route_is_owner_only_and_shows_failed_status(self):
        notice=self.booking.events.get(title='Đã giữ phòng')
        notice.email_error_code='connection';notice.email_attempts=10;notice.save()
        path=reverse('reservation_detail',args=[self.booking.pk])
        self.client.force_login(self.other)
        self.assertNotEqual(self.client.post(path,{'action':'retry_email','event_id':notice.pk}).status_code,200)
        self.client.force_login(self.owner)
        page=self.client.get(path)
        self.assertContains(page,'Gửi thất bại')
        self.assertContains(page,'Gửi lại')
        self.assertContains(self.client.get(reverse('owner_dashboard')),'Email đặt phòng gửi thất bại')

    def test_customer_history_and_email_omit_internal_copy_without_rewriting_original(self):
        notice=self.booking.events.get(title='Đã giữ phòng')
        notice.title='Hết hạn giữ phòng'
        notice.message='Phòng được mở đặt lại; không tự kết luận mất cọc.'
        notice.save()
        url=reverse('reservation_status',args=[self.booking.token])
        page=self.client.get(url)
        self.assertNotContains(page,'Phòng được mở đặt lại')
        self.assertNotContains(page,'không tự kết luận')
        service.send_reservation_emails(event_ids=[notice.pk])
        self.assertNotIn('Phòng được mở đặt lại',mail.outbox[0].body)
        notice.refresh_from_db()
        self.assertEqual(notice.message,'Phòng được mở đặt lại; không tự kết luận mất cọc.')

    def test_obsolete_notices_do_not_permanently_block_later_email_batches(self):
        self.booking.events.update(email_sent_at=timezone.now())
        for _ in range(2):
            ReservationEvent.objects.create(reservation=self.booking,title='Đã duyệt thời hạn nhận phòng',message='Hướng dẫn cũ')
        latest=ReservationEvent.objects.create(reservation=self.booking,title='Thông tin đặt phòng',message='Nội dung mới')
        self.assertEqual(service.send_reservation_emails(limit=2),0)
        self.assertEqual(service.send_reservation_emails(limit=2),1)
        latest.refresh_from_db()
        self.assertEqual(latest.delivery_state,'sent')

    def test_no_show_keeps_owner_instructions_out_of_customer_review(self):
        with patch('django.utils.timezone.now',return_value=self.booking.hold_until+timedelta(seconds=1)):
            service.expire_reservations()
        page=self.client.get(reverse('reservation_status',args=[self.booking.token]))
        self.assertNotContains(page,'cần liên hệ khách')
        self.assertContains(page,'Vui lòng liên hệ chủ trọ để giải quyết tiền cọc.')
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse('reservation_detail',args=[self.booking.pk])),'cần liên hệ khách')
