import re
from io import StringIO
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .assignment import auto_assign_booking
from .models import AssignmentRejection, City, Country, Feedback, Response, ServiceCatogarys, ServiceRequests, State, users, workers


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


class StarterServicesAndHomepageTests(TestCase):
    expected = {
        "Home Cleaning": 699,
        "Plumbing": 299,
        "AC Repair": 599,
        "Door Repair": 349,
        "TV Repair": 499,
        "Carpentry": 399,
        "Painting": 899,
        "Appliance Repair": 499,
        "Washing Machine Repair": 449,
    }

    def test_seed_services_is_idempotent_and_updates_starter_rows(self):
        other = ServiceCatogarys.objects.create(
            Name="Custom Service", Description="Keep me", price=123
        )

        call_command("seed_services", stdout=StringIO())
        self.assertEqual(
            dict(ServiceCatogarys.objects.filter(Name__in=self.expected).values_list("Name", "price")),
            self.expected,
        )
        self.assertTrue(
            all(
                not service.img
                for service in ServiceCatogarys.objects.filter(Name__in=self.expected)
            )
        )

        ServiceCatogarys.objects.filter(Name="Plumbing").update(price=1)
        call_command("seed_services", stdout=StringIO())

        self.assertEqual(
            ServiceCatogarys.objects.filter(Name__in=self.expected).count(), 9
        )
        self.assertEqual(ServiceCatogarys.objects.get(Name="Plumbing").price, 299)
        other.refresh_from_db()
        self.assertEqual((other.Description, other.price), ("Keep me", 123))

    def test_trimmed_homepage_and_services_render_seeded_services(self):
        call_command("seed_services", stdout=StringIO())
        user = User.objects.create_user(
            username="home@example.com", email="home@example.com", password="<redacted>"
        )
        self.client.force_login(user)

        home = self.client.get(reverse("index"))
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, "Popular services")
        self.assertNotContains(home, "Simple process")
        self.assertNotContains(home, "Book in three easy steps")
        self.assertNotContains(home, "How it works")
        self.assertNotContains(home, "Why choose Fixora")
        self.assertNotContains(home, "Professional workers")
        self.assertNotContains(home, "What customers say")
        self.assertNotContains(home, "No feedback yet")
        self.assertRegex(home.content.decode(), r'href="/bookservice/\d+"')

        services = self.client.get(reverse("services"))
        self.assertEqual(services.status_code, 200)
        for name, price in self.expected.items():
            self.assertContains(services, name)
            self.assertContains(services, f"₹{price}")
        self.assertContains(services, 'data-search="washing machine repair')
        self.assertNotContains(services, "No feedback yet")
        for photo_id in [
            "6196693",
            "6419128",
            "5463584",
            "5691518",
            "37492292",
            "6790066",
            "7218011",
            "32588545",
            "34734504",
        ]:
            self.assertContains(
                services, f"https://images.pexels.com/photos/{photo_id}/"
            )
        self.assertContains(services, 'loading="lazy"')
        self.assertContains(services, 'referrerpolicy="no-referrer"')

    def test_public_can_browse_and_booking_requires_login(self):
        call_command("seed_services", stdout=StringIO())
        service = ServiceCatogarys.objects.get(Name="AC Repair")

        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, "Popular services")
        self.assertContains(home, "Log in")
        self.assertContains(home, "Create account")
        self.assertEqual(self.client.get(reverse("services")).status_code, 200)
        self.assertEqual(self.client.get(reverse("about")).status_code, 200)

        booking_url = reverse("bookservice", args=[service.id])
        protected = self.client.get(booking_url)
        self.assertRedirects(protected, f"/login/?next={booking_url}")
        profile = self.client.get(reverse("userprofile"))
        self.assertRedirects(profile, "/login/?next=/userprofile/")

        auth = User.objects.create_user(
            username="public@example.com", email="public@example.com",
            password="TestPass123!",
        )
        users.objects.create(admin=auth, is_verified=True)
        login = self.client.post(
            reverse("login"),
            {"uname": "public@example.com", "psw": "TestPass123!", "next": booking_url},
        )
        self.assertRedirects(login, booking_url)

    def test_uploaded_service_image_wins_and_unknown_service_uses_icon(self):
        ServiceCatogarys.objects.create(
            Name="Plumbing",
            Description="Uploaded image should win",
            price=299,
            img="catogry_imgs/custom-plumbing.jpg",
        )
        ServiceCatogarys.objects.create(
            Name="Mystery Help", Description="Unknown category", price=199
        )
        user = User.objects.create_user(
            username="photos@example.com",
            email="photos@example.com",
            password="<redacted>",
        )
        self.client.force_login(user)

        services = self.client.get(reverse("services"))

        self.assertEqual(services.status_code, 200)
        self.assertContains(services, "/media/catogry_imgs/custom-plumbing.jpg")
        self.assertNotContains(
            services, "https://images.pexels.com/photos/6419128/"
        )
        self.assertContains(services, "Mystery Help")
        self.assertContains(services, "fa fa-tools")

    def test_booking_page_renders_photo_price_and_preserves_post_contract(self):
        call_command("seed_services", stdout=StringIO())
        service = ServiceCatogarys.objects.get(Name="AC Repair")
        auth_user = User.objects.create_user(
            username="booking@example.com",
            email="booking@example.com",
            password="<redacted>",
        )
        profile = users.objects.create(admin=auth_user, is_verified=True)
        self.client.force_login(auth_user)

        response = self.client.get(reverse("bookservice", args=[service.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Book AC Repair")
        self.assertContains(
            response, "https://images.pexels.com/photos/5463584/"
        )
        self.assertContains(response, "₹599")
        self.assertContains(response, "Confirm booking")
        for field in [
            'name="csrfmiddlewaretoken"',
            'name="Problem_Description"',
            'name="House_No"',
            'name="Address"',
            'name="contact"',
            'name="service"',
            'name="city"',
            'name="Pincode"',
            'name="landmark"',
        ]:
            self.assertContains(response, field)
        self.assertContains(response, f'value="{service.id}"')
        city = City.objects.get(name="Bhiwandi")
        self.assertContains(
            response, f'<option value="{city.id}" selected>Bhiwandi</option>'
        )
        self.assertNotContains(response, "Select city")
        self.assertContains(response, "Booking details")
        self.assertContains(response, "starting price")
        for clutter in [
            "Selected service",
            "Problem details",
            "Contact &amp; address",
            "Location",
            "Need help",
            "Price first",
            "BOOK A SERVICE",
            "Book a service",
            "Your booking details",
        ]:
            self.assertNotContains(response, clutter)

        post_response = self.client.post(
            reverse("bookservice", args=[service.id]),
            {
                "Problem_Description": "AC is not cooling",
                "House_No": "12",
                "Address": "Test street",
                "contact": "9999999999",
                "service": str(service.id),
                "city": str(city.id),
                "Pincode": "421302",
                "landmark": "Near station",
            },
        )

        self.assertRedirects(
            post_response,
            reverse("Viewappointment_history"),
            fetch_redirect_response=False,
        )
        booking = ServiceRequests.objects.get(user=profile, service=service)
        self.assertEqual(booking.Problem_Description, "AC is not cooling")
        self.assertEqual(booking.city, city)
        self.assertEqual(booking.city.name, "Bhiwandi")
        self.assertEqual(booking.status, "pending")


class SecurityTests(TestCase):
    def make_user(self, email="person@example.com"):
        auth = User.objects.create_user(username=email, email=email, password="StrongPass123!")
        profile = users.objects.create(admin=auth, is_verified=True)
        return auth, profile

    def test_regular_user_cannot_access_admin_pages_or_contacts(self):
        auth, _ = self.make_user()
        self.client.force_login(auth)
        for name in ("manageusers", "manageworker", "ViewRequests", "view_contacts", "admmin_home"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_anonymous_cannot_access_contacts_or_edit_profile(self):
        self.assertEqual(self.client.get(reverse("view_contacts")).status_code, 302)
        self.assertEqual(self.client.get(reverse("edit_profile")).status_code, 302)

    def test_state_changing_actions_require_post(self):
        auth, profile = self.make_user()
        admin = User.objects.create_superuser(username="admin@example.com", email="admin@example.com", password="StrongPass123!")
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("delete_user", args=[profile.id])).status_code, 405)
        self.assertTrue(User.objects.filter(id=auth.id).exists())
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)

    def test_weak_password_is_rejected_at_registration(self):
        response = self.client.post(reverse("user_registration"), {
            "fullname": "Weak User", "email": "weak@example.com",
            "contactnumber": "9999999999", "address": "Bhiwandi", "password": "12345678",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="weak@example.com").exists())

    def test_user_cannot_cancel_another_users_booking(self):
        owner, owner_profile = self.make_user("owner@example.com")
        other, _ = self.make_user("other@example.com")
        country = Country.objects.create(name="India")
        state = State.objects.create(country=country, name="Maharashtra")
        city = City.objects.create(state=state, name="Bhiwandi")
        service = ServiceCatogarys.objects.create(Name="Plumbing", Description="Fix", price=299)
        booking = ServiceRequests.objects.create(
            user=owner_profile, Problem_Description="Leak", service=service,
            Address="Addr", city=city, pin="421302", House_No="1",
            landmark="", contact="9999999999",
        )
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse("CancelRequest", args=[booking.id])).status_code, 404)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "pending")
        self.client.force_login(owner)
        self.client.post(reverse("CancelRequest", args=[booking.id]))
        booking.refresh_from_db()
        self.assertEqual(booking.status, "cancelled")

    def test_non_image_profile_upload_is_rejected(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        auth, profile = self.make_user()
        self.client.force_login(auth)
        upload = SimpleUploadedFile("evil.html", b"<script>alert(1)</script>", content_type="text/html")
        response = self.client.post(reverse("edit_profile"), {
            "first_name": "Person", "last_name": "", "email": auth.email,
            "contact_number": "", "address": "", "profile_pic": upload,
        })
        self.assertEqual(response.status_code, 200)
        profile.refresh_from_db()
        self.assertFalse(profile.profile_pic)

    def test_admin_site_registers_monitoring_models(self):
        from django.contrib import admin
        from .models import Contact, Feedback, Response, workers
        for model in (users, workers, ServiceCatogarys, ServiceRequests, Response, Feedback, Contact, City):
            self.assertIn(model, admin.site._registry)


class MyBookingsHistoryTests(TestCase):
    def make_user(self, email):
        auth = User.objects.create_user(username=email, email=email, password="Str0ng!Passw0rd")
        profile = users.objects.create(admin=auth, is_verified=True)
        return auth, profile

    def setUp(self):
        country = Country.objects.create(name="India")
        state = State.objects.create(country=country, name="Maharashtra")
        self.city = City.objects.create(state=state, name="Bhiwandi")
        self.service = ServiceCatogarys.objects.create(
            Name="AC Repair", Description="Cooling", price=599
        )

    def make_booking(self, profile, **kwargs):
        defaults = dict(
            user=profile, Problem_Description="AC is not cooling",
            service=self.service, Address="Test street", city=self.city,
            pin="421302", House_No="12", landmark="", contact="9999999999",
        )
        defaults.update(kwargs)
        return ServiceRequests.objects.create(**defaults)

    def test_booking_appears_in_history_immediately_as_pending(self):
        auth, profile = self.make_user("history@example.com")
        self.client.force_login(auth)
        post = self.client.post(
            reverse("bookservice", args=[self.service.id]),
            {
                "Problem_Description": "AC is not cooling", "House_No": "12",
                "Address": "Test street", "contact": "9999999999",
                "service": str(self.service.id), "city": str(self.city.id),
                "Pincode": "421302", "landmark": "",
            },
        )
        self.assertRedirects(post, reverse("Viewappointment_history"))
        history = self.client.get(reverse("Viewappointment_history"))
        self.assertEqual(history.status_code, 200)
        self.assertContains(history, "My bookings")
        self.assertContains(history, "AC Repair")
        self.assertContains(history, "₹599")
        self.assertContains(history, "Pending")
        self.assertContains(history, "AC is not cooling")
        self.assertContains(history, "Bhiwandi")
        self.assertContains(history, "Cancel booking")
        self.assertNotContains(history, "No bookings yet")
        self.assertNotContains(history, "No service updates yet")

    def test_empty_or_invalid_booking_is_not_created(self):
        auth, _ = self.make_user("invalid-booking@example.com")
        self.client.force_login(auth)
        url = reverse("bookservice", args=[self.service.id])

        empty = self.client.post(url, {"city": str(self.city.id)})
        self.assertEqual(empty.status_code, 200)
        self.assertContains(empty, "Please describe the problem")
        self.assertContains(empty, "valid 10-digit mobile")
        self.assertEqual(ServiceRequests.objects.count(), 0)

        invalid = self.client.post(url, {
            "Problem_Description": "AC is not cooling", "House_No": "12",
            "Address": "Test street, Bhiwandi", "contact": "12345",
            "city": str(self.city.id), "Pincode": "4213", "landmark": "",
        })
        self.assertEqual(invalid.status_code, 200)
        self.assertContains(invalid, "valid 6-digit pincode")
        self.assertEqual(ServiceRequests.objects.count(), 0)

    def test_profile_feedback_and_contact_open_with_get(self):
        auth, _ = self.make_user("pages@example.com")
        self.client.force_login(auth)
        self.assertEqual(self.client.get(reverse("userprofile")).status_code, 200)
        self.assertEqual(self.client.get(reverse("feedback_form")).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("contact")).status_code, 200)
        self.assertEqual(self.client.get("/manifest.webmanifest").status_code, 200)
        self.assertEqual(self.client.get("/sw.js").status_code, 200)

    def test_empty_state_only_when_no_bookings(self):
        auth, _ = self.make_user("empty@example.com")
        self.client.force_login(auth)
        history = self.client.get(reverse("Viewappointment_history"))
        self.assertContains(history, "No bookings yet")
        self.assertContains(history, "Browse services")

    def test_other_users_bookings_do_not_show(self):
        owner, owner_profile = self.make_user("owner2@example.com")
        other, _ = self.make_user("other2@example.com")
        self.make_booking(owner_profile, Problem_Description="Owner secret problem")
        self.client.force_login(other)
        history = self.client.get(reverse("Viewappointment_history"))
        self.assertNotContains(history, "Owner secret problem")
        self.assertContains(history, "No bookings yet")

    def test_cancelled_and_completed_statuses_display(self):
        auth, profile = self.make_user("status@example.com")
        self.make_booking(profile, status="cancelled",
                          Problem_Description="Cancelled job")
        worker_auth = User.objects.create_user(
            username="worker@example.com", email="worker@example.com",
            password="Str0ng!Passw0rd", first_name="Ravi",
        )
        worker = workers.objects.create(
            admin=worker_auth, contact_number="9999999999", address="Addr",
            city="Bhiwandi", gender="Male", designation="Technician",
            acc_activation=True,
        )
        done = self.make_booking(profile, status="assigned", worker=worker,
                                 Problem_Description="Finished job")
        Response.objects.create(requests=done, assigned_worker=worker, status=True)
        self.client.force_login(auth)
        history = self.client.get(reverse("Viewappointment_history"))
        self.assertContains(history, "Cancelled")
        self.assertContains(history, "Completed")
        self.assertContains(history, "Ravi")
        self.assertNotContains(history, "Cancel booking")


