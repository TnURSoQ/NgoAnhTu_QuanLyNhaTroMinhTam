from datetime import date, datetime, time, timedelta
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from .appointment_calendar import calendar_context
from .appointment_emails import dispatch_email, queue_email
from .appointment_schedule import expired_pending_q, has_ended, lock_calendar, outcome_due_q
from .appointment_services import cancel_by_guest, change_status, expire_pending_appointments, reschedule
from .appointment_schedule import validate_start
from .models import AppointmentEmail as Mail, Room, ViewingAppointment as VA
from .public_forms import BookingForm


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    PUBLIC_SITE_URL='https://nhatro.example', PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AppointmentCalendarTests(TestCase):
    def setUp(self):
        self.today=timezone.localdate()
        self.owner=User.objects.create_user('calendar-owner',role='owner')
        self.room=Room.objects.create(room_number='101',price=2500000)
        self.other=Room.objects.create(room_number='201',price=2500000)
        self.client.force_login(self.owner)
        self.index=0

    def at(self,hour,minute=0,day=None):
        return timezone.make_aware(datetime.combine(day or self.today,time(hour,minute)))

    def appointment(self,**changes):
        self.index+=1
        data=dict(room=self.room,appointment_date=self.today,slot='sang',
                  visitor_name=f'Khách {self.index}',visitor_phone=f'090000{self.index:04}')
        data.update(changes)
        return VA.objects.create(**data)

    def test_month_grid_has_monday_first_leap_day_and_cross_year_navigation(self):
        context=calendar_context({'calendar_month':'2028-02'})
        days=[day['date'] for week in context['calendar_weeks'] for day in week]
        self.assertEqual(days[0].weekday(),0)
        self.assertIn(date(2028,2,29),days)
        self.assertEqual(context['previous_month'],'2028-01')
        self.assertEqual(context['next_month'],'2028-03')
        self.assertEqual(calendar_context({'calendar_month':'2026-12'})['next_month'],'2027-01')
        self.assertEqual(calendar_context({'calendar_month':'2000-01'})['previous_month'],'')
        self.assertEqual(calendar_context({'calendar_month':'2100-12'})['next_month'],'')

    def test_invalid_calendar_dates_fall_back_without_crashing(self):
        for params in [{'calendar_month':'bad'},{'calendar_month':'0000-01'},{'calendar_date':'2026-02-31'},
                       {'calendar_month':'9999-12'},{'room':'not-a-number','status':'bad'}]:
            with self.subTest(params=params):
                response=self.client.get(reverse('appointment_list'),params)
                self.assertEqual(response.status_code,200)
                self.assertContains(response,'cal-month-table')
        self.assertEqual(calendar_context({'calendar_month':'bad'})['calendar_month'],self.today.replace(day=1))

    def test_days_show_all_statuses_and_expand_more_than_three_visits_in_agenda(self):
        day=self.today+timedelta(days=2)
        for i in range(5):
            self.appointment(appointment_date=day,status='da_xem' if i==4 else 'cho_xac_nhan')
        context=calendar_context({'calendar_month':f'{day:%Y-%m}','calendar_date':day.isoformat()})
        cell=next(d for week in context['calendar_weeks'] for d in week if d['date']==day)
        self.assertEqual(cell['count'],5)
        self.assertEqual(len(cell['events']),3)
        self.assertEqual(cell['extra'],2)
        self.assertEqual(len(context['calendar_items']),5)
        response=self.client.get(reverse('appointment_list'),{'calendar_date':day.isoformat()})
        self.assertContains(response,'+2 lịch khác')
        self.assertNotContains(response,'Xem lịch ngày')

    def test_room_status_and_accent_insensitive_search_apply_to_calendar_and_results(self):
        day=self.today+timedelta(days=2)
        chosen=self.appointment(appointment_date=day,room=self.other,visitor_name='Đặng Thị Ánh',
                                 status='da_xac_nhan',start_time=time(9))
        self.appointment(appointment_date=day)
        params={'calendar_month':f'{day:%Y-%m}','room':str(self.other.pk),'status':'da_xac_nhan','q':'dang thi anh'}
        context=calendar_context(params)
        self.assertEqual(context['items'],[chosen])
        self.assertEqual(context['month_count'],1)
        self.assertTrue(context['list_mode'])
        response=self.client.get(reverse('appointment_list'),params)
        self.assertContains(response,chosen.visitor_name)
        self.assertContains(response,reverse('appointment_detail',args=[chosen.pk]))

    def test_calendar_is_private_and_uncached(self):
        self.assertIn('no-store',self.client.get(reverse('appointment_list')).headers['Cache-Control'])
        self.client.logout()
        self.assertEqual(self.client.get(reverse('appointment_list')).status_code,302)
        tenant=User.objects.create_user('calendar-tenant',role='tenant')
        self.client.force_login(tenant)
        self.assertRedirects(self.client.get(reverse('appointment_list')),reverse('home'),fetch_redirect_response=False)
        self.assertEqual(self.client.post(reverse('appointment_list')).status_code,302)

    def test_pending_expires_at_session_end_once_and_never_becomes_cancellation_or_no_show(self):
        pending=self.appointment(visitor_email='guest@example.com')
        with patch('django.utils.timezone.now',return_value=self.at(11,29)):
            self.assertEqual(expire_pending_appointments(),0)
        with patch('django.utils.timezone.now',return_value=self.at(11,30)), self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(expire_pending_appointments(),1)
            self.assertEqual(expire_pending_appointments(),0)
        pending.refresh_from_db()
        self.assertEqual(pending.status,VA.Status.HET_HAN)
        self.assertEqual(pending.outcome_at,self.at(11,30))
        self.assertIsNone(pending.outcome_by)
        self.assertFalse(pending.cancelled_by)
        self.assertFalse(pending.can_guest_cancel)
        self.assertEqual(pending.emails.count(),1)
        self.assertEqual(pending.emails.get().event,Mail.Event.EXPIRED)
        self.assertEqual(len(mail.outbox),1)

    def test_confirmed_visit_needs_a_human_result_after_thirty_minutes(self):
        appointment=self.appointment(status=VA.Status.DA_XAC_NHAN,start_time=time(9))
        with patch('django.utils.timezone.now',return_value=self.at(9,29)):
            self.assertFalse(appointment.needs_outcome)
            with self.assertRaises(ValidationError):
                change_status(appointment.pk,VA.Status.KHONG_DEN,'Đã liên hệ khách',actor=self.owner)
        with patch('django.utils.timezone.now',return_value=self.at(9,30)):
            self.assertEqual(expire_pending_appointments(),0)
            self.assertTrue(appointment.needs_outcome)
            self.assertTrue(VA.objects.filter(outcome_due_q()).filter(pk=appointment.pk).exists())
        appointment.refresh_from_db()
        self.assertEqual(appointment.status,VA.Status.DA_XAC_NHAN)

    def test_guest_cancelling_before_start_frees_exact_slot_across_rooms_immediately(self):
        first=self.appointment(status=VA.Status.DA_XAC_NHAN,start_time=time(9))
        next_visit=self.appointment(room=self.other)
        with patch('django.utils.timezone.now',return_value=self.at(8)):
            with self.assertRaises(ValidationError):
                validate_start(self.today,'sang','09:00',next_visit.pk)
            cancelled,changed=cancel_by_guest(first.code,'Không sắp xếp đến được')
            self.assertTrue(changed)
            self.assertEqual(cancelled.status,VA.Status.HUY)
            confirmed,_=change_status(next_visit.pk,VA.Status.DA_XAC_NHAN,start_time='09:00')
        self.assertEqual(confirmed.start_time,time(9))
        self.assertTrue(VA.objects.filter(pk=first.pk,status=VA.Status.HUY).exists())

    def test_expiry_email_has_reason_and_new_booking_link_and_is_sent_only_once(self):
        appointment=self.appointment(visitor_email='guest@example.com')
        with patch('django.utils.timezone.now',return_value=self.at(12)),self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(expire_pending_appointments(),1)
            self.assertEqual(expire_pending_appointments(),0)
        record=appointment.emails.get()
        self.assertEqual(record.status,Mail.Status.SENT)
        self.assertIn('hết hạn xác nhận',record.subject)
        self.assertIn('đặt một lịch mới',record.text_body)
        self.assertEqual(len(mail.outbox),1)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',EMAIL_HOST='smtp.mail-provider.invalid')
    def test_reserved_example_email_is_kept_but_not_sent_to_external_smtp(self):
        appointment=self.appointment(visitor_email='guest@example.com')
        with patch('django.utils.timezone.now',return_value=self.at(12)),self.captureOnCommitCallbacks(execute=True),patch('rooms.appointment_emails.EmailMultiAlternatives.send') as send:
            expire_pending_appointments()
        send.assert_not_called()
        appointment.refresh_from_db()
        self.assertEqual(appointment.visitor_email,'guest@example.com')
        self.assertEqual(appointment.emails.get().error_code,'reserved_recipient')

    def test_no_show_requires_owner_note_and_end_time_and_saves_audit(self):
        appointment=self.appointment(status=VA.Status.DA_XAC_NHAN,start_time=time(9))
        with patch('django.utils.timezone.now',return_value=self.at(10)):
            with self.assertRaises(ValidationError):
                change_status(appointment.pk,VA.Status.KHONG_DEN,'Đã kiểm tra')
            with self.assertRaises(ValidationError):
                change_status(appointment.pk,VA.Status.KHONG_DEN,actor=self.owner)
            result,changed=change_status(appointment.pk,VA.Status.KHONG_DEN,'Đã gọi, khách xin hẹn lần khác',actor=self.owner)
        self.assertTrue(changed)
        self.assertEqual(result.status,VA.Status.KHONG_DEN)
        self.assertEqual(result.outcome_by,self.owner)
        self.assertEqual(result.outcome_at,self.at(10))
        self.assertEqual(result.outcome_note,'Đã gọi, khách xin hẹn lần khác')
        self.assertFalse(result.cancelled_by)
        self.assertFalse(result.can_guest_cancel)
        with self.assertRaises(IntegrityError),transaction.atomic():
            self.appointment(status=VA.Status.KHONG_DEN)

    def test_owner_post_records_no_show_and_public_page_does_not_invite_to_past_time(self):
        appointment=self.appointment(status=VA.Status.DA_XAC_NHAN,start_time=time(9))
        with patch('django.utils.timezone.now',return_value=self.at(10)):
            public=self.client.get(reverse('appointment_status',args=[appointment.code]))
            self.assertContains(public,'Thời gian hẹn đã qua')
            self.assertNotContains(public,'Vui lòng đến ngày')
            response=self.client.post(reverse('appointment_set_status',args=[appointment.pk]),
                {'status':VA.Status.KHONG_DEN,'owner_note':'Khách báo không đến được'})
            self.assertEqual(response.status_code,302)
            public=self.client.get(reverse('appointment_status',args=[appointment.code]))
            self.assertContains(public,'Chủ trọ đã ghi nhận khách không đến')
        appointment.refresh_from_db()
        self.assertEqual(appointment.outcome_by,self.owner)

    def test_owner_can_mark_an_actual_visit_after_time_has_passed(self):
        appointment=self.appointment(status=VA.Status.DA_XAC_NHAN,start_time=time(9))
        with patch('django.utils.timezone.now',return_value=self.at(10)):
            result,_=change_status(appointment.pk,VA.Status.DA_XEM,'Khách đã xem, cập nhật bổ sung')
        self.assertEqual(result.status,VA.Status.DA_XEM)

    def test_legacy_confirmed_visit_without_a_time_waits_until_session_end(self):
        appointment=self.appointment(status=VA.Status.DA_XAC_NHAN,slot='chieu')
        with patch('django.utils.timezone.now',return_value=self.at(16,59)):
            self.assertFalse(appointment.needs_outcome)
        with patch('django.utils.timezone.now',return_value=self.at(17)):
            self.assertTrue(appointment.needs_outcome)

    def test_expired_pending_cannot_confirm_or_reschedule_old_record(self):
        appointment=self.appointment()
        with patch('django.utils.timezone.now',return_value=self.at(12)):
            with self.assertRaises(ValidationError):
                change_status(appointment.pk,VA.Status.DA_XAC_NHAN,start_time='09:00')
            with self.assertRaises(ValidationError):
                reschedule(appointment.pk,{'appointment_date':self.today+timedelta(days=1),'slot':'sang'})
            self.client.get(reverse('appointment_detail',args=[appointment.pk]))
            response=self.client.get(reverse('appointment_status',args=[appointment.code]))
            self.assertContains(response,'Yêu cầu đã hết hạn xác nhận')
        appointment.refresh_from_db()
        self.assertEqual(appointment.status,VA.Status.HET_HAN)
        self.assertEqual(appointment.appointment_date,self.today)

    def test_expired_request_does_not_block_a_new_afternoon_booking_on_same_day(self):
        old=self.appointment(visitor_phone='0901234567',visitor_email='guest@example.com')
        with patch('django.utils.timezone.now',return_value=self.at(12)):
            form=BookingForm({'visitor_name':'Khách','visitor_phone':old.visitor_phone,'visitor_email':old.visitor_email,
                              'appointment_date':self.today,'slot':'chieu'},room=self.room)
            self.assertTrue(form.is_valid(),form.errors)
            self.assertTrue(VA.objects.filter(expired_pending_q()).filter(pk=old.pk).exists())

    def test_expiry_command_only_closes_pending_and_old_confirmation_email_is_not_sent(self):
        pending=self.appointment()
        confirmed=self.appointment(status=VA.Status.DA_XAC_NHAN,start_time=time(9),visitor_email='guest@example.com')
        with self.captureOnCommitCallbacks(execute=False),transaction.atomic():
            lock_calendar()
            record=queue_email(confirmed,Mail.Event.CONFIRMED)
        with patch('django.utils.timezone.now',return_value=self.at(12)):
            call_command('expire_appointments',stdout=StringIO())
            self.assertFalse(dispatch_email(record.pk))
        pending.refresh_from_db();confirmed.refresh_from_db();record.refresh_from_db()
        self.assertEqual(pending.status,VA.Status.HET_HAN)
        self.assertEqual(confirmed.status,VA.Status.DA_XAC_NHAN)
        self.assertEqual(record.status,Mail.Status.SUPERSEDED)
        self.assertFalse(mail.outbox)

    def test_expired_requests_leave_notifications_and_confirmed_overdue_visits_remain_actionable(self):
        expired=self.appointment()
        followup=self.appointment(status=VA.Status.DA_XAC_NHAN,start_time=time(9))
        from support.services import owner_notification_feed
        with patch('django.utils.timezone.now',return_value=self.at(12)):
            feed=owner_notification_feed(self.owner)
            self.assertFalse(any(row['target_id']==expired.pk and row['notification_kind']=='owner_appointment' for row in feed))
            response=self.client.get(reverse('owner_dashboard'))
            tasks=response.context['tasks']
            self.assertFalse(any(t['title']=='Lịch hẹn xem phòng mới' for t in tasks))
            self.assertTrue(any(t['url']==reverse('appointment_detail',args=[followup.pk]) for t in tasks))
            self.assertEqual(VA.objects.get(pk=followup.pk).status,VA.Status.DA_XAC_NHAN)
