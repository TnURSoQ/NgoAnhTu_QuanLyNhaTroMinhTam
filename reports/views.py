from datetime import timedelta
from decimal import Decimal
import csv

from django.db.models import Case, DecimalField, F, Q, Sum, When
from django.shortcuts import render
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone

from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from accounts.decorators import owner_required
from billing.models import Invoice, Payment, PaymentNotice
from rooms.display import representative_of
from rooms.models import Contract, DepositEntry, ViewingAppointment
from billing.models import InvoiceDraft
from support.models import MaintenanceRequest

@owner_required
@never_cache
@require_GET
def overview(request):
    """Trang Tổng quan của chủ trọ."""
    return render(request, 'reports/overview.html', _overview_context(request))


@owner_required
@never_cache
@require_GET
def overview_print(request):
    context = _overview_context(request)
    return render(request, 'print/overview.html', {
        **context, 'document_title': f'Tổng quan nhà trọ ngày {context["today"]:%d/%m/%Y}',
    })


def _overview_context(request):
    from .overview import collection_chart, reservation_overview, room_overview
    from .services import ReportPeriod
    from rooms.appointment_schedule import expired_pending_q, outcome_due_q
    today = timezone.localdate()
    period = ReportPeriod(today.year, today.month)
    rooms = room_overview()

    # Hóa đơn chưa thu đủ: tổng nợ tháng này và danh sách quá hạn
    unpaid = (
        Invoice.objects.all()
        .select_related('contract__room')
        .prefetch_related('payments', 'contract__contract_tenants__tenant')
    )
    month_unpaid = Decimal('0')
    overdue = []
    for inv in unpaid:
        paid = sum((p.amount for p in inv.payments.all() if not p.is_voided), Decimal('0'))
        remaining = inv.total_amount - paid
        if remaining <= 0:
            continue
        if (inv.year, inv.month) == (period.year, period.month):
            month_unpaid += remaining
        days = (today - inv.due_date).days
        if days > 0:
            overdue.append((days, inv))
    overdue.sort(key=lambda x: -x[0])
    payments = list(Payment.objects.active().filter(paid_date__range=(period.first, period.last),
                    method__in=[Payment.Method.TIEN_MAT, Payment.Method.CHUYEN_KHOAN]).only('paid_date', 'method', 'amount'))
    chart = collection_chart(payments, period, today)

    # Công việc cần xử lý
    tasks = []
    pending_drafts = InvoiceDraft.objects.filter(invoice__isnull=True)
    for draft in pending_drafts.select_related('contract__room')[:3]:
        tasks.append({'icon': 'bi-speedometer2', 'tone': 'amber', 'title': 'Điện nước chưa chốt',
                      'subtitle': f'P.{draft.contract.room.room_number} · tháng {draft.month}/{draft.year}',
            'badge': 'Chờ nhập', 'badge_tone': 'warning',
                      'url': f'{reverse("invoice_drafts")}?month={draft.month}&year={draft.year}'})
    deposit_returns = Contract.objects.filter(status=Contract.Status.KET_THUC).annotate(
        held=Sum(Case(
            When(deposit_entries__kind__in=['receive', 'transfer_in'], then=F('deposit_entries__amount')),
            When(deposit_entries__kind__in=['refund', 'deduct', 'transfer_out', 'pay_invoice'], then=-F('deposit_entries__amount')),
            default=0, output_field=DecimalField(max_digits=14, decimal_places=0)))
    ).filter(held__gt=0).select_related('room').order_by('checkout_date', 'pk')
    for contract in deposit_returns[:3]:
        tasks.append({'icon': 'bi-wallet2', 'tone': 'amber', 'title': 'Cọc còn giữ sau bàn giao',
                      'subtitle': f'{contract.display_code} · P.{contract.room.room_number}',
                      'amount': contract.held, 'badge': 'Chờ quyết toán', 'badge_tone': 'warning',
                      'url': reverse('contract_detail', args=[contract.pk])})
    open_maintenance = MaintenanceRequest.objects.filter(
        status__in=[MaintenanceRequest.Status.DA_GUI, MaintenanceRequest.Status.DANG_XU_LY])
    for item in open_maintenance.filter(status=MaintenanceRequest.Status.DA_GUI).select_related('room', 'tenant').order_by(
        Case(When(priority=MaintenanceRequest.Priority.RAT_KHAN_CAP, then=0),
             When(priority=MaintenanceRequest.Priority.KHAN_CAP, then=1), default=2), 'created_at', 'pk')[:3]:
        tasks.append({
            'icon': 'bi-tools', 'tone': 'rose', 'title': 'Yêu cầu sửa chữa mới',
            'subtitle': f'{item.display_code} · P.{item.room.room_number} - {item.tenant.full_name} · {item.title}',
            'badge': item.get_priority_display(),
            'badge_tone': 'danger' if item.priority != MaintenanceRequest.Priority.BINH_THUONG else 'warning',
            'url': reverse('maintenance_detail', args=[item.pk]),
        })
    for days, inv in overdue[:5]:
        tenant = representative_of(inv.contract)
        who = tenant.full_name if tenant else 'chưa có người đại diện'
        tasks.append({
            'icon': 'bi-receipt', 'tone': 'rose',
            'title': 'Hóa đơn quá hạn',
            'subtitle': f'P.{inv.contract.room.room_number} - {who}',
            'badge': f'{days} ngày', 'badge_tone': 'danger',
            'url': reverse('invoice_detail', args=[inv.pk]),
        })

    pending_transfers = PaymentNotice.objects.filter(
        status=PaymentNotice.Status.CHO_XAC_NHAN).select_related('invoice__contract__room', 'tenant')
    for notice in pending_transfers.order_by('created_at', 'pk')[:5]:
        tasks.append({
            'icon': 'bi-cash-stack' if notice.method == Payment.Method.TIEN_MAT else 'bi-bank', 'tone': 'amber',
            'title': 'Yêu cầu thanh toán tiền mặt' if notice.method == Payment.Method.TIEN_MAT else 'Chuyển khoản chờ xác nhận',
            'subtitle': f'P.{notice.invoice.contract.room.room_number} - {notice.tenant.full_name}',
            'amount': notice.amount, 'badge': 'Chờ xác nhận', 'badge_tone': 'warning',
            'url': reverse('invoice_detail', args=[notice.invoice_id]),
        })

    pending = ViewingAppointment.objects.filter(
        status=ViewingAppointment.Status.CHO_XAC_NHAN).exclude(expired_pending_q()).select_related('room').order_by('appointment_date')
    for a in pending[:3]:
        tasks.append({
            'icon': 'bi-calendar-check', 'tone': 'lavender',
            'title': 'Lịch hẹn xem phòng mới',
            'subtitle': f'P.{a.room.room_number} - {a.visitor_name}',
            'badge': f'{a.appointment_date:%d/%m}', 'badge_tone': 'warning',
            'url': reverse('appointment_detail', args=[a.pk]),
        })

    outcomes = ViewingAppointment.objects.filter(outcome_due_q()).select_related('room').order_by('appointment_date', 'pk')
    for appointment in outcomes[:3]:
        tasks.append({'icon': 'bi-calendar2-check', 'tone': 'amber', 'title': 'Cập nhật kết quả xem phòng',
            'subtitle': f'P.{appointment.room.room_number} - {appointment.visitor_name}',
            'badge': 'Đã quá giờ', 'badge_tone': 'warning',
            'url': reverse('appointment_detail', args=[appointment.pk])})
        
    expiring = (
        Contract.objects.filter(
            status=Contract.Status.HIEU_LUC,
            end_date__lte=today + timedelta(days=30),
        )
        .select_related('room')
        .prefetch_related('contract_tenants__tenant')
        .order_by('end_date')
    )
    for c in expiring[:5]:
        days = (c.end_date - today).days
        tenant = representative_of(c)
        who = tenant.full_name if tenant else 'chưa có người đại diện'
        tasks.append({
            'icon': 'bi-file-earmark-text', 'tone': 'sky',
            'title': 'Hợp đồng sắp hết hạn' if days >= 0 else 'Hợp đồng đã hết hạn',
            'subtitle': f'P.{c.room.room_number} - {who}',
            'badge': f'Còn {days} ngày' if days >= 0 else f'Quá {-days} ngày',
            'badge_tone': 'warning' if days >= 0 else 'danger',
            'url': reverse('contract_detail', args=[c.pk]),
        })

    from rooms.models import RoomReservation, ReservationEvent
    from rooms.reservation_followup import followup_context
    from rooms.reservations import active_q
    active_bookings=RoomReservation.objects.filter(active_q()).select_related('room')
    refundable_bookings=RoomReservation.objects.filter(settlement__in=['refund_due','review']).select_related('room')
    compensation_bookings=RoomReservation.objects.filter(compensation_due__gt=0).annotate(
        paid_compensation=Sum(Case(When(entries__kind='compensate', then=F('entries__amount')),
            default=0, output_field=DecimalField(max_digits=14, decimal_places=0))))
    compensation_bookings=compensation_bookings.filter(compensation_due__gt=F('paid_compensation')).select_related('room')
    awaiting_bookings=RoomReservation.objects.filter(status='awaiting', approval_deadline__gt=timezone.now(),
                                                     planned_arrival_at__gt=timezone.now()).select_related('room')
    change_bookings=RoomReservation.objects.filter(active_q(), status='held', change_status='requested').select_related('room')
    for booking in awaiting_bookings.order_by('approval_deadline','pk'):
        tasks.append({'icon':'bi-calendar-check','tone':'amber','title':'Đặt phòng chờ duyệt',
            'subtitle':f'P.{booking.room.room_number} · {booking.guest_name} · Nhận phòng {timezone.localtime(booking.planned_arrival_at):%H:%M %d/%m}',
            'badge':f'Hạn {timezone.localtime(booking.approval_deadline):%H:%M %d/%m}', 'badge_tone':'warning',
            'url':reverse('reservation_detail',args=[booking.pk])})
    for booking in change_bookings.order_by('hold_until','pk')[:3]:
        tasks.append({'icon':'bi-calendar-check','tone':'amber','title':'Duyệt đổi ngày nhận phòng',
            'subtitle':f'P.{booking.room.room_number} · {booking.guest_name}', 'badge':'Chờ duyệt', 'badge_tone':'warning',
            'url':reverse('reservation_detail',args=[booking.pk])})
    for booking in active_bookings.filter(status='arrived').order_by('arrived_at','pk'):
        followup=followup_context(booking)
        tasks.append({'icon':'bi-file-earmark-text','tone':'amber','title':'Hoàn tất hợp đồng đặt phòng',
            'subtitle':f'P.{booking.room.room_number} · {booking.guest_name}',
            'badge':'Đã chờ hơn 24 giờ' if followup['contract_followup_late'] else 'Khách đã đến',
            'badge_tone':'danger' if followup['contract_followup_late'] else 'warning',
            'url':reverse('reservation_detail',args=[booking.pk])})
    for booking in active_bookings.filter(status='held').order_by('hold_until','pk')[:3]:
        tasks.append({'icon':'bi-bookmark-check','tone':'amber','title':'Khách đã đặt cọc giữ phòng',
            'subtitle':f'P.{booking.room.room_number} · {booking.guest_name}',
            'badge':'Hoàn tất hợp đồng' if booking.status=='arrived' else f'Hạn {timezone.localtime(booking.hold_until):%H:%M %d/%m}',
            'badge_tone':'warning','url':reverse('reservation_detail',args=[booking.pk])})
    for booking in refundable_bookings[:3]:
        followup=followup_context(booking)
        due=followup['review_deadline'] if booking.review_state in ('open','disputed') else followup['payout_deadline']
        late=bool(due and due<=timezone.now())
        tasks.append({'icon':'bi-bank','tone':'rose','title':'Đối chiếu cọc đặt phòng' if booking.settlement=='review' else 'Hoàn cọc đặt phòng',
            'subtitle':f'P.{booking.room.room_number} · {booking.guest_name}',
            'badge':'Chờ khách phản hồi' if booking.review_state=='proposed' else 'Trễ hạn' if late else f'Hạn {timezone.localtime(due):%H:%M %d/%m}' if due else 'Cần tài khoản' if followup['payout_needs_account'] else 'Chờ xử lý',
            'badge_tone':'danger' if late else 'warning','url':reverse('reservation_detail',args=[booking.pk])})
    for booking in compensation_bookings.order_by('pk')[:3]:
        tasks.append({'icon':'bi-bank','tone':'rose','title':'Phạt cọc chờ chi trả',
            'subtitle':f'P.{booking.room.room_number} · {booking.guest_name}',
            'amount':booking.compensation_due-booking.paid_compensation,
            'badge':'Chờ chi trả','badge_tone':'warning','url':reverse('reservation_detail',args=[booking.pk])})
    failed_emails=ReservationEvent.objects.filter(email_sent_at__isnull=True).filter(
        Q(email_error_code__in=['connection','authentication','recipient','delivery'])|Q(email_attempts__gte=10)
    ).exclude(email_error_code='superseded').select_related('reservation__room').order_by('created_at','pk')
    for item in failed_emails[:3]:
        tasks.append({'icon':'bi-envelope-exclamation','tone':'rose','title':'Email đặt phòng gửi thất bại',
            'subtitle':f'P.{item.reservation.room.room_number} · {item.reservation.guest_name} · {item.title}',
            'badge':'Kiểm tra email','badge_tone':'warning','url':reverse('reservation_detail',args=[item.reservation_id])})
    task_count = (failed_emails.count()+compensation_bookings.count()+awaiting_bookings.count()+change_bookings.count()+active_bookings.count()+refundable_bookings.count()+pending_drafts.count() + deposit_returns.count() + len(overdue) + pending_transfers.count()
                  + pending.count() + outcomes.count() + expiring.count()
                  + open_maintenance.filter(status=MaintenanceRequest.Status.DA_GUI).count())
    priorities = {'Đặt phòng chờ duyệt': 1, 'Duyệt đổi ngày nhận phòng': 2, 'Hoàn tất hợp đồng đặt phòng':2,
                  'Đối chiếu cọc đặt phòng':4,'Hoàn cọc đặt phòng':4,'Phạt cọc chờ chi trả':4,'Email đặt phòng gửi thất bại':5,
                  'Hóa đơn quá hạn': 3, 'Yêu cầu thanh toán tiền mặt': 4, 'Chuyển khoản chờ xác nhận': 4,
                  'Hợp đồng đã hết hạn': 5, 'Điện nước chưa chốt': 6, 'Yêu cầu sửa chữa mới': 7,
                  'Cọc còn giữ sau bàn giao': 8, 'Lịch hẹn xem phòng mới': 9,
                  'Cập nhật kết quả xem phòng': 9, 'Hợp đồng sắp hết hạn': 10}
    tasks.sort(key=lambda task: 0 if task['icon'] == 'bi-tools' and task['badge_tone'] == 'danger'
               else priorities.get(task['title'], 11))
    upcoming = ViewingAppointment.objects.filter(
        appointment_date__range=(today, today + timedelta(days=6)),
        status__in=[ViewingAppointment.Status.CHO_XAC_NHAN, ViewingAppointment.Status.DA_XAC_NHAN]
    ).exclude(expired_pending_q()).exclude(outcome_due_q()).select_related('room').order_by('appointment_date', 'start_time', 'pk')
    return {
        **rooms, **reservation_overview(), 'today': today, 'period': period,
        'maintenance_count': open_maintenance.count(),
        'month_unpaid': month_unpaid,
        'month_collected': chart['total'], 'collection_chart': chart,
        'upcoming_appointments': list(upcoming[:4]), 'upcoming_count': upcoming.count(),
        'upcoming_until': today + timedelta(days=6),
        'overdue_count': len(overdue),
        'tasks': tasks, 'task_count': task_count,
        'task_overflow_count': max(task_count - len(tasks), 0),
    }

