from functools import wraps
import json
import re
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_GET
from django.db import transaction
from django.core.paginator import Paginator
from django.db.models import Count, Sum, Q
from accounts.decorators import owner_required
from accounts.text import normalize
from billing.models import BankAccount
from billing.sepay import is_mb
from billing.vietqr import qr_png
from . import reservations as service
from .models import Room, RoomReservation as Booking, ReservationEntry
from .reservation_forms import (ReservationForm, ReservationCancelForm, ReservationLookupForm,
                                ReservationRefundForm, OwnerReservationCancelForm, ArrivalChangeForm,
                                DepositClaimForm, DepositReviewForm, CompensationForm, RefundAccountForm, normalize_phone)
from .reservation_policies import POLICY_SECTIONS, policy_sections

STATUS_TONES={'awaiting':'amber','pending':'amber','held':'mint','arrived':'mint','converted':'blue','cancelled':'gray','expired':'rose'}


def _present(booking):
    booking.state_tone=STATUS_TONES.get(booking.status,'gray')
    return booking


def _reason_text(booking):
    for prefix in ('owner_cancel: ','guest_cancel: '):
        if booking.close_reason.startswith(prefix):
            return booking.close_reason[len(prefix):]
    return {'payment_timeout':'Hết thời gian thanh toán cọc.',
            'arrival_timeout':'Quá hạn nhận phòng.', 'approval_timeout':'Hết hạn duyệt thời hạn nhận phòng.',
            'payment_unavailable':'Khoản chuyển cần đối chiếu và hoàn tiền.'}.get(booking.close_reason,booking.close_reason)


def private_response(view):
    @wraps(view)
    @never_cache
    def wrapped(*args, **kwargs):
        response = view(*args, **kwargs)
        response['Referrer-Policy'] = 'same-origin'
        response['X-Robots-Tag'] = 'noindex, nofollow'
        return response
    return wrapped


@private_response
def reserve(request, pk):
    room = get_object_or_404(Room, pk=pk)
    service.expire_reservations(room_id=pk)
    from .services import is_free
    if request.method != 'POST':
        return redirect('public_room_detail',pk=pk)
    form = ReservationForm(request.POST)
    if request.method == 'POST' and form.is_valid():
        try:
            data = form.cleaned_data.copy()
            data.pop('website')
            booking = service.create_reservation(room, **data, client_key=salted_hmac(
                'reservation-client', request.META.get('REMOTE_ADDR','')).hexdigest())
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            return redirect('reservation_status', token=booking.token)
    from .public_forms import BookingForm
    from .public_views import room_detail_response
    return room_detail_response(request,room,BookingForm(room=room),reservation_form=form)


def _booking(token):
    booking = get_object_or_404(Booking.objects.select_related('room','contract'), token=token)
    service.expire_reservations(room_id=booking.room_id)
    booking.refresh_from_db()
    return booking


@private_response
def status(request, token, change_form=None, claim_form=None):
    booking = _booking(token)
    account = BankAccount.objects.first()
    ready = (service.payments_ready() and re.fullmatch(r'[0-9]{1,19}',booking.receiver_account) and account and is_mb(account.bank_name)
             and account.account_number == booking.receiver_account and booking.can_cancel
             and booking.status == 'pending' and service.balance(booking) < booking.deposit_amount)
    return render(request, 'rooms/reservations/status.html', {'booking':booking,
        'received':service.received(booking), 'balance':service.balance(booking),
        'refunded':booking.entries.filter(kind='refund').aggregate(total=Sum('amount'))['total'] or 0,
        'remaining':max(booking.deposit_amount-service.received(booking),0), 'payment_ready':ready,
        'cancel_form':ReservationCancelForm(booking=booking, initial={k:getattr(booking,k) for k in
                       ('refund_bank','refund_account','refund_holder')}), 'events':booking.events.all(),
        'change_form':change_form if change_form is not None else ArrivalChangeForm(booking=booking),
        'claim_form':claim_form if claim_form is not None else DepositClaimForm(),
        'can_claim':booking.status in ('cancelled','expired') and service.received(booking)>0
                    and booking.review_state not in ('open','proposed','disputed'),
        **_settlement_context(booking),
        'account_form':RefundAccountForm(initial={k:getattr(booking,k) for k in ('refund_bank','refund_account','refund_holder')}),
        'bank_account':account if ready else None, 'policy_sections':policy_sections(booking.policy_snapshot)})


