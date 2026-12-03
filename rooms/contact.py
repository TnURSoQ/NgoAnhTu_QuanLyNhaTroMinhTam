"""Public contact destinations, configured only by the landlord."""
import re
from urllib.parse import urlsplit, parse_qs
from django import forms
from django.core.exceptions import ValidationError
from accounts.forms import BootstrapFormMixin
from .models import PropertyInfo


def phone_number(value):
    value=re.sub(r'[\s().-]', '', value or '')
    if value.startswith('+84'):value='0'+value[3:]
    elif value.startswith('0084'):value='0'+value[4:]
    if value and not re.fullmatch(r'0[0-9]{9,10}',value):
        raise ValidationError('Nhập số điện thoại Việt Nam gồm 10 hoặc 11 chữ số, bắt đầu bằng 0.')
    return value


def messenger_link(value):
    value=(value or '').strip()
    if not value:return ''
    if '://' not in value:value='https://'+value
    try:
        parts=urlsplit(value)
        port=parts.port
    except ValueError:raise ValidationError('Đường dẫn Messenger không hợp lệ.')
    if parts.scheme!='https' or parts.username or parts.password or port:
        raise ValidationError('Dùng đường dẫn HTTPS chính thức của Messenger hoặc Facebook.')
    host=(parts.hostname or '').lower()
    path=parts.path.strip('/')
    if host in ('facebook.com','www.facebook.com','m.facebook.com'):
        if path=='profile.php':path=parse_qs(parts.query).get('id',[''])[0]
        elif path.startswith('messages/t/'):path=path[len('messages/t/'):]
        elif path in ('groups','marketplace','share','reel','watch','l.php','login','events'):path=''
    elif host in ('messenger.com','www.messenger.com'):
        path=path[2:] if path.startswith('t/') else ''
    elif host not in ('m.me','www.m.me'):
        raise ValidationError('Nhập link m.me, messenger.com/t hoặc trang Facebook của chủ trọ.')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,149}',path):
        raise ValidationError('Nhập đường dẫn nhắn tin đầy đủ, ví dụ https://m.me/ten-trang.')
    return 'https://m.me/'+path


class PublicContactForm(BootstrapFormMixin,forms.ModelForm):
    same_phone=forms.BooleanField(label='Zalo dùng cùng số điện thoại',required=False)
    contact_messenger=forms.CharField(label='Đường dẫn Messenger',required=False,max_length=300,
        widget=forms.URLInput(attrs={'placeholder':'https://m.me/ten-trang'}),
        help_text='Dán link Messenger hoặc link trang Facebook. Để trống khi chưa sử dụng.')

    class Meta:
        model=PropertyInfo
        fields=['contact_phone','contact_zalo_phone','contact_messenger']
        widgets={'contact_phone':forms.TextInput(attrs={'type':'tel','inputmode':'tel','autocomplete':'tel'}),
                 'contact_zalo_phone':forms.TextInput(attrs={'type':'tel','inputmode':'tel','autocomplete':'off'}),
                 'contact_messenger':forms.TextInput(attrs={'type':'url','placeholder':'https://m.me/ten-trang'})}
        help_texts={'contact_phone':'Khách bấm gọi để mở ứng dụng điện thoại hoặc sao chép số.',
                    'contact_zalo_phone':'Nhập số có tài khoản Zalo, hoặc tích dùng chung số điện thoại.',
                    'contact_messenger':'Có thể dán link Messenger hoặc link trang Facebook. Để trống khi chưa sử dụng.'}

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.initial['same_phone']=bool(self.instance.contact_phone and self.instance.contact_phone==self.instance.contact_zalo_phone)

    def clean_contact_phone(self):return phone_number(self.cleaned_data['contact_phone'])
    def clean_contact_zalo_phone(self):return phone_number(self.cleaned_data['contact_zalo_phone'])
    def clean_contact_messenger(self):return messenger_link(self.cleaned_data['contact_messenger'])

    def clean(self):
        data=super().clean()
        if data.get('same_phone'):
            if not data.get('contact_phone'):
                self.add_error('contact_phone','Nhập số điện thoại để dùng chung với Zalo.')
            else:data['contact_zalo_phone']=data['contact_phone']
        return data


def public_contacts(info, fallback_phone=''):
    try:phone=phone_number(info.contact_phone or fallback_phone)
    except ValidationError:phone=''
    try:zalo=phone_number(info.contact_zalo_phone)
    except ValidationError:zalo=''
    try:messenger=messenger_link(info.contact_messenger)
    except (ValidationError,ValueError):messenger=''
    return {'phone':phone,'phone_url':'tel:+84'+phone[1:] if phone else '',
            'zalo_url':'https://zalo.me/'+zalo if zalo else '', 'messenger_url':messenger,
            'enabled':bool(phone or zalo or messenger)}
