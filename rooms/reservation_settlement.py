"""Deposit cancellation and agreed outcomes; no bank transfer is initiated here."""
from decimal import Decimal
import hashlib

from django.core.exceptions import ValidationError
from django.core import signing
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import RoomReservation as Booking, ReservationEntry
from .reservation_policies import uses_cancellation_policy
from .appointment_schedule import lock_calendar


def net_forfeit(booking):
    amounts = dict(booking.entries.values('kind').annotate(total=Sum('amount')).values_list('kind', 'total'))
    return max(amounts.get('forfeit', 0) - amounts.get('restore', 0), 0)


def compensation_paid(booking):
    return booking.entries.filter(kind='compensate').aggregate(total=Sum('amount'))['total'] or Decimal(0)


def compensation_remaining(booking):
    return max(booking.compensation_due - compensation_paid(booking), 0)


def proposal_payload(booking):
    return {'booking':booking.pk, 'at':booking.review_proposed_at.isoformat() if booking.review_proposed_at else '',
            'refund':str(booking.review_refund_amount), 'principal':str(booking.review_principal_amount),
            'compensation':str(booking.review_compensation_amount),
            'note':hashlib.sha256(booking.review_note.encode()).hexdigest()}


def proposal_token(booking):
    return signing.dumps(proposal_payload(booking), salt='reservation-deposit-proposal', compress=True)


def available_principal(booking):
    from .reservations import balance
    return balance(booking) + net_forfeit(booking)


def open_review(booking, reason):
    from datetime import timedelta
    from .reservation_followup import REVIEW_HOURS
    booking.review_state, booking.review_reason = 'open', reason
    booking.review_opened_at = timezone.now()
    booking.review_due_at = booking.review_opened_at + timedelta(hours=REVIEW_HOURS)
    booking.settlement = 'review'


def adjust_principal(booking, refundable, owner=None, note=''):
    """Retain only an agreed principal amount; never retain overpayment or compensation."""
    from .reservations import balance
    available = available_principal(booking)
    keep = available - refundable
    if refundable < 0 or refundable != int(refundable) or keep < 0 or keep > booking.deposit_amount:
        raise ValidationError('Số tiền hoàn không hợp lệ; không được giữ lại tiền chuyển dư.')
    previous = net_forfeit(booking)
    delta = keep - previous
    if delta:
        ReservationEntry.objects.create(reservation=booking, kind='forfeit' if delta > 0 else 'restore',
            amount=abs(delta), created_by=owner, note=note)
    remaining = balance(booking)
    refunded = booking.entries.filter(kind='refund').exists()
    booking.settlement = 'refund_due' if remaining else 'settled' if keep and refunded else 'forfeited' if keep else 'refunded'


def cancellation_outcome(booking, *, actor, category, reason, was_held):
    from .reservations import balance
    if not uses_cancellation_policy(booking) or not was_held:
        booking.settlement = 'refund_due' if balance(booking) else 'unpaid'
        return 'Tiền đã nhận được đối chiếu để hoàn.' if balance(booking) else 'Chưa ghi nhận tiền cọc.'
    if actor is None:
        if category not in ('change_of_mind', 'support', 'owner_issue', 'exception'):
            raise ValidationError('Chọn trường hợp hủy đặt phòng và xác nhận điều kiện tiền cọc.')
        if category == 'change_of_mind':
            keep = min(booking.deposit_amount, balance(booking))
            adjust_principal(booking, balance(booking)-keep, note='Khách xác nhận đổi ý, hủy theo chính sách đã đồng ý. '+reason)
            return f'Khách xác nhận tự hủy do đổi ý. Khoản cọc được xử lý theo chính sách đã đồng ý; tiền chuyển dư vẫn được hoàn nếu có.'
    else:
        if category not in ('owner_fault', 'guest_request', 'exception'):
            raise ValidationError('Chọn trường hợp hủy đặt phòng.')
        if category == 'owner_fault':
            booking.compensation_due = max(booking.compensation_due, booking.deposit_amount)
            booking.settlement = 'refund_due' if balance(booking) else 'refunded'
            return 'Chủ trọ xác nhận không giao được phòng theo cam kết: hoàn tiền cọc và chi trả thêm khoản phạt cọc bằng tiền cọc đã thỏa thuận.'
    open_review(booking, reason)
    return 'Tiền cọc đang chờ đối chiếu. Chủ trọ sẽ phản hồi trong 48 giờ.'


@transaction.atomic
def request_review(pk, *, reason):
    from .reservations import notify, received
    lock_calendar()
    booking = Booking.objects.select_for_update().get(pk=pk)
    if booking.status not in ('cancelled', 'expired') or received(booking) <= 0:
        raise ValidationError('Chỉ đề nghị đối chiếu tiền cọc của lượt đã hủy hoặc hết hạn có khoản tiền đã nhận.')
    if booking.review_state in ('open', 'proposed', 'disputed'):
        raise ValidationError('Yêu cầu đang được xử lý. Bạn có thể liên hệ chủ trọ để bổ sung thông tin.')
    if not reason.strip() or len(reason.strip()) > 700:
        raise ValidationError('Nhập nội dung đề nghị đối chiếu, tối đa 700 ký tự.')
    open_review(booking, reason.strip())
    booking.save()
    notify(booking, 'Đã tiếp nhận đề nghị đối chiếu cọc', reason.strip())
    return booking


