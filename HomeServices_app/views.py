from datetime import datetime, timedelta
import logging
import secrets
import email
import os
import random
import re
from urllib import request
from django.db.models import Q
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.password_validation import validate_password
from django.utils.http import url_has_allowed_host_and_scheme
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.core.cache import cache
from django.views.decorators.http import require_POST
from django.contrib.auth.models import User
from django.http import HttpResponseRedirect, HttpResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.views import View
from django.db import transaction
from .models import AssignmentRejection, ContactMessage, Response, State, workers, users, ServiceCatogarys, Country, City, Feedback, ServiceRequests
from .assignment import assign_waiting_bookings, auto_assign_booking, manual_assign_booking
from .emails import send_worker_activation_email
from .forms import stateform
from django.shortcuts import render, redirect

from django.contrib import messages
from .models import City   
from django.db import models
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.contrib.auth.hashers import make_password
from .models import Contact 

from django.contrib.auth.decorators import login_required

from django.contrib.auth.views import PasswordChangeView, PasswordResetView



class Commenlib:
    def __init__(self):
        self.DEFAULT_REDIRECT_PATH={'ROOT':'/login/'}

common_lib = Commenlib()

logger = logging.getLogger(__name__)

class AdminRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def test_func(self):
        return self.request.user.is_superuser
    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            return HttpResponse("Unauthorized", status=403)
        return super().handle_no_permission()

class WorkerRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def test_func(self):
        return workers.objects.filter(admin=self.request.user, acc_activation=True).exists()
    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            return HttpResponse("Unauthorized", status=403)
        return super().handle_no_permission()

class UserRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def test_func(self):
        return users.objects.filter(admin=self.request.user).exists()
    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            return HttpResponse("Unauthorized", status=403)
        return super().handle_no_permission()

def _password_error(password, user=None):
    try:
        validate_password(password, user=user)
    except ValidationError as exc:
        return " ".join(exc.messages)
    return None

def _upload_error(upload, *, allow_pdf=False):
    """Reject oversized/non-image uploads (SVG/HTML can carry scripts)."""
    if not upload:
        return None
    if upload.size > 5 * 1024 * 1024:
        return "File is too large. Maximum size is 5 MB."
    try:
        upload.seek(0)
        header = upload.read(8)
        upload.seek(0)
    except Exception:
        return "Could not read the uploaded file."
    if allow_pdf and header.startswith(b"%PDF-"):
        return None
    try:
        from PIL import Image
        with Image.open(upload) as image:
            image.verify()
            fmt = image.format
    except Exception:
        return "Please upload a valid JPG, PNG or WebP image" + (" or PDF." if allow_pdf else ".")
    finally:
        try:
            upload.seek(0)
        except Exception:
            pass
    if fmt not in {"JPEG", "PNG", "WEBP"}:
        return "Please upload a valid JPG, PNG or WebP image" + (" or PDF." if allow_pdf else ".")
    return None


def _client_ip(request):
    if os.environ.get("TRUST_PROXY_HEADERS", "").lower() in {"1", "true", "yes"}:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")

def _rate_limited(request, action, limit, window_seconds, identity=""):
    """Small cache-based throttle; use Redis if Fixora scales to many instances."""
    key = f"ratelimit:{action}:{_client_ip(request)}:{identity.lower()}"
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window_seconds)
        count = 1
    return count > limit

def _clear_rate_limit(request, action, identity=""):
    cache.delete(f"ratelimit:{action}:{_client_ip(request)}:{identity.lower()}")

class RateLimitedPasswordResetView(PasswordResetView):
    """Password reset with a throttle so it cannot be used to bomb inboxes."""

    def post(self, request, *args, **kwargs):
        email = (request.POST.get("email") or "").strip().lower()
        if _rate_limited(request, "password_reset", 5, 60 * 60, email):
            messages.error(request, "Too many password reset requests. Please try again later.")
            return redirect("password-reset")
        return super().post(request, *args, **kwargs)


# Create your views here.
class Login(View):
    def get(self, request):
        if request.user.is_authenticated:
            if request.user.is_superuser:
                return redirect('admmin_home')
            if workers.objects.filter(admin=request.user, acc_activation=True).exists():
                return redirect('workers_home')
            if users.objects.filter(admin=request.user).exists():
                return redirect('index')
        return render(request, 'login.html', {'next': request.GET.get('next', '')})

    def post(self,request):
        username = (request.POST.get('uname') or '').strip()
        if _rate_limited(request, 'login', 10, 15 * 60, username):
            return render(request, 'login.html', {'error_msg': 'Too many login attempts. Please wait 15 minutes and try again.', 'next': request.POST.get('next', '')})
        password = request.POST.get('psw') or ''
        user = authenticate(username=username, password=password)

        if user is not None:
            worker = workers.objects.filter(admin=user).first()
            if worker is not None and not worker.acc_activation:
                return render(request, 'login.html', {'error_msg': "Your worker account is pending admin approval.", 'next': request.POST.get('next', '')})
            _clear_rate_limit(request, 'login', username)
            login(request, user)

            # ✅ Admin
            if user.is_superuser:
                return redirect('admmin_home')

            # ✅ Worker
            elif workers.objects.filter(admin=user).exists():
                return redirect('workers_home')

            # ✅ Client
            elif users.objects.filter(admin=user).exists():
                next_url = request.POST.get('next', '')
                if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                    return redirect(next_url)
                return redirect('index')

            else:
                return redirect('login')

        else:
            return render(request, 'login.html', {'error_msg': "Invalid credentials.", 'next': request.POST.get('next', '')})

@require_POST
def logout_view(request):
    logout(request)
    return redirect('index')



from django.core.mail import send_mail
from django.shortcuts import render, redirect
from django.views import View
from django.contrib.auth.models import User
from .models import users  # your profile model

# --- OTP helpers -----------------------------------------------------------