@private_response
@require_GET
def payment_status(request, token):
    booking = _booking(token)
    from .reservation_settlement import compensation_paid
    return JsonResponse({'status':booking.status, 'settlement':booking.settlement,
                         'balance':int(service.balance(booking)),
                         'refunded':int(booking.entries.filter(kind='refund').aggregate(total=Sum('amount'))['total'] or 0),
                         'review_due_at':booking.review_due_at.isoformat() if booking.review_due_at else None,
                         'payout_due_at':booking.payout_due_at.isoformat() if booking.payout_due_at else None,
                         'received':int(service.received(booking)), 'change_status':booking.change_status,
                         'review_state':booking.review_state, 'compensation_paid':int(compensation_paid(booking)),
                         'review_proposed_at':booking.review_proposed_at.isoformat() if booking.review_proposed_at else None,
                         'planned_arrival_at':booking.planned_arrival_at.isoformat() if booking.planned_arrival_at else None})


@private_response
@require_GET
def payment_qr(request, token):
    booking = _booking(token)
    account = BankAccount.objects.first()
    amount = booking.deposit_amount-service.received(booking)
    if (not service.payments_ready() or not re.fullmatch(r'[0-9]{1,19}',booking.receiver_account)
        or not booking.can_cancel or booking.status != 'pending' or amount <= 0
        or not account or not is_mb(account.bank_name) or account.account_number != booking.receiver_account):
        raise Http404
    return HttpResponse(qr_png('970422',booking.receiver_account,int(amount),booking.code),content_type='image/png')


@private_response
@require_POST
def cancel(request, token):
    booking = _booking(token)
    form = ReservationCancelForm(request.POST, booking=booking)
    if form.is_valid():
        try:
            with transaction.atomic():
                result = service.cancel_reservation(booking.pk,reason=form.cleaned_data['reason'], category=form.cleaned_data.get('category'))
                for name in ('refund_bank','refund_account','refund_holder'):
                    setattr(result,name,form.cleaned_data[name])
                from .reservation_followup import prepare_payout
                prepare_payout(result)
                result.save(update_fields=['refund_bank','refund_account','refund_holder','payout_approved_at','payout_due_at'])
        except ValidationError as exc:
            messages.error(request,' '.join(exc.messages))
        else:
            messages.success(request,'Đã hủy đặt phòng. Kết quả xử lý tiền cọc được hiển thị trong thông tin đặt phòng.')
    else:
        messages.error(request,'Chưa hủy: '+ ' '.join(str(e) for errors in form.errors.values() for e in errors))
    return redirect('reservation_status',token=token)


def _settlement_context(booking):
    from .reservation_followup import followup_context
    from .reservation_settlement import compensation_paid, compensation_remaining, available_principal, proposal_token
    from .reservation_policies import uses_cancellation_policy
    available=available_principal(booking)
    return {**followup_context(booking), 'strict_cancellation':uses_cancellation_policy(booking), 'compensation_paid':compensation_paid(booking),
            'cancellation_label':{'support':'Khách đề nghị hỗ trợ hoàn cọc vì lý do chính đáng',
                'change_of_mind':'Khách hủy do đổi ý', 'owner_issue':'Khách phản ánh điều kiện giao phòng',
                'exception':'Nguyên nhân cần đối chiếu', 'owner_fault':'Chủ trọ không giao phòng đúng cam kết',
                'guest_request':'Khách đề nghị hủy'}.get(booking.cancellation_category,''),
            'customer_review_reason':'Vui lòng liên hệ chủ trọ để giải quyết tiền cọc.'
                if booking.review_reason.startswith('Quá hạn nhận phòng; cần liên hệ khách') else booking.review_reason,
            'compensation_remaining':compensation_remaining(booking), 'available_principal':available_principal(booking),
            'cancellation_keep_amount':min(booking.deposit_amount,max(service.balance(booking),0)),
            'review_retained':max(booking.review_principal_amount-booking.review_refund_amount,0),
            'proposal_token':proposal_token(booking) if booking.review_state=='proposed' else '',
            'proposal_stale':booking.review_state == 'proposed' and available != booking.review_principal_amount,
            'review_active':booking.review_state in ('open','proposed','disputed')}


