"""Direct room reservations. Only verified bank events may create deposit credit."""
from datetime import timedelta
from decimal import Decimal
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum, Max, Case, When
from django.utils import timezone

from .appointment_schedule import lock_calendar
from .models import Contract, DepositEntry, Room, RoomReservation as Booking, ReservationEntry, ReservationEvent
from .reservation_policies import (POLICY, POLICY_VERSION, POLICY_SECTIONS, uses_cancellation_policy,
                                   LEGACY_POLICY, LEGACY_POLICY_VERSION)

DEPOSIT = 300000


def notify(booking, title, message, actor=None):
    notice = event(booking, title, message, actor)
    transaction.on_commit(lambda: send_reservation_emails(event_ids=[notice.pk]), robust=True)
    return notice


def active_q(now=None):
    return Q(status=Booking.Status.ARRIVED) | Q(status=Booking.Status.HELD, hold_until__gt=now or timezone.now())


def active_for_room(room):
    return room.reservations.filter(active_q()).first()


def event(booking, title, message, actor=None):
    return ReservationEvent.objects.create(reservation=booking, title=title, message=message, actor=actor)


def balance(booking):
    values = dict(booking.entries.values('kind').annotate(total=Sum('amount')).values_list('kind', 'total'))
    return values.get('receive', Decimal(0)) + values.get('restore', Decimal(0)) - sum(values.get(k, Decimal(0)) for k in ('refund', 'apply', 'forfeit'))


def received(booking):
    return booking.entries.filter(kind='receive').aggregate(total=Sum('amount'))['total'] or Decimal(0)


def _expire_locked(booking):
    now = timezone.now()
    if booking.status == Booking.Status.AWAITING and (booking.approval_deadline <= now or booking.planned_arrival_at <= now):
        booking.status = Booking.Status.EXPIRED
        booking.close_reason = 'approval_timeout'
        booking.closed_at = now
        booking.save(update_fields=['status', 'close_reason', 'closed_at'])
        notify(booking, 'Hết hạn duyệt thời hạn', 'Yêu cầu chưa được duyệt trước hạn. Bạn có thể chọn phòng và gửi yêu cầu mới.')
        return True
    if booking.status == Booking.Status.PENDING and booking.payment_deadline <= now:
        booking.status = Booking.Status.EXPIRED
        booking.close_reason = 'payment_timeout'
        booking.closed_at = now
        booking.settlement = 'refund_due' if balance(booking) else 'unpaid'
        from .reservation_followup import prepare_payout
        prepare_payout(booking)
        booking.save(update_fields=['status', 'close_reason', 'closed_at', 'settlement','payout_approved_at','payout_due_at'])
        notify(booking, 'Hết thời gian thanh toán', 'Yêu cầu chưa nhận đủ cọc. Phòng không bị giữ bởi yêu cầu này.')
        return True
    if booking.status == Booking.Status.HELD and booking.hold_until <= now:
        amount = balance(booking)
        if uses_cancellation_policy(booking):
            from .reservation_settlement import open_review
            open_review(booking, 'Quá hạn nhận phòng; cần liên hệ khách và đối chiếu nguyên nhân trước khi xử lý tiền cọc.')
        elif amount:
            ReservationEntry.objects.create(reservation=booking, kind='forfeit', amount=amount,
                note='Quá hạn nhận phòng, không hủy và chưa được ghi nhận đến theo chính sách đã đồng ý.')
        booking.status = Booking.Status.EXPIRED
        if not uses_cancellation_policy(booking):
            booking.settlement = 'forfeited'
        booking.close_reason = 'arrival_timeout'
        booking.closed_at = now
        if booking.change_status == 'requested':
            booking.change_status = 'closed'
            booking.change_decided_at = now
        booking.save()
        notify(booking, 'Hết hạn giữ phòng', 'Thời hạn giữ phòng đã kết thúc. Vui lòng liên hệ chủ trọ để giải quyết tiền cọc.')
        return True
    return False


