from django.contrib import admin, messages
from django.utils.html import format_html

from .assignment import assign_waiting_bookings, manual_assign_booking
from .emails import send_worker_activation_email

from .models import (
    AdminProfile, AssignmentRejection, City, Contact, ContactMessage, Country, Feedback, Response,
    ServiceCatogarys, ServiceRequests, State, users, workers,
)

admin.site.site_header = "Fixora Admin"
admin.site.site_title = "Fixora Admin"
admin.site.index_title = "Monitor users, workers, services and bookings"


@admin.register(users)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("admin", "contact_number", "is_verified")
    search_fields = ("admin__username", "admin__email", "admin__first_name", "admin__last_name", "contact_number")
    list_filter = ("is_verified",)
    readonly_fields = ("otp", "otp_expires_at", "otp_attempts", "otp_last_sent_at")


@admin.register(workers)
class WorkerAdmin(admin.ModelAdmin):
    list_display = ("admin", "contact_number", "city", "designation", "acc_activation", "avalability_status", "created_at")
    search_fields = ("admin__username", "admin__email", "admin__first_name", "admin__last_name", "contact_number", "city", "designation")
    list_filter = ("acc_activation", "avalability_status", "city", "designation")
    # Tick Acc activation directly in the Workers list, then press Save.
    # Clicking the worker email still opens the full change form.
    list_editable = ("acc_activation", "avalability_status")
    readonly_fields = ("aadhar_card_preview", "created_at", "updated_at")
    actions = ("approve_workers",)

    def save_model(self, request, obj, form, change):
        was_active = False
        if change and obj.pk:
            was_active = (
                workers.objects.filter(pk=obj.pk)
                .values_list("acc_activation", flat=True)
                .first()
                or False
            )
        super().save_model(request, obj, form, change)
        if obj.acc_activation and not was_active:
            if send_worker_activation_email(obj, request=request):
                self.message_user(
                    request,
                    f"Activation email sent to {obj.admin.email}.",
                    level=messages.SUCCESS,
                )
            else:
                self.message_user(
                    request,
                    "Worker activated, but the activation email could not be sent. "
                    "Check the email settings/logs and inform the worker manually.",
                    level=messages.WARNING,
                )
            assign_waiting_bookings(request=request)

    def save_formset(self, request, form, formset, change):
        # Changelist list_editable saves through a formset, not save_model,
        # so capture pre-save activation states to email only new approvals.
        changed_ids = [obj.pk for obj, _fields in formset.changed_objects if obj.pk]
        was_active = dict(
            workers.objects.filter(pk__in=changed_ids).values_list(
                "pk", "acc_activation"
            )
        )
        instances = formset.save(commit=False)
        for instance in instances:
            instance.save()
        formset.save_m2m()
        for instance in instances:
            if instance.acc_activation and not was_active.get(instance.pk, False):
                # Refresh related account data for the email recipient/name.
                worker = workers.objects.select_related("admin").get(pk=instance.pk)
                if send_worker_activation_email(worker, request=request):
                    self.message_user(
                        request,
                        f"Activation email sent to {worker.admin.email}.",
                        level=messages.SUCCESS,
                    )
                else:
                    self.message_user(
                        request,
                        "Worker activated, but the activation email could not be sent. "
                        "Check the email settings/logs and inform the worker manually.",
                        level=messages.WARNING,
                    )
        if any(
            instance.acc_activation and not was_active.get(instance.pk, False)
            for instance in instances
        ):
            assign_waiting_bookings(request=request)

    @admin.action(description="Approve selected workers")
    def approve_workers(self, request, queryset):
        approved = 0
        already_active = 0
        email_failures = 0
        for worker in queryset.select_related("admin"):
            if worker.acc_activation:
                already_active += 1
                continue
            worker.acc_activation = True
            worker.save(update_fields=["acc_activation", "updated_at"])
            approved += 1
            if not send_worker_activation_email(worker, request=request):
                email_failures += 1

        if approved:
            self.message_user(
                request,
                f"Approved {approved} worker(s); activation email sent to "
                f"{approved - email_failures}.",
                level=messages.SUCCESS,
            )
        if already_active:
            self.message_user(
                request,
                f"{already_active} selected worker(s) were already active; "
                "no duplicate email sent.",
                level=messages.INFO,
            )
        if email_failures:
            self.message_user(
                request,
                f"{email_failures} activation email(s) could not be sent. "
                "The worker(s) are still activated; check email settings/logs.",
                level=messages.WARNING,
            )
        if approved:
            assign_waiting_bookings(request=request)

    def aadhar_card_preview(self, obj):
        if obj.aadhar_card:
            return format_html(
                '<a href="{}" target="_blank" rel="noopener noreferrer">View Aadhaar file</a>',
                obj.aadhar_card.url,
            )
        return "No file"
    aadhar_card_preview.short_description = "Aadhaar Card"


