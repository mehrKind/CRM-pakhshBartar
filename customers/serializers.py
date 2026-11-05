from rest_framework import serializers

from accounts.models import User
from accounts.serializers import UserSummarySerializer
from .models import Customer, CustomerNote


class CustomerSerializer(serializers.ModelSerializer):
    tier = serializers.SerializerMethodField()
    total_purchase = serializers.SerializerMethodField()
    last_purchase_at = serializers.SerializerMethodField()
    display_score = serializers.SerializerMethodField()
    at_risk = serializers.SerializerMethodField()

    def _analytics(self, obj):
        rows = self.context.get("customer_analytics", {})
        if obj.id in rows: return rows[obj.id]
        from customers.analytics import CustomerAnalytics
        if '_current_analytics' not in self.context:
            self.context['_current_analytics'] = CustomerAnalytics({}, Customer.objects.all()).rows
        return self.context['_current_analytics'].get(obj.id, {})

    def get_tier(self, obj): return self._analytics(obj).get("tier")
    def get_total_purchase(self, obj): return self._analytics(obj).get("total_purchase")
    def get_last_purchase_at(self, obj): return self._analytics(obj).get("last_purchase_at")
    def get_display_score(self, obj): return self._analytics(obj).get("display_score", str(obj.manual_score))
    def get_at_risk(self, obj): return self._analytics(obj).get("at_risk", False)
    assigned_marketer_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            "id",
            "tier", "total_purchase", "last_purchase_at", "display_score", "at_risk",
            "registered_at",
            "store_name",
            "manager_name",
            "manager_national_id",
            "phone_number",
            "alternate_phone",
            "address", "region",
            "assigned_marketer",
            "assigned_marketer_name",
            "status",
            "manual_score",
            "performance_score",
            "performance_updated_at",
            "description",
            "created_by",
            "created_by_name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "performance_score",
            "performance_updated_at",
            "created_by",
            "created_by_name",
            "created_at",
            "updated_at",
        ]

    def to_representation(self, instance):
        result = super().to_representation(instance)
        result['performance_score'] = result['display_score']
        result['performance_updated_at'] = self._analytics(instance).get('score_as_of')
        return result

    def get_assigned_marketer_name(self, obj):
        user = obj.assigned_marketer
        return user.get_full_name() or user.username

    def get_created_by_name(self, obj):
        user = obj.created_by
        return user.get_full_name() or user.username

    def validate_assigned_marketer(self, value):
        if value.role != User.Role.MARKETER:
            raise serializers.ValidationError(
                "مسئول مشتری باید بازاریاب باشد."
            )
        if not value.is_active:
            raise serializers.ValidationError(
                "بازاریاب انتخاب‌شده غیرفعال است."
            )
        return value

    def validate_manual_score(self, value):
        if not 0 <= value <= 100:
            raise serializers.ValidationError(
                "امتیاز باید بین صفر تا صد باشد."
            )
        return value


class CustomerNoteSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    class Meta:
        model = CustomerNote
        fields = [
            "id",
            "customer",
            "author",
            "author_name",
            "text",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "customer",
            "author",
            "author_name",
            "created_at",
            "updated_at",
        ]

    def get_author_name(self, obj):
        return obj.author.get_full_name() or obj.author.username

    def validate_text(self, value):
        if not value.strip():
            raise serializers.ValidationError(
                "متن یادداشت نمی‌تواند خالی باشد."
            )
        return value
