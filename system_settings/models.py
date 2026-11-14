from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models

class AccessPolicy(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='access_policy')
    matrix = models.JSONField(default=dict)

class AuditEvent(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    actor_name = models.CharField(max_length=200)
    action = models.CharField(max_length=30)
    resource = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100)
    before = models.JSONField(default=dict, encoder=DjangoJSONEncoder)
    after = models.JSONField(default=dict, encoder=DjangoJSONEncoder)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class AppRelease(models.Model):
    version_name = models.CharField('نام نسخه', max_length=40, help_text='مثلاً 1.0.2')
    build_number = models.PositiveIntegerField('شماره ساخت', unique=True, help_text='بخش بعد از + در نسخه Flutter؛ باید از نسخه نصب‌شده بزرگ‌تر باشد.')
    notes = models.TextField('توضیحات تغییرات', blank=True, max_length=4000)
    apk = models.FileField('فایل APK', upload_to='app_releases/', blank=True)
    download_url = models.URLField('لینک مستقیم دانلود', blank=True, max_length=1000)
    is_active = models.BooleanField('انتشار فعال', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-build_number']
        verbose_name = 'نسخه برنامه اندروید'
        verbose_name_plural = 'نسخه‌های برنامه اندروید'

    def __str__(self): return f'{self.version_name}+{self.build_number}'

    def clean(self):
        from django.core.exceptions import ValidationError
        from zipfile import ZipFile, BadZipFile
        if bool(self.apk) == bool(self.download_url):
            raise ValidationError('دقیقاً یکی از فایل APK یا لینک دانلود را وارد کنید.')
        if self.download_url:
            from urllib.parse import urlsplit
            if urlsplit(self.download_url).scheme not in {'http','https'}:
                raise ValidationError({'download_url':'لینک HTTP یا HTTPS مستقیم وارد کنید.'})
        if self.build_number is not None and self.build_number < 1: raise ValidationError({'build_number':'شماره ساخت باید مثبت باشد.'})
        if self.apk and not self.apk._committed:
            try:
                if not self.apk.name.lower().endswith('.apk') or self.apk.size > 200 * 1024 * 1024:
                    raise ValidationError({'apk':'فایل APK با حجم حداکثر ۲۰۰ مگابایت انتخاب کنید.'})
                with ZipFile(self.apk) as archive:
                    if 'AndroidManifest.xml' not in archive.namelist():
                        raise ValidationError({'apk':'فایل APK معتبر نیست.'})
            except (BadZipFile, OSError):
                raise ValidationError({'apk':'فایل APK معتبر نیست.'})
            finally:
                self.apk.seek(0)