@admin.register(ServiceCatogarys)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("Name", "price")
    search_fields = ("Name", "Description")


@admin.register(ServiceRequests)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "service", "user", "worker", "status", "city", "contact", "dateofrequest")
    search_fields = ("user__admin__email", "user__admin__first_name", "contact", "Address", "Problem_Description")
    list_filter = ("status", "service", "city", "dateofrequest")
    readonly_fields = ("dateofrequest",)
    date_hierarchy = "dateofrequest"

    def save_model(self, request, obj, form, change):
        old_worker_id = None
        if change and obj.pk:
            old_worker_id = (
                ServiceRequests.objects.filter(pk=obj.pk)
                .values_list("worker_id", flat=True)
                .first()
            )
        super().save_model(request, obj, form, change)
        if obj.worker_id and obj.worker_id != old_worker_id:
            # Manual assignment from Django admin: sync the worker task
            # and email the worker, same as the custom assign page.
            worker, newly_assigned = manual_assign_booking(
                obj.pk, obj.worker_id, request=request
            )
            if worker is not None and newly_assigned:
                self.message_user(
                    request,
                    f"Assigned to {worker.admin.email}; new-task email sent.",
                    level=messages.SUCCESS,
                )
        elif not obj.worker_id and old_worker_id:
            Response.objects.filter(requests=obj, status=False).delete()
            if obj.status in ("assigned", "accepted"):
                obj.status = "pending"
                obj.save(update_fields=["status"])


@admin.register(Response)
class ResponseAdmin(admin.ModelAdmin):
    list_display = ("id", "requests", "assigned_worker", "status", "Date")
    list_filter = ("status", "Date")
    search_fields = ("assigned_worker__admin__email",)


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ("id", "User", "Employ", "Rating", "Date")
    list_filter = ("Rating", "Date")
    search_fields = ("User__email", "Employ__admin__email", "Description")


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "subject", "created_at")
    search_fields = ("name", "email", "subject", "message")
    list_filter = ("created_at",)
    readonly_fields = ("created_at",)


@admin.register(Contact)
class ContactAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "subject", "created_at")
    search_fields = ("name", "email", "subject", "message")
    list_filter = ("created_at",)
    readonly_fields = ("created_at",)


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(State)
class StateAdmin(admin.ModelAdmin):
    list_display = ("name", "country")
    search_fields = ("name",)
    list_filter = ("country",)


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ("name", "state")
    search_fields = ("name",)
    list_filter = ("state",)


@admin.register(AdminProfile)
class AdminProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "gender")
    search_fields = ("user__username", "user__email")


@admin.register(AssignmentRejection)
class AssignmentRejectionAdmin(admin.ModelAdmin):
    list_display = ("id", "requests", "worker", "created_at")
    list_filter = ("created_at",)
    search_fields = ("worker__admin__email",)
    readonly_fields = ("created_at",)
