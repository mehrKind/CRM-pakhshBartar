from pathlib import Path
from system_settings.policy import explicitly_allowed
from django.conf import settings
from rest_framework import serializers
from .models import Activity, ActivityAttachment
from accounts.models import User


class AttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ActivityAttachment
        fields = ["id", "original_name", "created_at"]


class ActivitySerializer(serializers.ModelSerializer):
    marketer = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(role="MARKETER", is_active=True), required=False)
    marketer_name = serializers.SerializerMethodField()
    customer_name = serializers.CharField(source="customer.store_name", read_only=True, default=None)
    order_number = serializers.CharField(source="order.number", read_only=True, default=None)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True)
    attachments = AttachmentSerializer(many=True, read_only=True)
    can_edit = serializers.SerializerMethodField()

    class Meta:
        model = Activity
        fields = ["id", "marketer", "marketer_name", "customer", "customer_name", "activity_type", "title", "description", "outcome", "occurred_at", "created_at", "order", "order_number", "attachments", "can_edit"]
        read_only_fields = ["id", "created_at", "order"]

    def get_marketer_name(self, obj):
        return obj.marketer.get_full_name() or obj.marketer.username

    def get_can_edit(self, obj):
        user = self.context["request"].user
        from system_settings.policy import can_operation
        return can_operation(user, 'activities', 'update')

    def validate(self, attrs):
        user = self.context["request"].user
        customer = attrs.get("customer", getattr(self.instance, "customer", None))
        marketer = attrs.get("marketer", getattr(self.instance, "marketer", None))
        if user.role == "MARKETER" and not explicitly_allowed(self.context["request"]):
            if marketer and marketer != user:
                raise serializers.ValidationError({"marketer": "انتساب فعالیت به بازاریاب دیگر مجاز نیست."})
            if customer and customer.assigned_marketer_id != user.id:
                raise serializers.ValidationError({"customer": "این مشتری به شما اختصاص داده نشده است."})
            attrs["marketer"] = user
        elif not marketer:
            raise serializers.ValidationError({"marketer": "بازاریاب را انتخاب کنید."})
        activity_type = attrs.get("activity_type", getattr(self.instance, "activity_type", None))
        if activity_type == "ORDER" and not (self.instance and self.instance.order_id):
            raise serializers.ValidationError("ثبت سفارش از API فروش انجام می‌شود؛ فعالیت آن خودکار ثبت می‌شود.")
        if self.instance and self.instance.order_id:
            for field in ["marketer", "customer", "activity_type"]:
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError("انتساب فعالیت سفارش قابل تغییر نیست.")
        if not attrs.get("title", getattr(self.instance, "title", "")):
            attrs["title"] = Activity.ActivityType(activity_type).label
        return attrs


class AttachmentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    def validate_file(self, value):
        if value.size > settings.ACTIVITY_ATTACHMENT_MAX_BYTES:
            raise serializers.ValidationError("حداکثر اندازه فایل ۱۰ مگابایت است.")
        if Path(value.name).suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".pdf", ".txt", ".docx", ".xlsx"}:
            raise serializers.ValidationError("نوع فایل پشتیبانی نمی‌شود.")
        return value
