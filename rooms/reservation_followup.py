"""Operational deadlines; never release a room or decide a deposit outcome."""
from datetime import timedelta
from django.utils import timezone

REVIEW_HOURS = 48
PAYOUT_HOURS = 72
CONTRACT_HOURS = 24


def prepare_payout(booking):
    from .reservations import balance
    from .reservation_settlement import compensation_remaining
    if booking.status not in ('cancelled','expired') or booking.review_state in ('open','proposed','disputed'):
        return
    if balance(booking) <= 0 and compensation_remaining(booking) <= 0:
        return
    if not booking.payout_approved_at:
        booking.payout_approved_at = timezone.now()
    if all((booking.refund_bank.strip(), booking.refund_account.strip(), booking.refund_holder.strip())) and not booking.payout_due_at:
        # Updating account details or splitting a payout must not restart an existing clock.
        booking.payout_due_at = timezone.now() + timedelta(hours=PAYOUT_HOURS)


def followup_context(booking):
    from .reservations import balance
    from .reservation_settlement import compensation_remaining
    now=timezone.now()
    contract_due = booking.arrived_at + timedelta(hours=CONTRACT_HOURS) if booking.status=='arrived' and booking.arrived_at else None
    review_due = booking.review_due_at if booking.review_state in ('open','disputed') else None
    payout_open = booking.status in ('cancelled','expired') and (balance(booking)>0 or compensation_remaining(booking)>0)
    payout_due = booking.payout_due_at if payout_open else None
    return {'contract_followup_at':contract_due, 'contract_followup_late':bool(contract_due and contract_due<=now),
            'review_deadline':review_due, 'review_overdue':bool(review_due and review_due<=now),
            'payout_deadline':payout_due, 'payout_overdue':bool(payout_due and payout_due<=now),
            'payout_needs_account':bool(payout_open and booking.payout_approved_at and not all((booking.refund_bank,booking.refund_account,booking.refund_holder)))}