@transaction.atomic
def expire_reservations(*, room_id=None, limit=200):
    now = timezone.now()
    due = Booking.objects.filter(Q(status='pending', payment_deadline__lte=now) |
                                 Q(status='awaiting', approval_deadline__lte=now) |
                                 Q(status='awaiting', planned_arrival_at__lte=now) |
                                 Q(status='held', hold_until__lte=now)).order_by(Case(When(status='held',then=0),default=1),'pk')
    if room_id is not None:
        due = due.filter(room_id=room_id)
    if not due.exists():
        return 0
    lock_calendar()
    return sum(_expire_locked(item) for item in due.select_for_update()[:limit])


@transaction.atomic
def create_reservation(room, *, guest_name, phone, email, client_key='', accepted=False, planned_arrival_at=None):
    lock_calendar()
    room = Room.objects.select_for_update().get(pk=room.pk)
    expire_reservations(room_id=room.pk)
    if not accepted:
        raise ValidationError('Bạn cần đọc và đồng ý chính sách đặt phòng.')
    if room.status != Room.Status.TRONG or room.contracts.filter(status='hieu_luc').exists() or active_for_room(room):
        raise ValidationError('Phòng đã có người thuê hoặc đã được đặt. Vui lòng chọn phòng khác.')
    recent = Booking.objects.filter(created_at__gte=timezone.now()-timedelta(minutes=15))
    if recent.filter(phone=phone).count() >= 3 or client_key and recent.filter(client_key=client_key).count() >= 10:
        raise ValidationError('Bạn đã gửi nhiều yêu cầu liên tiếp. Vui lòng chờ 15 phút hoặc liên hệ chủ trọ.')
    now = timezone.now()
    if planned_arrival_at is not None:
        if timezone.is_naive(planned_arrival_at) or not now < planned_arrival_at <= now + timedelta(days=7):
            raise ValidationError('Ngày giờ nhận phòng phải trong tương lai và không quá 7 ngày.')
    needs_approval = planned_arrival_at and planned_arrival_at > now + timedelta(days=3)
    booking = Booking.objects.create(room=room, guest_name=guest_name, phone=phone, email=email,
        client_key=client_key, deposit_amount=DEPOSIT, quoted_monthly_rent=room.price,
        policy_version=POLICY_VERSION if planned_arrival_at else LEGACY_POLICY_VERSION,
        policy_snapshot=POLICY if planned_arrival_at else LEGACY_POLICY,
        planned_arrival_at=planned_arrival_at,
        status='awaiting' if needs_approval else 'pending',
        approval_deadline=now+timedelta(hours=24) if needs_approval else None,
        approved_at=None if needs_approval else now, payment_opened_at=None if needs_approval else now,
        payment_deadline=None if needs_approval else min(now+timedelta(minutes=30), planned_arrival_at or now+timedelta(minutes=30)))
    from billing.models import BankAccount
    account = BankAccount.objects.first()
    if account:
        booking.receiver_account = account.account_number
        booking.receiver_name = account.account_holder
        booking.save(update_fields=['receiver_account', 'receiver_name'])
    if needs_approval:
        notify(booking, 'Chờ duyệt thời hạn', 'Yêu cầu nhận phòng sau hơn 3 ngày đang chờ chủ trọ duyệt trong 24 giờ. Chưa chuyển cọc; phòng chưa được giữ.')
    else:
        event(booking, 'Đã tạo yêu cầu đặt phòng', 'Chỉ giữ phòng sau khi hệ thống nhận đủ cọc chuyển khoản hợp lệ.')
    return booking


def _require_owner(owner):
    from accounts.permissions import is_owner
    if not owner or not is_owner(owner):
        raise ValidationError('Chỉ chủ trọ được thực hiện thao tác này.')