def _issue_otp(profile):
    """Generate a fresh OTP for a profile, store only its hash, return plain OTP."""
    otp = f"{secrets.randbelow(900000) + 100000:06d}"
    now = timezone.now()
    profile.otp = make_password(otp)
    profile.otp_expires_at = now + timedelta(minutes=settings.OTP_EXPIRY_MINUTES)
    profile.otp_attempts = 0
    profile.otp_last_sent_at = now
    profile.save(update_fields=["otp", "otp_expires_at", "otp_attempts", "otp_last_sent_at"])
    return otp


def _send_otp_email(profile, otp):
    """Send the OTP email. Returns True only if Django reports 1 message sent."""
    recipient = profile.admin.email
    try:
        sent = send_mail(
            "Fixora OTP Verification",
            (
                f"Your Fixora verification code is {otp}. "
                f"It expires in {settings.OTP_EXPIRY_MINUTES} minutes. "
                "If you did not create a Fixora account, ignore this email."
            ),
            settings.DEFAULT_FROM_EMAIL,
            [recipient],
            fail_silently=False,
        )
    except Exception:
        logger.exception("Failed to send Fixora OTP email")
        return False
    return sent == 1


def _otp_redirect_with_message(request, profile, otp_sent, resent=False):
    if otp_sent:
        messages.success(
            request,
            "A new OTP has been sent to your email." if resent else "OTP sent to your email.",
        )
    else:
        # Never reveal the OTP itself in a page message.
        messages.error(
            request,
            "We could not send the OTP email. Please check the email settings "
            "or use Resend OTP to try again.",
        )
    return redirect("verify_otp", user_id=profile.id)


class User_Register(View):

    def get(self, request):
        return render(request, "user_register.html")

    def post(self, request):
        if _rate_limited(request, "register", 10, 60 * 60):
            return render(request, "user_register.html", {"msg": "Too many registration attempts. Please try again later."})
        # One "Full name" field; split for Django's first/last name fields so
        # existing templates showing "first_name last_name" keep working.
        # Legacy firstname/lastname posts are still accepted.
        full_name = " ".join((request.POST.get("fullname") or "").split())
        if not full_name:
            full_name = " ".join(
                part
                for part in [
                    (request.POST.get("firstname") or "").strip(),
                    (request.POST.get("lastname") or "").strip(),
                ]
                if part
            )
        name_parts = full_name.split(" ", 1)
        first_name = name_parts[0] if name_parts else ""
        last_name = name_parts[1] if len(name_parts) > 1 else ""
        email = (request.POST.get("email") or "").strip().lower()
        contact_number = request.POST.get("contactnumber")
        address = request.POST.get("address")
        # No gender or profile photo at registration; both model fields are
        # blank/null and users can add a photo later from their profile.
        password = request.POST.get("password") or ""

        if not email or not password:
            return render(request, "user_register.html", {"msg": "Email and password are required."})
        try:
            validate_email(email)
        except ValidationError:
            return render(request, "user_register.html", {"msg": "Please enter a valid email address."})
        pw_error = _password_error(password, User(username=email, email=email, first_name=first_name, last_name=last_name))
        if pw_error:
            return render(request, "user_register.html", {"msg": pw_error})

        # Duplicate email: never crash with an IntegrityError.
        existing_user = (
            User.objects.filter(username__iexact=email).first()
            or User.objects.filter(email__iexact=email).first()
        )
        if existing_user is not None:
            profile = users.objects.filter(admin=existing_user).first()
            if profile is not None and not profile.is_verified and not existing_user.is_active:
                # Same person retrying before verifying: issue a fresh OTP
                # to that email address instead of creating a second account.
                otp = _issue_otp(profile)
                return _otp_redirect_with_message(request, profile, _send_otp_email(profile, otp), resent=True)
            messages.info(request, "An account with this email already exists. Please log in instead.")
            return redirect("login")

        with transaction.atomic():
            new_user = User.objects.create(
                username=email,
                email=email,
                password=make_password(password),
                first_name=first_name,
                last_name=last_name,
                is_active=False,  # cannot log in until OTP is verified
                is_staff=False,
            )
            profile = users.objects.create(
                admin=new_user,
                contact_number=contact_number,
                address=address,
                is_verified=False,
            )

        otp = _issue_otp(profile)
        return _otp_redirect_with_message(request, profile, _send_otp_email(profile, otp))


class Worker_Register(View):
    def get(self, request):
        return render(request, 'workers_registration.html', {'designations': ServiceCatogarys.objects.all()})

    def post(self, request):
        if _rate_limited(request, "worker_register", 5, 60 * 60):
            return render(request, 'workers_registration.html', {'designations': ServiceCatogarys.objects.all(), 'msg': 'Too many registration attempts. Please try again later.'})
        # One "Full name" field, like customer registration; legacy
        # firstname/lastname posts are still accepted.
        full_name = " ".join((request.POST.get("fullname") or "").split())
        if not full_name:
            full_name = " ".join(
                part for part in [
                    (request.POST.get("firstname") or "").strip(),
                    (request.POST.get("lastname") or "").strip(),
                ] if part
            )
        name_parts = full_name.split(" ", 1)
        firstname = name_parts[0] if name_parts else ""
        lastname = name_parts[1] if len(name_parts) > 1 else ""
        email = (request.POST.get('email') or '').strip().lower()
        contactnumber = request.POST.get('contactnumber')
        dob = request.POST.get('dob') or None
        city = (request.POST.get('city') or '').strip() or 'Bhiwandi'
        address = request.POST.get('address')
        designation = request.POST.get('designation')
        profile_pic = request.FILES.get('profile_pic')
        aadhar_card = request.FILES.get('aadhar_card')
        password = request.POST.get('password')
        cpassword = request.POST.get('cpassword')

        def render_error(msg):
            return render(request, 'workers_registration.html',
                          {'msg': msg, 'designations': ServiceCatogarys.objects.all()})

        if not email or not password:
            return render_error("Email and password are required.")
        try:
            validate_email(email)
        except ValidationError:
            return render_error("Please enter a valid email address.")
        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            return render_error("An account with this email already exists. Please log in instead.")
        # Single password box now; only check confirm if an old form sends it.
        if cpassword and password != cpassword:
            return render_error("Passwords do not match!")
        pw_error = _password_error(password, User(username=email, email=email, first_name=firstname, last_name=lastname))
        if pw_error:
            return render_error(pw_error)
        for upload, allow_pdf in ((profile_pic, False), (aadhar_card, True)):
            error = _upload_error(upload, allow_pdf=allow_pdf)
            if error:
                return render_error(error)
        with transaction.atomic():
            new_user = User.objects.create(
                username=email,
                email=email,
                password=make_password(password),
                first_name=firstname,
                last_name=lastname,
                is_active=True,
                is_staff=False,
            )
            # No gender asked at registration; acc_activation stays False
            # until an admin approves, and login is blocked until then.
            workers.objects.create(
                admin=new_user, contact_number=contactnumber, dob=dob,
                address=address, city=city, gender='', designation=designation,
                profile_pic=profile_pic, aadhar_card=aadhar_card,
                acc_activation=False, avalability_status=True,
            )
        messages.success(request, "Registration received. Your worker account will be activated after admin approval.")
        return redirect('login')


