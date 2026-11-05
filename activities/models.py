from django.conf import settings
from django.db import models
from pathlib import Path
from uuid import uuid4


def activity_upload_path(instance, filename):
    return f"activities/{instance.activity_id}/{uuid4().hex}{Path(filename).suffix.lower()}"


class Activity(models.Model):
    class ActivityType(models.TextChoices):
        CALL = "CALL", "تماس"
        VISIT = "VISIT", "مراجعه حضوری"
        FOLLOW_UP = "FOLLOW_UP", "پیگیری"
        MEETING = "MEETING", "جلسه"
        OTHER = "OTHER", "سایر"
        ORDER = "ORDER", "ثبت سفارش"

    class Outcome(models.TextChoices):
        SUCCESS = "SUCCESS", "موفق"
        PENDING = "PENDING", "نیازمند پیگیری"
        UNSUCCESSFUL = "UNSUCCESSFUL", "ناموفق"

    marketer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="crm_activities",
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="activities",
        null=True,
        blank=True,
    )

    activity_type = models.CharField(
        max_length=20,
        choices=ActivityType.choices,
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    outcome = models.CharField(
        max_length=20,
        choices=Outcome.choices,
        default=Outcome.PENDING,
    )

    occurred_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    order = models.OneToOneField("sales.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="activity")

    class Meta:
        ordering = ["-occurred_at", "-id"]


class ActivityAttachment(models.Model):
    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=activity_upload_path)
    original_name = models.CharField(max_length=255)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