@transaction.atomic
def approve_arrival(pk, owner):
    _require_owner(owner)
    lock_calendar()
    booking = Booking.objects.select_for_update().select_related('room').get(pk=pk)
    _expire_locked(booking)
    if booking.status != 'awaiting':
        raise ValidationError('Yêu cầu không còn chờ duyệt thời hạn.')
    if booking.room.status != Room.Status.TRONG or booking.room.contracts.filter(status='hieu_luc').exists() or active_for_room(booking.room):
        raise ValidationError('Phòng đã có người thuê hoặc đã được đặt. Hãy hủy yêu cầu và thông báo cho khách.')
    from billing.models import BankAccount
    account = BankAccount.objects.first()
    if account:
        booking.receiver_account, booking.receiver_name = account.account_number, account.account_holder
    now = timezone.now()
    booking.status, booking.approved_at, booking.approved_by = 'pending', now, owner
    booking.payment_opened_at = now
    booking.payment_deadline = min(now + timedelta(minutes=30), booking.planned_arrival_at)
    booking.save()
    notify(booking, 'Đã duyệt thời hạn nhận phòng',
           f'Đã chấp thuận nhận phòng lúc {timezone.localtime(booking.planned_arrival_at):%H:%M %d/%m/%Y}. '
           'Phòng chỉ được giữ khi nhận đủ cọc. Vui lòng thanh toán trong thời hạn được ghi bên dưới.', owner)
    return booking


@transaction.atomic
def request_arrival_change(pk, *, change_arrival_at, reason):
    lock_calendar()
    booking = Booking.objects.select_for_update().get(pk=pk)
    _expire_locked(booking)
    if not booking.can_request_arrival_change:
        raise ValidationError('Chỉ gửi một yêu cầu đổi ngày khi lượt giữ phòng còn hạn.')
    now = timezone.now()
    if (timezone.is_naive(change_arrival_at) or not now < change_arrival_at <= booking.paid_at + timedelta(days=7)
            or change_arrival_at == (booking.planned_arrival_at or booking.hold_until)):
        raise ValidationError('Chọn ngày giờ mới trong tương lai, khác lịch cũ và không quá 7 ngày từ lúc nhận đủ cọc.')
    if not reason.strip() or len(reason.strip()) > 220:
        raise ValidationError('Nhập lý do đổi ngày, tối đa 220 ký tự.')
    booking.change_arrival_at, booking.change_requested_at = change_arrival_at, now
    booking.change_reason, booking.change_status = reason.strip(), 'requested'
    booking.save(update_fields=['change_arrival_at', 'change_requested_at', 'change_reason', 'change_status'])
    notify(booking, 'Đã tiếp nhận yêu cầu đổi ngày nhận phòng',
           f'Ngày giờ đề nghị: {timezone.localtime(change_arrival_at):%H:%M %d/%m/%Y}. '
           'Hạn nhận phòng hiện tại vẫn có hiệu lực cho đến khi chủ trọ đồng ý.')
    return booking


@transaction.atomic
def decide_arrival_change(pk, owner, *, approve, note=''):
    _require_owner(owner)
    lock_calendar()
    booking = Booking.objects.select_for_update().get(pk=pk)
    _expire_locked(booking)
    if booking.status != 'held' or booking.change_status != 'requested':
        raise ValidationError('Yêu cầu đổi ngày không còn được xử lý hoặc lượt giữ phòng đã kết thúc.')
    now = timezone.now()
    if approve:
        if not now < booking.change_arrival_at <= booking.paid_at + timedelta(days=7):
            raise ValidationError('Ngày giờ mới đã qua hoặc vượt thời hạn tối đa 7 ngày.')
        previous = booking.hold_until
        booking.planned_arrival_at = booking.hold_until = booking.change_arrival_at
        message = (f'Đổi từ {timezone.localtime(previous):%H:%M %d/%m/%Y} '
                   f'sang {timezone.localtime(booking.hold_until):%H:%M %d/%m/%Y}. Không cần chuyển thêm tiền cọc.')
    else:
        if not note.strip():
            raise ValidationError('Nhập lý do từ chối đổi ngày.')
        message = 'Hạn nhận phòng hiện tại giữ nguyên. Lý do: ' + note.strip()[:220]
    booking.change_status = 'approved' if approve else 'rejected'
    booking.change_decided_at, booking.change_decided_by, booking.change_note = now, owner, note.strip()[:220]
    booking.save()
    notify(booking, 'Đã duyệt đổi ngày nhận phòng' if approve else 'Không chấp thuận đổi ngày nhận phòng', message, owner)
    return booking


