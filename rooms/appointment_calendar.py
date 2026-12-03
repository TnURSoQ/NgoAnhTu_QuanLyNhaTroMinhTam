"""Month and day presentation for short viewing visits, rather than hotel stays."""
import calendar
from collections import defaultdict
from datetime import date
from types import SimpleNamespace

from django.core.paginator import Paginator
from django.utils import timezone
from django.urls import reverse

from .appointment_schedule import SLOT_STARTS, has_ended
from .models import Room, RoomReservation, ViewingAppointment as VA

STATUS_TONE = {
    VA.Status.CHO_XAC_NHAN: 'amber', VA.Status.DA_XAC_NHAN: 'mint', VA.Status.DA_XEM: 'sky',
    VA.Status.DA_CHOT: 'lavender', VA.Status.HUY: 'gray', VA.Status.HET_HAN: 'gray', VA.Status.KHONG_DEN: 'rose',
}
SHORT_SLOTS = {'sang': 'Sáng', 'chieu': 'Chiều', 'toi': 'Tối'}


def present(appointment):
    status = VA.Status.HET_HAN if appointment.status == VA.Status.CHO_XAC_NHAN and has_ended(appointment) else appointment.status
    appointment.calendar_status = status
    appointment.calendar_label = VA.Status(status).label
    appointment.tone = STATUS_TONE[status]
    appointment.short_time = appointment.start_time.strftime('%H:%M') if appointment.start_time else SHORT_SLOTS[appointment.slot]
    appointment.is_arrival = False
    appointment.detail_url = reverse('appointment_detail', args=[appointment.pk])
    return appointment


def arrival_items():
    """Expected arrivals are calendar entries, not viewing slots or holds."""
    tones = {'awaiting':'amber', 'pending':'amber', 'held':'lavender', 'arrived':'mint',
             'converted':'sky', 'cancelled':'gray', 'expired':'gray'}
    result = []
    for booking in RoomReservation.objects.filter(planned_arrival_at__isnull=False).select_related('room'):
        local = timezone.localtime(booking.planned_arrival_at)
        result.append(SimpleNamespace(pk=booking.pk, code=booking.code, room=booking.room, room_id=booking.room_id,
            appointment_date=local.date(), start_time=local.time().replace(tzinfo=None),
            visitor_name=booking.guest_name, visitor_phone=booking.phone, visitor_email=booking.email,
            calendar_status='arrival', calendar_label=booking.get_status_display(),
            tone=tones[booking.status], short_time=local.strftime('%H:%M'), is_arrival=True,
            needs_outcome=False, arrival_status=booking.status, detail_url=reverse('reservation_detail', args=[booking.pk])))
    return result


def calendar_context(params):
    today = timezone.localdate()
    error = ''
    try:
        selected = date.fromisoformat(params.get('calendar_date') or today.isoformat())
        if not 2000 <= selected.year <= 2100:
            raise ValueError
    except (ValueError, TypeError):
        selected, error = today, 'Ngày được chọn không hợp lệ. Đang hiển thị lịch hiện tại.'
    try:
        raw = params.get('calendar_month') or f'{selected:%Y-%m}'
        if len(raw) != 7:
            raise ValueError
        month = date.fromisoformat(raw + '-01')
        if not 2000 <= month.year <= 2100:
            raise ValueError
    except (ValueError, TypeError):
        month, error = today.replace(day=1), 'Tháng được chọn không hợp lệ. Đang hiển thị tháng hiện tại.'
    if (selected.year, selected.month) != (month.year, month.month):
        selected = month
    items = [present(a) for a in VA.objects.select_related('room').order_by('appointment_date', 'pk')]
    items.sort(key=lambda a: (a.appointment_date, a.start_time or SLOT_STARTS[a.slot][0], a.pk))
    counts = {'all': len(items), **{key: sum(a.calendar_status == key for a in items) for key in VA.Status.values}}
    counts['needs_outcome'] = sum(a.needs_outcome for a in items)
    counts['today'] = sum(a.appointment_date == today and a.calendar_status in
                          (VA.Status.CHO_XAC_NHAN, VA.Status.DA_XAC_NHAN) for a in items)
    arrivals = arrival_items()
    counts['today'] += sum(a.appointment_date == today and a.arrival_status in ('awaiting','pending','held','arrived') for a in arrivals)
    items.extend(arrivals)
    items.sort(key=lambda a: (a.appointment_date, a.start_time or SLOT_STARTS[a.slot][0], a.pk))
    status = params.get('status', '')
    if status not in (*VA.Status.values, 'needs_outcome', 'arrival'):
        status = ''
    q = params.get('q', '').strip()[:150]
    from accounts.text import normalize
    query, digits = normalize(q), ''.join(c for c in q if c.isdigit())
    rooms = list(Room.objects.order_by('floor', 'room_number'))
    try:
        room_id = int(params['room']) if params.get('room') else None
    except (ValueError, TypeError):
        room_id = None
    if room_id not in {room.pk for room in rooms}:
        room_id = None
    shown = [a for a in items if (not status or (a.needs_outcome if status == 'needs_outcome' else a.calendar_status == status))
              and (room_id is None or a.room_id == room_id)
              and (not q or query in normalize(' '.join((a.code, a.visitor_name, a.room.room_number, a.visitor_email)))
                   or digits and digits in a.visitor_phone)]
    by_day = defaultdict(list)
    for appointment in shown:
        by_day[appointment.appointment_date].append(appointment)
    weeks = []
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(month.year, month.month):
        weeks.append([{'date': day, 'in_month': day.month == month.month, 'is_today': day == today,
                       'is_selected': day == selected, 'events': by_day[day][:3], 'count': len(by_day[day]),
                       'extra': max(len(by_day[day]) - 3, 0), 'month': f'{day:%Y-%m}',
                       'valid_year': 2000 <= day.year <= 2100} for day in week])
    previous = date(month.year - 1, 12, 1) if month.month == 1 else month.replace(month=month.month - 1)
    following = date(month.year + 1, 1, 1) if month.month == 12 else month.replace(month=month.month + 1)
    list_mode = bool(q or status or room_id) and not params.get('calendar_date')
    return {'items': shown, 'counts': counts, 'status': status, 'q': q, 'today': today,
        'calendar_date': selected, 'calendar_items': by_day[selected], 'calendar_weeks': weeks,
        'calendar_month': month, 'month_value': f'{month:%Y-%m}', 'today_month': f'{today:%Y-%m}',
        'previous_month': f'{previous:%Y-%m}' if previous.year >= 2000 else '',
        'next_month': f'{following:%Y-%m}' if following.year <= 2100 else '',
        'calendar_error': error, 'calendar_rooms': rooms, 'room_id': room_id,
        'month_count': sum(a.appointment_date.year == month.year and a.appointment_date.month == month.month for a in shown),
        'status_choices': [*VA.Status.choices, ('needs_outcome', 'Chờ cập nhật kết quả'), ('arrival', 'Nhận phòng')],
        'status_legend': [{'key': key, 'label': label, 'tone': STATUS_TONE[key]} for key, label in VA.Status.choices] + [{'key':'arrival', 'label':'Nhận phòng'}],
        'list_mode': list_mode, 'results_page': Paginator(shown, 12).get_page(params.get('page'))}