@owner_required
@never_cache
@require_GET
def dashboard(request):
    return render(request, 'reports/dashboard.html', _dashboard_context(request))


def _dashboard_context(request):
    from .services import build_report, report_period
    period, error = report_period(request.GET)
    return {**build_report(period), 'filter_error': error}


def _csv_cell(value):
    text = str(value or '')
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else text


@owner_required
@never_cache
@require_GET
def cashbook_csv(request):
    from .services import cashbook_rows, report_period
    try:
        period, _ = report_period(request.GET, strict=True)
    except ValueError as exc:
        return HttpResponse(str(exc), status=400)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="so-thu-coc-{period.year}-{period.month:02d}.csv"'
    response['Cache-Control'] = 'private, no-store'
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow(['Ngày', 'Nhóm', 'Nội dung', 'Hợp đồng', 'Phòng', 'Số tiền (đ)',
                     'Thu tiền mới (đ)', 'Chi tiền thực tế (đ)', 'Biến động nội bộ (đ)', 'Hình thức', 'Ghi chú'])
    for row in cashbook_rows(period):
        writer.writerow([row['date'].isoformat(), row['group'], _csv_cell(row['code']), row['contract'].display_code if row['contract'] else '',
            _csv_cell(row['room']), int(row['amount']), int(row['cash_in']), int(row['cash_out']),
            int(row['internal']), row['method'], _csv_cell(row['note'])])
    return response


@owner_required
@never_cache
@require_GET
def dashboard_excel(request):
    from .exports import report_excel
    from .services import build_report, report_period
    try:
        period, _ = report_period(request.GET, strict=True)
    except ValueError as exc:
        return HttpResponse(str(exc), status=400)
    return report_excel(build_report(period))