def payments_ready():
    return (settings.SEPAY_MODE == 'live' and bool(settings.SEPAY_WEBHOOK_SECRET)
            and urlsplit(settings.PUBLIC_SITE_URL).scheme == 'https')


def apply_bank_event(bank_event):
    """Called inside the authenticated, receiver-checked SePay transaction and shared room lock."""
    booking = Booking.objects.select_for_update().select_related('room').get(pk=bank_event.reservation_id)
    Room.objects.select_for_update().get(pk=booking.room_id)
    expire_reservations(room_id=booking.room_id)
    booking.refresh_from_db()
    if ReservationEntry.objects.filter(bank_event=bank_event).exists():
        return
    ReservationEntry.objects.create(reservation=booking, kind='receive', amount=bank_event.amount,
        bank_event=bank_event, occurred_at=bank_event.transaction_date,
        note=f'Chuyển khoản {bank_event.reference_code or bank_event.transaction_id}')
    bank_event.status = 'paid'
    bank_event.processed_at = timezone.now()
    bank_event.reason = 'Đã ghi nhận tiền cọc đặt phòng.'
    total = balance(booking)
    timely = (booking.payment_deadline is not None and
              (booking.payment_opened_at or booking.created_at) - timedelta(minutes=5) <= bank_event.transaction_date <= booking.payment_deadline
              and (not booking.planned_arrival_at or bank_event.transaction_date >= booking.payment_opened_at.replace(microsecond=0)))
    can_open = booking.status == 'pending' or (booking.status == 'expired' and booking.close_reason == 'payment_timeout')
    funded_at=booking.entries.filter(kind='receive').aggregate(latest=Max('occurred_at'))['latest']
    held_until = booking.planned_arrival_at or funded_at + timedelta(hours=72)
    if can_open and total < booking.deposit_amount and timely and booking.payment_deadline > timezone.now():
        booking.settlement = 'partial'
        event(booking, 'Đã nhận một phần cọc', 'Chưa đủ 300.000đ nên phòng chưa được giữ.')
    elif (can_open and total == booking.deposit_amount and timely and held_until > timezone.now()
          and booking.room.status == Room.Status.TRONG
          and not booking.room.contracts.filter(status='hieu_luc').exists()
          and not Booking.objects.filter(room_id=booking.room_id).filter(active_q()).exclude(pk=booking.pk).exists()):
        booking.status = Booking.Status.HELD
        booking.hold_until = held_until
        booking.paid_at = funded_at
        booking.closed_at = None
        booking.close_reason = ''
        booking.settlement = 'held'
        _cancel_future_viewings(booking)
        notify(booking, 'Đã giữ phòng', f'Đã nhận đủ cọc. Hạn nhận phòng: {timezone.localtime(held_until):%H:%M %d/%m/%Y}.')
    elif booking.status in ('held', 'arrived', 'converted'):
        # Extra transfers never restart the 72-hour clock or add to contract deposit silently.
        booking.settlement = 'review'
        event(booking, 'Có khoản chuyển thêm', 'Tiền chuyển thêm cần đối chiếu và hoàn, không kéo dài hạn giữ phòng.')
    else:
        booking.status = Booking.Status.CANCELLED
        booking.settlement = 'refund_due'
        booking.close_reason = booking.close_reason or 'payment_unavailable'
        booking.closed_at = booking.closed_at or timezone.now()
        event(booking, 'Cọc chờ hoàn', 'Tiền đến sau khi yêu cầu đóng, quá thời gian, không đúng số tiền hoặc phòng không còn nhận đặt. Chủ trọ sẽ đối chiếu và hoàn tiền.')
    from .reservation_followup import prepare_payout
    prepare_payout(booking)
    booking.save()


