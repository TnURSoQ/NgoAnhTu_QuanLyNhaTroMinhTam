"""Current operating figures and an accessible SVG shared with the daily printout."""
import calendar
import math
from collections import defaultdict

from django.db.models import Case, Count, Q, When
from django.utils import timezone

from billing.models import Payment
from rooms.models import Room, RoomReservation


def _money(value):
    return f'{int(value):,}'.replace(',', '.') + ' đ'


def _axis_label(value):
    divisor, unit = (1000000000, ' tỷ') if value >= 1000000000 else (1000000, ' tr') if value >= 1000000 else (1000, ' nghìn') if value >= 1000 else (1, '')
    return f'{value / divisor:g}'.replace('.', ',') + unit


def collection_chart(payments, period, today):
    days = calendar.monthrange(period.year, period.month)[1]
    cash, bank = [0] * days, [0] * days
    for payment in payments:
        target = cash if payment.method == Payment.Method.TIEN_MAT else bank
        target[payment.paid_date.day - 1] += int(payment.amount)
    total = [a + b for a, b in zip(cash, bank)]
    observed = days if period.last < today else today.day if period.first <= today else 0
    observed = max(observed, max((i + 1 for i, value in enumerate(total) if value), default=0))
    chart = {'cash': sum(cash), 'bank': sum(bank), 'total': sum(total), 'has_activity': any(total),
             'future': not observed, 'days': days, 'points': [], 'ticks': [], 'labels': []}
    maximum = max(total)
    rough = (maximum or 1) / 4
    power = 10 ** math.floor(math.log10(rough))
    step = max(1, next(n * power for n in (1, 2, 2.5, 5, 10) if n * power >= rough))
    tick_count = max(1, math.ceil(maximum / step))
    ceiling = step * tick_count
    left, right, top, bottom = 76, 700, 22, 218
    stride = (right - left) / (days - 1)
    for tick in range(tick_count + 1):
        y = round(bottom - tick / tick_count * (bottom - top), 2)
        chart['ticks'].append({'y': y, 'text_y': y + 4,
                               'label': _axis_label(step * tick) if maximum or tick == 0 else ''})
    path = []
    for index in range(days):
        x = round(left + index * stride, 2)
        y = round(bottom - total[index] / ceiling * (bottom - top), 2)
        if index < observed:
            path.append(f'{x},{y}')
            chart['points'].append({'x': x, 'y': y, 'hit_x': max(left, x - stride / 2),
                'hit_width': min(right, x + stride / 2) - max(left, x - stride / 2),
                'show_dot': bool(total[index]) or index == observed - 1,
                'tip': f'{index + 1:02d}/{period.month:02d}/{period.year}\nTiền mặt: {_money(cash[index])}\nChuyển khoản: {_money(bank[index])}\nTổng thu: {_money(total[index])}'})
        if index == 0 or index == days - 1 or (index + 1) % 5 == 0 and index < days - 3:
            chart['labels'].append({'x': x, 'label': f'{index + 1:02d}'})
    chart['line'] = 'M' + ' L'.join(path) if path else ''
    chart['area'] = (f'M{left},{bottom} L' + ' L'.join(path)
                     + f' L{chart["points"][-1]["x"]},{bottom} Z') if path else ''
    return chart


def room_overview():
    stats = {key: 0 for key in Room.Status.values}
    stats['da_dat']=0
    floors = defaultdict(lambda: {**{key:0 for key in Room.Status.values},'da_dat':0})
    for room in Room.objects.all():
        key='da_dat' if room.is_reserved else room.status
        stats[key]+=1
        floors[room.floor_id][key]+=1
    total = sum(stats.values())
    status_rows = []
    for key, label, color in [('dang_thue', 'Đang thuê', 'occupied'), ('trong', 'Còn trống', 'vacant'), ('bao_tri', 'Đang sửa chữa', 'repair'),('da_dat','Đã được đặt','reserved')]:
        status_rows.append({'key': key, 'label': label, 'color': color, 'count': stats[key],
                            'pct': round(stats[key] * 100 / total, 1) if total else 0})
    floor_rows = []
    for floor, counts in sorted(floors.items()):
        count = sum(counts.values())
        floor_rows.append({'floor': floor, 'total': count, 'empty': counts['trong'],
                           'occupied': counts['dang_thue'], 'repair': counts['bao_tri'],
                           'empty_pct': round(counts['trong'] * 100 / count, 1)})
    return {'rooms_total': total, 'rooms_empty': stats['trong'], 'rooms_occupied': stats['dang_thue'],
            'occupancy_pct': round(stats['dang_thue'] * 100 / total, 1) if total else 0,
            'room_status_rows': status_rows, 'floor_rows': floor_rows}


def reservation_overview():
    """Show current bookings without changing their state on a dashboard request."""
    from rooms.reservations import active_q

    now = timezone.now()
    current = RoomReservation.objects.filter(
        active_q(now) | Q(status=RoomReservation.Status.PENDING, payment_deadline__gt=now)
    )
    counts = current.aggregate(
        held=Count('pk', filter=Q(status=RoomReservation.Status.HELD)),
        arrived=Count('pk', filter=Q(status=RoomReservation.Status.ARRIVED)),
        pending=Count('pk', filter=Q(status=RoomReservation.Status.PENDING)),
    )
    bookings = current.select_related('room').order_by(
        Case(When(status=RoomReservation.Status.HELD, then=0),
             When(status=RoomReservation.Status.ARRIVED, then=1), default=2),
        'hold_until', 'payment_deadline', 'pk',
    )
    return {'reservation_counts': counts, 'reservation_count': sum(counts.values()),
            'overview_reservations': list(bookings[:4])}