class WorkerRegistrationTests(TestCase):
    def png_upload(self, name="photo.png"):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        buf = BytesIO()
        Image.new("RGB", (10, 10), "teal").save(buf, format="PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def payload(self, **overrides):
        data = {
            "fullname": "Rahul Sharma",
            "email": "rahul.worker@example.com",
            "contactnumber": "9876543210",
            "dob": "1995-05-01",
            "city": "Bhiwandi",
            "designation": "Plumbing",
            "address": "Test address, Bhiwandi",
            "profile_pic": self.png_upload(),
            "password": "Str0ng!Passw0rd",
        }
        data.update(overrides)
        return data

    def test_worker_register_page_simplified_fields(self):
        ServiceCatogarys.objects.create(Name="Plumbing", Description="Pipes", price=299)
        response = self.client.get(reverse("Worker_Register"))
        self.assertEqual(response.status_code, 200)
        for field in (b'name="fullname"', b'name="email"', b'name="contactnumber"',
                      b'name="dob"', b'name="city"', b'value="Bhiwandi"',
                      b'name="designation"', b"Plumbing", b'name="address"',
                      b'name="profile_pic"', b'name="aadhar_card"',
                      b'name="password"', b'enctype="multipart/form-data"',
                      b"csrfmiddlewaretoken", b"admin approval"):
            self.assertIn(field, response.content)
        for removed in (b'name="firstname"', b'name="lastname"', b'name="gender"',
                        b'name="cpassword"'):
            self.assertNotIn(removed, response.content)
        # Professional centered layout: no left green brand panel or its
        # marketing text/chips, but polished section structure remains.
        for panel in (b'class="brand-panel"', b"Home services,", b"without the hassle",
                      b"Verified, experienced professionals", b'class="chip"'):
            self.assertNotIn(panel, response.content)
        for structure in (b"auth-shell plain", b"Personal details",
                          b"Service details", b"Documents",
                          b"Account security", b"upload-card",
                          b"approval-note"):
            self.assertIn(structure, response.content)
        # Other auth pages keep the split brand-panel layout unchanged.
        login = self.client.get(reverse("login"))
        self.assertEqual(login.status_code, 200)
        self.assertIn(b'class="brand-panel"', login.content)
        self.assertIn(b"without the hassle", login.content)

    def test_worker_registration_creates_pending_worker_who_cannot_login(self):
        response = self.client.post(reverse("Worker_Register"), self.payload())
        self.assertRedirects(response, reverse("login"), fetch_redirect_response=False)
        worker = workers.objects.get(admin__email="rahul.worker@example.com")
        self.assertEqual(worker.admin.first_name, "Rahul")
        self.assertEqual(worker.admin.last_name, "Sharma")
        self.assertEqual(worker.city, "Bhiwandi")
        self.assertFalse(worker.gender)
        self.assertFalse(worker.acc_activation)
        # Pending approval: login is refused with a clear message.
        login_response = self.client.post(
            reverse("login"),
            {"uname": "rahul.worker@example.com", "psw": "Str0ng!Passw0rd"},
        )
        self.assertContains(login_response, "pending admin approval")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_worker_registration_rejects_weak_password_and_bad_upload(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        weak = self.client.post(reverse("Worker_Register"), self.payload(password="123"))
        self.assertEqual(weak.status_code, 200)
        self.assertFalse(workers.objects.exists())
        bad = self.client.post(
            reverse("Worker_Register"),
            self.payload(profile_pic=SimpleUploadedFile("x.html", b"<script>1</script>", content_type="text/html")),
        )
        self.assertEqual(bad.status_code, 200)
        self.assertFalse(workers.objects.exists())


class AdminSessionPersistenceTests(TestCase):
    def test_admin_stays_logged_in_across_requests(self):
        User.objects.create_superuser(
            username="admin@example.com", email="admin@example.com",
            password="Str0ng!AdminPass",
        )
        response = self.client.post(
            reverse("login"),
            {"uname": "admin@example.com", "psw": "Str0ng!AdminPass"},
        )
        self.assertRedirects(response, reverse("admmin_home"), fetch_redirect_response=False)
        cookie = self.client.cookies.get("sessionid")
        self.assertIsNotNone(cookie)
        # Long-lived cookie, not a browser-session-only cookie.
        self.assertTrue(cookie["max-age"] and int(cookie["max-age"]) >= 60 * 60 * 24 * 7)
        for _ in range(3):
            self.assertEqual(self.client.get("/admin/").status_code, 200)
            self.assertEqual(self.client.get(reverse("admmin_home")).status_code, 200)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="fixora@example.com",
    SUPPORT_EMAIL="fixora355@gmail.com",
)
class WorkerActivationEmailTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="owner@example.com", email="owner@example.com",
            password="Str0ng!AdminPass",
        )
        self.client.force_login(self.superuser)

    def make_worker(self, email="rahul.worker@example.com", active=False, aadhar=False):
        account = User.objects.create_user(
            username=email, email=email, password="Str0ng!Passw0rd",
            first_name="Rahul", last_name="Sharma",
        )
        return workers.objects.create(
            admin=account, contact_number="9876543210", address="Addr",
            city="Bhiwandi", gender="", designation="AC Repair",
            profile_pic="workers_pic/rahul.png",
            aadhar_card="aadhar_cards/rahul.pdf" if aadhar else None,
            acc_activation=active,
        )

    def _png(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        buf = BytesIO()
        Image.new("RGB", (10, 10), "teal").save(buf, format="PNG")
        return SimpleUploadedFile("rahul.png", buf.getvalue(), content_type="image/png")

    def admin_change_data(self, worker, active=True):
        data = {
            "admin": str(worker.admin_id),
            "contact_number": worker.contact_number,
            "dob": "",
            "address": worker.address,
            "city": worker.city,
            "gender": "",
            "designation": worker.designation,
            "profile_pic": self._png(),
            "_save": "Save",
        }
        if active:
            data["acc_activation"] = "on"
        data["avalability_status"] = "on"
        return data

    def test_admin_activation_sends_email_once(self):
        worker = self.make_worker()
        url = reverse("admin:HomeServices_app_workers_change", args=[worker.pk])

        response = self.client.post(url, self.admin_change_data(worker, active=True))

        self.assertEqual(response.status_code, 302)
        worker.refresh_from_db()
        self.assertTrue(worker.acc_activation)
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["rahul.worker@example.com"])
        self.assertEqual(email.from_email, "fixora@example.com")
        self.assertEqual(
            email.subject, "Your Fixora professional account is activated"
        )
        self.assertIn("Rahul Sharma", email.body)
        self.assertIn("AC Repair in Bhiwandi", email.body)
        self.assertIn("http://testserver/", email.body)
        self.assertIn("fixora355@gmail.com", email.body)
        self.assertEqual(email.alternatives[0][1], "text/html")
        self.assertIn("Log in to Fixora", email.alternatives[0][0])

        # Saving an already-active worker again must not resend.
        response = self.client.post(url, self.admin_change_data(worker, active=True))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)

    def test_changelist_tick_activation_sends_email(self):
        worker = self.make_worker(email="list.worker@example.com")
        changelist = reverse("admin:HomeServices_app_workers_changelist")
        page = self.client.get(changelist)
        self.assertContains(page, 'name="form-0-acc_activation"')
        self.assertContains(page, 'name="form-0-avalability_status"')

        response = self.client.post(
            changelist,
            {
                "form-TOTAL_FORMS": "1",
                "form-INITIAL_FORMS": "1",
                "form-MIN_NUM_FORMS": "0",
                "form-MAX_NUM_FORMS": "1000",
                "form-0-id": str(worker.pk),
                "form-0-acc_activation": "on",
                "form-0-avalability_status": "on",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        worker.refresh_from_db()
        self.assertTrue(worker.acc_activation)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["list.worker@example.com"])

    def test_bulk_approve_action_emails_only_newly_approved(self):
        pending = self.make_worker(email="pending@example.com")
        active = self.make_worker(email="active@example.com", active=True)
        changelist = reverse("admin:HomeServices_app_workers_changelist")

        response = self.client.post(
            changelist,
            {
                "action": "approve_workers",
                "_selected_action": [str(pending.pk), str(active.pk)],
                "index": "0",
            },
        )

        self.assertEqual(response.status_code, 302)
        pending.refresh_from_db()
        self.assertTrue(pending.acc_activation)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["pending@example.com"])

    def test_custom_verify_page_activation_sends_email(self):
        worker = self.make_worker(email="verify@example.com", aadhar=True)
        response = self.client.post(
            reverse("verify_worker", args=["active", worker.pk])
        )
        self.assertRedirects(
            response, reverse("manageworker"), fetch_redirect_response=False
        )
        worker.refresh_from_db()
        self.assertTrue(worker.acc_activation)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["verify@example.com"])

        # Verifying again does not duplicate the email.
        self.client.post(reverse("verify_worker", args=["active", worker.pk]))
        self.assertEqual(len(mail.outbox), 1)

    def test_email_failure_does_not_block_activation(self):
        from unittest.mock import patch

        worker = self.make_worker(email="fail@example.com")
        changelist = reverse("admin:HomeServices_app_workers_changelist")
        with patch(
            "HomeServices_app.emails.EmailMultiAlternatives.send",
            side_effect=Exception("SMTP down"),
        ):
            response = self.client.post(
                changelist,
                {
                    "action": "approve_workers",
                    "_selected_action": [str(worker.pk)],
                    "index": "0",
                },
            )
        self.assertEqual(response.status_code, 302)
        worker.refresh_from_db()
        self.assertTrue(worker.acc_activation)
        self.assertEqual(len(mail.outbox), 0)