def _cancel_future_viewings(booking):
    from .models import ViewingAppointment as VA, AppointmentEmail
    from .appointment_emails import queue_email
    local=timezone.localtime()
    future=Q(appointment_date__gt=local.date()) | Q(appointment_date=local.date(),status=VA.Status.CHO_XAC_NHAN)
    future |= Q(appointment_date=local.date(),start_time__gte=local.time().replace(tzinfo=None))
    for appointment in VA.objects.select_for_update().select_related('room').filter(future,room_id=booking.room_id,
        status__in=[VA.Status.CHO_XAC_NHAN,VA.Status.DA_XAC_NHAN]):
        appointment.status=VA.Status.HUY
        appointment.cancelled_by=VA.CancelledBy.SYSTEM
        appointment.cancelled_at=timezone.now()
        appointment.owner_note='Phòng đã có khách đặt cọc giữ nên không thể tiếp tục lịch xem. Nhà trọ xin lỗi; bạn có thể chọn phòng khác hoặc đặt lịch mới nếu phòng được mở lại.'
        appointment.cancellation_reason=appointment.owner_note
        appointment.save(update_fields=['status','cancelled_by','cancelled_at','owner_note','cancellation_reason'])
        queue_email(appointment,AppointmentEmail.Event.CANCELLED)


@transaction.atomic
def cancel_reservation(pk, *, actor=None, reason='', category=None):
    reason = reason.strip()
    if actor:
        from accounts.permissions import is_owner
        if not is_owner(actor):
            raise ValidationError('Chỉ chủ trọ được thực hiện thao tác này.')
        if not reason:
            raise ValidationError('Nhập lý do hủy đặt phòng.')
    if len(reason)>220:
        raise ValidationError('Lý do hủy tối đa 220 ký tự.')
    lock_calendar()
    booking = Booking.objects.select_for_update().get(pk=pk)
    _expire_locked(booking)
    if booking.status not in ('awaiting', 'pending', 'held', 'arrived') or actor is None and booking.status == 'arrived':
        raise ValidationError('Lượt đặt này không còn cho phép hủy. Vui lòng liên hệ chủ trọ nếu cần đối chiếu.')
    was_held = booking.status in ('held','arrived') and bool(booking.paid_at)
    if uses_cancellation_policy(booking) and was_held and not reason:
        raise ValidationError('Nhập lý do hủy đặt phòng.')
    from .reservation_settlement import cancellation_outcome
    message = cancellation_outcome(booking, actor=actor, category=category, reason=reason, was_held=was_held)
    booking.cancellation_category = category or ''
    booking.status = Booking.Status.CANCELLED
    booking.closed_at = timezone.now()
    booking.close_reason = ('owner_cancel: ' if actor else 'guest_cancel: ') + reason[:220]
    if booking.change_status == 'requested':
        booking.change_status, booking.change_decided_at = 'closed', timezone.now()
    from .reservation_followup import prepare_payout
    prepare_payout(booking)
    booking.save()
    notice = event(booking, 'Chủ trọ hủy đặt phòng' if actor else 'Khách hủy đặt phòng',
          'Đã hủy đặt phòng. ' + message
          + (f' Lý do: {reason[:220]}' if reason else ''), actor)
    transaction.on_commit(lambda: send_reservation_emails(event_ids=[notice.pk]), robust=True)
    return booking


@transaction.atomic
def mark_arrived(pk, owner):
    lock_calendar()
    booking = Booking.objects.select_for_update().get(pk=pk)
    _expire_locked(booking)
    if booking.status != 'held':
        raise ValidationError('Chỉ ghi nhận đến nhận phòng khi lượt giữ phòng còn hạn.')
    booking.status = Booking.Status.ARRIVED
    booking.arrived_at = timezone.now()
    if booking.change_status == 'requested':
        booking.change_status, booking.change_decided_at = 'closed', timezone.now()
    booking.save(update_fields=['status', 'arrived_at', 'change_status', 'change_decided_at'])
    event(booking, 'Khách đã đến nhận phòng', 'Chờ hoàn tất hợp đồng thuê phòng.', owner)
    return booking