@transaction.atomic
def propose_resolution(pk, owner, *, resolution, refund_amount=0, note):
    from .reservations import _require_owner, notify
    _require_owner(owner)
    lock_calendar()
    booking = Booking.objects.select_for_update().get(pk=pk)
    if booking.status not in ('cancelled','expired') or booking.review_state not in ('open','proposed','disputed'):
        raise ValidationError('Lượt đặt không có đề nghị đối chiếu đang mở.')
    if not note.strip() or len(note.strip()) > 700:
        raise ValidationError('Nhập căn cứ và nội dung trao đổi, tối đa 700 ký tự.')
    available = available_principal(booking)
    if resolution in ('refund_full','owner_fault'):
        refund_amount = available
    elif resolution != 'proposal':
        raise ValidationError('Kết quả xử lý không hợp lệ.')
    if refund_amount < 0 or refund_amount != int(refund_amount) or refund_amount > available or available-refund_amount > booking.deposit_amount:
        raise ValidationError('Kiểm tra số tiền đề xuất hoàn; tiền chuyển dư phải được hoàn.')
    if resolution == 'owner_fault' and not booking.paid_at:
        raise ValidationError('Khoản chuyển chưa từng giữ phòng cần hoàn, không tự tính phạt cọc.')
    booking.review_refund_amount = refund_amount
    booking.review_principal_amount = available
    booking.review_compensation_amount = max(booking.compensation_due, booking.deposit_amount if resolution == 'owner_fault' else 0)
    booking.review_note, booking.review_proposed_at = note.strip(), timezone.now()
    booking.review_decided_by = owner
    booking.review_responded_at = None
    if refund_amount == available:
        # Returning all remaining principal never requires a waiver from the guest.
        adjust_principal(booking, refund_amount, owner, note.strip())
        booking.compensation_due = booking.review_compensation_amount
        booking.review_state = 'resolved'
        title = 'Đã chấp thuận hoàn cọc'
        message = 'Đã chấp thuận hoàn toàn bộ tiền cọc còn phải xử lý. '+note.strip()
    else:
        booking.review_state, booking.settlement = 'proposed', 'review'
        title, message = 'Đề xuất xử lý tiền cọc', 'Vui lòng mở trang tra cứu để xem nội dung và gửi phản hồi. '+note.strip()
    booking.review_due_at = None
    from .reservation_followup import prepare_payout
    prepare_payout(booking)
    booking.save()
    notify(booking, title, message, owner)
    return booking


@transaction.atomic
def respond_resolution(pk, *, accept, note='', token=''):
    from .reservations import notify
    lock_calendar()
    booking = Booking.objects.select_for_update().get(pk=pk)
    responded_at = timezone.now()
    if booking.review_state != 'proposed':
        raise ValidationError('Đề xuất đã được cập nhật hoặc đã có phản hồi. Hãy tải lại thông tin.')
    if accept:
        try:
            valid = signing.loads(token, salt='reservation-deposit-proposal') == proposal_payload(booking)
        except (signing.BadSignature, ValueError, TypeError):
            valid = False
        if not valid:
            raise ValidationError('Đề xuất đã được cập nhật. Hãy tải lại và kiểm tra số tiền trước khi xác nhận.')
        # Amounts are rechecked against the ledger; no stale or excessive proposal can settle.
        if available_principal(booking) != booking.review_principal_amount:
            raise ValidationError('Số tiền cọc đã thay đổi. Chủ trọ cần cập nhật đề xuất trước khi bạn xác nhận.')
        adjust_principal(booking, booking.review_refund_amount, note='Khách đồng ý đề xuất: '+booking.review_note)
        booking.compensation_due = max(booking.compensation_due, booking.review_compensation_amount)
        booking.review_state = 'resolved'
        booking.review_due_at = None
        title, message = 'Đã xác nhận kết quả đối chiếu', 'Bạn đã đồng ý kết quả đối chiếu tiền cọc.'
    else:
        if not note.strip() or len(note.strip()) > 700:
            raise ValidationError('Nhập nội dung cần trao đổi thêm, tối đa 700 ký tự.')
        booking.review_state = 'disputed'
        from datetime import timedelta
        from .reservation_followup import REVIEW_HOURS
        booking.review_due_at = responded_at+timedelta(hours=REVIEW_HOURS)
        title, message = 'Khách đề nghị trao đổi thêm về tiền cọc', note.strip()
    booking.review_responded_at = responded_at
    from .reservation_followup import prepare_payout
    prepare_payout(booking)
    booking.save()
    notify(booking, title, message)
    return booking


@transaction.atomic
def record_compensation(pk, owner, *, amount, reference, note, beneficiary_bank='', beneficiary_account='', beneficiary_name=''):
    from .reservations import _require_owner, notify
    _require_owner(owner)
    lock_calendar()
    booking = Booking.objects.select_for_update().get(pk=pk)
    if amount <= 0 or amount != int(amount) or amount > compensation_remaining(booking):
        raise ValidationError('Số tiền phải dương và không vượt khoản phạt cọc còn phải trả.')
    reference = reference.strip().upper()
    if not reference or len(reference) > 150 or not note.strip() or len(note.strip()) > 700:
        raise ValidationError('Nhập mã chuyển khoản thực tế và nội dung đối chiếu.')
    if ReservationEntry.objects.filter(kind__in=['refund','compensate'], reference=reference).exists():
        raise ValidationError('Mã chuyển khoản chi đã được ghi nhận; không ghi lại lần nữa.')
    ReservationEntry.objects.create(reservation=booking, kind='compensate', amount=amount,
        reference=reference, note=note.strip(), created_by=owner,
        beneficiary_bank=beneficiary_bank or booking.refund_bank, beneficiary_account=beneficiary_account or booking.refund_account,
        beneficiary_name=beneficiary_name or booking.refund_holder)
    notify(booking, 'Đã ghi nhận chi trả phạt cọc', 'Đã ghi nhận khoản phạt cọc chi trả riêng; không khấu trừ vào tiền cọc phải hoàn.', owner)
    return booking