class VerifyOTP(View):

    def get(self, request, user_id):
        profile = get_object_or_404(users.objects.select_related("admin"), id=user_id)
        if profile.is_verified:
            messages.info(request, "Your account is already verified. Please log in.")
            return redirect("login")
        return render(request, "userpages/verify_otp.html", {"user_id": profile.id})

    def post(self, request, user_id):
        profile = get_object_or_404(users.objects.select_related("admin"), id=user_id)
        if profile.is_verified:
            messages.info(request, "Your account is already verified. Please log in.")
            return redirect("login")

        entered_otp = (request.POST.get("otp") or "").strip()

        if not profile.otp or profile.otp_expires_at is None or timezone.now() > profile.otp_expires_at:
            messages.error(request, "This OTP has expired. Please request a new one with Resend OTP.")
            return render(request, "userpages/verify_otp.html", {"user_id": profile.id})

        if profile.otp_attempts >= settings.OTP_MAX_ATTEMPTS:
            messages.error(request, "Too many incorrect attempts. Please request a new OTP with Resend OTP.")
            return render(request, "userpages/verify_otp.html", {"user_id": profile.id})

        if entered_otp and check_password(entered_otp, profile.otp):
            with transaction.atomic():
                profile.is_verified = True
                profile.otp = None
                profile.otp_expires_at = None
                profile.otp_attempts = 0
                profile.save(update_fields=["is_verified", "otp", "otp_expires_at", "otp_attempts"])
                profile.admin.is_active = True
                profile.admin.save(update_fields=["is_active"])
            messages.success(request, "OTP verified successfully! You can now log in.")
            return redirect("login")

        profile.otp_attempts += 1
        update_fields = ["otp_attempts"]
        if profile.otp_attempts >= settings.OTP_MAX_ATTEMPTS:
            # Invalidate the code so it cannot be brute-forced further.
            profile.otp = None
            profile.otp_expires_at = None
            update_fields += ["otp", "otp_expires_at"]
            messages.error(request, "Too many incorrect attempts. Please request a new OTP with Resend OTP.")
        else:
            remaining = settings.OTP_MAX_ATTEMPTS - profile.otp_attempts
            messages.error(request, f"Invalid OTP. {remaining} attempt(s) remaining.")
        profile.save(update_fields=update_fields)
        return render(request, "userpages/verify_otp.html", {"user_id": profile.id})


class ResendOTP(View):

    def post(self, request, user_id):
        profile = get_object_or_404(users.objects.select_related("admin"), id=user_id)
        if profile.is_verified:
            messages.info(request, "Your account is already verified. Please log in.")
            return redirect("login")

        if _rate_limited(request, "otp_resend", 5, 60 * 60, str(profile.id)):
            messages.error(request, "Too many OTP requests. Please try again later.")
            return redirect("verify_otp", user_id=profile.id)

        cooldown = settings.OTP_RESEND_COOLDOWN_SECONDS
        if profile.otp_last_sent_at and cooldown:
            elapsed = (timezone.now() - profile.otp_last_sent_at).total_seconds()
            if elapsed < cooldown:
                wait = int(cooldown - elapsed) + 1
                messages.warning(request, f"Please wait {wait} seconds before requesting another OTP.")
                return redirect("verify_otp", user_id=profile.id)

        otp = _issue_otp(profile)
        return _otp_redirect_with_message(request, profile, _send_otp_email(profile, otp), resent=True)

    def get(self, request, user_id):
        return redirect("verify_otp", user_id=user_id)


class home(View):

    def get(self, request):
        # Fetch all services and feedbacks
        services = ServiceCatogarys.objects.all()
        feedbacks = Feedback.objects.select_related('User', 'Employ', 'Employ__admin').order_by('-Date', '-id')[:3]

        # Convert queryset to list for random sampling
        all_services = list(services)

        # Safely select up to 3 random services
        num_to_sample = 3
        if all_services:
            selected_services = random.sample(all_services, min(len(all_services), num_to_sample))
        else:
            selected_services = []  # fallback if no services exist

        context = {
            'services': services,
            'feedbacks': feedbacks,
            'selected_services': selected_services,
        }

        return render(request, 'userpages/index.html', context)







class about(View):
    def get(self,request):
        return render(request, 'userpages/about.html')
    
class services(View):
    def get(self,request):
        services = ServiceCatogarys.objects.all()
        feedbacks = Feedback.objects.select_related('User', 'Employ', 'Employ__admin').order_by('-Date', '-id')[:6]
        all_services = list(ServiceCatogarys.objects.all())  # Convert QuerySet to a list
         # Select 6 random services
        context = {
            'services': services,
            'feedbacks': feedbacks,
        }
        return render(request,'userpages/service.html',context)


