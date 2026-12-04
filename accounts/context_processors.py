from django.conf import settings

from .forms import LoginForm


def site_info(request):
    from rooms.models import PropertyInfo
    from rooms.contact import public_contacts
    contact=public_contacts(PropertyInfo.current())
    context = {
        'SITE_NAME': getattr(settings, 'SITE_NAME', 'Nhà trọ Minh Tâm'),
        'SITE_ADDRESS': getattr(settings, 'SITE_ADDRESS', ''),
        'SITE_PHONE': contact['phone'] or getattr(settings,'SITE_PHONE',''),
        'public_contacts':contact,
        'cloud_uploads_enabled': getattr(settings, 'CLOUD_DEPLOYMENT', False),
        'sepay_mode': settings.SEPAY_MODE,
        'sepay_secret_configured': bool(settings.SEPAY_WEBHOOK_SECRET),
    }
    if not request.user.is_authenticated:
        form = LoginForm(request=request, auto_id='modal_%s')
        form.fields['username'].widget.attrs.pop('autofocus', None)
        context['modal_login_form'] = form
    return context