def validate_contract_reservation(room, booking_id, representative):
    current = active_for_room(room)
    if not booking_id:
        if current:
            raise ValidationError('Phòng đã được đặt. Hãy lập hợp đồng từ chi tiết đặt phòng để chuyển cọc đúng người.')
        return None
    booking = Booking.objects.select_for_update().filter(pk=booking_id, room=room).first()
    if not booking or booking.status not in ('held', 'arrived') or current is None or current.pk != booking.pk:
        raise ValidationError('Lượt đặt không còn giữ phòng hoặc không thuộc phòng đã chọn.')
    if booking.settlement != 'held' or balance(booking) != booking.deposit_amount:
        raise ValidationError('Cần đối chiếu tiền cọc đặt phòng trước khi lập hợp đồng.')
    # A phone match ties the handover to the guest; do not let another tenant consume their deposit.
    from .reservation_forms import normalize_phone
    if representative is None or normalize_phone(representative.phone) != booking.phone:
        raise ValidationError('Số điện thoại người đại diện phải trùng khách đặt phòng. Kiểm tra lại hồ sơ trước khi chuyển cọc.')
    return booking


def transfer_to_contract(booking, contract, owner):
    if contract.deposit < booking.deposit_amount:
        raise ValidationError('Cọc hợp đồng không được thấp hơn cọc đặt phòng đã nhận.')
    # Internal transfer: the money entered at reservation time, not a second bank receipt today.
    DepositEntry.objects.create(contract=contract, kind='transfer_in', amount=booking.deposit_amount,
        method='internal', occurred_on=timezone.localdate(), created_by=owner,
        note=f'Chuyển cọc đặt phòng {booking.code}; tiền đã nhận ngày {timezone.localtime(booking.paid_at):%d/%m/%Y}.')
    ReservationEntry.objects.create(reservation=booking, kind='apply', amount=booking.deposit_amount,
        created_by=owner, note=f'Chuyển vào cọc hợp đồng {contract.display_code}.')
    booking.status = 'converted'
    booking.settlement = 'transferred'
    booking.contract = contract
    if booking.change_status == 'requested':
        booking.change_status, booking.change_decided_at = 'closed', timezone.now()
    booking.save(update_fields=['status', 'settlement', 'contract', 'change_status', 'change_decided_at'])
    event(booking, 'Đã ký hợp đồng', f'Cọc đặt phòng được cộng vào cọc hợp đồng {contract.display_code}.', owner)


