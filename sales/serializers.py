from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from accounts.models import User
from .models import Product, Order, OrderItem, Lead


def record_order_activity(order):
    if order.status == Order.Status.CONFIRMED:
        from activities.models import Activity
        Activity.objects.get_or_create(order=order, defaults={"marketer": order.marketer, "customer": order.customer, "activity_type": "ORDER", "title": "ثبت سفارش", "description": f"شماره سفارش: {order.number}", "outcome": "SUCCESS", "occurred_at": order.occurred_at})


class ProductSerializer(serializers.ModelSerializer):
    def validate_unit(self, value):
        if self.instance and self.instance.unit != value and (self.instance.order_items.exists() or self.instance.purchases.exists()):
            raise serializers.ValidationError("واحد محصول دارای سابقه فروش قابل تغییر نیست؛ محصول جدید بسازید.")
        return value

    @transaction.atomic
    def update(self, instance, validated_data):
        instance=Product.objects.select_for_update().get(pk=instance.pk)
        if 'unit' in validated_data and validated_data['unit']!=instance.unit and (instance.order_items.exists() or instance.purchases.exists()):
            raise serializers.ValidationError({'unit':'واحد محصول دارای سابقه قابل تغییر نیست.'})
        return super().update(instance,validated_data)

    class Meta:
        model = Product
        fields = ["id", "name", "sku", "unit", "sale_price", "cost_price", "stock_quantity", "is_active"]


class OrderItemSerializer(serializers.ModelSerializer):
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0, required=False)
    unit_cost = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0, required=False)

    class Meta:
        model = OrderItem
        fields = ["id", "product", "product_name", "unit", "quantity", "returned_quantity", "unit_price", "unit_cost", "unit_discount"]
        read_only_fields = ["id", "product_name", "unit"]

    def validate(self, attrs):
        if "product" not in attrs or "quantity" not in attrs:
            raise serializers.ValidationError("هر قلم باید محصول و مقدار داشته باشد.")
        product = attrs["product"]
        if not product.is_active:
            raise serializers.ValidationError("محصول غیرفعال است.")
        attrs.setdefault("unit_price", product.sale_price)
        attrs.setdefault("unit_cost", product.cost_price)
        if attrs.get("returned_quantity", 0) > attrs["quantity"]:
            raise serializers.ValidationError("مقدار مرجوعی بیشتر از مقدار فروش است.")
        if attrs.get("unit_discount", 0) > attrs["unit_price"]:
            raise serializers.ValidationError("تخفیف بیشتر از قیمت فروش است.")
        attrs["product_name"] = product.name
        attrs["unit"] = product.unit
        return attrs


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True)
    customer_name = serializers.CharField(source="customer.store_name", read_only=True)

    class Meta:
        model = Order
        fields = ["id", "region", "number", "customer", "customer_name", "marketer", "created_by", "status", "occurred_at", "operating_cost", "notes", "created_at", "items"]
        read_only_fields = ["id", "region", "created_by", "created_at"]

    def validate(self, attrs):
        if self.instance and self.instance.status != Order.Status.DRAFT:
            raise serializers.ValidationError("فقط سفارش پیش‌نویس قابل ویرایش است؛ سفارش تأییدشده را از مسیر لغو، باطل کنید.")
        if attrs.get("status") == Order.Status.CANCELLED:
            raise serializers.ValidationError("برای لغو از عملیات cancel استفاده کنید.")
        if "items" in attrs and not attrs["items"]:
            raise serializers.ValidationError({"items": "حداقل یک قلم لازم است."})
        if self.partial and "items" in attrs:
            # Nested replacement still requires complete line objects.
            for line in attrs["items"]:
                if "product" not in line or "quantity" not in line:
                    raise serializers.ValidationError({"items": "هر قلم باید محصول و مقدار داشته باشد."})
        marketer = attrs.get("marketer", getattr(self.instance, "marketer", None))
        if marketer and (marketer.role != User.Role.MARKETER or not marketer.is_active):
            raise serializers.ValidationError({"marketer": "بازاریاب فعال انتخاب کنید."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        items = validated_data.pop("items")
        order = Order.objects.create(**validated_data, region=validated_data["customer"].region, created_by=self.context["request"].user)
        OrderItem.objects.bulk_create([OrderItem(order=order, **line) for line in items])
        if order.status == Order.Status.CONFIRMED:
            from .inventory import apply_order
            apply_order(order)
        record_order_activity(order)
        return order

    @transaction.atomic
    def update(self, instance, validated_data):
        # Lock before rechecking immutable financial records.
        instance = Order.objects.select_for_update().get(pk=instance.pk)
        if instance.status != Order.Status.DRAFT:
            raise serializers.ValidationError("این سفارش دیگر پیش‌نویس نیست.")
        if "customer" in validated_data:
            validated_data["region"] = validated_data["customer"].region
        items = validated_data.pop("items", None)
        instance = super().update(instance, validated_data)
        if items is not None:
            instance.items.all().delete()
            OrderItem.objects.bulk_create([OrderItem(order=instance, **line) for line in items])
        if instance.status == Order.Status.CONFIRMED:
            from .inventory import apply_order
            apply_order(instance)
        record_order_activity(instance)
        return instance


class LeadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lead
        fields = ["id", "name", "marketer", "customer", "status", "qualified_at", "converted_at"]

    def validate(self, attrs):
        value = lambda key: attrs.get(key, getattr(self.instance, key, timezone.now() if key == "qualified_at" else None))
        marketer = value("marketer")
        if marketer and (marketer.role != User.Role.MARKETER or not marketer.is_active):
            raise serializers.ValidationError({"marketer": "بازاریاب فعال انتخاب کنید."})
        if value("status") == Lead.Status.WON:
            if not value("customer") or not value("converted_at"):
                raise serializers.ValidationError("تبدیل موفق نیازمند مشتری و تاریخ تبدیل است.")
            if value("converted_at") < value("qualified_at"):
                raise serializers.ValidationError("تاریخ تبدیل قبل از ایجاد سرنخ است.")
        elif value("converted_at"):
            raise serializers.ValidationError("سرنخ تبدیل‌نشده نباید تاریخ تبدیل داشته باشد.")
        return attrs
