"""Owner-only selected printing and a two-step, all-or-nothing deletion."""
from django.contrib import messages
from django.core import signing
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.http import HttpResponseBadRequest, Http404
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_GET
from accounts.decorators import owner_required
from billing.models import Invoice, UtilityRate
from billing.receipts import invoice_statement
from rooms.models import Contract, ContractTenant, ViewingAppointment
from support.models import MaintenanceRequest

CONFIG={
    'invoice':(Invoice,'invoice_list','hóa đơn'),
    'contract':(Contract,'contract_list','hợp đồng'),
    'maintenance':(MaintenanceRequest,'maintenance_list','yêu cầu sửa chữa'),
}


def deletion_problem(kind,obj):
    if kind=='invoice':
        if obj.payments.exists() or obj.payment_notices.exists() or obj.sepay_transactions.exists():
            return 'Đã có giao dịch hoặc yêu cầu thanh toán, cần giữ lịch sử.'
    elif kind=='contract':
        if obj.status!='ket_thuc':
            return 'Hợp đồng còn hiệu lực; cần làm thủ tục kết thúc, không xóa trực tiếp.'
        for relation in obj._meta.related_objects:
            if relation.related_model==ContractTenant:
                continue
            try:
                related=getattr(obj,relation.get_accessor_name())
            except ObjectDoesNotExist:
                continue
            if relation.one_to_one or related.exists():
                return 'Đã có hồ sơ, hóa đơn, cọc hoặc lịch sử liên quan, cần lưu để đối chiếu.'
    elif kind=='maintenance' and obj.status!='da_huy':
        return 'Chỉ xóa yêu cầu sửa chữa đã hủy; giữ hồ sơ đang xử lý hoặc đã hoàn thành.'
    return ''


@owner_required
@never_cache
@require_POST
def selected_action(request,kind):
    if kind not in CONFIG:
        raise Http404
    model,back_name,label=CONFIG[kind]
    action=request.POST.get('action')
    if action=='confirm_delete':
        try:
            data=signing.loads(request.POST.get('selection',''),salt='bulk-delete',max_age=900)
            if data['kind']!=kind or data['owner']!=request.user.pk or request.POST.get('confirm')!='yes':
                raise ValueError
            ids=data['ids']
        except (signing.BadSignature,KeyError,ValueError,TypeError):
            return HttpResponseBadRequest('Xác nhận không hợp lệ hoặc đã hết hạn. Hãy chọn lại danh sách.')
    else:
        try:
            raw=request.POST.getlist('ids')
            if len(raw)>400:
                raise ValueError
            ids=sorted(set(int(value) for value in raw))
        except (ValueError,TypeError):
            return HttpResponseBadRequest('Danh sách chọn không hợp lệ.')
    if not ids or len(ids)>200:
        messages.error(request,'Chọn từ 1 đến 200 bản ghi cho mỗi lần in hoặc xóa.')
        return redirect(back_name)
    objects=list(model.objects.filter(pk__in=ids).order_by('pk'))
    if len(objects)!=len(ids):
        return HttpResponseBadRequest('Danh sách đã thay đổi hoặc có bản ghi không tồn tại. Hãy chọn lại.')
    if action=='print':
        documents=[]
        for obj in objects:
            if kind=='invoice':
                context=invoice_statement(obj)
            elif kind=='contract':
                context={'contract':obj,'people':obj.contract_tenants.select_related('tenant'),
                         'utility_rate':UtilityRate.current()}
            else:
                context={'maintenance':obj}
            documents.append(context)
        return render(request,'print/selected.html',{'documents':documents,'kind':kind,
            'document_title':f'In {len(objects)} {label} đã chọn'})
    if action not in ('delete','confirm_delete'):
        return HttpResponseBadRequest('Thao tác không hợp lệ.')
    if action=='confirm_delete':
        try:
            with transaction.atomic():
                from rooms.appointment_schedule import lock_calendar
                lock_calendar()
                locked=list(model.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
                if len(locked)!=len(ids):
                    raise ValidationError('Danh sách đã thay đổi, chưa xóa bản ghi nào.')
                for obj in locked:
                    problem=deletion_problem(kind,obj)
                    if problem:
                        raise ValidationError(f'{obj}: {problem} Chưa xóa bản ghi nào.')
                for obj in locked:
                    if kind=='invoice':
                        from billing.services import delete_invoice
                        delete_invoice(obj)
                    else:
                        if kind=='maintenance':
                            for photo in obj.photos.all():
                                transaction.on_commit(lambda storage=photo.image.storage,name=photo.image.name: storage.delete(name))
                        obj.delete()
        except (ValidationError,ProtectedError) as exc:
            messages.error(request,' '.join(exc.messages) if isinstance(exc,ValidationError)
                           else 'Có lịch sử liên quan cần giữ lại. Chưa xóa bản ghi nào.')
        else:
            messages.success(request,f'Đã xóa {len(ids)} {label} đã chọn.')
        return redirect(back_name)
    rows=[{'object':obj,'problem':deletion_problem(kind,obj)} for obj in objects]
    return render(request,'reports/confirm_bulk_delete.html',{'rows':rows,'label':label,
        'blocked':any(row['problem'] for row in rows),'back_url':reverse(back_name),
        'selection':signing.dumps({'kind':kind,'ids':ids,'owner':request.user.pk},salt='bulk-delete')})


@owner_required
@never_cache
@require_GET
def appointments_print(request):
    from datetime import date
    from django.utils import timezone
    try:
        day=date.fromisoformat(request.GET['date']) if request.GET.get('date') else timezone.localdate()
    except ValueError:
        return HttpResponseBadRequest('Ngày in không hợp lệ.')
    from rooms.appointment_calendar import arrival_items
    return render(request,'print/appointments.html',{'arrivals':[a for a in arrival_items() if a.appointment_date == day], 'items':ViewingAppointment.objects.filter(
        appointment_date=day).select_related('room').order_by('start_time','pk'),
        'day':day,'document_title':f'Lịch xem phòng ngày {day:%d/%m/%Y}'})
