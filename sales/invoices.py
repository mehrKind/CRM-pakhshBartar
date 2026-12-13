"""Invoice entry points share the existing order, inventory and receipt ledger."""
from datetime import datetime
import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination

from customers.models import Customer
from system_settings.models import AccountingReceipt
from .inventory import apply_order
from .models import Invoice, InvoiceLine, Order, OrderItem, Product
from .serializers import record_order_activity, ProductSerializer
from .views import IsManager, JWTAuthentication

ZERO = Decimal('0')
CENT = Decimal('.01')


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def balance(customer):
    orders = Order.objects.filter(customer=customer, status='CONFIRMED', occurred_at__lte=timezone.now()).prefetch_related('items')
    total = sum((money((i.quantity-i.returned_quantity)*(i.unit_price-i.unit_discount)) for o in orders for i in o.items.all()), ZERO)
    # Tax is excluded from sales revenue, but included in the customer's debt.
    for invoice in Invoice.objects.filter(customer=customer, kind='SALE', order__status='CONFIRMED').select_related('order').prefetch_related('order__items'):
        net = sum((money((i.quantity-i.returned_quantity)*(i.unit_price-i.unit_discount)) for i in invoice.order.items.all()), ZERO)
        total += money(net*invoice.tax_percent/100)
    paid = AccountingReceipt.objects.filter(Q(customer=customer) | Q(customer__isnull=True, order__customer=customer), is_void=False, received_at__lte=timezone.now()).aggregate(total=Sum('amount'))['total'] or ZERO
    return money(total-paid)


class LineInput(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal('.001'))
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=ZERO)
    order_item = serializers.IntegerField(required=False)


class InvoiceInput(serializers.Serializer):
    client_reference = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=Invoice.Kind.choices)
    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())
    source = serializers.PrimaryKeyRelatedField(queryset=Invoice.objects.filter(kind='SALE'), required=False)
    date = serializers.DateField()
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=ZERO, max_value=100, default=ZERO)
    tax_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=ZERO, max_value=100, default=ZERO)
    items = LineInput(many=True, allow_empty=False)

    def validate(self, attrs):
        if attrs['date'] > timezone.localdate(timezone=ZoneInfo('Asia/Tehran')):
            raise serializers.ValidationError({'date': 'تاریخ فاکتور نمی‌تواند در آینده باشد.'})
        source = attrs.get('source')
        if attrs['kind'] == 'RETURN':
            if not source or source.customer_id != attrs['customer'].pk:
                raise serializers.ValidationError({'source': 'فاکتور فروش همین مشتری را انتخاب کنید.'})
            if attrs['date'] < source.date:
                raise serializers.ValidationError({'date': 'تاریخ مرجوعی قبل از فروش است.'})
        elif source:
            raise serializers.ValidationError({'source': 'فاکتور فروش نیاز به فاکتور مبنا ندارد.'})
        if attrs['kind'] == 'SALE' and any(not line['product'].is_active for line in attrs['items']):
            raise serializers.ValidationError({'items': 'محصول غیرفعال قابل فروش نیست.'})
        if len(attrs['items']) > 200:
            raise serializers.ValidationError({'items': 'حداکثر ۲۰۰ قلم مجاز است.'})
        return attrs


def invoice_data(row):
    return {
        'id': row.pk, 'number': row.number, 'kind': row.kind,
        'customer': row.customer_id, 'customer_name': row.customer.store_name,
        'customer_display_name': f'{row.customer.manager_name} / {row.customer.store_name}' if row.customer.manager_name else row.customer.store_name,
        'source': row.source_id, 'source_number': row.source.number if row.source_id else None, 'date': str(row.date),
        **{key: str(getattr(row, key)) for key in ['discount_percent', 'tax_percent', 'subtotal', 'discount_amount', 'tax_amount', 'total', 'previous_balance']},
        'items': [{
            'product': line.order_item.product_id, 'product_name': line.order_item.product_name,
            'order_item': line.order_item_id, 'quantity': str(line.quantity),
            'unit_price': str(line.unit_price), 'unit': line.order_item.unit,
            'line_total': str(money(line.quantity*line.unit_price)),
            'remaining_quantity': str(max(ZERO, line.order_item.quantity-line.order_item.returned_quantity)) if row.kind == 'SALE' else None,
        } for line in row.items.all()],
        'returnable': row.kind == 'SALE' and row.order.status == 'CONFIRMED',
    }


class InvoicePagination(PageNumberPagination):
    page_size = 25


