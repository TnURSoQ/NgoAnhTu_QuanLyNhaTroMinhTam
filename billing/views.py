from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.cache import never_cache

from accounts.decorators import tenant_required
from rooms.models import Contract, PropertyInfo
from support.models import Announcement, MaintenanceRequest
from support.services import announcements_for
from . import services
from .forms import CashPaymentRequestForm, PaymentNoticeForm
from .models import BankAccount, Invoice, Payment, PaymentNotice
from .receipts import invoice_statement, payment_records, payment_receipt


def _invoices_of(tenant):
    # Chỉ hóa đơn thuộc hợp đồng mà người thuê này tham gia
    return (
        Invoice.objects.filter(contract__contract_tenants__tenant=tenant)
        .select_related('contract__room', 'utility_reading')
        .prefetch_related('contract__contract_tenants__tenant')
        .order_by('-year', '-month', '-pk')
    )


def _transfer_context(invoice, remaining, notice_form=None, cash_form=None):
    from .sepay import checkout_context
    notice = invoice.payment_notices.filter(method=Payment.Method.CHUYEN_KHOAN).select_related('payment').first() if invoice else None
    cash_notice = invoice.payment_notices.filter(method=Payment.Method.TIEN_MAT).select_related('payment').first() if invoice else None
    pending = bool(invoice and invoice.payment_notices.filter(status=PaymentNotice.Status.CHO_XAC_NHAN).exists())
    return {
        'bank_account': BankAccount.objects.first(), 'transfer_invoice': invoice,
        'transfer_content': services.transfer_content(invoice) if invoice else '',
        'latest_notice': notice,
        'notice_form': notice_form if notice_form is not None else PaymentNoticeForm(),
        'can_report_transfer': bool(invoice and remaining > 0 and not pending),
        'can_request_cash': bool(invoice and remaining > 0 and not pending),
        'cash_notice': cash_notice,
        'cash_form': cash_form if cash_form is not None else CashPaymentRequestForm(initial={'amount': max(remaining, 0)}, auto_id='cash_%s'),
        'selected_payment_method': 'transfer' if notice_form is not None and notice_form.is_bound else 'cash',
        **checkout_context(invoice, remaining),
    }


def _detail_context(invoice, notice_form=None, cash_form=None):
    context = invoice_statement(invoice)
    return {
        **context, **_transfer_context(invoice, context['remaining'], notice_form, cash_form),
    }


@tenant_required
@never_cache
def my_room(request):
    contract = (Contract.objects.filter(contract_tenants__tenant=request.tenant,
                                         status=Contract.Status.HIEU_LUC)
                .select_related('room').order_by('-start_date', '-pk').first())
    invoices = list(_invoices_of(request.tenant).prefetch_related('payments'))
    for invoice in invoices:
        invoice.paid = sum((p.amount for p in invoice.payments.all() if not p.is_voided), Decimal('0'))
        invoice.remaining = invoice.total_amount - invoice.paid
    latest_invoice = invoices[0] if invoices else None
    unpaid_invoice = next((i for i in invoices if i.remaining > 0), None)
    transfer_invoice = unpaid_invoice or latest_invoice
    return render(request, 'billing/my_room.html', {
        'contract': contract, 'room': contract.room if contract else None,
        'property_info': PropertyInfo.current(),
        'can_submit_cooccupants': bool(contract and contract.contract_tenants.filter(tenant=request.tenant, is_representative=True).exists()),
        'latest_invoice': latest_invoice, 'unpaid_invoice': unpaid_invoice,
        'maintenance_requests': MaintenanceRequest.objects.filter(tenant=request.tenant)[:3],
        'announcements': announcements_for(request.tenant)[:3],
        **_transfer_context(transfer_invoice, transfer_invoice.remaining if transfer_invoice else 0),
    })


@tenant_required
def my_invoices(request):
    invoices = list(_invoices_of(request.tenant))
    total_debt = 0
    for inv in invoices:
        inv.paid = inv.total_paid()
        inv.remaining = inv.total_amount - inv.paid
        if inv.status != Invoice.Status.DA_THANH_TOAN:
            total_debt += inv.remaining
    # Nhắc đổi mật khẩu nếu vẫn đang dùng mật khẩu mặc định (số CCCD)
    default_password = (request.user.check_password(request.tenant.id_card_number)
                        or request.user.check_password(request.user.username))
    return render(request, 'billing/invoice_list.html', {
        'invoices': invoices,
        'total_debt': total_debt,
        'default_password': default_password,
    })


@tenant_required
@never_cache
def my_invoice_detail(request, pk):
    invoice = get_object_or_404(_invoices_of(request.tenant), pk=pk)
    return render(request, 'billing/invoice_detail.html', _detail_context(invoice))


@tenant_required
@require_POST
def request_cash(request, pk):
    invoice = get_object_or_404(_invoices_of(request.tenant), pk=pk)
    form = CashPaymentRequestForm(request.POST, auto_id='cash_%s')
    if form.is_valid():
        try:
            services.request_cash_payment(invoice, request.tenant, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, 'Đã gửi yêu cầu thanh toán tiền mặt. Chủ trọ sẽ xác nhận sau khi nhận tiền.')
            return redirect('my_invoice_detail', pk=pk)
    return render(request, 'billing/invoice_detail.html', _detail_context(invoice, cash_form=form))


@tenant_required
@require_POST
def cancel_cash(request, pk):
    invoice = get_object_or_404(_invoices_of(request.tenant), pk=pk)
    try:
        services.cancel_cash_request(invoice, request.tenant, actor=request.user)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    else:
        messages.success(request, 'Đã hủy yêu cầu tiền mặt. Bạn có thể chọn lại phương thức thanh toán.')
    return redirect('my_invoice_detail', pk=pk)


@tenant_required
@require_POST
def report_transfer(request, pk):
    invoice = get_object_or_404(_invoices_of(request.tenant), pk=pk)
    form = PaymentNoticeForm(request.POST)
    if form.is_valid():
        try:
            services.report_payment(invoice, request.tenant, **form.cleaned_data)
        except ValidationError as e:
            form.add_error(None, e.messages)
        else:
            messages.success(request, 'Đã báo chuyển khoản. Vui lòng chờ chủ trọ xác nhận.')
            return redirect('my_invoice_detail', pk=pk)
    return render(request, 'billing/invoice_detail.html', _detail_context(invoice, form))


@tenant_required
@never_cache
@require_GET
def my_payments(request):
    payments = (
        Payment.objects.filter(invoice__contract__contract_tenants__tenant=request.tenant)
        .select_related('invoice__contract__room', 'replaces', 'replacement')
        .order_by('-paid_date', '-id')
    )
    return render(request, 'billing/payment_list.html', {'payments': payments})


def _payment_of(tenant, pk):
    return get_object_or_404(payment_records().filter(invoice__contract__contract_tenants__tenant=tenant), pk=pk)


@tenant_required
@never_cache
@require_GET
def my_payment_detail(request, pk):
    payment = _payment_of(request.tenant, pk)
    return render(request, 'billing/payment_detail.html', payment_receipt(payment))


@tenant_required
@never_cache
@require_GET
def my_payment_print(request, pk):
    payment = _payment_of(request.tenant, pk)
    return render(request, 'print/transaction.html', payment_receipt(payment))


@tenant_required
@never_cache
@require_GET
def my_invoice_print(request, pk):
    invoice = get_object_or_404(_invoices_of(request.tenant), pk=pk)
    return render(request, 'print/invoice.html', invoice_statement(invoice))
