"""One-use, user-bound uploads keep large request bodies away from Vercel."""
import json
import logging
import uuid
from datetime import timedelta
from pathlib import PurePosixPath

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import storages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.db.models import F
from django.http import JsonResponse
from django.urls import Resolver404, resolve
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import UploadTicket

logger = logging.getLogger(__name__)
TICKET_FIELD = '_cloud_uploads'
IDENTITY_FIELDS = {'identity_front', 'identity_back', 'identity_front_camera', 'identity_back_camera'}
TTL = timedelta(minutes=15)


def allowed_fields(user, path):
    if not user.is_authenticated or not user.is_active or not path.startswith('/') or path.startswith('//'):
        return set()
    try:
        name = resolve(path).url_name
    except Resolver404:
        return set()
    if user.role == 'owner':
        if name in ('room_create', 'room_update'):
            return {'photos'}
        if name in ('tenant_create', 'tenant_update'):
            return IDENTITY_FIELDS
        if name == 'contract_document_upload':
            return {'file'}
        if name == 'contract_renew_offline':
            return {'signed_file'}
    if user.role == 'tenant' and name in ('my_profile', 'cooccupant_create', 'cooccupant_resubmit'):
        return IDENTITY_FIELDS
    return set()


def private_client():
    storage = storages['private']
    return storage.connection.meta.client, storage.bucket_name


@require_POST
def issue_upload(request):
    if not settings.CLOUD_DEPLOYMENT or not request.user.is_authenticated:
        return JsonResponse({'error': 'Bạn cần đăng nhập để tải tệp.'}, status=403)
    if len(request.body) > 4096:
        return JsonResponse({'error': 'Thông tin tệp không hợp lệ.'}, status=400)
    try:
        data = json.loads(request.body)
        path, field = data['path'], data['field']
        name = PurePosixPath(data['name'].replace('\\', '/')).name
        size = data['size']
        content_type = data['type']
        if field not in allowed_fields(request.user, path) or not name or len(name) > 255:
            raise ValueError
        maximum = (10 if field in ('file', 'signed_file') else 5) * 1024 * 1024
        suffix = PurePosixPath(name).suffix.lower()
        permitted = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}
        if field in ('file', 'signed_file'):
            permitted['.pdf'] = 'application/pdf'
        if suffix not in permitted or not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= maximum:
            raise ValueError
        # Browsers sometimes report an empty MIME type; use a restricted server mapping.
        content_type = permitted[suffix]
    except (ValueError, KeyError, TypeError, AttributeError):
        return JsonResponse({'error': 'Tệp không hợp lệ hoặc vượt dung lượng cho phép.'}, status=400)
    now = timezone.now()
    # Serialize issuance for this user so simultaneous tabs cannot exceed the quota.
    from accounts.models import User
    with transaction.atomic():
        User.objects.filter(pk=request.user.pk).update(last_login=F('last_login'))
        if UploadTicket.objects.filter(user=request.user, created_at__gte=now - TTL).count() >= 40:
            return JsonResponse({'error': 'Bạn đã tải nhiều tệp liên tiếp. Vui lòng chờ 15 phút.'}, status=429)
        ticket = UploadTicket.objects.create(user=request.user, target_path=path, field_name=field,
            filename=name, size=size, content_type=content_type)
    try:
        client, bucket = private_client()
        url = client.generate_presigned_url('put_object', Params={
            'Bucket': bucket, 'Key': ticket.object_key,
            'ContentType': content_type, 'ContentLength': size,
        }, ExpiresIn=600)
    except Exception:
        ticket.delete()
        logger.warning('Could not prepare cloud upload.')
        return JsonResponse({'error': 'Chưa tải được tệp. Vui lòng thử lại sau.'}, status=503)
    response = JsonResponse({'id': str(ticket.pk), 'url': url, 'type': content_type})
    response['Cache-Control'] = 'private, no-store'
    return response


class CloudUploadMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not settings.CLOUD_DEPLOYMENT or request.method != 'POST' or TICKET_FIELD not in request.POST:
            return self.get_response(request)
        tickets = []
        try:
            raw = request.POST.get(TICKET_FIELD, '')
            ids = json.loads(raw)
            if (not isinstance(ids, list) or not 1 <= len(ids) <= 14 or len(set(ids)) != len(ids)
                    or not request.user.is_authenticated):
                raise ValueError
            now = timezone.now()
            claim = uuid.uuid4()
            with transaction.atomic():
                # A write before reading also serializes concurrent redemption on SQLite.
                UploadTicket.objects.filter(pk__in=ids, user=request.user, used_at__isnull=True).update(
                    used_at=now, claim_token=claim)
                tickets = list(UploadTicket.objects.select_for_update().filter(
                    pk__in=ids, user=request.user, claim_token=claim,
                    target_path=request.path, created_at__gt=now - TTL))
                if len(tickets) != len(ids):
                    raise ValueError
            by_id = {str(item.pk): item for item in tickets}
            ordered = [by_id[item] for item in ids]
            files = request.FILES.copy()
            client, bucket = private_client()
            fields = allowed_fields(request.user, request.path)
            for item in ordered:
                if item.field_name not in fields:
                    raise ValueError
                result = client.get_object(Bucket=bucket, Key=item.object_key)
                stream = result['Body']
                try:
                    if result['ContentLength'] != item.size:
                        raise ValueError
                    content = stream.read(item.size + 1)
                finally:
                    stream.close()
                if len(content) != item.size:
                    raise ValueError
                files.appendlist(item.field_name, SimpleUploadedFile(item.filename, content, item.content_type))
            request._files = files
            return self.get_response(request)
        except (ValueError, KeyError, TypeError, ValidationError):
            return JsonResponse({'error': 'Phiên tải tệp không còn hợp lệ. Vui lòng tải lại trang và chọn lại tệp.'}, status=400)
        except Exception as error:
            # Django handles business view exceptions separately. Never disclose signed URLs or credentials.
            logger.warning('Cloud upload could not be completed (%s).', type(error).__name__)
            return JsonResponse({'error': 'Chưa lưu được tệp. Vui lòng tải lại trang và thử lại.'}, status=503)
        finally:
            for ticket in tickets:
                try:
                    client, bucket = private_client()
                    client.delete_object(Bucket=bucket, Key=ticket.object_key)
                except Exception:
                    logger.warning('Deferred temporary upload cleanup.')


def clean_uploads(limit=50):
    expired = list(UploadTicket.objects.filter(created_at__lt=timezone.now() - timedelta(hours=1))[:limit])
    if not expired:
        return 0
    client, bucket = private_client()
    cleaned = 0
    for item in expired:
        client.delete_object(Bucket=bucket, Key=item.object_key)
        item.delete()
        cleaned += 1
    return cleaned
