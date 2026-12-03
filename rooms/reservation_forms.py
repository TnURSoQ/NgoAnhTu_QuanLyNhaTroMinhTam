import re
from datetime import timedelta
from django import forms
from accounts.forms import BootstrapFormMixin
from accounts.form_fields import MoneyField
from django.utils import timezone


def arrival_field(label):
    return forms.DateTimeField(label=label, input_formats=['%Y-%m-%dT%H:%M'],
        widget=forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type':'datetime-local', 'step':60}))


def validate_arrival(value):
    now = timezone.now()
    if value <= now:
        raise forms.ValidationError('Chọn thời gian nhận phòng trong tương lai.')
    if value > now + timedelta(days=7):
        raise forms.ValidationError('Chỉ nhận đặt phòng trước tối đa 7 ngày.')
    return value


def normalize_phone(value):
    phone = re.sub(r'[ .()-]', '', value or '')
    if phone.startswith('+84'):
        phone = '0' + phone[3:]
    return phone


class ReservationForm(BootstrapFormMixin, forms.Form):
    guest_name = forms.CharField(label='Họ và tên', max_length=100)
    phone = forms.CharField(label='Số điện thoại', max_length=20)
    email = forms.EmailField(label='Email nhận thông tin đặt phòng',max_length=254)
    planned_arrival_at = arrival_field('Dự kiến nhận phòng')
    accepted = forms.BooleanField(label='Tôi đã đọc và đồng ý chính sách đặt phòng, hủy và hoàn cọc.')
    website = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        now = timezone.localtime()
        self.fields['planned_arrival_at'].widget.attrs.update(
            min=(now + timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M'),
            max=(now + timedelta(days=7)).strftime('%Y-%m-%dT%H:%M'))

    def clean_planned_arrival_at(self):
        return validate_arrival(self.cleaned_data['planned_arrival_at'])

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data['phone'])
        if not re.fullmatch(r'0[0-9]{9}', phone):
            raise forms.ValidationError('Nhập số điện thoại Việt Nam gồm 10 chữ số.')
        return phone

    def clean_website(self):
        if self.cleaned_data['website']:
            raise forms.ValidationError('Yêu cầu không hợp lệ.')
        return ''


class ReservationCancelForm(BootstrapFormMixin, forms.Form):
    category = forms.ChoiceField(label='Trường hợp hủy', choices=[('', 'Chọn trường hợp'),
        ('change_of_mind', 'Tôi đổi ý, không tiếp tục thuê'),
        ('support', 'Có lý do chính đáng, đề nghị hỗ trợ hoàn cọc'),
        ('owner_issue', 'Phòng hoặc điều kiện giao không đúng cam kết'),
        ('exception', 'Bất khả kháng hoặc cần đối chiếu nguyên nhân')])
    reason = forms.CharField(label='Lý do hủy', max_length=220, widget=forms.Textarea(attrs={'rows':2}))
    refund_bank = forms.CharField(label='Ngân hàng nhận hoàn cọc', max_length=100, required=False)
    refund_account = forms.RegexField(label='Số tài khoản nhận hoàn', regex=r'^[0-9]{1,50}$', required=False,
                                     max_length=50)
    refund_holder = forms.CharField(label='Tên chủ tài khoản', max_length=150, required=False)
    confirm = forms.BooleanField(label='Tôi xác nhận hủy đặt phòng. Việc hoàn cọc cần chủ trọ đối chiếu và xử lý.')

    def __init__(self, *args, booking=None, **kwargs):
        super().__init__(*args, **kwargs)
        from .reservation_policies import uses_cancellation_policy
        if not booking or not uses_cancellation_policy(booking) or not booking.paid_at:
            self.fields.pop('category')
        else:
            self.fields['confirm'].label = 'Tôi đã kiểm tra trường hợp hủy và điều kiện tiền cọc bên trên, xác nhận hủy đặt phòng.'


class ReservationLookupForm(BootstrapFormMixin, forms.Form):
    code = forms.CharField(label='Mã đặt', max_length=24)
    phone = forms.CharField(label='Số điện thoại đã đăng ký', max_length=20)


class ReservationRefundForm(BootstrapFormMixin, forms.Form):
    amount = MoneyField(label='Số tiền đã thực sự chuyển hoàn (đ)', min_value=1, max_digits=18, decimal_places=0)
    reference = forms.CharField(label='Mã giao dịch hoàn tiền', max_length=150)
    beneficiary_bank = forms.CharField(label='Ngân hàng đã chuyển đến', max_length=100, required=False)
    beneficiary_account = forms.RegexField(label='Tài khoản đã chuyển đến', regex=r'^[0-9]{1,50}$', max_length=50, required=False)
    beneficiary_name = forms.CharField(label='Tên người nhận tiền', max_length=150, required=False)
    note = forms.CharField(label='Nội dung đối chiếu', max_length=700, widget=forms.Textarea(attrs={'rows':2}))
    confirm = forms.BooleanField(label='Tôi đã chuyển tiền hoàn thực tế và kiểm tra đúng người nhận.')


class OwnerReservationCancelForm(BootstrapFormMixin, forms.Form):
    category = forms.ChoiceField(label='Trường hợp hủy', choices=[('', 'Chọn trường hợp'),
        ('owner_fault', 'Chủ trọ không giao phòng theo cam kết'), ('guest_request', 'Khách đề nghị hủy, cần đối chiếu'),
        ('exception', 'Bất khả kháng hoặc nguyên nhân cần đối chiếu')])
    reason = forms.CharField(label='Lý do hủy', max_length=220,
                             widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'Nhập lý do hủy để thông báo cho khách'}))
    confirm_cancel = forms.BooleanField(label='Xác nhận hủy đặt phòng', widget=forms.HiddenInput)

    def __init__(self, *args, booking=None, **kwargs):
        super().__init__(*args, **kwargs)
        from .reservation_policies import uses_cancellation_policy
        if not booking or not uses_cancellation_policy(booking) or not booking.paid_at:
            self.fields.pop('category')