class bookservice(UserRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request,id):
        services = get_object_or_404(ServiceCatogarys, id=id)
        default_city = City.objects.filter(name__iexact='Bhiwandi').first()
        if default_city is None:
            country, _ = Country.objects.get_or_create(name='India')
            state, _ = State.objects.get_or_create(
                country=country, name='Maharashtra'
            )
            default_city = City.objects.create(state=state, name='Bhiwandi')
        cities = sorted(
            City.objects.all(),
            key=lambda city: (city.id != default_city.id, city.name.lower()),
        )
        context = {
            'services': services,
            'cities': cities,
            'default_city_id': default_city.id,
        }

        return render(request,'userpages/servicebook.html',context)
    def post(self,request,id):
        user_id = request.user.id
        user=get_object_or_404(users, admin=user_id)
        problem_description = (request.POST.get('Problem_Description') or '').strip()
        service_id = get_object_or_404(ServiceCatogarys, id=id)
        address = (request.POST.get('Address') or '').strip()
        city_id = request.POST.get('city')
        pin = (request.POST.get('Pincode') or '').strip()
        house_no = (request.POST.get('House_No') or '').strip()
        landmark = (request.POST.get('landmark') or '').strip()
        contact = re.sub(r"[\s-]", "", (request.POST.get('contact') or '').strip())
        if contact.startswith('+91'):
            contact = contact[3:]
        elif len(contact) == 12 and contact.startswith('91'):
            contact = contact[2:]

        errors = []
        if len(problem_description) < 10:
            errors.append('Please describe the problem in at least 10 characters.')
        if not house_no:
            errors.append('Please enter your house / flat number.')
        if len(address) < 10:
            errors.append('Please enter your full address.')
        if not re.fullmatch(r'[6-9]\d{9}', contact):
            errors.append('Please enter a valid 10-digit mobile number.')
        if not re.fullmatch(r'\d{6}', pin):
            errors.append('Please enter a valid 6-digit pincode.')
        city = City.objects.filter(id=city_id).first() if str(city_id).isdigit() else None
        if city is None:
            errors.append('Please select a valid city.')
        recent_bookings = ServiceRequests.objects.filter(
            user=user, dateofrequest__gte=timezone.now() - timedelta(hours=1)
        ).count()
        if recent_bookings >= 5:
            errors.append('Too many bookings in the last hour. Please try again later.')
        if errors:
            for error in errors:
                messages.error(request, error)
            cities = sorted(City.objects.all(), key=lambda c: c.name.lower())
            return render(request, 'userpages/servicebook.html', {
                'services': service_id,
                'cities': cities,
                'default_city_id': city.id if city else None,
                'form_data': {
                    'Problem_Description': problem_description,
                    'House_No': house_no,
                    'contact': contact,
                    'Address': address,
                    'landmark': landmark,
                    'Pincode': pin,
                },
            })
  
         




        # Create a new ServiceRequests instance and save it
        service_request = ServiceRequests(
            user=user,
            Problem_Description=problem_description,
            service=service_id,
            Address=address,
            city=city,
            pin=pin,
            House_No=house_no,
            landmark=landmark,
            contact=contact,
            status='pending'
        )
        service_request.save()

        assigned_worker = auto_assign_booking(service_request.id, request=request)
        if assigned_worker is not None:
            worker_name = (
                assigned_worker.admin.get_full_name().strip()
                or assigned_worker.admin.username
            )
            messages.success(
                request,
                f"Booking confirmed for {service_id.Name}. "
                f"Professional assigned: {worker_name}.",
            )
        else:
            messages.success(
                request,
                f"Booking confirmed for {service_id.Name}. "
                "Status: Pending — a professional will be assigned soon.",
            )
        return redirect('Viewappointment_history')

