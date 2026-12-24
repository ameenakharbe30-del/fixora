import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.urls import reverse
from django.utils.html import escape

logger = logging.getLogger(__name__)


def _login_url(request=None):
    path = reverse("login")
    if request is not None:
        return request.build_absolute_uri(path)
    site_url = (getattr(settings, "SITE_URL", "") or "").strip().rstrip("/")
    if site_url:
        return f"{site_url}{path}"
    return path


def send_worker_activation_email(worker, request=None):
    """Notify a worker that admin approved their account.

    Returns True when Django reports the message was sent. Email problems
    are logged and return False so activation itself is never rolled back.
    """
    account = worker.admin
    recipient = (account.email or "").strip()
    if not recipient:
        logger.warning("Worker %s activated without an email address", worker.pk)
        return False

    name = account.get_full_name().strip() or account.username or "there"
    designation = (worker.designation or "home services").strip()
    city = (worker.city or "").strip()
    login_url = _login_url(request)
    support_email = getattr(settings, "SUPPORT_EMAIL", "fixora355@gmail.com")
    subject = "Your Fixora professional account is activated"

    approved_for = designation + (f" in {city}" if city else "")
    text_body = (
        f"Hello {name},\n\n"
        "Good news — your Fixora professional account has been approved "
        f"and activated for {approved_for}.\n\n"
        "You can now log in and start receiving service requests:\n"
        f"{login_url}\n\n"
        f"If you need help, contact us at {support_email}.\n\n"
        "Welcome to Fixora,\n"
        "Team Fixora\n"
    )
    html_body = f"""<!doctype html>
<html>
  <body style="margin:0;padding:24px;background:#f4f7f6;font-family:Arial,sans-serif;color:#173b36;">
    <div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #dce8e4;border-radius:16px;padding:32px;">
      <div style="font-size:24px;font-weight:700;color:#0f766e;margin-bottom:24px;">Fixora</div>
      <h1 style="font-size:22px;line-height:1.35;margin:0 0 16px;">Your account is activated</h1>
      <p style="line-height:1.6;margin:0 0 14px;">Hello {escape(name)},</p>
      <p style="line-height:1.6;margin:0 0 14px;">Good news — your Fixora professional account has been approved and activated for <strong>{escape(approved_for)}</strong>.</p>
      <p style="line-height:1.6;margin:0 0 24px;">You can now log in and start receiving service requests.</p>
      <p style="margin:0 0 24px;"><a href="{escape(login_url)}" style="display:inline-block;background:#0f766e;color:#ffffff;text-decoration:none;font-weight:700;padding:12px 20px;border-radius:10px;">Log in to Fixora</a></p>
      <p style="line-height:1.6;margin:0;color:#5b6f6a;">If you need help, contact us at <a href="mailto:{escape(support_email)}" style="color:#0f766e;">{escape(support_email)}</a>.</p>
    </div>
  </body>
</html>"""

    try:
        message = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient],
            reply_to=[support_email],
        )
        message.attach_alternative(html_body, "text/html")
        sent = message.send(fail_silently=False)
    except Exception:
        logger.exception(
            "Failed to send Fixora worker activation email to worker %s", worker.pk
        )
        return False
    return sent == 1
