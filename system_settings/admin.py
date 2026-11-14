from django.contrib import admin
from .models import AppRelease

@admin.register(AppRelease)
class AppReleaseAdmin(admin.ModelAdmin):
    list_display = ['version_name','build_number','is_active','created_at']
    list_filter = ['is_active']
    search_fields = ['version_name','notes']
    readonly_fields = ['created_at']
