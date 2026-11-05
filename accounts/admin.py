
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, MarketerProfile


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("اطلاعات تکمیلی", {
            "fields": (
                "role",
                "phone_number",
                "national_id",
                "address",
            )
        }),
    )

    add_fieldsets = UserAdmin.add_fieldsets + (
        ("اطلاعات تکمیلی", {
            "fields": (
                "role",
                "phone_number",
                "national_id",
                "address",
            )
        }),
    )


@admin.register(MarketerProfile)
class MarketerProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "is_active",
        "manual_score",
        "performance_score",
        "created_at",
    )

    list_filter = ("is_active",)
    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        "user__phone_number",
    )
