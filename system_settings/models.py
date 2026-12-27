from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from decimal import Decimal
from django.core.validators import MinValueValidator
from django.utils import timezone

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


class IntegrationToken(models.Model):
    name = models.CharField('نام توکن', max_length=120, unique=True)
    token_digest = models.CharField(max_length=64, unique=True, editable=False)
    is_active = models.BooleanField('فعال', default=True)
    expires_at = models.DateTimeField('انقضا (اختیاری)', null=True, blank=True)
    last_used_at = models.DateTimeField('آخرین استفاده', null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'توکن گزارش حسابداری'
        verbose_name_plural = 'توکن‌های گزارش حسابداری'
    def __str__(self): return self.name
    @staticmethod
    def digest(secret):
        from hashlib import sha256
        return sha256(secret.encode('utf-8')).hexdigest()


class AccountingReceipt(models.Model):
    class Method(models.TextChoices):
        TRANSFER = 'TRANSFER', 'حواله'
        POS = 'POS', 'پوز'
        CHEQUE = 'CHEQUE', 'چک'
        CASH = 'CASH', 'نقدی'
    class Bank(models.TextChoices):
        MEHR = 'MEHR', 'مهر'
        SAMAN = 'SAMAN', 'سامان'
        SADERAT = 'SADERAT', 'صادرات'
        TEJARAT = 'TEJARAT', 'تجارت'
        MELLI = 'MELLI', 'ملی'
        POST_BANK = 'POST_BANK', 'پست بانک'
        MELLAT = 'MELLAT', 'ملت'
        OTHER = 'OTHER', 'سایر'
    method = models.CharField('روش دریافت', max_length=10, choices=Method.choices)
    payer_name = models.CharField('پرداخت‌کننده / فروشگاه', max_length=200, blank=True)
    customer = models.ForeignKey('customers.Customer', verbose_name='مشتری (اختیاری)', null=True, blank=True, on_delete=models.SET_NULL)
    order = models.ForeignKey('sales.Order', verbose_name='فاکتور مرتبط (اختیاری)', null=True, blank=True, on_delete=models.SET_NULL)
    amount = models.DecimalField('مبلغ (ریال)', max_digits=20, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    bank = models.CharField('بانک / دستگاه پوز', max_length=20, choices=Bank.choices, blank=True)
    other_bank_name = models.CharField('نام بانک دیگر', max_length=100, blank=True)
    reference_number = models.CharField('شماره پیگیری / چک', max_length=120, blank=True)
    received_at = models.DateTimeField('زمان دریافت', default=timezone.now, db_index=True)
    due_date = models.DateField('سررسید چک', null=True, blank=True)
    is_void = models.BooleanField('ابطال شده', default=False)
    description = models.TextField('توضیحات', blank=True, max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['received_at','id']
        verbose_name = 'دریافت حسابداری'
        verbose_name_plural = 'دریافت‌های حسابداری'
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name='accounting_receipt_positive'), models.UniqueConstraint(fields=['method','bank','reference_number'], condition=~models.Q(reference_number=''), name='accounting_receipt_unique_reference')]
    def __str__(self): return f'{self.payer_name} - {self.amount}'
    @property
    def bank_label(self): return self.other_bank_name if self.bank == self.Bank.OTHER else self.get_bank_display()
    def clean(self):
        from django.core.exceptions import ValidationError
        if not self.payer_name and self.customer_id: self.payer_name = self.customer.store_name
        errors = {}
        if not self.payer_name.strip(): errors['payer_name'] = 'نام پرداخت‌کننده یا مشتری را مشخص کنید.'
        if self.method in {self.Method.POS,self.Method.CHEQUE} and not self.bank: errors['bank'] = 'بانک را انتخاب کنید.'
        if self.bank == self.Bank.OTHER and not self.other_bank_name.strip(): errors['other_bank_name'] = 'نام بانک را وارد کنید.'
        if self.method == self.Method.CHEQUE and not self.due_date: errors['due_date'] = 'سررسید چک را وارد کنید.'
        if self.method != self.Method.CHEQUE and self.due_date: errors['due_date'] = 'سررسید فقط برای چک مجاز است.'
        if self.method == self.Method.CASH and self.bank: errors['bank'] = 'دریافت نقدی بانک ندارد.'
        if self.order_id and self.customer_id and self.order.customer_id != self.customer_id: errors['order'] = 'فاکتور متعلق به این مشتری نیست.'
        if errors: raise ValidationError(errors)


class TreasuryEntry(models.Model):
    client_reference = models.UUIDField(unique=True)
    request_hash = models.CharField(max_length=64)
    direction = models.CharField(max_length=3, choices=[('IN','دریافت'),('OUT','پرداخت')])
    method = models.CharField(max_length=10, choices=AccountingReceipt.Method.choices)
    party_name = models.CharField(max_length=200)
    customer = models.ForeignKey('customers.Customer', null=True, blank=True, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=20, decimal_places=2, validators=[MinValueValidator(Decimal('.01'))])
    date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    reference_number = models.CharField(max_length=120, blank=True)
    sayad_id = models.CharField(max_length=16, blank=True)
    bank_account = models.CharField(max_length=200, blank=True)
    account_number = models.CharField(max_length=100, blank=True)
    description = models.TextField(max_length=1000, blank=True)
    receipt = models.OneToOneField(AccountingReceipt, null=True, blank=True, on_delete=models.PROTECT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['-date','-id']
