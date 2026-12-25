import json
from unittest import mock

from django.core.mail import EmailMultiAlternatives, send_mail
from django.test import SimpleTestCase, override_settings

from HomeServices_app.email_backends import BrevoEmailBackend, _parse_address


class _FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b'{"messageId":"test"}'


@override_settings(BREVO_API_KEY="test-key", EMAIL_TIMEOUT=10)
class BrevoEmailBackendTests(SimpleTestCase):
    def test_parse_address(self):
        self.assertEqual(
            _parse_address("Fixora <fixora355@gmail.com>"),
            {"email": "fixora355@gmail.com", "name": "Fixora"},
        )
        self.assertEqual(
            _parse_address("fixora355@gmail.com"),
            {"email": "fixora355@gmail.com"},
        )

    def test_send_mail_posts_to_brevo_api(self):
        backend = BrevoEmailBackend()
        with mock.patch(
            "HomeServices_app.email_backends.urllib.request.urlopen",
            return_value=_FakeResponse(),
        ) as urlopen:
            sent = send_mail(
                "Fixora OTP Verification",
                "Your code is 123456",
                "fixora355@gmail.com",
                ["user@example.com"],
                connection=backend,
            )
        self.assertEqual(sent, 1)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(request.headers.get("Api-key"), "test-key")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["sender"], {"email": "fixora355@gmail.com"})
        self.assertEqual(payload["to"], [{"email": "user@example.com"}])
        self.assertEqual(payload["subject"], "Fixora OTP Verification")
        self.assertIn("123456", payload["textContent"])
        self.assertEqual(urlopen.call_args.kwargs.get("timeout"), 10)

    def test_html_alternative_is_included(self):
        backend = BrevoEmailBackend()
        message = EmailMultiAlternatives(
            "Subject", "plain", "fixora355@gmail.com", ["user@example.com"],
            connection=backend,
        )
        message.attach_alternative("<p>html</p>", "text/html")
        with mock.patch(
            "HomeServices_app.email_backends.urllib.request.urlopen",
            return_value=_FakeResponse(),
        ) as urlopen:
            self.assertEqual(message.send(), 1)
        payload = json.loads(urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(payload["htmlContent"], "<p>html</p>")

    def test_missing_key_raises_unless_fail_silently(self):
        backend = BrevoEmailBackend(api_key="")
        with self.assertRaises(RuntimeError):
            backend.send_messages([mock.Mock()])
        quiet = BrevoEmailBackend(api_key="", fail_silently=True)
        self.assertEqual(quiet.send_messages([mock.Mock()]), 0)
