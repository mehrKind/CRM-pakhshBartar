
from django.contrib import admin
from .models import Customer, CustomerNote, CustomerAssignmentHistory


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = (
        "store_name",
        "manager_name",
        "phone_number",
        "assigned_marketer",
        "status",
        "manual_score",
        "performance_score",
        "created_at",
    )

    list_filter = (
        "status",
        "assigned_marketer",
        "created_at",
    )

    search_fields = (
        "store_name",
        "manager_name",
        "phone_number",
        "manager_national_id",
        "assigned_marketer__username",
    )

    readonly_fields = (
        "performance_score",
        "performance_updated_at",
        "created_at",
        "updated_at",
    )

    autocomplete_fields = (
        "assigned_marketer",
        "created_by",
    )


@admin.register(CustomerNote)
class CustomerNoteAdmin(admin.ModelAdmin):
    list_display = (
        "customer",
        "author",
        "created_at",
        "updated_at",
    )

    search_fields = (
        "customer__store_name",
        "author__username",
        "text",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    autocomplete_fields = (
        "customer",
        "author",
    )


@admin.register(CustomerAssignmentHistory)
class CustomerAssignmentHistoryAdmin(admin.ModelAdmin):
    list_display = (
        "customer",
        "marketer",
        "assigned_by",
        "started_at",
        "ended_at",
    )

    list_filter = (
        "started_at",
        "ended_at",
    )

    search_fields = (
        "customer__store_name",
        "marketer__username",
        "assigned_by__username",
    )

    readonly_fields = (
        "started_at",
    )

    autocomplete_fields = (
        "customer",
        "marketer",
        "assigned_by",
    )
