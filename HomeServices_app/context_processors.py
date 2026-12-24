from .models import workers


def worker_shell(request):
    """Expose the signed-in worker (if any) to the shared worker layout."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    worker = (
        workers.objects.select_related("admin")
        .filter(admin=user, acc_activation=True)
        .first()
    )
    if worker is None:
        return {}
    return {"current_worker": worker}