@private_response
@require_POST
def deposit_response(request, token):
    from .reservation_settlement import request_review, respond_resolution
    booking = _booking(token)
    action = request.POST.get('action')
    form = DepositClaimForm(request.POST)
    try:
        if action == 'claim':
            if not form.is_valid():
                return status(request, token, claim_form=form)
            request_review(booking.pk, reason=form.cleaned_data['reason'])
        elif action == 'refund_account':
            account_form = RefundAccountForm(request.POST)
            if not account_form.is_valid():
                raise ValidationError('Kiểm tra ngân hàng, tài khoản nhận hoàn và ô xác nhận.')
            if booking.status not in ('cancelled','expired') or service.received(booking) <= 0:
                raise ValidationError('Lượt đặt chưa có khoản tiền cần đối chiếu hoặc hoàn.')
            with transaction.atomic():
                current=Booking.objects.select_for_update().get(pk=booking.pk)
                for name in ('refund_bank','refund_account','refund_holder'):
                    setattr(current,name,account_form.cleaned_data[name])
                from .reservation_followup import prepare_payout
                prepare_payout(current)
                current.save(update_fields=['refund_bank','refund_account','refund_holder','payout_approved_at','payout_due_at'])
                service.notify(current,'Đã cập nhật tài khoản nhận hoàn',
                    'Thông tin tài khoản nhận hoàn đã được cập nhật. Chủ trọ cần đối chiếu với người chuyển cọc trước khi chuyển tiền.')
        elif action == 'accept' and request.POST.get('confirm') == 'on':
            respond_resolution(booking.pk, accept=True, token=request.POST.get('proposal_token',''))
        elif action == 'dispute':
            respond_resolution(booking.pk, accept=False, note=request.POST.get('reason',''))
        else:
            raise ValidationError('Kiểm tra nội dung và xác nhận trước khi phản hồi đề xuất.')
    except ValidationError as exc:
        messages.error(request,' '.join(exc.messages))
    else:
        messages.success(request,'Đã ghi nhận phản hồi về tiền cọc.')
    return redirect('reservation_status', token=token)


@private_response
@require_POST
def arrival_change(request, token):
    booking = _booking(token)
    form = ArrivalChangeForm(request.POST, booking=booking)
    if form.is_valid():
        try:
            service.request_arrival_change(booking.pk, change_arrival_at=form.cleaned_data['change_arrival_at'],
                                           reason=form.cleaned_data['reason'])
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, 'Đã gửi yêu cầu đổi ngày nhận phòng. Hạn hiện tại vẫn có hiệu lực trong lúc chờ duyệt.')
            return redirect('reservation_status', token=token)
    return status(request, token, change_form=form)


@private_response
def lookup(request):
    form = ReservationLookupForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        key = salted_hmac('reservation-lookup',request.META.get('REMOTE_ADDR','')).hexdigest()
        from django.core.cache import cache
        attempts=cache.get(key,0)
        cache.set(key,attempts+1,300)
        booking = (Booking.objects.filter(code=form.cleaned_data['code'].strip().upper(),
                   phone=normalize_phone(form.cleaned_data['phone'])).first() if attempts<20 else None)
        if booking:
            return redirect('reservation_status',token=booking.token)
        form.add_error(None,'Thông tin tra cứu chưa đúng hoặc tra cứu quá nhiều lần. Kiểm tra lại mã và số điện thoại.')
    return render(request,'rooms/reservations/lookup.html',{'form':form})


