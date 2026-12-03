"""SePay HMAC verification and receipt reconciliation. No provider secret enters HTML."""
import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.urls import reverse

from accounts.money import MAX_MONEY
from accounts.permissions import is_owner
from .models import BankAccount, Invoice, Payment, PaymentNotice, SePayTransaction, TransferIntent
from .services import record_payment

CODE_PATTERN = re.compile(r'(?<![A-Z0-9])MT[0-9A-F]{20}(?![A-Z0-9])')
BOOKING_PATTERN = re.compile(r'(?<![A-Z0-9])DP[0-9A-F]{20}(?![A-Z0-9])')


def enabled():
    return settings.SEPAY_MODE in ('sandbox', 'live')


def is_mb(value):
    return re.sub(r'[^a-z0-9]', '', value.lower()) in ('mb', 'mbbank', 'mbbanking', '970422')


def verify_signature(body, timestamp, signature):
    secret = settings.SEPAY_WEBHOOK_SECRET
    if not secret or not re.fullmatch(r'[0-9]{10}', timestamp):
        return False
    if abs(time.time() - int(timestamp)) > 300:
        return False
    expected = 'sha256=' + hmac.new(secret.encode(), timestamp.encode() + b'.' + body,
                                    hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def checkout_context(invoice, remaining):
    account = BankAccount.objects.first()
    context = {'bank_account': account, 'payment_automatic': enabled(), 'payment_remaining': max(remaining, 0),
               'payment_ready': False, 'payment_setup_message': '', 'payment_qr_url': '',
               'payment_success_title': 'Đã thanh toán đủ'}
    if invoice and remaining <= 0 and invoice.total_amount > 0:
        by_method = {row['method']: row['total'] for row in invoice.payments.active().values('method').annotate(total=Sum('amount'))}
        if by_method.get(Payment.Method.CHUYEN_KHOAN, 0) >= invoice.total_amount:
            context['payment_success_title'] = 'Chuyển khoản thành công'
        elif by_method.get(Payment.Method.TIEN_MAT, 0) >= invoice.total_amount:
            context['payment_success_title'] = 'Đã thanh toán bằng tiền mặt'
    if not account:
        context['payment_setup_message'] = 'Chủ trọ chưa cập nhật thông tin chuyển khoản.'
    elif not is_mb(account.bank_name) or not re.fullmatch(r'[0-9]{1,19}', account.account_number):
        context['payment_setup_message'] = 'Chủ trọ cần kiểm tra lại tài khoản MB Bank nhận thanh toán.'
    elif not enabled() and invoice and remaining > 0:
        # Local QR works before webhook deployment. Never simulate a receipt.
        context.update(payment_ready=True, transfer_content=f'HD{invoice.pk} P{invoice.contract.room.room_number}')
        if not re.fullmatch(r'[A-Za-z0-9 ]{1,25}', context['transfer_content']):
            context['transfer_content'] = f'HD{invoice.pk}'
        context['payment_qr_url'] = reverse('my_payment_qr', args=[invoice.pk])
    elif enabled() and not settings.SEPAY_WEBHOOK_SECRET:
        context['payment_setup_message'] = 'Chuyển khoản tự động chưa được cấu hình. Vui lòng liên hệ chủ trọ.'
    elif enabled() and invoice and remaining > 0:
        intent, _ = TransferIntent.objects.get_or_create(
            invoice=invoice, mode=settings.SEPAY_MODE, account_number=account.account_number,
            defaults={'code': 'MT' + secrets.token_hex(10).upper()})
        context.update(payment_ready=True, transfer_content=intent.code)
        context['payment_qr_url'] = reverse('my_payment_qr', args=[invoice.pk])
    return context


def _text(payload, key, limit, *, required=False):
    value = payload.get(key) or ''
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValidationError(f'Trường {key} không hợp lệ.')
    return value.strip()


def parse_event(payload):
    if not isinstance(payload, dict):
        raise ValidationError('Dữ liệu phải là một đối tượng JSON.')
    event_id = payload.get('id')
    if type(event_id) is not int or not 0 < event_id <= 9223372036854775807:
        raise ValidationError('Mã giao dịch không hợp lệ.')
    raw_amount = payload.get('transferAmount')
    try:
        amount = Decimal(str(raw_amount))
        if not amount.is_finite() or amount <= 0 or amount != amount.to_integral_value() or amount >= 10**18:
            raise ValueError
    except (InvalidOperation, ValueError):
        raise ValidationError('Số tiền giao dịch không hợp lệ.')
    date_value = _text(payload, 'transactionDate', 40, required=True)
    try:
        occurred_at = datetime.fromisoformat(date_value)
    except ValueError:
        raise ValidationError('Thời gian giao dịch không hợp lệ.')
    if timezone.is_naive(occurred_at):
        occurred_at = timezone.make_aware(occurred_at, ZoneInfo('Asia/Ho_Chi_Minh'))
    direction = _text(payload, 'transferType', 10, required=True)
    if direction not in ('in', 'out'):
        raise ValidationError('Loại giao dịch không hợp lệ.')
    return dict(transaction_id=event_id, amount=amount, transaction_date=occurred_at,
                account_number=_text(payload, 'accountNumber', 50, required=True),
                reference_code=_text(payload, 'referenceCode', 150),
                content=_text(payload, 'content', 10000), direction=direction,
                gateway=_text(payload, 'gateway', 100, required=True),
                code=_text(payload, 'code', 200), sub_account=_text(payload, 'subAccount', 100))


@transaction.atomic
def receive_event(payload):
    values = parse_event(payload)
    from rooms.appointment_schedule import lock_calendar
    lock_calendar()
    direction, gateway, code, sub_account = (values.pop(k) for k in ('direction', 'gateway', 'code', 'sub_account'))
    mode = settings.SEPAY_MODE
    # A bank reference is also unique, even if the provider assigns another event ID.
    existing = SePayTransaction.objects.select_for_update().filter(mode=mode, transaction_id=values['transaction_id']).first()
    if not existing and values['reference_code']:
        existing = SePayTransaction.objects.select_for_update().filter(
            mode=mode, account_number=values['account_number'], reference_code=values['reference_code']).first()
    if existing:
        if existing.amount != values['amount'] or existing.account_number != values['account_number']:
            raise ValidationError('Giao dịch trùng mã nhưng khác thông tin, cần đối soát.')
        return existing
    event, created = SePayTransaction.objects.get_or_create(mode=mode, transaction_id=values['transaction_id'],
                                                           defaults={**values, 'payload': payload})
    if not created:
        return event
    account = BankAccount.objects.select_for_update().first()
    if direction != 'in' or sub_account or not account or not is_mb(gateway) or not is_mb(account.bank_name) or account.account_number != event.account_number:
        event.status = SePayTransaction.Status.IGNORED
        event.reason = 'Không phải tiền vào tài khoản MB chính đang nhận thanh toán.'
    else:
        # Require one exact reference. Never guess a room, amount or tenant name.
        reference_text = (code + ' ' + event.content).upper()
        candidates = set(CODE_PATTERN.findall(reference_text))
        booking_codes = set(BOOKING_PATTERN.findall(reference_text))
        if booking_codes:
            from rooms.models import RoomReservation
            from rooms.reservations import apply_bank_event
            booking = (RoomReservation.objects.filter(code__in=booking_codes,
                       receiver_account=event.account_number).first()
                       if len(booking_codes) == 1 and not candidates and mode == 'live' else None)
            if not booking:
                event.reason = 'Không xác định được duy nhất một yêu cầu đặt phòng Live đúng tài khoản nhận.'
            elif event.transaction_date > timezone.now() + timedelta(minutes=5):
                event.reason = 'Thời gian giao dịch ở tương lai, cần kiểm tra.'
            elif event.transaction_date < booking.created_at - timedelta(minutes=5):
                event.reason = 'Giao dịch có trước yêu cầu đặt phòng, cần kiểm tra.'
            else:
                event.reservation = booking
                event.save(update_fields=['reservation'])
                apply_bank_event(event)
            event.save()
            return event
        intent = (TransferIntent.objects.filter(mode=mode, account_number=event.account_number,
                                               code__in=candidates).first() if len(candidates) == 1 else None)
        if not intent:
            event.reason = 'Không tìm thấy một mã thanh toán hợp lệ duy nhất.'
        else:
            invoice = Invoice.objects.select_for_update().get(pk=intent.invoice_id)
            event.invoice = invoice
            remaining = invoice.total_amount - invoice.total_paid()
            if (event.transaction_date > timezone.now() + timedelta(minutes=5)
                    or timezone.localtime(event.transaction_date).date() > timezone.localdate()):
                event.reason = 'Thời gian giao dịch ở tương lai, cần kiểm tra.'
            elif event.transaction_date < intent.created_at - timedelta(minutes=5):
                event.reason = 'Giao dịch có trước thời điểm tạo mã thanh toán.'
            elif invoice.payment_notices.filter(status=PaymentNotice.Status.CHO_XAC_NHAN, method=Payment.Method.CHUYEN_KHOAN).exists():
                event.reason = 'Có thông báo chuyển khoản cũ đang chờ xác nhận, cần đối soát trước.'
            elif remaining <= 0:
                event.reason = 'Hóa đơn đã thu đủ trước khi nhận giao dịch này.'
            elif event.amount > remaining or event.amount > MAX_MONEY:
                event.reason = 'Số tiền chuyển vượt số còn nợ; cần xử lý tiền dư trước khi ghi nhận.'
            else:
                event.payment = record_payment(invoice, amount=event.amount,
                    paid_date=timezone.localtime(event.transaction_date).date(), method=Payment.Method.CHUYEN_KHOAN,
                    note=f'SePay #{event.transaction_id} · {event.reference_code} · {intent.code}')
                event.status = SePayTransaction.Status.PAID
                event.reason = 'Đã đối chiếu mã hóa đơn và ghi nhận tiền vào.'
                event.processed_at = timezone.now()
                _close_cash_requests_if_paid(invoice)
    event.save()
    return event


@transaction.atomic
def resolve_event(event_id, *, owner, action, note, invoice_id=None):
    if not is_owner(owner):
        raise ValidationError('Chỉ chủ trọ được đối soát giao dịch.')
    event = SePayTransaction.objects.select_for_update().get(pk=event_id, mode=settings.SEPAY_MODE)
    if event.reservation_id:
        raise ValidationError('Giao dịch cọc đặt phòng phải xử lý trong chi tiết đặt phòng, không gán vào hóa đơn.')
    if event.status != SePayTransaction.Status.REVIEW or event.payment_id:
        raise ValidationError('Giao dịch này đã được xử lý.')
    note = note.strip()
    if not note or len(note) > 1000:
        raise ValidationError('Nhập ghi chú đối soát từ 1 đến 1.000 ký tự.')
    if action == 'record':
        try:
            invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
        except (Invoice.DoesNotExist, ValueError, TypeError):
            raise ValidationError('Chọn hóa đơn cần ghi nhận.')
        if invoice.payment_notices.filter(status=PaymentNotice.Status.CHO_XAC_NHAN, method=Payment.Method.CHUYEN_KHOAN).exists():
            raise ValidationError('Xử lý thông báo chuyển khoản cũ trước để tránh ghi nhận hai lần.')
        event.payment = record_payment(invoice, amount=event.amount,
            paid_date=timezone.localtime(event.transaction_date).date(), method=Payment.Method.CHUYEN_KHOAN,
            note=f'Đối soát SePay #{event.transaction_id}: {note}', recorded_by=owner)
        event.invoice = invoice
        event.status = SePayTransaction.Status.PAID
        _close_cash_requests_if_paid(invoice)
    elif action == 'dismiss':
        event.status = SePayTransaction.Status.IGNORED
    else:
        raise ValidationError('Thao tác đối soát không hợp lệ.')
    event.resolution_note = note
    event.processed_by = owner
    event.processed_at = timezone.now()
    event.save()
    return event


def _close_cash_requests_if_paid(invoice):
    if invoice.total_paid() >= invoice.total_amount:
        invoice.payment_notices.filter(method=Payment.Method.TIEN_MAT, status=PaymentNotice.Status.CHO_XAC_NHAN).update(
            status=PaymentNotice.Status.TU_CHOI, reject_reason='Hóa đơn đã được thanh toán đủ bằng chuyển khoản.',
            processed_at=timezone.now())
