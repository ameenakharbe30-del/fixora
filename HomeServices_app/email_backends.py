"""Email backend that sends through Brevo's HTTPS API.

Render's free web services block outbound SMTP ports (25, 465, 587), so
Gmail SMTP hangs there until the request dies with a 502. Brevo's API
runs over HTTPS (port 443), which is not blocked.

Set BREVO_API_KEY in the environment to enable this backend. The sender
address (DEFAULT_FROM_EMAIL) must be a verified sender in Brevo.
"""

import json
import urllib.error
import urllib.request

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from django.utils.encoding import force_str

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


def _parse_address(address):
    """Return {'email': ..., 'name': ...} for 'Name <a@b.c>' or 'a@b.c'."""
    address = force_str(address).strip()
    if "<" in address and address.endswith(">"):
        name, _, rest = address.partition("<")
        email = rest[:-1].strip()
        name = name.strip().strip('"')
        if name:
            return {"email": email, "name": name}
        return {"email": email}
    return {"email": address}


class BrevoEmailBackend(BaseEmailBackend):
    def __init__(self, api_key=None, timeout=None, **kwargs):
        super().__init__(**kwargs)
        self.api_key = (
            getattr(settings, "BREVO_API_KEY", "") if api_key is None else api_key
        )
        self.timeout = timeout or getattr(settings, "EMAIL_TIMEOUT", None) or 10

    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        if not self.api_key:
            if self.fail_silently:
                return 0
            raise RuntimeError("BREVO_API_KEY is not set")
        sent = 0
        for message in email_messages:
            try:
                self._send(message)
            except Exception:
                if not self.fail_silently:
                    raise
            else:
                sent += 1
        return sent

    def _send(self, message):
        payload = {
            "sender": _parse_address(message.from_email),
            "to": [_parse_address(addr) for addr in message.to],
            "subject": message.subject,
            "textContent": message.body,
        }
        if message.cc:
            payload["cc"] = [_parse_address(addr) for addr in message.cc]
        if message.bcc:
            payload["bcc"] = [_parse_address(addr) for addr in message.bcc]
        if message.reply_to:
            payload["replyTo"] = _parse_address(message.reply_to[0])
        for content, mimetype in getattr(message, "alternatives", []):
            if mimetype == "text/html":
                payload["htmlContent"] = content
                break

        request = urllib.request.Request(
            BREVO_API_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "api-key": self.api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            raise RuntimeError(
                f"Brevo API error {exc.code}: {detail}"
            ) from exc
