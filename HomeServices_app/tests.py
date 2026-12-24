import re
from datetime import timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import users


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="fixora@example.com",
    OTP_RESEND_COOLDOWN_SECONDS=0,
)
class OTPRegistrationTests(TestCase):
    def register(
        self, email="new.user@example.com", password="TestPass123!", fullname="New User"
    ):
        return self.client.post(
            reverse("user_registration"),
            {
                "fullname": fullname,
                "email": email,
                "contactnumber": "9999999999",
                "address": "Test address",
                "password": password,
            },
        )

    def otp_from_last_email(self):
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_registration_sends_otp_email_and_creates_inactive_user(self):
        response = self.register()

        profile = users.objects.get(admin__email="new.user@example.com")
        self.assertRedirects(response, reverse("verify_otp", args=[profile.id]))
        self.assertFalse(profile.admin.is_active)
        self.assertFalse(profile.is_verified)
        # Full name is split for display; no gender/photo needed to register.
        self.assertEqual(profile.admin.first_name, "New")
        self.assertEqual(profile.admin.last_name, "User")
        self.assertFalse(profile.gender)
        self.assertFalse(profile.profile_pic)
        self.assertTrue(profile.otp)  # hashed OTP is stored
        self.assertIsNotNone(profile.otp_expires_at)

        otp = self.otp_from_last_email()
        self.assertEqual(mail.outbox[0].to, ["new.user@example.com"])
        self.assertEqual(mail.outbox[0].from_email, "fixora@example.com")
        # Plain OTP must not be what is stored in the database.
        self.assertNotEqual(profile.otp, otp)

    def test_registration_page_has_simplified_fields(self):
        response = self.client.get(reverse("user_registration"))

        self.assertEqual(response.status_code, 200)
        for field in [b'name="fullname"', b'name="email"', b'name="contactnumber"',
                      b'name="address"', b'name="password"']:
            self.assertIn(field, response.content)
        for removed in [b'name="firstname"', b'name="lastname"', b'name="gender"',
                        b'name="cpassword"', b'name="profile_pic"']:
            self.assertNotIn(removed, response.content)

    def test_single_word_name_registers(self):
        self.register(email="single@example.com", fullname="Ameena")

        profile = users.objects.get(admin__email="single@example.com")
        self.assertEqual(profile.admin.first_name, "Ameena")
        self.assertEqual(profile.admin.last_name, "")

    def test_correct_otp_verifies_and_activates_user(self):
        self.register()
        otp = self.otp_from_last_email()
        profile = users.objects.get(admin__email="new.user@example.com")

        response = self.client.post(reverse("verify_otp", args=[profile.id]), {"otp": otp})

        self.assertRedirects(response, reverse("login"), fetch_redirect_response=False)
        profile.refresh_from_db()
        self.assertTrue(profile.is_verified)
        self.assertTrue(profile.admin.is_active)
        self.assertIsNone(profile.otp)

    def test_expired_otp_is_rejected(self):
        self.register()
        otp = self.otp_from_last_email()
        profile = users.objects.get(admin__email="new.user@example.com")
        profile.otp_expires_at = timezone.now() - timedelta(minutes=1)
        profile.save(update_fields=["otp_expires_at"])

        response = self.client.post(reverse("verify_otp", args=[profile.id]), {"otp": otp})

        self.assertEqual(response.status_code, 200)
        profile.refresh_from_db()
        self.assertFalse(profile.is_verified)
        self.assertFalse(profile.admin.is_active)

    def test_duplicate_verified_email_does_not_crash(self):
        auth_user = User.objects.create_user(
            username="existing@example.com",
            email="existing@example.com",
            password="TestPass123!",
            is_active=True,
        )
        users.objects.create(admin=auth_user, is_verified=True)

        response = self.register(email="existing@example.com")

        self.assertRedirects(response, reverse("login"), fetch_redirect_response=False)
        self.assertEqual(User.objects.filter(email="existing@example.com").count(), 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_duplicate_unverified_email_resends_otp_without_new_account(self):
        self.register()
        mail.outbox.clear()

        response = self.register()

        profile = users.objects.get(admin__email="new.user@example.com")
        self.assertRedirects(response, reverse("verify_otp", args=[profile.id]))
        self.assertEqual(User.objects.filter(email="new.user@example.com").count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_wrong_otp_attempts_are_limited(self):
        self.register()
        otp = self.otp_from_last_email()
        wrong_otp = "000000" if otp != "000000" else "111111"
        profile = users.objects.get(admin__email="new.user@example.com")

        for _ in range(5):
            response = self.client.post(
                reverse("verify_otp", args=[profile.id]), {"otp": wrong_otp}
            )
            self.assertEqual(response.status_code, 200)

        profile.refresh_from_db()
        self.assertEqual(profile.otp_attempts, 5)
        self.assertIsNone(profile.otp)  # invalidated after max attempts
        self.assertFalse(profile.is_verified)

        # Even the correct code no longer works; a resend is required.
        self.client.post(reverse("verify_otp", args=[profile.id]), {"otp": otp})
        profile.refresh_from_db()
        self.assertFalse(profile.is_verified)

    def test_resend_otp_issues_a_working_code(self):
        self.register()
        profile = users.objects.get(admin__email="new.user@example.com")
        mail.outbox.clear()

        response = self.client.post(reverse("resend_otp", args=[profile.id]))

        self.assertRedirects(response, reverse("verify_otp", args=[profile.id]))
        otp = self.otp_from_last_email()
        self.client.post(reverse("verify_otp", args=[profile.id]), {"otp": otp})
        profile.refresh_from_db()
        self.assertTrue(profile.is_verified)
        self.assertTrue(profile.admin.is_active)
