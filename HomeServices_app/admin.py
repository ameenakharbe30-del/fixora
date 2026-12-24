from django.contrib import admin
from django.utils.html import format_html

from .models import (
    AdminProfile, City, Contact, ContactMessage, Country, Feedback, Response,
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
    readonly_fields = ("aadhar_card_preview", "created_at", "updated_at")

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