@require_GET
def policies(request):
    from .public_policies import UPDATED_ON, TOPICS, reservation_sections
    from .models import PropertyInfo
    from billing.models import UtilityRate
    return render(request,'public/policies.html',{'policy_sections':reservation_sections(),
        'policy_topics':TOPICS, 'policy_updated_on':UPDATED_ON,
        'property_info':PropertyInfo.current(), 'utility_rate':UtilityRate.current()})


@owner_required
@never_cache
@require_GET
def owner_list(request):
    service.expire_reservations()
    all_items=Booking.objects.all()
    counts=all_items.aggregate(total=Count('pk'),active=Count('pk',filter=Q(status__in=['held','arrived'])),
        pending=Count('pk',filter=Q(status='pending')),cancelled=Count('pk',filter=Q(status__in=['cancelled','expired'])))
    items=all_items.select_related('room').annotate(received_amount=Sum('entries__amount',filter=Q(entries__kind='receive'))).order_by('-created_at','-pk')
    state=request.GET.get('status','')
    q=request.GET.get('q','').strip()
    if state in Booking.Status.values:
        items=items.filter(status=state)
    else:
        state=''
    if q:
        items=[b for b in items if normalize(q) in normalize(f'{b.code} {b.room.room_number} {b.guest_name} {b.phone}')]
    page=Paginator(items,20).get_page(request.GET.get('page'))
    rows=[_present(booking) for booking in page]
    return render(request,'rooms/reservations/list.html',{'items':rows,'page_obj':page,'counts':counts,'status':state,'q':q,
        'statuses':Booking.Status.choices,'refund_count':Booking.objects.filter(settlement__in=['refund_due','review']).count(),
        'awaiting_count':Booking.objects.filter(status='awaiting').count()})


