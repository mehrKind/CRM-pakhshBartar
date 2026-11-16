from django.contrib import admin
from .models import Product, Order, OrderItem, Lead


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ["product_name", "unit"]


# Financial writes use the validated API. Admin provides a read-only audit view.
class OrderAdmin(admin.ModelAdmin):
    list_display = ["number", "customer", "marketer", "status", "occurred_at"]
    list_filter = ["status"]
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['name','sku','unit','include_in_daily_cream_report']
    list_editable = ['include_in_daily_cream_report']
    list_filter = ['include_in_daily_cream_report','unit']
    search_fields = ['name','sku']
admin.site.register(Order, OrderAdmin)
# Leads are edited through the validated API as well.
class LeadAdmin(admin.ModelAdmin):
    list_display = ["name", "marketer", "status", "qualified_at"]
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
admin.site.register(Lead, LeadAdmin)
