"""Safe owner retries of current reservation notifications."""
from datetime import timedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import ReservationEvent


def is_current(record):
    b=record.reservation
    now=timezone.now()
    if record.title=='Đề xuất xử lý tiền cọc':
        latest=b.events.filter(title=record.title).order_by('-pk').values_list('pk',flat=True).first()
        return b.review_state=='proposed' and record.pk==latest
    if record.title=='Chờ duyệt thời hạn':
        return b.status=='awaiting' and bool(b.approval_deadline and b.approval_deadline>now)
    if record.title=='Đã duyệt thời hạn nhận phòng':
        return b.status=='pending' and bool(b.payment_deadline and b.payment_deadline>now)
    if record.title=='Đã tiếp nhận yêu cầu đổi ngày nhận phòng':
        return b.status=='held' and b.change_status=='requested' and b.hold_until>now
    if record.title=='Đã giữ phòng':
        return b.status in ('held','arrived') and not (b.change_status=='approved' and b.change_decided_at and record.created_at<=b.change_decided_at)
    if record.title in ('Đã duyệt đổi ngày nhận phòng','Không chấp thuận đổi ngày nhận phòng'):
        return b.status=='held'
    if record.title in ('Đã tạo yêu cầu đặt phòng','Đã nhận một phần cọc'):
        return b.status=='pending'
    if record.title=='Hết thời gian thanh toán':
        return b.status not in ('held','arrived','converted')
    return True


@transaction.atomic
def retry_email(booking_id, event_id, owner):
    from .reservations import _require_owner, send_reservation_emails
    from .appointment_emails import configuration_problem, preview_mode
    _require_owner(owner)
    record=ReservationEvent.objects.select_for_update().select_related('reservation').filter(pk=event_id,reservation_id=booking_id).first()
    if not record:
        raise ValidationError('Không tìm thấy thông báo trong lượt đặt này.')
    if record.email_sent_at:
        raise ValidationError('Thông báo đã gửi thành công.')
    if not is_current(record):
        raise ValidationError('Thông báo đã có thông tin mới hơn hoặc đã hết hiệu lực.')
    if preview_mode() or configuration_problem():
        raise ValidationError('Cần kiểm tra cấu hình email trước khi gửi lại.')
    if record.reservation.email.lower().endswith(('@example.com','@example.org','@example.net')):
        raise ValidationError('Cần cập nhật địa chỉ email nhận được thư.')
    if record.delivery_state=='sending' or (record.email_attempted_at and record.email_attempted_at>timezone.now()-timedelta(seconds=60)):
        raise ValidationError('Vui lòng chờ ít nhất một phút trước khi gửi lại.')
    record.email_attempts=0
    record.email_error_code=''
    record.email_claimed_at=None
    # Reserve this request immediately, even when the task runs after commit.
    record.email_attempted_at=timezone.now()
    record.save(update_fields=['email_attempts','email_error_code','email_claimed_at','email_attempted_at'])
    transaction.on_commit(lambda:send_reservation_emails(event_ids=[record.pk]),robust=True)


def delivery_error(exc):
    import smtplib
    if isinstance(exc,smtplib.SMTPAuthenticationError):return 'authentication'
    if isinstance(exc,smtplib.SMTPRecipientsRefused):return 'recipient'
    if isinstance(exc,(OSError,smtplib.SMTPConnectError,smtplib.SMTPServerDisconnected)):return 'connection'
    return 'delivery'
