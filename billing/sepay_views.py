import json
import logging
import re
import time

from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import RequestDataTooBig, ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from accounts.decorators import owner_required, tenant_required
from . import sepay
from .models import Invoice, SePayTransaction
from .views import _invoices_of
from .vietqr import qr_png

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
@sensitive_variables()
def webhook(request, mode):
    if not sepay.enabled() or mode != settings.SEPAY_MODE or not settings.SEPAY_WEBHOOK_SECRET:
        return JsonResponse({'success': False}, status=503)
    if request.content_type != 'application/json':
        return JsonResponse({'success': False}, status=415)
    try:
        if int(request.META.get('CONTENT_LENGTH') or 0) > 32768:
            return JsonResponse({'success': False}, status=413)
        body = request.body
    except (ValueError, RequestDataTooBig):
        return JsonResponse({'success': False}, status=413)
    if len(body) > 32768:
        return JsonResponse({'success': False}, status=413)
    if not sepay.verify_signature(body, request.headers.get('X-SePay-Timestamp', ''),
                                  request.headers.get('X-SePay-Signature', '')):
        timestamp = request.headers.get('X-SePay-Timestamp', '')
        signature = request.headers.get('X-SePay-Signature', '')
        timestamp_valid = bool(re.fullmatch(r'[0-9]{10}', timestamp))
        logger.warning('SePay authentication rejected: body_bytes=%s timestamp_valid=%s timestamp_fresh=%s signature_format=%s',
            len(body), timestamp_valid, timestamp_valid and abs(time.time() - int(timestamp)) <= 300,
            bool(re.fullmatch(r'sha256=[0-9a-f]{64}', signature)))
        return JsonResponse({'success': False}, status=401)
    try:
        payload = json.loads(body)
        sepay.receive_event(payload)
    except (ValueError, UnicodeError, ValidationError):
        return JsonResponse({'success': False}, status=400)
    except DatabaseError:
        # Includes concurrent SQLite writes. Let SePay retry instead of claiming receipt.
        return JsonResponse({'success': False}, status=503)
    return JsonResponse({'success': True}, status=201)


@tenant_required
@never_cache
@require_GET
def payment_qr(request, pk):
    invoice = get_object_or_404(_invoices_of(request.tenant), pk=pk)
    remaining = max(invoice.total_amount - invoice.total_paid(), 0)
    context = sepay.checkout_context(invoice, remaining)
    if not context['payment_ready']:
        raise Http404
    account = context['bank_account']
    response = HttpResponse(qr_png('970422', account.account_number, int(remaining), context['transfer_content']),
                            content_type='image/png')
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@tenant_required
@never_cache
@require_GET
def payment_status(request, pk):
    invoice = get_object_or_404(_invoices_of(request.tenant), pk=pk)
    paid = invoice.total_paid()
    remaining = max(invoice.total_amount - paid, 0)
    last = invoice.sepay_transactions.filter(mode=settings.SEPAY_MODE).first()
    return JsonResponse({
        'paid': int(paid), 'remaining': int(remaining), 'settled': remaining == 0,
        'review': bool(last and last.status == SePayTransaction.Status.REVIEW),
    })


class ResolveForm(forms.Form):
    action = forms.ChoiceField(label='Cách xử lý', choices=(
        ('record', 'Ghi nhận toàn bộ giao dịch vào hóa đơn'),
        ('dismiss', 'Đóng đối soát, không tạo khoản thu')))
    invoice = forms.ModelChoiceField(label='Hóa đơn', queryset=Invoice.objects.none(), required=False)
    note = forms.CharField(label='Ghi chú đối soát', max_length=1000,
                           widget=forms.Textarea(attrs={'rows': 3}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['invoice'].queryset = Invoice.objects.select_related('contract__room').order_by('-year', '-month', '-pk')
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'

    def clean(self):
        data = super().clean()
        if data.get('action') == 'record' and not data.get('invoice'):
            self.add_error('invoice', 'Chọn hóa đơn cần ghi nhận.')
        return data


@owner_required
@never_cache
@require_GET
def transaction_list(request):
    status = request.GET.get('status', 'review')
    rows = SePayTransaction.objects.filter(mode=settings.SEPAY_MODE).select_related('invoice__contract__room', 'payment')
    count = rows.filter(status='review').count()
    if status in SePayTransaction.Status.values:
        rows = rows.filter(status=status)
    else:
        status = ''
    return render(request, 'billing/owner/sepay_list.html', {
        'page_obj': Paginator(rows, 20).get_page(request.GET.get('page')),
        'review_count': count, 'status': status, 'status_choices': SePayTransaction.Status.choices,
        'hide_admin_navigation': True,
    })


@owner_required
@never_cache
def transaction_detail(request, pk):
    event = get_object_or_404(SePayTransaction.objects.select_related('invoice__contract__room', 'payment', 'processed_by'),
                              pk=pk, mode=settings.SEPAY_MODE)
    form = ResolveForm(request.POST if request.method == 'POST' else None, initial={'invoice': event.invoice_id})
    if request.method == 'POST' and form.is_valid():
        try:
            sepay.resolve_event(event.pk, owner=request.user, action=form.cleaned_data['action'],
                                 note=form.cleaned_data['note'],
                                 invoice_id=getattr(form.cleaned_data.get('invoice'), 'pk', None))
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, 'Đã lưu kết quả đối soát giao dịch.')
            return redirect('sepay_transaction_detail', pk=pk)
    return render(request, 'billing/owner/sepay_detail.html', {
        'event': event, 'form': form, 'hide_admin_navigation': True,
    })