@transaction.atomic
def refund(pk, *, owner, amount, reference, note, beneficiary_bank='', beneficiary_account='', beneficiary_name=''):
    _require_owner(owner)
    lock_calendar()
    booking = Booking.objects.select_for_update().get(pk=pk)
    if booking.review_state in ('open','proposed','disputed'):
        raise ValidationError('Hoàn tất đối chiếu hoặc chấp thuận hoàn đủ cọc trước khi ghi nhận chuyển hoàn.')
    if amount <= 0 or amount != int(amount) or amount > balance(booking):
        raise ValidationError('Tiền hoàn phải là số đồng dương, không vượt số cọc còn giữ.')
    active = booking.status in ('held', 'arrived')
    if (active and (booking.settlement != 'review' or amount > balance(booking)-booking.deposit_amount)
            or booking.settlement not in ('refund_due', 'review')):
        raise ValidationError('Hủy giữ phòng trước khi hoàn cọc; khoản đã chuyển hoặc mất cọc không được hoàn bằng thao tác này.')
    if not reference.strip() or not note.strip():
        raise ValidationError('Nhập mã chuyển khoản hoàn tiền và nội dung đã đối chiếu.')
    if ReservationEntry.objects.filter(kind__in=['refund','compensate'],reference=reference.strip().upper()).exists():
        raise ValidationError('Mã giao dịch hoàn tiền đã được ghi nhận; không ghi lại lần nữa.')
    ReservationEntry.objects.create(reservation=booking, kind='refund', amount=amount,
        created_by=owner, reference=reference.strip().upper(), note=note.strip(),
        beneficiary_bank=beneficiary_bank or booking.refund_bank, beneficiary_account=beneficiary_account or booking.refund_account,
        beneficiary_name=beneficiary_name or booking.refund_holder)
    from .reservation_settlement import net_forfeit
    booking.settlement = ('held' if active and balance(booking)==booking.deposit_amount else 'review' if active
                          else 'transferred' if booking.status=='converted' and balance(booking)==0
                          else 'settled' if balance(booking)==0 and net_forfeit(booking)>0
                          else 'refunded' if balance(booking)==0 else 'refund_due')
    booking.save(update_fields=['settlement'])
    event(booking, 'Đã ghi nhận hoàn cọc', f'Đã hoàn {amount:,.0f}đ qua chuyển khoản. Tham chiếu: {reference}.', owner)
    return booking


@transaction.atomic
def restore_for_refund(pk, owner, note):
    """Owner can correct a no-show decision without pretending that cash has been refunded."""
    _require_owner(owner)
    lock_calendar()
    booking=Booking.objects.select_for_update().get(pk=pk)
    if booking.settlement!='forfeited' or not note.strip():
        raise ValidationError('Chỉ điều chỉnh khoản mất cọc, phải nhập lý do đối chiếu.')
    from .reservation_settlement import net_forfeit
    amount=net_forfeit(booking)
    if not amount:
        raise ValidationError('Không còn khoản cọc đã xử lý cần điều chỉnh.')
    ReservationEntry.objects.create(reservation=booking,kind='restore',amount=amount,created_by=owner,note=note)
    booking.settlement='refund_due'
    from .reservation_followup import prepare_payout
    prepare_payout(booking)
    booking.save(update_fields=['settlement','payout_approved_at','payout_due_at'])
    event(booking,'Điều chỉnh xử lý mất cọc',note+' Tiền chuyển sang chờ hoàn; chưa ghi nhận đã hoàn.',owner)
    return booking


