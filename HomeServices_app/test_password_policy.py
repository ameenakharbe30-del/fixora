from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase


class PasswordPolicyTests(SimpleTestCase):
    """Any password longer than 5 characters is accepted (Ameena's call)."""

    def test_six_character_passwords_are_accepted(self):
        for password in ("123456", "abcdef", "password", "aaaaaa"):
            validate_password(password)  # should not raise

    def test_five_or_fewer_characters_are_rejected(self):
        for password in ("12345", "abc", ""):
            with self.assertRaises(ValidationError):
                validate_password(password)