class InvoiceViewSet(viewsets.GenericViewSet):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsManager]
    pagination_class = InvoicePagination
    serializer_class = InvoiceInput
    queryset = Invoice.objects.select_related('customer', 'order', 'source').prefetch_related('items__order_item')

    def list(self, request):
        rows = self.get_queryset()
        search = request.query_params.get('search', '').strip()
        if search:
            rows = rows.filter(Q(number__icontains=search) | Q(customer__store_name__icontains=search))
        if request.query_params.get('customer'):
            try:
                customer = int(request.query_params['customer'])
            except ValueError:
                raise serializers.ValidationError({'customer': 'مشتری معتبر نیست.'})
            rows = rows.filter(customer_id=customer)
        if request.query_params.get('kind') in ['SALE', 'RETURN']:
            rows = rows.filter(kind=request.query_params['kind'])
        page = self.paginate_queryset(rows)
        return self.get_paginated_response([invoice_data(row) for row in page])

    def retrieve(self, request, pk=None):
        return Response(invoice_data(self.get_object()))

    @action(detail=False, methods=['get'])
    def options_data(self, request):
        # Scoped to sales permission so invoice entry doesn't require customer administration.
        search = request.query_params.get('search', '').strip()
        customers = Customer.objects.select_related('assigned_marketer').filter(store_name__icontains=search).order_by('store_name', 'id')[:50]
        products = Product.objects.filter(is_active=True, name__icontains=search)[:50]
        return Response({'customers': [{'id': c.pk, 'name': c.store_name} for c in customers], 'products': ProductSerializer(products, many=True).data})

    @action(detail=False, methods=['get'])
    def customer_balance(self, request):
        field = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())
        customer = field.run_validation(request.query_params.get('customer'))
        return Response({'balance': str(balance(customer))})

    @transaction.atomic
    def create(self, request):
        data = InvoiceInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        request_hash = hashlib.sha256(json.dumps(request.data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        customer = Customer.objects.select_for_update().get(pk=values['customer'].pk)
        existing = Invoice.objects.filter(client_reference=values['client_reference']).first()
        if existing:
            if existing.customer_id != customer.pk or existing.created_by_id != request.user.pk or existing.kind != values['kind']:
                raise serializers.ValidationError({'client_reference': 'شناسه درخواست قبلاً استفاده شده است.'})
            if existing.request_hash and existing.request_hash != request_hash:
                raise serializers.ValidationError({'client_reference': 'این درخواست قبلاً ثبت شده و اطلاعات آن قابل تغییر نیست؛ فاکتور جدید ایجاد کنید.'})
            return Response(invoice_data(existing), status=200)
        previous = balance(customer)
        source = values.get('source')
        lines = values.pop('items')
        discount, tax = values['discount_percent'], values['tax_percent']
        order = None
        if values['kind'] == 'RETURN':
            order = Order.objects.select_for_update().get(pk=source.order_id)
            if order.status != 'CONFIRMED':
                raise serializers.ValidationError({'source': 'فاکتور مبنا لغو شده است.'})
            discount, tax = source.discount_percent, source.tax_percent
            originals = {i.pk: i for i in order.items.select_for_update().all()}
            seen = set()
            for line in lines:
                original = originals.get(line.get('order_item'))
                if not original or original.pk in seen or original.product_id != line['product'].pk:
                    raise serializers.ValidationError({'items': 'قلم مرجوعی باید از فاکتور مبنا انتخاب شود و تکراری نباشد.'})
                seen.add(original.pk)
                if line['quantity'] > original.quantity-original.returned_quantity:
                    raise serializers.ValidationError({'items': f'مقدار برگشتی {original.product_name} بیشتر از باقی‌مانده فروش است.'})
                line['unit_price'] = original.unit_price
                line['original'] = original
        maximum = Decimal('999999999999999999.99')
        if sum((l['quantity']*l['unit_price'] for l in lines), ZERO) > maximum:
            raise serializers.ValidationError({'items': 'مبلغ فاکتور از سقف مجاز بیشتر است.'})
        subtotal = sum((money(l['quantity']*l['unit_price']) for l in lines), ZERO)
        # Match the order ledger's per-unit discount rounding exactly.
        net = sum((money(l['quantity']*(l['unit_price']-money(l['unit_price']*discount/100))) for l in lines), ZERO)
        discount_amount = subtotal-net
        tax_amount = money((subtotal-discount_amount)*tax/100)
        if subtotal > maximum or subtotal-discount_amount+tax_amount > maximum:
            raise serializers.ValidationError({'items': 'مبلغ فاکتور از سقف مجاز بیشتر است.'})
        if values['kind'] == 'SALE':
            if not customer.assigned_marketer.is_active:
                raise serializers.ValidationError({'customer': 'بازاریاب مشتری غیرفعال است.'})
            order = Order.objects.create(number=f'INV-{uuid4().hex}', customer=customer, marketer=customer.assigned_marketer, created_by=request.user, region=customer.region, status='CONFIRMED', occurred_at=datetime.combine(values['date'], timezone.localtime(timezone.now(), ZoneInfo('Asia/Tehran')).time(), tzinfo=ZoneInfo('Asia/Tehran')))
        row = Invoice.objects.create(**{k: v for k, v in values.items() if k != 'source'}, request_hash=request_hash, source=source, order=order if values['kind'] == 'SALE' else None, number=f'TMP-{uuid4().hex}', subtotal=subtotal, discount_amount=discount_amount, tax_amount=tax_amount, total=subtotal-discount_amount+tax_amount, previous_balance=previous, created_by=request.user)
        row.discount_percent, row.tax_percent = discount, tax
        row.number = f'{"S" if row.kind == "SALE" else "R"}-{row.pk:06d}'
        row.save(update_fields=['number', 'discount_percent', 'tax_percent'])
        for line in lines:
            product = line['product']
            if row.kind == 'SALE':
                original = OrderItem.objects.create(order=order, product=product, product_name=product.name, unit=product.unit, quantity=line['quantity'], unit_price=line['unit_price'], unit_cost=product.cost_price, unit_discount=money(line['unit_price']*discount/100))
            else:
                original = line['original']
                original.returned_quantity += line['quantity']
                original.save(update_fields=['returned_quantity'])
                if original.inventory_applied:
                    product = Product.objects.select_for_update().get(pk=product.pk)
                    if product.stock_quantity is None:
                        raise serializers.ValidationError({'stock': 'ابتدا موجودی فعلی محصول را ثبت کنید.'})
                    product.stock_quantity += line['quantity']
                    product.save(update_fields=['stock_quantity'])
            InvoiceLine.objects.create(invoice=row, order_item=original, quantity=line['quantity'], unit_price=line['unit_price'])
        if row.kind == 'SALE':
            order.number = row.number
            order.save(update_fields=['number'])
            apply_order(order)
            record_order_activity(order)
        return Response(invoice_data(row), status=201)