@owner_required
@never_cache
def owner_detail(request, pk):
    booking=get_object_or_404(Booking.objects.select_related('room','contract'),pk=pk)
    service.expire_reservations(room_id=booking.room_id)
    booking.refresh_from_db()
    form=ReservationRefundForm(request.POST if request.method=='POST' and request.POST.get('action')=='refund' else None,
                               initial={'amount':service.balance(booking), 'beneficiary_bank':booking.refund_bank,
                                        'beneficiary_account':booking.refund_account, 'beneficiary_name':booking.refund_holder})
    cancel_form=OwnerReservationCancelForm(request.POST if request.method=='POST' and request.POST.get('action')=='cancel' else None, booking=booking)
    from . import reservation_settlement as settlement
    review_form=DepositReviewForm(request.POST if request.method=='POST' and request.POST.get('action')=='review' else None,
                                  initial={'refund_amount':settlement.available_principal(booking)})
    compensation_form=CompensationForm(request.POST if request.method=='POST' and request.POST.get('action')=='compensate' else None,
                                      initial={'amount':settlement.compensation_remaining(booking), 'beneficiary_bank':booking.refund_bank,
                                               'beneficiary_account':booking.refund_account, 'beneficiary_name':booking.refund_holder})
    if request.method=='POST':
        action=request.POST.get('action')
        try:
            if action == 'retry_email':
                from .reservation_mail import retry_email
                try:
                    event_id=int(request.POST.get('event_id',''))
                except (TypeError,ValueError):
                    raise ValidationError('Thông báo không hợp lệ.')
                retry_email(pk,event_id,request.user)
            elif action == 'review':
                if not review_form.is_valid():
                    raise ValidationError('Kiểm tra hướng xử lý, số tiền và nội dung đối chiếu.')
                settlement.propose_resolution(pk, request.user, **review_form.cleaned_data)
            elif action == 'compensate':
                if not compensation_form.is_valid():
                    raise ValidationError('Kiểm tra khoản phạt cọc đã chuyển và ô xác nhận.')
                settlement.record_compensation(pk, request.user, **{k:compensation_form.cleaned_data[k] for k in
                    ('amount','reference','note','beneficiary_bank','beneficiary_account','beneficiary_name')})
            elif action=='approve':
                service.approve_arrival(pk, request.user)
            elif action in ('approve_change', 'reject_change'):
                service.decide_arrival_change(pk, request.user, approve=action=='approve_change',
                                              note=request.POST.get('decision_note',''))
            elif action=='arrived':
                service.mark_arrived(pk,request.user)
            elif action=='cancel':
                if not cancel_form.is_valid():
                    raise ValidationError('Nhập lý do và xác nhận hủy đặt phòng.')
                service.cancel_reservation(pk,actor=request.user,reason=cancel_form.cleaned_data['reason'], category=cancel_form.cleaned_data.get('category'))
            elif action=='refund' and form.is_valid():
                service.refund(pk,owner=request.user,**{k:form.cleaned_data[k] for k in
                    ('amount','reference','note','beneficiary_bank','beneficiary_account','beneficiary_name')})
            elif action=='restore':
                service.restore_for_refund(pk,request.user,request.POST.get('reason','').strip())
            elif action=='refund':
                raise ValidationError('Kiểm tra thông tin hoàn tiền và ô xác nhận đã chuyển khoản.')
            else:
                raise ValidationError('Thao tác không hợp lệ.')
        except ValidationError as exc:
            messages.error(request,' '.join(exc.messages))
        else:
            messages.success(request,'Đã hủy đặt phòng.' if action=='cancel' else 'Đã yêu cầu gửi lại email. Kiểm tra trạng thái trong lịch sử.' if action=='retry_email' else 'Đã lưu kết quả xử lý đặt phòng.')
            if request.POST.get('return_to_list')=='1':
                return redirect('reservation_list')
            return redirect('reservation_detail',pk=pk)
    amounts=dict(booking.entries.values('kind').annotate(total=Sum('amount')).values_list('kind','total'))
    modal=request.method=='GET' and request.GET.get('modal')=='1'
    from .reservation_mail import is_current
    events=list(booking.events.select_related('actor','reservation'))
    for item in events:
        if not item.email_sent_at and not is_current(item):
            item.email_error_code='superseded'
    from .appointment_emails import configuration_problem, preview_mode
    context={'booking':_present(booking), 'refund_form':form, 'cancel_form':cancel_form,
        'email_problem':bool(configuration_problem() or preview_mode()),
        'review_form':review_form, 'compensation_form':compensation_form, **_settlement_context(booking),
        'contact_history':Booking.objects.filter(Q(phone=booking.phone)|Q(email__iexact=booking.email)).exclude(pk=booking.pk).select_related('room')[:5],
        'received':service.received(booking),'balance':service.balance(booking),
        'refunded':amounts.get('refund',0),'transferred':amounts.get('apply',0),
        'forfeited':max(amounts.get('forfeit',0)-amounts.get('restore',0),0),
        'can_owner_cancel':booking.status in ('awaiting','pending','held','arrived'), 'close_reason':_reason_text(booking),
        'is_modal':modal,'policy_sections':policy_sections(booking.policy_snapshot),
        'events':events,'entries':booking.entries.select_related('created_by','bank_event')}
    response=render(request,'rooms/reservations/_detail_modal.html' if modal else 'rooms/reservations/detail.html',context)
    if modal:
        response['X-Reservation-Detail']='1'
    return response


@owner_required
@private_response
@require_GET
def booking_print(request, pk):
    booking = get_object_or_404(Booking.objects.select_related('room', 'contract'), pk=pk)
    entries = list(booking.entries.select_related('created_by', 'bank_event'))
    amounts = {}
    for entry in entries:
        amounts[entry.kind] = amounts.get(entry.kind, 0) + entry.amount
    return render(request, 'print/reservation.html', {
        'document_title': 'Thông tin đặt phòng', 'booking': booking, 'entries': entries,
        'received': amounts.get('receive', 0), 'balance': service.balance(booking),
        'refunded': amounts.get('refund', 0), 'transferred': amounts.get('apply', 0),
        'forfeited': max(amounts.get('forfeit', 0) - amounts.get('restore', 0), 0),
        **_settlement_context(booking),
        'close_reason': _reason_text(booking), 'policy_sections': policy_sections(booking.policy_snapshot),
    })


