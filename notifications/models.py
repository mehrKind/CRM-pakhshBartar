from django.conf import settings
from django.db import models
from django.utils import timezone
class Notification(models.Model):
    title = models.CharField(max_length=200)
    content = models.TextField(max_length=5000)
    kind = models.CharField(max_length=20, choices=[('ANNOUNCEMENT','اعلان'),('MESSAGE','پیام'),('NOTE','یادداشت')], default='ANNOUNCEMENT')
    audience = models.CharField(max_length=20, choices=[('ALL','همه کاربران'),('MANAGER','مدیران'),('MARKETER','بازاریاب‌ها'),('SECRETARY','منشی‌ها')], default='ALL')
    customer = models.ForeignKey('customers.Customer', null=True, blank=True, on_delete=models.SET_NULL)
    publish_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
class NotificationRead(models.Model):
    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name='reads')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    read_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['notification','user'], name='unique_notification_reader')]
