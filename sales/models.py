from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Product(models.Model):
    include_in_daily_cream_report = models.BooleanField("خامه در گزارش روزانه حسابداری", default=False, help_text="برای محصولات خامه‌ای که باید در جمع کیلوگرم گزارش روزانه باشند فعال کنید.")
    name = models.CharField(max_length=200)
    sku = models.CharField(max_length=80, unique=True)
    unit = models.CharField(max_length=30, default="kg")
    sale_price = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    cost_price = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    stock_quantity = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [models.CheckConstraint(condition=Q(sale_price__gte=0, cost_price__gte=0), name="sales_product_prices_nonnegative")]

    def __str__(self):
        return self.name


class Order(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "پیش‌نویس"
        CONFIRMED = "CONFIRMED", "تأییدشده"
        CANCELLED = "CANCELLED", "لغوشده"

    region = models.CharField(max_length=120, blank=True, db_index=True)
    number = models.CharField(max_length=80, unique=True)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="sales_orders")
    marketer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales_orders")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_sales_orders")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    operating_cost = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(0)])
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        constraints = [models.CheckConstraint(condition=Q(operating_cost__gte=0), name="sales_order_cost_nonnegative")]
        indexes = [models.Index(fields=["status", "occurred_at"])]

    def __str__(self):
        return self.number


class OrderItem(models.Model):
    inventory_applied = models.BooleanField(default=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="order_items")
    product_name = models.CharField(max_length=200)
    unit = models.CharField(max_length=30)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, validators=[MinValueValidator(Decimal("0.001"))])
    returned_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal("0"), validators=[MinValueValidator(0)])
    unit_price = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    unit_cost = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    unit_discount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(0)])

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sales_item_positive_quantity"),
            models.CheckConstraint(condition=Q(returned_quantity__gte=0) & Q(returned_quantity__lte=F("quantity")), name="sales_item_valid_return"),
            models.CheckConstraint(condition=Q(unit_price__gte=0, unit_cost__gte=0, unit_discount__gte=0) & Q(unit_discount__lte=F("unit_price")), name="sales_item_valid_prices"),
        ]


class Lead(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "باز"
        WON = "WON", "تبدیل‌شده"
        LOST = "LOST", "از دست‌رفته"

    name = models.CharField(max_length=200)
    marketer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales_leads")
    customer = models.ForeignKey("customers.Customer", null=True, blank=True, on_delete=models.PROTECT, related_name="sales_leads")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    qualified_at = models.DateTimeField(default=timezone.now, db_index=True)
    converted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=(Q(status="WON", customer__isnull=False, converted_at__isnull=False, converted_at__gte=F("qualified_at")) | (~Q(status="WON") & Q(converted_at__isnull=True))), name="sales_lead_conversion_consistent")]


class SalesNotice(models.Model):
    key = models.CharField(max_length=100, unique=True)
    title = models.CharField(max_length=200, blank=True)
    detail = models.TextField(max_length=2000, blank=True)
    hidden = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class Invoice(models.Model):
    class Kind(models.TextChoices):
        SALE = 'SALE', 'فاکتور فروش'
        RETURN = 'RETURN', 'برگشت از فروش'

    client_reference = models.UUIDField(unique=True)
    request_hash = models.CharField(max_length=64, blank=True)
    number = models.CharField(max_length=80, unique=True)
    kind = models.CharField(max_length=6, choices=Kind.choices)
    customer = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, related_name='invoices')
    order = models.OneToOneField(Order, null=True, blank=True, on_delete=models.PROTECT, related_name='invoice')
    source = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='returns')
    date = models.DateField()
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    subtotal = models.DecimalField(max_digits=20, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=20, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=20, decimal_places=2)
    total = models.DecimalField(max_digits=20, decimal_places=2)
    previous_balance = models.DecimalField(max_digits=20, decimal_places=2)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='items')
    order_item = models.ForeignKey(OrderItem, on_delete=models.PROTECT, related_name='invoice_lines')
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit_price = models.DecimalField(max_digits=18, decimal_places=2)