class DepositReviewForm(BootstrapFormMixin, forms.Form):
    resolution = forms.ChoiceField(label='Hướng xử lý', choices=[('refund_full','Hoàn đủ cọc'),
        ('owner_fault','Hoàn cọc và trả thêm phạt cọc do lỗi chủ trọ'), ('proposal','Đề xuất hoàn một phần hoặc giữ cọc')])
    refund_amount = MoneyField(label='Số tiền đề xuất hoàn (đ)', min_value=0, max_digits=18, decimal_places=0, required=False)
    note = forms.CharField(label='Căn cứ và nội dung trao đổi', max_length=700, widget=forms.Textarea(attrs={'rows':3}))

    def clean(self):
        data = super().clean()
        if data.get('resolution') == 'proposal' and data.get('refund_amount') is None:
            self.add_error('refund_amount', 'Nhập số tiền đề xuất hoàn, có thể là 0đ.')
        return data


class DepositClaimForm(BootstrapFormMixin, forms.Form):
    reason = forms.CharField(label='Nội dung cần đối chiếu', max_length=700, widget=forms.Textarea(attrs={'rows':3}))


class CompensationForm(ReservationRefundForm):
    amount = MoneyField(label='Số tiền phạt cọc đã chuyển (đ)', min_value=1, max_digits=18, decimal_places=0)
    confirm = forms.BooleanField(label='Tôi đã chuyển riêng khoản phạt cọc và kiểm tra đúng người nhận.')


class RefundAccountForm(BootstrapFormMixin, forms.Form):
    refund_bank = forms.CharField(label='Ngân hàng nhận', max_length=100)
    refund_account = forms.RegexField(label='Số tài khoản nhận', regex=r'^[0-9]{1,50}$', max_length=50)
    refund_holder = forms.CharField(label='Tên chủ tài khoản', max_length=150)
    confirm = forms.BooleanField(label='Tôi xác nhận thông tin tài khoản nhận và đồng ý để chủ trọ đối chiếu với người chuyển cọc.')


class ArrivalChangeForm(BootstrapFormMixin, forms.Form):
    change_arrival_at = arrival_field('Ngày giờ nhận phòng mới')
    reason = forms.CharField(label='Lý do đổi ngày', max_length=220, widget=forms.Textarea(attrs={'rows':2}))
    confirm = forms.BooleanField(label='Tôi hiểu thời hạn hiện tại vẫn có hiệu lực cho đến khi chủ trọ đồng ý.')

    def __init__(self, *args, booking=None, **kwargs):
        super().__init__(*args, **kwargs)
        now = timezone.localtime()
        self.fields['change_arrival_at'].widget.attrs['min'] = (now+timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M')
        if booking and booking.paid_at:
            maximum = timezone.localtime(booking.paid_at)+timedelta(days=7)
            self.fields['change_arrival_at'].widget.attrs['max'] = maximum.strftime('%Y-%m-%dT%H:%M')
            self.fields['change_arrival_at'].help_text = f'Tối đa {maximum:%H:%M %d/%m/%Y} (giờ Việt Nam).'
