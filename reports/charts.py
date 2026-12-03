"""Chart series derived from the same read-only report figures as the tables."""
import calendar
from datetime import timedelta
from django.utils import timezone

from billing.models import Payment


def report_charts(report, payments):
    period = report['period']
    if period.daily:
        days = (period.last-period.first).days+1
        cash, bank = [0] * days, [0] * days
        for payment in payments:
            if payment.method == Payment.Method.TIEN_MAT:
                cash[(payment.paid_date-period.first).days] += int(payment.amount)
            elif payment.method == Payment.Method.CHUYEN_KHOAN:
                bank[(payment.paid_date-period.first).days] += int(payment.amount)
        labels = [f'{day.day}/{day.month}' for day in (period.first+timedelta(days=offset) for offset in range(days))]
    else:
        labels = [row['label'] if period.custom_start else f'Tháng {row["month"]}' for row in report['months']]
        cash = [int(row['cash']) for row in report['months']]
        bank = [int(row['bank']) for row in report['months']]

    stats = report['room_stats']
    invoice_totals = [0] * len(labels)
    if not period.daily:
        for row in report['issued']:
            issued_day=timezone.localtime(row['invoice'].created_at).date()
            invoice_group=(issued_day.year,issued_day.month) if period.custom_start else (row['invoice'].year,row['invoice'].month)
            for index,group in enumerate(report['months']):
                if (group['year'],group['month'])==invoice_group:
                    invoice_totals[index]+=int(row['invoice'].total_amount)
    today = report['today']
    observed = len(labels)
    if period.year == today.year and not period.custom_start:
        observed = today.day if period.month == today.month else today.month if not period.month else len(labels)
    # Future empty periods stay blank rather than suggesting a drop in collections.
    last_activity = max((index + 1 for index in range(len(labels))
                         if cash[index] or bank[index] or invoice_totals[index]), default=0)
    observed = max(observed, last_activity)
    return {
        'collections': {'labels': labels, 'cash': cash, 'bank': bank, 'invoice': invoice_totals,
                        'daily': period.daily, 'observed_count': observed},
        'debt': [{'label': row['label'], 'value': int(row['amount']), 'count': row['count']}
                 for row in report['aging']],
        'rooms': [{'label': label, 'value': stats[key]} for key, label in (
            ('dang_thue', 'Đang thuê'), ('trong', 'Phòng trống'), ('bao_tri', 'Đang sửa chữa'),('da_dat','Đã được đặt'))],
    }
