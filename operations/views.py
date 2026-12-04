import logging
import secrets

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .tasks import JOB_NAMES, run_job

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def scheduled_job(request, name):
    expected = settings.CRON_SECRET
    supplied = request.headers.get('Authorization', '')
    if not expected or not secrets.compare_digest(supplied, 'Bearer ' + expected):
        return JsonResponse({'status': 'unauthorized'}, status=401)
    if name not in JOB_NAMES:
        return JsonResponse({'status': 'not_found'}, status=404)
    try:
        result = run_job(name)
    except Exception as error:
        logger.warning('Scheduled job %s failed (%s).', name, type(error).__name__)
        return JsonResponse({'status': 'failed'}, status=503)
    response = JsonResponse(result)
    response['Cache-Control'] = 'no-store'
    return response


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception:
        return JsonResponse({'status': 'unavailable'}, status=503)
    response = JsonResponse({'status': 'ok'})
    response['Cache-Control'] = 'no-store'
    return response
