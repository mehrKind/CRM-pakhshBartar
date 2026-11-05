import uuid
from django.utils import timezone
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models


class User(AbstractUser):
    token_version = models.PositiveIntegerField(default=0)
    description = models.TextField(blank=True)
    class Role(models.TextChoices):
        MANAGER = "MANAGER", "مدیر"
        MARKETER = "MARKETER", "بازاریاب"
        SECRETARY = "SECRETARY", "منشی"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        db_index=True,
    )
    phone_number = models.CharField(max_length=20, blank=True)
    national_id = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)

    def __str__(self):
        return self.get_full_name() or self.username


class MarketerProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.PROTECT,
        related_name="marketer_profile",
        limit_choices_to={"role": "MARKETER"},
    )

    is_active = models.BooleanField(default=True)
    alternate_phone = models.CharField(max_length=20, blank=True)
    description = models.TextField(blank=True)

    manual_score = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=0,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100),
        ],
    )

    performance_score = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        editable=False,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100),
        ],
    )

    performance_updated_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
    )

    registered_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"پروفایل {self.user}"

class MarketerNote(models.Model):
    marketer = models.ForeignKey(MarketerProfile, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="marketer_notes")
    title = models.CharField(max_length=200, default="یادداشت")
    kind = models.CharField(max_length=12, choices=[("GENERAL", "عادی"), ("COMPLAINT", "شکایت")], default="GENERAL")
    outcome = models.CharField(max_length=12, choices=[("PENDING", "نیازمند بررسی"), ("REVIEWED", "بررسی شد")], default="PENDING")
    text = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class PasswordResetChallenge(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    phone = models.CharField(max_length=20, db_index=True)
    role = models.CharField(max_length=20)
    code_hash = models.CharField(max_length=128)
    token_version = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True)