def _entry_context(pk, entry_pk):
    entry = get_object_or_404(ReservationEntry.objects.select_related(
        'reservation__room', 'reservation__contract', 'created_by', 'bank_event__processed_by'),
        pk=entry_pk, reservation_id=pk)
    bank = entry.bank_event
    payload = bank.payload if bank and isinstance(bank.payload, dict) else {}
    # Fields already shown with their normalized values in the bank section.
    shown = {'id', 'gateway', 'transactionDate', 'accountNumber', 'referenceCode',
             'transferAmount', 'content', 'transferType'}
    labels = {'code': 'Mã thanh toán', 'subAccount': 'Tài khoản phụ',
              'accumulated': 'Số dư sau giao dịch', 'description': 'Diễn giải',
              'senderName': 'Tên người chuyển', 'senderAccount': 'Tài khoản người chuyển',
              'senderBank': 'Ngân hàng người chuyển'}
    additional = []
    for key, value in payload.items():
        if key in shown or value is None or value == '':
            continue
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False, indent=2)
        additional.append({'label': labels.get(key, key), 'value': value,
                           'money': key == 'accumulated' and isinstance(value, (int, float))})
    descriptions = {
        'receive': 'Nhận tiền cọc đặt phòng.',
        'refund': 'Ghi nhận khoản tiền cọc đã chuyển hoàn cho khách.',
        'apply': 'Chuyển tiền cọc đã nhận vào cọc hợp đồng. Không phát sinh khoản thu mới.',
        'forfeit': 'Ghi nhận mất cọc theo chính sách đặt phòng. Không phát sinh khoản thu mới.',
        'restore': 'Điều chỉnh khoản mất cọc sang chờ hoàn. Chưa ghi nhận chuyển tiền hoàn.',
        'compensate': 'Khoản phạt cọc do chủ trọ chi trả riêng; không khấu trừ vào tiền cọc phải hoàn.',
    }
    direction = {'in': 'Tiền vào', 'out': 'Tiền ra'}.get(payload.get('transferType'), 'Chưa có thông tin')
    return {'entry': entry, 'booking': entry.reservation, 'bank_event': bank,
            'entry_code': f'CDP{entry.pk:06d}', 'entry_description': descriptions.get(entry.kind, ''),
            'entry_method': {'receive':'Chuyển khoản', 'refund':'Chuyển khoản', 'compensate':'Chuyển khoản',
                             'apply':'Chuyển cọc nội bộ', 'forfeit':'Xử lý cọc',
                             'restore':'Điều chỉnh cọc'}.get(entry.kind, ''),
            'bank_name': payload.get('gateway', ''), 'bank_direction': direction,
            'bank_additional': additional}


@owner_required
@private_response
@require_GET
def entry_detail(request, pk, entry_pk):
    return render(request, 'rooms/reservations/entry_detail.html', _entry_context(pk, entry_pk))


@owner_required
@private_response
@require_GET
def entry_print(request, pk, entry_pk):
    context = _entry_context(pk, entry_pk)
    title = {'receive': 'Phiếu nhận cọc đặt phòng', 'refund': 'Phiếu hoàn cọc đặt phòng',
             'apply': 'Phiếu chuyển cọc vào hợp đồng', 'forfeit': 'Phiếu ghi nhận mất cọc',
             'restore': 'Phiếu điều chỉnh mất cọc', 'compensate':'Phiếu chi trả phạt cọc'}[context['entry'].kind]
    return render(request, 'print/reservation_entry.html', {**context, 'document_title': title})