class admmin_home(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def get(self,request):
        if not request.user.is_superuser:
            return HttpResponse("Unauthorized", status=403)

        total_requests = ServiceRequests.objects.count()
        completed_requests = Response.objects.filter(status=True).count()
        pending_requests = Response.objects.filter(status=False).count()
        total_users = users.objects.count()

        context = {
            'total_requests': total_requests,
            'completed_requests': completed_requests,
            'pending_requests': pending_requests,
            'total_users': total_users,
        }
        return render(request, 'adminpages/adminhompage.html',context)

        

class workers_home(WorkerRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def get(self, request):
        if not workers.objects.filter(admin=request.user).exists():
            return HttpResponse("Unauthorized", status=403)

        worker = workers.objects.select_related('admin').get(admin=request.user)

        assigned_responses = Response.objects.filter(assigned_worker=worker)

        context = {
            'worker': worker,
            'total_requests': assigned_responses.count(),
            'completed_requests': assigned_responses.filter(status=True).count(),
            'pending_requests': assigned_responses.filter(status=False).count(),
            'total_clients': assigned_responses.values('requests__user').distinct().count(),
            # Pending first, then newest, so the dashboard leads with work to do.
            'recent_responses': assigned_responses.select_related(
                'requests__service', 'requests__user__admin', 'requests__city',
            ).order_by('status', '-requests__dateofrequest', '-id')[:5],
        }

        return render(request, 'workerpages/Workerhompage.html', context)


class worker_availability(WorkerRequiredMixin, View):
    """Let a worker toggle their own availability (POST only)."""
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def post(self, request):
        worker = get_object_or_404(workers, admin=request.user, acc_activation=True)
        worker.avalability_status = not worker.avalability_status
        worker.save(update_fields=['avalability_status', 'updated_at'])
        if worker.avalability_status:
            # Pick up waiting bookings that match now-available workers.
            assign_waiting_bookings(request=request)
        messages.success(
            request,
            "You are now available for work." if worker.avalability_status
            else "You are now marked unavailable.",
        )
        from django.utils.http import url_has_allowed_host_and_scheme
        next_url = request.POST.get('next', '')
        if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
            return redirect(next_url)
        return redirect('workers_home')





class manageworker(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        workers_records=workers.objects.all()
        context={'workers_records':workers_records}
        return render(request,'adminpages/Manage_Workers.html',context)

class verify_worker(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def post(self, request, action, id):
        worker = workers.objects.get(id=id)

        if action in ('verify', 'active'):
           if worker.aadhar_card:
                was_active = worker.acc_activation
                worker.acc_activation = True
                worker.save(update_fields=["acc_activation", "updated_at"])
                if was_active:
                    messages.success(request, "Worker is already verified.")
                elif send_worker_activation_email(worker, request=request):
                    messages.success(
                        request,
                        f"Worker verified successfully. Activation email sent to {worker.admin.email}.",
                    )
                else:
                    messages.warning(
                        request,
                        "Worker verified successfully, but the activation email "
                        "could not be sent. Check email settings/logs.",
                    )
                if not was_active:
                    assign_waiting_bookings(request=request)
           else:
                messages.error(request, "Cannot verify: Aadhaar not uploaded ❌")

        elif action == 'activate':
            worker.avalability_status = True
            worker.save()
            assign_waiting_bookings(request=request)

        elif action == 'deactivate':
            worker.avalability_status = False
            worker.save()

        elif action == 'delete':
            worker.delete()
            return redirect('manageworker')

        return redirect('manageworker')
    


class manageusers(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def get(self, request):
        user_data = users.objects.filter(admin__is_staff=False)

        return render(request, 'adminpages/View_Users.html', {
            'users': user_data
        })


    post = get

class verify_user(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def post(self, request, id):
        user_obj = users.objects.get(id=id)
        user_obj.is_verified = True
        user_obj.save()
        return HttpResponseRedirect('/manageusers')


class toggle_user_status(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def post(self, request, id):
        user_obj = users.objects.get(id=id)

        if user_obj.admin.is_active:
            user_obj.admin.is_active = False
        else:
            user_obj.admin.is_active = True

        user_obj.admin.save()
        return HttpResponseRedirect('/manageusers')


class delete_user(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def post(self, request, id):
        user_obj = users.objects.get(id=id)
        user_obj.admin.delete()
        return HttpResponseRedirect('/manageusers')
    



class AddCountry(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self, request):
        return render(request, 'country.html')

    def post(self, request):
        country_name = request.POST.get('name')
        Country.objects.create(name=country_name)
        return HttpResponseRedirect('/ManageCountry')

class ManageCountry(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        Country_record=Country.objects.all()
        context={
            'Country_record':Country_record
        }
        return render(request,'adminpages/Manage_Country.html',context)
class DeleteCountry(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def post(self,request,id):
        data=Country.objects.get(id=id)
        data.delete()
        return HttpResponseRedirect('/ManageCountry')



class ManageState(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        State_record=State.objects.all()
        context={
            'State_record':State_record
        }
        return render(request,'adminpages/ManageState.html',context)

class AddState(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self, request):
        country_recorsd = Country.objects.all()
        return render(request, 'state.html', {'country_recorsd': country_recorsd})

    def post(self, request):
        form = stateform(request.POST)
        if form.is_valid():
            form.save()
            return HttpResponseRedirect('/ManageState')
        else:
            # Handle the case where the form data is not valid
            country_records = State.objects.all()
            return render(request, 'state.html', {'form': form, 'country_records': country_records})

class DeleteState(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def post(self,request,id):
        data=State.objects.get(id=id)
        data.delete()
        return HttpResponseRedirect('/ManageState')

class managecity(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        city_records=City.objects.all()
        context={
            'city_records':city_records
        }
        return render(request,'adminpages/ManageCity.html',context)
    
class AddCity(AdminRequiredMixin, View):

    def get(self, request):
        states = State.objects.all()
        return render(request, 'city.html', {'state_recorsd': states})

    def post(self, request):
        city_name = request.POST.get('name')
        state_id = request.POST.get('state')

        if not state_id:
            return render(request, 'city.html', {
                'state_recorsd': State.objects.all(),
                'error': 'Please select a state'
            })

        state_obj = State.objects.get(id=int(state_id))

        City.objects.create(name=city_name, state=state_obj)

        return redirect('managecity')
    
    
    
class DeleteCity(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def post(self,request,id):
        data=City.objects.get(id=id)
        data.delete()
        return HttpResponseRedirect('/managecity')



class AddServices(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def get(self, request):
        return render(request, 'adminpages/ServiceCatogry.html')

    def post(self, request):
        Name = request.POST.get('Name')
        Description = request.POST.get('Description')
        img = request.FILES.get('img')
        price = request.POST.get('price')
        error = _upload_error(img)
        if error:
            messages.error(request, error)
            return render(request, 'adminpages/ServiceCatogry.html')

        ServiceCatogarys.objects.create(
            Name=Name,
            Description=Description,
            img=img,
            price=price
        )

        return HttpResponseRedirect("/ManageServices")



class ManageServices(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        service_records=ServiceCatogarys.objects.all()
        context= {
            'services':service_records,
        }
        return render(request,'adminpages/Manage_Services.html',context)
    

    

class DeleteServices(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def post(self,request,id):
        data = ServiceCatogarys.objects.get(id=id)
        data.delete()

        service_records=ServiceCatogarys.objects.all()
        context= {
            'services':service_records,
        }
        return render(request,'adminpages/Manage_Services.html',context)
    
class EditServices(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self, request, id):
        service = get_object_or_404(ServiceCatogarys, id=id)
        return render(request,'adminpages/ServiceCatogry.html',{'record':service})
    
    def post(self, request, id):
        service = get_object_or_404(ServiceCatogarys, id=id)
        Name = request.POST.get('Name')
        Description = request.POST.get('Description')
        img = request.FILES.get('img')
        error = _upload_error(img)
        if error:
            messages.error(request, error)
            return render(request, 'adminpages/ServiceCatogry.html', {'record': service})

        # Update the service category fields
        service.Name = Name
        service.Description = Description
        if img:
            service.img = img
        service.save()
        return HttpResponse("Update Successful")
    


    
class feedback_form(UserRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def get(self, request):
        current_user = request.user
        user_obj = users.objects.get(admin=current_user)

       
        worker_list = workers.objects.filter(
            response__requests__user=user_obj,
            response__status=True
        ).distinct()
        return render(request, 'userpages/feedback_form.html', {
            'workers': worker_list
        })

    def post(self,request):
        try:
            rating = int(request.POST.get('rating'))
        except (TypeError, ValueError):
            rating = 0
        description = (request.POST.get('description') or '').strip()
        user = request.user
        employ_id = request.POST.get('employ')
        user_obj = get_object_or_404(users, admin=user)
        employ = workers.objects.filter(
            id=employ_id,
            response__requests__user=user_obj,
            response__status=True,
        ).distinct().first()
        if employ is None or not (1 <= rating <= 5) or not description:
            messages.error(request, "Please choose a worker from your completed bookings and give a rating from 1 to 5.")
            return redirect('feedback_form')
        date = datetime.now()

        Feedback.objects.create(
            Rating=rating,
            Description=description,
            User=user,
            Employ=employ,
            Date=date
        )

        
        messages.success(request, "Thanks for your feedback!")
        return redirect('index')   
    
    
    

class viewfeedbacks(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        feedback_records=Feedback.objects.all()
        context= {
            'feedback_records':feedback_records,
        }
        return render(request,'adminpages/View_feedbacks.html',context)
    

class ViewRequests(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        request_records=ServiceRequests.objects.all()
        context={
            'request_records':request_records,
        }
        return render(request, 'adminpages/View_request.html', context)



class ViewColleagues(WorkerRequiredMixin, View):
    def get(self,request):

        # 🔒 Only allow workers
        if not workers.objects.filter(admin=request.user).exists():
            return HttpResponse("Unauthorized", status=403)

        # Approved colleagues only; no contact/address/document details.
        workers_records = (
            workers.objects.filter(acc_activation=True)
            .select_related('admin')
            .order_by('admin__first_name', 'admin__last_name', 'id')
        )

        context = {'workers_records': workers_records}
        return render(request, 'workerpages/View_colleagues.html', context)



class WorkerViewRequests(WorkerRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def _render(self, request):
        assigned_responses = (
            Response.objects.filter(assigned_worker__admin=request.user)
            .select_related('requests__service', 'requests__user__admin', 'requests__city')
            .order_by('-requests__dateofrequest', '-id')
        )
        context = {
            'request_records': ServiceRequests.objects.filter(
                response__in=assigned_responses
            ).distinct(),
            'assigned_responses': assigned_responses,
        }
        return render(request, 'workerpages/View_request.html', context)

    # Sidebar links are GET; POST kept for older forms.
    def get(self, request):
        return self._render(request)

    def post(self, request):
        return self._render(request)


class viewworkerfeedbacks(WorkerRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        feedback_records = (
            Feedback.objects.filter(Employ__admin=request.user)
            .select_related('User')
            .order_by('-Date', '-id')
        )
        average = feedback_records.aggregate(avg=models.Avg('Rating'))['avg']
        context = {
            'feedback_records': feedback_records,
            'average_rating': average or 0,
        }
        return render(request,'workerpages/View_feedbacks.html',context)


class viewrequests(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        worker=request.user
        print("worker_id",worker)
        request_records=ServiceRequests.objects.all()
        context= {
            'request_records':request_records,
        }
        return render(request,'adminpages/View_request.html',context)
    
class acceptrequest(WorkerRequiredMixin, View):
    """Worker accepts/rejects a task assigned to them (POST, own tasks only).

    The id is the Response id (as used by the request cards). Accepting
    moves the booking to Accepted; rejecting records the rejection and
    auto-assigns the next matching worker, or leaves it Pending for admin.
    """
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def post(self,request,action,id):
        response_record = get_object_or_404(
            Response, id=id, assigned_worker__admin=request.user
        )
        booking = response_record.requests
        if action == 'accept':
            if (
                not response_record.status
                and booking.status in ('assigned', 'accepted')
            ):
                if response_record.accepted_at is None:
                    response_record.accepted_at = timezone.now()
                    response_record.save(update_fields=['accepted_at'])
                if booking.status != 'accepted':
                    booking.status = 'accepted'
                    booking.save(update_fields=['status'])
                messages.success(request, "Task accepted.")
        elif action == 'reject':
            return _reject_assignment(request, response_record)
        return HttpResponseRedirect('/WorkerpendingTask')


def _reject_assignment(request, response_record):
    booking = response_record.requests
    if response_record.status or booking.status in ('completed', 'cancelled'):
        messages.error(request, "This task can no longer be rejected.")
        return HttpResponseRedirect('/WorkerpendingTask')
    with transaction.atomic():
        locked = (
            ServiceRequests.objects.select_for_update()
            .filter(pk=booking.pk)
            .first()
        )
        AssignmentRejection.objects.get_or_create(
            requests=locked, worker=response_record.assigned_worker
        )
        response_record.delete()
        locked.worker = None
        locked.status = 'pending'
        locked.save(update_fields=['worker', 'status'])
    next_worker = auto_assign_booking(booking.id, request=request)
    if next_worker is not None:
        messages.success(
            request, "Task rejected and reassigned to another professional."
        )
    else:
        messages.success(
            request,
            "Task rejected. It is pending again for admin assignment.",
        )
    return HttpResponseRedirect('/WorkerpendingTask')


class viewresponse(AdminRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):
        Response_records=Response.objects.all()
        context= {
            'Response_records':Response_records,
        }
        return render(request,'adminpages/view_response.html',context)
    
def _worker_responses(request, *, completed):
    return (
        Response.objects.filter(
            assigned_worker__admin=request.user, status=completed,
        )
        .select_related('requests__service', 'requests__user__admin', 'requests__city')
        .order_by('-requests__dateofrequest', '-id')
    )


class workerviewresponse(WorkerRequiredMixin, View):
    def get(self, request):
        return render(request, 'workerpages/viewpending_task.html', {
            'Response_records': _worker_responses(request, completed=False),
            'completed_only': False,
        })


class WorkerCompletedTasks(WorkerRequiredMixin, View):
    def _render(self, request):
        return render(request, 'workerpages/viewpending_task.html', {
            'Response_records': _worker_responses(request, completed=True),
            'completed_only': True,
        })

    # Dashboard/sidebar links are GET; POST kept for older forms.
    def get(self, request):
        return self._render(request)

    def post(self, request):
        return self._render(request)


class Viewappointment_history(UserRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def get(self, request):
        bookings = list(
            ServiceRequests.objects.filter(user__admin=request.user)
            .select_related('service', 'city', 'worker', 'worker__admin')
            .prefetch_related('response_set__assigned_worker__admin')
            .order_by('-dateofrequest', '-id')
        )
        for booking in bookings:
            booking.response = next(iter(booking.response_set.all()), None)
            if booking.status == 'cancelled':
                booking.display_status = 'cancelled'
            elif booking.status == 'completed' or (
                booking.response and booking.response.status
            ):
                booking.display_status = 'completed'
            elif booking.status == 'accepted' or (
                booking.response and booking.response.accepted_at
            ):
                booking.display_status = 'accepted'
            elif booking.status == 'assigned' or booking.worker_id or booking.response:
                booking.display_status = 'assigned'
            else:
                booking.display_status = 'pending'
            booking.status_label = booking.display_status.capitalize()
            booking.assigned_worker = booking.worker or (
                booking.response.assigned_worker if booking.response else None
            )
            booking.can_cancel = booking.display_status in (
                'pending', 'assigned', 'accepted'
            )
        return render(
            request,
            'userpages/appointment_history.html',
            {'bookings': bookings},
        )

    # Older links/forms posted here; show the same page.
    def post(self, request):
        return self.get(request)


class CancelRequest(LoginRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def post(self,request,id):
        if request.user.is_superuser:
            booking = get_object_or_404(ServiceRequests, id=id)
            redirect_to = '/ViewRequests'
        else:
            booking = get_object_or_404(ServiceRequests, id=id, user__admin=request.user)
            redirect_to = '/Viewappointment_history/'
        already_completed = booking.status == 'completed' or Response.objects.filter(
            requests=booking, status=True
        ).exists()
        if not already_completed and booking.status != 'cancelled':
            booking.status = 'cancelled'
            booking.save(update_fields=['status'])
            messages.success(request, "Booking cancelled.")
            # The worker's capacity freed up; offer waiting bookings.
            assign_waiting_bookings(request=request)
        return HttpResponseRedirect(redirect_to)


class AssignWorker(AdminRequiredMixin, View):
    """Admin manual assignment (also the fallback when auto-assign
    finds no matching worker)."""
    def get(self, request, id):
        req = get_object_or_404(ServiceRequests, id=id)
        workers_records = (
            workers.objects.filter(acc_activation=True)
            .select_related('admin')
            .order_by('-avalability_status', 'designation', 'admin__first_name', 'id')
        )
        return render(request, 'adminpages/assign_worker.html', {
            'req': req,
            'workers_records': workers_records,
        })

    def post(self, request, id):
        worker_id = request.POST.get('assigned_worker')
        req = get_object_or_404(ServiceRequests, id=id)
        assigned_worker, newly_assigned = manual_assign_booking(
            req.id, worker_id, request=request
        )
        if assigned_worker is None:
            messages.error(
                request,
                "Could not assign. Choose an activated worker for an "
                "open booking.",
            )
            return redirect('AssignWorker', id=req.id)
        worker_name = (
            assigned_worker.admin.get_full_name().strip()
            or assigned_worker.admin.username
        )
        if newly_assigned:
            messages.success(
                request,
                f"Assigned to {worker_name}. New-task email sent to "
                f"{assigned_worker.admin.email}.",
            )
        else:
            messages.info(request, f"Already assigned to {worker_name}.")
        return redirect('/viewresponse')


class userprofile(UserRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']

    def get(self, request):
        user = request.user

        data, created = users.objects.get_or_create(
            admin= request.user,
            defaults={
                'contact_number': '',
                'address': '',
                'gender': '',
                'profile_pic': ''
            }
        )

        context = {
            'data': data,
        }

        return render(request, 'userpages/user_profile.html', context)
    

    post = get

class admin_profile(AdminRequiredMixin, View):
    def get(self, request):
        data, created = users.objects.get_or_create(
            admin=request.user,
            defaults={
                'contact_number': '',
                'address': '',
                'gender': 'Not Set'
            }
        )

        return render(request, 'adminpages/admin_profile.html', {'data': data})


    
    post = get

class workerprofile(WorkerRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def get(self,request):

        user=request.user.id

        data = workers.objects.filter(admin=user).first()
        context={
            'data':data,
        }
        return render(request,'workerpages/worker_profile.html',context)

class markcompleted(WorkerRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def post(self, request, action, id):
        response_record = get_object_or_404(
            Response, id=id, assigned_worker__admin=request.user
        )
        booking = response_record.requests
        if action == 'completed' and not response_record.status:
            if booking.status == 'cancelled':
                messages.error(request, "This booking was cancelled.")
            elif response_record.accepted_at is None:
                messages.error(
                    request, "Please accept the task before marking it completed."
                )
            else:
                with transaction.atomic():
                    response_record.status = True
                    response_record.save(update_fields=['status'])
                    booking.status = 'completed'
                    booking.save(update_fields=['status'])
                messages.success(request, "Task marked completed.")
                # Capacity freed up; offer waiting bookings.
                assign_waiting_bookings(request=request)
        return HttpResponseRedirect('/WorkerpendingTask')

class reject(WorkerRequiredMixin, View):
    login_url = common_lib.DEFAULT_REDIRECT_PATH['ROOT']
    def post(self,request,action,id):
        response_record = get_object_or_404(
            Response, id=id, assigned_worker__admin=request.user
        )
        return _reject_assignment(request, response_record)



@login_required(login_url='/login/')
def edit_profile(request):
    user = request.user

    try:
        data = users.objects.get(admin=user)
    except users.DoesNotExist:
        data = users.objects.create(admin=user)

    if request.method == "POST":
        email = (request.POST.get('email') or '').strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, "Please enter a valid email address.")
            return render(request, 'userpages/edit_profile.html', {'data': data})
        if User.objects.filter(email__iexact=email).exclude(id=user.id).exists():
            messages.error(request, "That email is already used by another account.")
            return render(request, 'userpages/edit_profile.html', {'data': data})
        error = _upload_error(request.FILES.get('profile_pic'))
        if error:
            messages.error(request, error)
            return render(request, 'userpages/edit_profile.html', {'data': data})
        user.first_name = (request.POST.get('first_name') or '').strip()
        user.last_name = (request.POST.get('last_name') or '').strip()
        user.email = email
        user.save()


        data.contact_number = request.POST.get('contact_number') or ""
        data.address = request.POST.get('address') or ""
        data.gender = request.POST.get('gender') or ""

        if request.FILES.get('profile_pic'):
            data.profile_pic = request.FILES.get('profile_pic')

        data.save()


        messages.success(request, "Profile updated successfully!")
        return redirect('userprofile')

    return render(request, 'userpages/edit_profile.html', {'data': data})




class ContactView(View):
    def get(self, request):
        return render(request, 'userpages/contact.html')

    def post(self, request):
        if _rate_limited(request, 'contact', 5, 60 * 60):
            return render(request, 'userpages/contact.html', {'msg': 'Too many messages. Please try again later.'})
        name = request.POST.get('name')
        email = request.POST.get('email')
        subject = request.POST.get('subject')
        message = request.POST.get('message')

        name = (name or '').strip()[:200]
        email = (email or '').strip().lower()
        subject = (subject or '').strip()[:300]
        message = (message or '').strip()[:5000]
        try:
            validate_email(email)
        except ValidationError:
            return render(request, 'userpages/contact.html', {'msg': 'Please enter a valid email address.'})
        if not name or not subject or not message:
            return render(request, 'userpages/contact.html', {'msg': 'Please fill in all fields.'})
        Contact.objects.create(name=name, email=email, subject=subject, message=message)

        return render(request, 'userpages/contact.html', {
            'msg': 'Message sent successfully'
        })


class ViewContacts(AdminRequiredMixin, View):
    def get(self, request):
        contacts = Contact.objects.all().order_by('-id')
        return render(request, 'adminpages/view_contacts.html', {'contacts': contacts})

    


    post = get

class AdminPendingRequests(AdminRequiredMixin, View):
    def get(self, request):
        pending = Response.objects.filter(status=False)
        return render(request, 'adminpages/view_response.html', {
            'Response_records': pending
        })
    


    post = get

class AdminCompletedRequests(AdminRequiredMixin, View):
    def get(self, request):
        completed = Response.objects.filter(status=True)
        return render(request, 'adminpages/view_response.html', {
            'Response_records': completed
        })




    post = get

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.password_validation import validate_password
from django.utils.http import url_has_allowed_host_and_scheme
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.core.cache import cache
from django.views.decorators.http import require_POST

from .forms import UserProfileForm

class edit_admin_profile(AdminRequiredMixin, View):

    def get(self, request):
        profile, _ = users.objects.get_or_create(admin=request.user)
        return render(request, 'adminpages/edit_profile.html', {'data': profile})

    def post(self, request):
        profile, _ = users.objects.get_or_create(admin=request.user)

        user = request.user
        user.first_name = request.POST.get('first_name')
        user.last_name = request.POST.get('last_name')
        user.email = request.POST.get('email')
        user.save()

        profile.contact_number = request.POST.get('contact_number')
        profile.gender = request.POST.get('gender')
        profile.address = request.POST.get('address')

        error = _upload_error(request.FILES.get('profile_pic'))
        if error:
            messages.error(request, error)
            return render(request, 'adminpages/edit_profile.html', {'data': profile})
        if request.FILES.get('profile_pic'):
            profile.profile_pic = request.FILES.get('profile_pic')

        profile.save()

        return redirect('admin_user_profile')






@login_required
def change_password(request):
    if request.method == "POST":
        current = request.POST.get('current_password')
        new = request.POST.get('new_password')
        confirm = request.POST.get('confirm_password')

        user = request.user

        # 🔐 Check current password
        if not user.check_password(current):
            messages.error(request, "Current password is incorrect!")
            return redirect('change_password')

        # 🔐 Check new password match
        if new != confirm:
            messages.error(request, "New passwords do not match!")
            return redirect('change_password')

        pw_error = _password_error(new, user)
        if pw_error:
            messages.error(request, pw_error)
            return redirect('change_password')
        user.set_password(new)
        user.save()

        # ✅ Keep user logged in
        update_session_auth_hash(request, user)

        messages.success(request, "Password updated successfully!")
        return redirect('userprofile')

    return render(request, 'userpages/change_password.html')







class WorkerProfileView(WorkerRequiredMixin, View):
    login_url = '/login/'

    def get(self, request):
        worker = request.user.workers  # your worker instance
        return render(request, 'workerpages/worker_profile.html', {'data': worker})

    def post(self, request):
        worker = request.user.workers

        # ✅ ONLY update allowed fields
        worker.contact_number = request.POST.get('contact_number', worker.contact_number)
        worker.address = request.POST.get('address', worker.address)

        if 'profile_pic' in request.FILES:
            error = _upload_error(request.FILES['profile_pic'])
            if error:
                messages.error(request, error)
                return render(request, 'workerpages/worker_profile.html', {'data': worker})
            worker.profile_pic = request.FILES['profile_pic']

        # 🔒 Fields you want read-only will NOT be updated here
        # e.g., worker.gender, worker.dob, worker.designation remain unchanged

        worker.save()
        messages.success(request, "Profile updated successfully!")
        return render(request, 'workerpages/worker_profile.html', {'data': worker})