class WorkerDashboardTests(TestCase):
    def make_worker(self, email, first_name="Ravi", active=True, available=True):
        account = User.objects.create_user(
            username=email, email=email, password="Str0ng!Passw0rd",
            first_name=first_name, last_name="Kumar",
        )
        return workers.objects.create(
            admin=account, contact_number="9876543210", address="Addr",
            city="Bhiwandi", gender="", designation="AC Repair",
            acc_activation=active, avalability_status=available,
        )

    def make_customer(self, email, first_name="Asha"):
        account = User.objects.create_user(
            username=email, email=email, password="Str0ng!Passw0rd",
            first_name=first_name, last_name="Patil",
        )
        return users.objects.create(admin=account, is_verified=True)

    def setUp(self):
        country = Country.objects.create(name="India")
        state = State.objects.create(country=country, name="Maharashtra")
        self.city = City.objects.create(state=state, name="Bhiwandi")
        self.service = ServiceCatogarys.objects.create(
            Name="AC Repair", Description="Cooling", price=599
        )
        self.worker = self.make_worker("ravi.worker@example.com")
        self.other_worker = self.make_worker(
            "other.worker@example.com", first_name="Suresh"
        )
        self.customer = self.make_customer("asha@example.com")
        self.customer2 = self.make_customer("meena@example.com", first_name="Meena")
        self.client.force_login(self.worker.admin)

    def assign(self, customer, worker, problem, completed=False):
        booking = ServiceRequests.objects.create(
            user=customer, Problem_Description=problem, service=self.service,
            Address="Test street", city=self.city, pin="421302", House_No="12",
            landmark="", contact="9999999999", status="assigned", worker=worker,
        )
        return Response.objects.create(
            requests=booking, assigned_worker=worker, status=completed
        )

    def test_empty_dashboard_shows_zero_counts_and_empty_state(self):
        response = self.client.get(reverse("workers_home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["pending_requests"], 0)
        self.assertEqual(response.context["completed_requests"], 0)
        self.assertEqual(response.context["total_requests"], 0)
        self.assertEqual(response.context["total_clients"], 0)
        self.assertContains(response, "Hello, Ravi")
        self.assertContains(response, "AC Repair · Bhiwandi")
        self.assertContains(response, "No requests yet")
        self.assertContains(response, "You are marked available")
        # Shell: availability switch + POST logout, no old black sidebar markup.
        self.assertContains(response, 'action="%s"' % reverse("worker_availability"))
        self.assertContains(response, 'action="%s"' % reverse("logout"))
        self.assertContains(response, "Log out")
        self.assertNotContains(response, "soft-sidebar")
        self.assertNotContains(response, "Requests Finished")

    def test_dashboard_counts_are_scoped_to_logged_in_worker(self):
        self.assign(self.customer, self.worker, "AC not cooling")
        self.assign(self.customer, self.worker, "AC gas refill", completed=True)
        self.assign(self.customer2, self.worker, "AC deep service", completed=True)
        self.assign(self.customer2, self.other_worker, "Other worker job")

        response = self.client.get(reverse("workers_home"))
        self.assertEqual(response.context["pending_requests"], 1)
        self.assertEqual(response.context["completed_requests"], 2)
        self.assertEqual(response.context["total_requests"], 3)
        # Two distinct clients for this worker, not three bookings.
        self.assertEqual(response.context["total_clients"], 2)
        self.assertContains(response, "AC not cooling")
        # Unaccepted task shows Accept; Mark completed appears after accepting.
        self.assertContains(response, "Accept")
        self.assertNotContains(response, "Mark completed")
        self.assertNotContains(response, "Other worker job")
        self.assertNotContains(response, "No requests yet")

    def test_sidebar_pages_render_via_get_and_stay_scoped(self):
        self.assign(self.customer, self.worker, "Pending job here")
        self.assign(self.customer, self.worker, "Finished job here", completed=True)
        self.assign(self.customer2, self.other_worker, "Someone elses job")
        Feedback.objects.create(
            Rating=5, Description="Great work", User=self.customer.admin,
            Employ=self.worker, Date=timezone.localdate(),
        )
        Feedback.objects.create(
            Rating=1, Description="Not for Ravi", User=self.customer2.admin,
            Employ=self.other_worker, Date=timezone.localdate(),
        )

        all_requests = self.client.get(reverse("WorkerViewRequests"))
        self.assertEqual(all_requests.status_code, 200)
        self.assertContains(all_requests, "Pending job here")
        self.assertContains(all_requests, "Finished job here")
        self.assertNotContains(all_requests, "Someone elses job")

        pending = self.client.get(reverse("WorkerpendingTask"))
        self.assertContains(pending, "Pending job here")
        self.assertNotContains(pending, "Finished job here")

        completed = self.client.get(reverse("WorkerCompletedTasks"))
        self.assertEqual(completed.status_code, 200)
        self.assertContains(completed, "Finished job here")
        self.assertNotContains(completed, "Pending job here")

        feedback = self.client.get(reverse("viewworkerfeedbacks"))
        self.assertContains(feedback, "Great work")
        self.assertContains(feedback, "5.0")
        self.assertNotContains(feedback, "Not for Ravi")

        colleagues = self.client.get(reverse("ViewColleagues"))
        self.assertContains(colleagues, "Ravi Kumar (You)")
        self.assertContains(colleagues, "Suresh Kumar")
        self.assertNotContains(colleagues, "9876543210")

        profile = self.client.get(reverse("workerprofile"))
        self.assertEqual(profile.status_code, 200)
        self.assertContains(profile, "Ravi Kumar")
        self.assertContains(profile, 'name="contact_number"')

    def test_availability_toggle_is_post_only_and_scoped(self):
        self.assertEqual(
            self.client.get(reverse("worker_availability")).status_code, 405
        )
        response = self.client.post(
            reverse("worker_availability"), {"next": reverse("workers_home")}
        )
        self.assertRedirects(response, reverse("workers_home"))
        self.worker.refresh_from_db()
        self.other_worker.refresh_from_db()
        self.assertFalse(self.worker.avalability_status)
        self.assertTrue(self.other_worker.avalability_status)

        dashboard = self.client.get(reverse("workers_home"))
        self.assertContains(dashboard, "Unavailable")
        self.assertContains(dashboard, "Turn on availability")

        # Unsafe next URLs fall back to the dashboard.
        response = self.client.post(
            reverse("worker_availability"), {"next": "https://evil.example/"}
        )
        self.assertRedirects(response, reverse("workers_home"))
        self.worker.refresh_from_db()
        self.assertTrue(self.worker.avalability_status)

    def test_pending_worker_cannot_open_dashboard(self):
        pending = self.make_worker("pending.worker@example.com", active=False)
        self.client.force_login(pending.admin)
        self.assertEqual(self.client.get(reverse("workers_home")).status_code, 403)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="fixora@example.com",
)
class AutoAssignmentTests(TestCase):
    def make_worker(self, email, first_name="Ravi", designation="AC Repair",
                    city="Bhiwandi", active=True, available=True):
        account = User.objects.create_user(
            username=email, email=email, password="Str0ng!Passw0rd",
            first_name=first_name, last_name="Kumar",
        )
        return workers.objects.create(
            admin=account, contact_number="9876543210", address="Addr",
            city=city, gender="", designation=designation,
            acc_activation=active, avalability_status=available,
        )

    def setUp(self):
        country = Country.objects.create(name="India")
        state = State.objects.create(country=country, name="Maharashtra")
        self.city = City.objects.create(state=state, name="Bhiwandi")
        self.service = ServiceCatogarys.objects.create(
            Name="AC Repair", Description="Cooling", price=599
        )
        customer_auth = User.objects.create_user(
            username="customer@example.com", email="customer@example.com",
            password="Str0ng!Passw0rd", first_name="Asha", last_name="Patil",
        )
        self.customer = users.objects.create(admin=customer_auth, is_verified=True)
        self.client.force_login(customer_auth)

    def book(self, problem="AC is not cooling"):
        return self.client.post(
            reverse("bookservice", args=[self.service.id]),
            {
                "Problem_Description": problem, "House_No": "12",
                "Address": "Test street", "contact": "9999999999",
                "service": str(self.service.id), "city": str(self.city.id),
                "Pincode": "421302", "landmark": "",
            },
        )

    def test_booking_auto_assigns_matching_worker_and_emails(self):
        worker = self.make_worker("ravi@example.com")
        response = self.book()
        self.assertRedirects(response, reverse("Viewappointment_history"))
        booking = ServiceRequests.objects.get()
        self.assertEqual(booking.status, "assigned")
        self.assertEqual(booking.worker, worker)
        self.assertEqual(Response.objects.filter(requests=booking).count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["ravi@example.com"])
        self.assertIn("New Fixora task: AC Repair", mail.outbox[0].subject)
        self.assertIn("AC is not cooling", mail.outbox[0].body)
        self.assertIn("9999999999", mail.outbox[0].body)
        # Customer sees the assigned professional.
        history = self.client.get(reverse("Viewappointment_history"))
        self.assertContains(history, "Assigned")
        self.assertContains(history, "Professional: Ravi Kumar")

    def test_no_match_stays_pending_without_email(self):
        self.make_worker("plumber@example.com", designation="Plumbing")
        self.make_worker("far@example.com", city="Mumbai")
        self.make_worker("off@example.com", available=False)
        self.make_worker("pending@example.com", active=False)
        self.make_worker("other@example.com", designation="Other")
        self.book()
        booking = ServiceRequests.objects.get()
        self.assertEqual(booking.status, "pending")
        self.assertIsNone(booking.worker)
        self.assertEqual(Response.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_matching_is_case_and_whitespace_insensitive(self):
        worker = self.make_worker(
            "case@example.com", designation="  ac   repair ", city=" bhiwandi "
        )
        self.book()
        booking = ServiceRequests.objects.get()
        self.assertEqual(booking.worker, worker)

    def test_least_loaded_worker_wins(self):
        busy = self.make_worker("busy@example.com", first_name="Busy")
        free = self.make_worker("free@example.com", first_name="Free")
        existing = ServiceRequests.objects.create(
            user=self.customer, Problem_Description="Earlier job",
            service=self.service, Address="Test street", city=self.city,
            pin="421302", House_No="12", landmark="", contact="9999999999",
            status="assigned", worker=busy,
        )
        Response.objects.create(requests=existing, assigned_worker=busy)
        self.book()
        booking = ServiceRequests.objects.exclude(pk=existing.pk).get()
        self.assertEqual(booking.worker, free)

    def test_auto_assign_is_idempotent_no_duplicate(self):
        self.make_worker("ravi@example.com")
        self.book()
        booking = ServiceRequests.objects.get()
        self.assertIsNone(auto_assign_booking(booking.id))
        self.assertEqual(Response.objects.filter(requests=booking).count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_worker_accepts_then_completes(self):
        worker = self.make_worker("ravi@example.com")
        self.book()
        booking = ServiceRequests.objects.get()
        task = Response.objects.get(requests=booking)
        self.client.force_login(worker.admin)
        dashboard = self.client.get(reverse("workers_home"))
        self.assertContains(dashboard, "Accept")
        # Cannot complete before accepting.
        self.client.post(reverse("markcompleted", args=["completed", task.id]))
        task.refresh_from_db()
        self.assertFalse(task.status)
        self.client.post(reverse("acceptrequest", args=["accept", task.id]))
        booking.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(booking.status, "accepted")
        self.assertIsNotNone(task.accepted_at)
        history = self.client.get(reverse("workers_home"))
        self.assertContains(history, "Mark completed")
        self.client.post(reverse("markcompleted", args=["completed", task.id]))
        booking.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(booking.status, "completed")
        self.assertTrue(task.status)

    def test_reject_reassigns_to_next_worker_excluding_rejecter(self):
        first = self.make_worker("first@example.com", first_name="First")
        second = self.make_worker("second@example.com", first_name="Second")
        self.book()
        booking = ServiceRequests.objects.get()
        self.assertEqual(booking.worker, first)
        task = Response.objects.get(requests=booking)
        self.client.force_login(first.admin)
        self.client.post(reverse("reject", args=["reject", task.id]))
        booking.refresh_from_db()
        self.assertEqual(booking.status, "assigned")
        self.assertEqual(booking.worker, second)
        self.assertTrue(
            AssignmentRejection.objects.filter(requests=booking, worker=first).exists()
        )
        self.assertEqual(Response.objects.filter(requests=booking).count(), 1)
        self.assertEqual(mail.outbox[-1].to, ["second@example.com"])
        # Second rejects too: nobody left, back to pending for admin.
        task2 = Response.objects.get(requests=booking)
        self.client.force_login(second.admin)
        self.client.post(reverse("reject", args=["reject", task2.id]))
        booking.refresh_from_db()
        self.assertEqual(booking.status, "pending")
        self.assertIsNone(booking.worker)
        self.assertEqual(Response.objects.filter(requests=booking).count(), 0)

    def test_admin_manual_assign_still_works_and_emails(self):
        worker = self.make_worker("manual@example.com", designation="Plumbing")
        self.book()
        booking = ServiceRequests.objects.get()
        self.assertEqual(booking.status, "pending")
        admin = User.objects.create_superuser(
            username="admin@example.com", email="admin@example.com",
            password="Str0ng!Passw0rd",
        )
        self.client.force_login(admin)
        page = self.client.get(reverse("AssignWorker", args=[booking.id]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Plumbing")
        mail.outbox.clear()
        self.client.post(
            reverse("AssignWorker", args=[booking.id]),
            {"assigned_worker": str(worker.id)},
        )
        booking.refresh_from_db()
        self.assertEqual(booking.status, "assigned")
        self.assertEqual(booking.worker, worker)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["manual@example.com"])
        # Re-assigning the same worker: no duplicate, no second email.
        self.client.post(
            reverse("AssignWorker", args=[booking.id]),
            {"assigned_worker": str(worker.id)},
        )
        self.assertEqual(Response.objects.filter(requests=booking).count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_availability_toggle_picks_up_waiting_booking(self):
        worker = self.make_worker("ravi@example.com", available=False)
        self.book()
        booking = ServiceRequests.objects.get()
        self.assertEqual(booking.status, "pending")
        self.client.force_login(worker.admin)
        self.client.post(reverse("worker_availability"), {})
        booking.refresh_from_db()
        self.assertEqual(booking.status, "assigned")
        self.assertEqual(booking.worker, worker)
        self.assertEqual(mail.outbox[-1].to, ["ravi@example.com"])

    def test_email_failure_does_not_block_assignment(self):
        from unittest.mock import patch
        worker = self.make_worker("ravi@example.com")
        with patch(
            "HomeServices_app.emails.EmailMultiAlternatives.send",
            side_effect=Exception("SMTP down"),
        ):
            self.book()
        booking = ServiceRequests.objects.get()
        self.assertEqual(booking.status, "assigned")
        self.assertEqual(booking.worker, worker)
