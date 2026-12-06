from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.models import Invoice, Payment
from billing.services import record_payment, void_payment
from rooms.models import Floor, Room, RoomReservation, ViewingAppointment
from support.models import MaintenanceRequest
from .overview import collection_chart
from .services import ReportPeriod
from .tests import build


class OperationalOverviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.owner = User.objects.create_user('overview-owner', role='owner')
        cls.room, cls.contract, cls.invoice = build('A01', '123456789012', 'Người thuê mẫu',
            cls.today + timedelta(days=90), total='4000000', due=cls.today + timedelta(days=5),
            month=cls.today.month, year=cls.today.year)

    def setUp(self):
        self.client.force_login(self.owner)

    def test_overview_is_a_current_operational_snapshot_without_report_filters_or_create_actions(self):
        response = self.client.get(reverse('owner_dashboard'), {'month':1,'year':2000})
        self.assertEqual((response.context['period'].month,response.context['period'].year),
                         (self.today.month,self.today.year))
        for text in ['Công việc cần xử lý','Lịch hẹn 7 ngày tới','Tình trạng phòng','In tổng quan']:
            self.assertContains(response,text)
        for text in ['Thêm phòng','Lập hợp đồng','reportInvoiceSearch','Hóa đơn &amp; công nợ','name="year"','name="month"']:
            self.assertNotContains(response,text)
        self.assertContains(response,reverse('overview_print'))
        self.assertIn('no-store',response.headers['Cache-Control'])

    def test_actual_collections_exclude_voided_payments_deposit_offsets_and_other_months(self):
        record_payment(self.invoice,amount=500000,method=Payment.Method.TIEN_MAT)
        record_payment(self.invoice,amount=250000,method=Payment.Method.CHUYEN_KHOAN)
        cancelled=record_payment(self.invoice,amount=100000)
        void_payment(cancelled,reason='Nhập nhầm',actor=self.owner)
        # Imported legacy offsets still reduce debt, but are not new cash receipts.
        Payment.objects.create(invoice=self.invoice,amount=200000,method=Payment.Method.TU_COC)
        Payment.objects.create(invoice=self.invoice,amount=50000,paid_date=self.today.replace(day=1)-timedelta(days=1))
        context=self.client.get(reverse('owner_dashboard')).context
        self.assertEqual(context['month_collected'],750000)
        self.assertEqual(context['month_unpaid'],3000000)
        self.assertEqual(context['collection_chart']['cash'],500000)
        self.assertEqual(context['collection_chart']['bank'],250000)
        self.assertEqual(sum(context['collection_chart'][key] for key in ('cash','bank')),750000)

    def test_weekly_appointments_exclude_past_cancelled_and_later_dates_and_limit_rows(self):
        for i,days in enumerate([-1,0,1,2,3,6,7]):
            ViewingAppointment.objects.create(room=self.room,visitor_name=f'Khách {i}',visitor_phone='0901234567',
                appointment_date=self.today+timedelta(days=days),status='da_xac_nhan')
        ViewingAppointment.objects.create(room=self.room,visitor_name='Khách đã hủy',visitor_phone='0901234567',
            appointment_date=self.today,status='huy')
        noon=timezone.make_aware(datetime.combine(self.today,time(12)))
        with patch('django.utils.timezone.now',return_value=noon):
            response=self.client.get(reverse('owner_dashboard'))
        # Today's legacy morning visit needs an outcome, rather than an upcoming slot.
        self.assertEqual(response.context['upcoming_count'],4)
        self.assertEqual(len(response.context['upcoming_appointments']),4)
        self.assertEqual([a.appointment_date for a in response.context['upcoming_appointments']],
                         [self.today+timedelta(days=d) for d in (1,2,3,6)])
        self.assertTrue(any(t['title']=='Cập nhật kết quả xem phòng' for t in response.context['tasks']))
        self.assertNotContains(response,'Khách đã hủy')

    def test_floor_links_and_empty_states_use_actual_room_status(self):
        for number in (2,3):
            Floor.objects.get_or_create(number=number)
        self.room.floor_id=2
        self.room.save(update_fields=['floor'])
        Room.objects.create(room_number='B02',floor_id=2,price=1,status='trong')
        Room.objects.create(room_number='C03',floor_id=3,price=1,status='bao_tri')
        response=self.client.get(reverse('owner_dashboard'))
        self.assertEqual(response.context['occupancy_pct'],33.3)
        self.assertEqual(response.context['floor_rows'][0]['empty'],1)
        self.assertContains(response,f'{reverse("room_list")}?floor=2&amp;status=trong')
        self.assertContains(response,'Chưa có doanh thu trong tháng này.')

    def test_screen_and_print_agree_and_neither_get_updates_the_ledger(self):
        record_payment(self.invoice,amount=300000)
        with CaptureQueriesContext(connection) as queries:
            screen=self.client.get(reverse('owner_dashboard'))
            printed=self.client.get(reverse('overview_print'))
        self.assertEqual(printed.status_code,200)
        for key in ['rooms_total','rooms_empty','month_collected','month_unpaid','overdue_count','task_count',
                    'reservation_counts','reservation_count']:
            self.assertEqual(screen.context[key],printed.context[key])
        self.assertNotContains(printed,'app-sidebar')
        self.assertContains(printed,'In / Lưu PDF')
        self.assertContains(printed,'300.000 đ')
        self.assertIn('no-store',printed.headers['Cache-Control'])
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in queries))

    def test_print_is_owner_only_and_get_only(self):
        self.assertEqual(self.client.post(reverse('overview_print')).status_code,405)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('overview_print')).status_code,302)
        tenant_user=self.contract.contract_tenants.first().tenant.user
        self.client.force_login(tenant_user)
        self.assertRedirects(self.client.get(reverse('overview_print')),reverse('home'),fetch_redirect_response=False)

    def test_daily_chart_stops_at_today_and_handles_one_dong_without_fractional_ticks(self):
        today=self.today.replace(day=3)
        period=ReportPeriod(today.year,today.month)
        chart=collection_chart([SimpleNamespace(method='tien_mat',paid_date=today,amount=1)],period,today)
        self.assertEqual(len(chart['points']),3)
        self.assertEqual(chart['cash'],1)
        self.assertTrue(all(',' not in tick['label'] for tick in chart['ticks']))
        self.assertIn('Tổng thu: 1 đ',chart['points'][-1]['tip'])

    def test_empty_month_still_shows_a_zero_chart_without_future_receipts(self):
        today = self.today.replace(day=3)
        chart = collection_chart([], ReportPeriod(today.year, today.month), today)
        self.assertFalse(chart['has_activity'])
        self.assertEqual(chart['total'], 0)
        self.assertEqual(len(chart['points']), 3)
        self.assertTrue(all(p['y'] == 218 for p in chart['points']))
        self.assertEqual([tick['label'] for tick in chart['ticks'] if tick['label']], ['0'])
        response = self.client.get(reverse('owner_dashboard'))
        self.assertContains(response, 'id="overviewRevenueTitle">Doanh thu</h2>')
        self.assertContains(response, '<svg class="ov-collection-chart"')
        self.assertNotContains(response, 'Doanh thu đã thu')
        self.assertLess(response.content.index(b'overviewRevenueTitle'), response.content.index(b'overviewBookingsTitle'))

    def test_future_month_empty_chart_has_no_observed_points(self):
        today = self.today.replace(day=1)
        next_month = (today + timedelta(days=32)).replace(day=1)
        chart = collection_chart([], ReportPeriod(next_month.year, next_month.month), today)
        self.assertTrue(chart['future'])
        self.assertEqual(chart['points'], [])
        self.assertEqual(chart['line'], '')
        self.assertEqual(chart['area'], '')

    def test_urgent_repairs_are_not_hidden_by_the_three_item_preview_limit(self):
        tenant=self.contract.contract_tenants.first().tenant
        for i in range(4):
            MaintenanceRequest.objects.create(room=self.room,tenant=tenant,title=f'Sửa chữa thường {i}',
                category='khac',description='Cần kiểm tra')
        urgent=MaintenanceRequest.objects.create(room=self.room,tenant=tenant,title='Rò điện khẩn cấp',
            category='dien',description='Cần kiểm tra',priority=MaintenanceRequest.Priority.RAT_KHAN_CAP)
        response=self.client.get(reverse('owner_dashboard'))
        self.assertEqual(response.context['tasks'][0]['url'],reverse('maintenance_detail',args=[urgent.pk]))
        self.assertEqual(response.context['task_count'],5)
        self.assertEqual(response.context['task_overflow_count'],2)

    def booking(self, index, status, **overrides):
        now = timezone.now()
        room = Room.objects.create(room_number=f'R{index}', price=2700000)
        data = dict(room=room, guest_name=f'Khách đặt {index}', phone='0901234567',
                    email='khach@example.com', status=status, policy_version='1', policy_snapshot='Chính sách',
                    payment_deadline=now + timedelta(minutes=30), hold_until=now + timedelta(hours=index))
        data.update(overrides)
        return RoomReservation.objects.create(**data)

    def test_booking_snapshot_counts_current_states_and_prioritizes_nearest_arrival(self):
        held = [self.booking(i, 'held') for i in range(1, 6)]
        arrived = self.booking(6, 'arrived', hold_until=timezone.now() - timedelta(days=1))
        self.booking(7, 'pending')
        self.booking(8, 'pending')
        self.booking(9, 'held', hold_until=timezone.now() - timedelta(seconds=1))
        self.booking(10, 'pending', payment_deadline=timezone.now() - timedelta(seconds=1))
        for i, status in enumerate(['cancelled', 'expired', 'converted'], start=11):
            self.booking(i, status)
        response = self.client.get(reverse('owner_dashboard'))
        self.assertEqual(response.context['reservation_counts'], {'held':5, 'arrived':1, 'pending':2})
        self.assertEqual(response.context['reservation_count'], 8)
        self.assertEqual([b.pk for b in response.context['overview_reservations']], [b.pk for b in held[:4]])
        self.assertContains(response, 'id="overviewBookingsTitle"')
        self.assertContains(response, f'href="{reverse("reservation_detail", args=[held[0].pk])}"')
        self.assertContains(response, 'Mã đặt')
        self.assertContains(response, 'Hiển thị 4 lượt đặt')
        printed = self.client.get(reverse('overview_print'))
        self.assertEqual(printed.context['reservation_counts'], response.context['reservation_counts'])
        self.assertContains(printed, held[0].code)
        self.assertNotContains(printed, arrived.code)

    def test_arrived_and_pending_bookings_keep_distinct_deadlines_and_empty_state(self):
        empty = self.client.get(reverse('owner_dashboard'))
        self.assertEqual(empty.context['reservation_count'], 0)
        self.assertContains(empty, 'Chưa có lượt đặt phòng đang xử lý.')
        arrived = self.booking(1, 'arrived', hold_until=timezone.now() - timedelta(days=1))
        pending = self.booking(2, 'pending')
        response = self.client.get(reverse('owner_dashboard'))
        self.assertEqual([b.pk for b in response.context['overview_reservations']], [arrived.pk, pending.pk])
        self.assertContains(response, 'Chờ ký hợp đồng')
        self.assertContains(response, 'Chuyển khoản cọc')
        self.assertEqual(response.context['rooms_empty'], 1)

    def test_pending_booking_reviews_are_visible_before_routine_tasks_and_not_limited_to_three(self):
        now = timezone.now()
        bookings = [self.booking(i, 'awaiting', planned_arrival_at=now+timedelta(days=5),
                    approval_deadline=now+timedelta(hours=i), payment_deadline=None, hold_until=None)
                    for i in range(1, 7)]
        tenant = self.contract.contract_tenants.first().tenant
        for i in range(5):
            MaintenanceRequest.objects.create(room=self.room, tenant=tenant, title=f'Sửa chữa {i}',
                                             category='khac', description='Cần kiểm tra')
        response = self.client.get(reverse('owner_dashboard'))
        tasks = response.context['tasks']
        reviews = [t for t in tasks if t['title'] == 'Đặt phòng chờ duyệt']
        self.assertEqual(len(reviews), 6)
        self.assertEqual([t['url'] for t in tasks[:5]],
                         [reverse('reservation_detail', args=[b.pk]) for b in bookings[:5]])
        self.assertContains(response, 'Đặt phòng chờ duyệt', count=6)
        self.assertEqual(response.context['task_count'], 11)
        for task, booking in zip(reviews, bookings):
            self.assertIn(booking.guest_name, task['subtitle'])
            self.assertIn(f'P.{booking.room.room_number}', task['subtitle'])
            self.assertIn('Nhận phòng', task['subtitle'])
            self.assertTrue(task['badge'].startswith('Hạn '))

    def test_approved_cancelled_and_expired_requests_leave_booking_review_tasks(self):
        from rooms.reservations import approve_arrival, cancel_reservation
        now = timezone.now()
        def waiting(index, **overrides):
            data = dict(planned_arrival_at=now+timedelta(days=5), approval_deadline=now+timedelta(hours=24),
                        payment_deadline=None, hold_until=None)
            data.update(overrides)
            return self.booking(index, 'awaiting', **data)
        approved = waiting(1)
        cancelled = waiting(2)
        waiting(3, approval_deadline=now-timedelta(minutes=1))
        approve_arrival(approved.pk, self.owner)
        cancel_reservation(cancelled.pk, actor=self.owner, reason='Không thể giao phòng theo lịch')
        response = self.client.get(reverse('owner_dashboard'))
        self.assertFalse(any(t['title'] == 'Đặt phòng chờ duyệt' for t in response.context['tasks']))
