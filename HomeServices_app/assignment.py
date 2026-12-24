"""Auto-assignment of bookings to matching available workers.

Matching rules: worker account activated, marked available, designation
matches the booked service name and worker city matches the booking city
(both case/whitespace-insensitive). Among matches, the worker with the
fewest open (assigned/accepted, not completed) tasks wins; ties go to the
earliest-registered worker, so assignment is deterministic.
"""
import logging
import re

from django.db import transaction
from django.db.models import Count, Q

from .emails import send_worker_new_task_email
from .models import AssignmentRejection, Response, ServiceRequests, workers

logger = logging.getLogger(__name__)

OPEN_STATUSES = ("assigned", "accepted")


def _normalize(value):
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def worker_matches_booking(worker, booking):
    designation = _normalize(worker.designation)
    # "Other" is the registration catch-all, not a real service match.
    if not designation or designation == "other":
        return False
    return (
        designation == _normalize(booking.service.Name if booking.service_id else "")
        and _normalize(worker.city) == _normalize(booking.city.name if booking.city_id else "")
    )


def _candidate_workers(booking):
    rejected_ids = AssignmentRejection.objects.filter(
        requests=booking
    ).values_list("worker_id", flat=True)
    candidates = (
        workers.objects.filter(acc_activation=True, avalability_status=True)
        .exclude(id__in=rejected_ids)
        .select_related("admin")
        .annotate(
            open_tasks=Count(
                "response",
                filter=Q(
                    response__status=False,
                    response__requests__status__in=OPEN_STATUSES,
                ),
                distinct=True,
            )
        )
    )
    matching = [w for w in candidates if worker_matches_booking(w, booking)]
    matching.sort(key=lambda w: (w.open_tasks, w.created_at, w.id))
    return matching


def _assign_locked(booking, worker):
    """Create/replace the current assignment. Caller holds the booking lock."""
    response, _created = Response.objects.update_or_create(
        requests=booking,
        defaults={
            "assigned_worker": worker,
            "status": False,
            "accepted_at": None,
        },
    )
    booking.worker = worker
    booking.status = "assigned"
    booking.save(update_fields=["worker", "status"])
    return response


def auto_assign_booking(booking_id, request=None, notify=True):
    """Assign a pending booking to the best matching worker, if any.

    Returns the assigned worker, or None when the booking stays pending
    (no match, or it was already assigned/completed/cancelled).
    """
    assigned_worker = None
    booking = None
    with transaction.atomic():
        booking = (
            ServiceRequests.objects.select_for_update()
            .select_related("service", "city", "user__admin")
            .filter(pk=booking_id)
            .first()
        )
        if booking is None or booking.status != "pending":
            return None
        if Response.objects.filter(requests=booking, status=False).exists():
            # Already has a live assignment; never duplicate it.
            return None
        candidates = _candidate_workers(booking)
        if not candidates:
            return None
        assigned_worker = candidates[0]
        _assign_locked(booking, assigned_worker)
    if notify and assigned_worker is not None:
        send_worker_new_task_email(assigned_worker, booking, request=request)
    return assigned_worker


def manual_assign_booking(booking_id, worker_id, request=None, notify=True):
    """Admin assignment to a chosen activated worker.

    Overrides any earlier rejection by that worker. Returns
    (worker, newly_assigned) or (None, False) for completed/cancelled
    bookings. Re-assigning the same worker is a no-op (no duplicate
    assignment, no duplicate email).
    """
    with transaction.atomic():
        booking = (
            ServiceRequests.objects.select_for_update()
            .select_related("service", "city", "user__admin")
            .filter(pk=booking_id)
            .first()
        )
        if booking is None or booking.status in ("completed", "cancelled"):
            return None, False
        worker = (
            workers.objects.select_related("admin")
            .filter(pk=worker_id, acc_activation=True)
            .first()
        )
        if worker is None:
            return None, False
        current = Response.objects.filter(requests=booking).first()
        if (
            current is not None
            and current.assigned_worker_id == worker.id
            and not current.status
            and booking.status in OPEN_STATUSES
        ):
            return worker, False
        AssignmentRejection.objects.filter(requests=booking, worker=worker).delete()
        _assign_locked(booking, worker)
    if notify:
        send_worker_new_task_email(worker, booking, request=request)
    return worker, True


def assign_waiting_bookings(request=None, limit=50):
    """Try to auto-assign oldest pending bookings (e.g. a worker just
    became available/activated, or finished a job). Returns how many
    bookings were assigned."""
    pending_ids = list(
        ServiceRequests.objects.filter(status="pending")
        .order_by("dateofrequest", "id")
        .values_list("id", flat=True)[:limit]
    )
    assigned = 0
    for booking_id in pending_ids:
        if auto_assign_booking(booking_id, request=request) is not None:
            assigned += 1
    return assigned