def send_reservation_emails(limit=100, *, event_ids=None):
    """Deliver after commit or from the scheduler, independently of bank integration."""
    from .appointment_emails import preview_mode, configuration_problem
    if preview_mode() or configuration_problem():
        return 0
    from django.core.mail import send_mail
    from django.urls import reverse
    from django.db.models import F
    from django.template.loader import render_to_string
    pending=ReservationEvent.objects.filter(email_sent_at__isnull=True,email_attempts__lt=10).exclude(
        email_error_code__in=['superseded','reserved_recipient']).filter(
        Q(email_claimed_at__isnull=True)|Q(email_claimed_at__lt=timezone.now()-timedelta(minutes=15)))
    if event_ids is not None:
        pending=pending.filter(pk__in=event_ids)
    sent=0
    for record in pending.select_related('reservation').order_by('pk')[:limit]:
        if record.reservation.email.lower().endswith(('@example.com','@example.org','@example.net')):
            ReservationEvent.objects.filter(pk=record.pk).update(email_error_code='reserved_recipient')
            continue
        from .reservation_mail import is_current
        if not is_current(record):
            ReservationEvent.objects.filter(pk=record.pk).update(email_error_code='superseded')
            continue
        claimed=pending.filter(pk=record.pk).update(email_claimed_at=timezone.now(),email_attempted_at=timezone.now(),email_error_code='',email_attempts=F('email_attempts')+1)
        if not claimed:
            continue
        url=(settings.PUBLIC_SITE_URL+reverse('reservation_status',args=[record.reservation.token])
             if urlsplit(settings.PUBLIC_SITE_URL).scheme=='https' else '')
        booking = record.reservation
        payment = None
        if record.title == 'Đã duyệt thời hạn nhận phòng':
            from billing.models import BankAccount
            from billing.sepay import is_mb
            account = BankAccount.objects.first()
            if (payments_ready() and account and is_mb(account.bank_name)
                    and account.account_number == booking.receiver_account
                    and re.fullmatch(r'[0-9]{1,19}', booking.receiver_account)):
                payment = {'bank':account.bank_name, 'account':booking.receiver_account,
                           'holder':booking.receiver_name, 'amount':max(booking.deposit_amount-received(booking), 0)}
        body=(f'{record.title}\nMã đặt: {record.reservation.code}\n'
              f'Phòng: P.{record.reservation.room.room_number}\n{record.customer_message}')
        if booking.planned_arrival_at:
            body += f'\nDự kiến nhận phòng: {timezone.localtime(booking.planned_arrival_at):%H:%M %d/%m/%Y} (giờ Việt Nam).'
        if record.title == 'Đã duyệt thời hạn nhận phòng':
            body += (f'\nHạn thanh toán cọc: {timezone.localtime(booking.payment_deadline):%H:%M %d/%m/%Y}.'
                     '\nHướng dẫn chuyển cọc:\n1. Mở trang tra cứu đặt phòng trên website; nhập mã đặt và số điện thoại đã đăng ký.'
                     '\n2. Kiểm tra ngày giờ nhận phòng và hạn thanh toán. Mở mã QR trên trang tra cứu để chuyển khoản.'
                     '\n3. Chuyển đúng số tiền và nội dung. Hệ thống tự xác nhận khi nhận được giao dịch hợp lệ.')
            if payment:
                amount_text = f'{payment["amount"]:,.0f}'.replace(',', '.')
                body += (f'\nNgân hàng: {payment["bank"]}\nTài khoản: {payment["account"]}'
                         f'\nChủ tài khoản: {payment["holder"]}\nSố tiền còn cần chuyển: {amount_text} đ'
                         f'\nNội dung: {booking.code}')
            else:
                body += '\nThanh toán đặt cọc trực tuyến chưa mở. Vui lòng liên hệ chủ trọ; chưa chuyển tiền khi trang tra cứu chưa có thông tin thanh toán.'
        if url:
            body+=f'\nTra cứu đặt phòng: {url}'
        from .reservation_followup import followup_context
        deadlines=followup_context(booking)
        for key,label in [('review_deadline','Chủ trọ phản hồi trước'),('payout_deadline','Chuyển tiền trước')]:
            if deadlines[key]:
                body+=f'\n{label}: {timezone.localtime(deadlines[key]):%H:%M %d/%m/%Y}.'
        if settings.SITE_PHONE:
            body+=f'\nLiên hệ nhà trọ: {settings.SITE_PHONE}'
        try:
            accepted=send_mail(f'[{settings.SITE_NAME}] {record.title} · {record.reservation.code}',
                body, settings.DEFAULT_FROM_EMAIL,[record.reservation.email],fail_silently=False,
                html_message=render_to_string('emails/reservation.html',{'record':record,
                    'booking':record.reservation,'status_url':url,'site_name':settings.SITE_NAME,'site_phone':settings.SITE_PHONE,
                    'is_approval':record.title == 'Đã duyệt thời hạn nhận phòng', 'payment':payment,
                    'strict_cancellation':uses_cancellation_policy(record.reservation), **deadlines}))
            if accepted:
                ReservationEvent.objects.filter(pk=record.pk).update(email_sent_at=timezone.now(),email_claimed_at=None,email_error_code='')
                sent+=1
            else:
                ReservationEvent.objects.filter(pk=record.pk).update(email_claimed_at=None,email_error_code='delivery')
        except Exception as exc:
            from .reservation_mail import delivery_error
            ReservationEvent.objects.filter(pk=record.pk).update(email_claimed_at=None,email_error_code=delivery_error(exc))
    return sent
