from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo
from decimal import ROUND_HALF_UP
from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator
from django.db.models import Q
from django.utils import timezone


def image_path(instance, filename):
    from pathlib import Path
    return f'purchases/{instance.pk}/{uuid4().hex}{Path(filename).suffix.lower()}'


def purchase_today():
    return timezone.now().astimezone(ZoneInfo('Asia/Tehran')).date()


class Purchase(models.Model):
    client_reference = models.UUIDField(default=uuid4, unique=True, editable=False)
    supplier = models.CharField(max_length=200)
    product = models.ForeignKey('sales.Product', on_delete=models.PROTECT, related_name='purchases')
    invoice_number = models.CharField(max_length=100)
    purchased_at = models.DateField(default=purchase_today)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    package_count = models.PositiveIntegerField(default=0)
    unit_price = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    sale_price = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    image = models.FileField(upload_to=image_path, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ['-purchased_at','-id']
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0,unit_price__gte=0,sale_price__gte=0),name='purchase_positive_values')]
    @property
    def base_cost(self): return (self.quantity*self.unit_price).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
    @property
    def extra_cost(self): return sum((-x.total_amount if x.kind=='DISCOUNT' else x.total_amount for x in self.expenses.all()),Decimal(0))
    @property
    def total_cost(self): return self.base_cost+self.extra_cost


class PurchaseExpense(models.Model):
    class Kind(models.TextChoices):
        TRANSPORT='TRANSPORT','حمل‌ونقل'
        PACKAGING='PACKAGING','بسته‌بندی'
        TAX='TAX','مالیات'
        DISCOUNT='DISCOUNT','تخفیف تأمین‌کننده'
        OTHER='OTHER','سایر'
    purchase = models.ForeignKey(Purchase,on_delete=models.CASCADE,related_name='expenses')
    kind = models.CharField(max_length=15,choices=Kind.choices)
    amount = models.DecimalField(max_digits=18,decimal_places=2,validators=[MinValueValidator(0)])
    basis = models.CharField(max_length=10, choices=[('TOTAL','کل خرید'),('KG','هر کیلو'),('CARTON','هر کارتن')], default='TOTAL')
    description = models.TextField(max_length=500,blank=True)
    @property
    def total_amount(self):
        multiplier = self.purchase.quantity if self.basis == 'KG' else self.purchase.package_count if self.basis == 'CARTON' else 1
        return (self.amount * multiplier).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    class Meta:
        ordering = ['id']
        constraints=[models.CheckConstraint(condition=Q(amount__gte=0),name='purchase_expense_nonnegative')]
