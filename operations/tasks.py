import logging
import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import ScheduledJob

logger = logging.getLogger(__name__)
JOB_NAMES = {'deadlines', 'emails', 'monthly', 'uploads'}


def run_job(name):
    """A DB lease prevents overlapping scheduled calls across Vercel instances."""
    if name not in JOB_NAMES:
        raise ValueError('Unknown scheduled job')
    now = timezone.now()
    token = uuid.uuid4()
    with transaction.atomic():
        ScheduledJob.objects.get_or_create(name=name)
        claimed = ScheduledJob.objects.filter(pk=name).filter(
            Q(lease_until__isnull=True) | Q(lease_until__lte=now)
        ).update(lease_until=now + timedelta(minutes=6), lease_token=token)
    if not claimed:
        return {'status': 'running'}
    try:
        if name == 'deadlines':
            from rooms.reservations import expire_reservations
            from rooms.appointment_services import expire_pending_appointments
            counts = {'reservations': expire_reservations(limit=5),
                      'appointments': expire_pending_appointments(limit=5)}
        elif name == 'emails':
            from rooms.reservations import send_reservation_emails
            from rooms.appointment_emails import pending_email_ids, dispatch_safely
            counts = {'reservations': send_reservation_emails(limit=5),
                      'appointments': sum(dispatch_safely(pk) for pk in pending_email_ids(5))}
        elif name == 'monthly':
            from billing.drafts import generate_monthly_drafts
            today = timezone.localdate()
            counts = {'drafts': generate_monthly_drafts(today.month, today.year)}
        else:
            from .uploads import clean_uploads
            counts = {'uploads': clean_uploads()}
        ScheduledJob.objects.filter(pk=name, lease_token=token).update(finished_at=timezone.now())
        return {'status': 'ok', **counts}
    finally:
        ScheduledJob.objects.filter(pk=name, lease_token=token).update(lease_until=None, lease_token=None)
