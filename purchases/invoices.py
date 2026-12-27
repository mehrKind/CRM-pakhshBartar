import hashlib
import json
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
from django.db import transaction
from django.db.models import Q
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from accounts.authentication import VersionedJWTAuthentication
from accounts.permissions import IsManager
from sales.models import Product
from .models import Purchase, PurchaseExpense, PurchaseInvoice, PurchaseInvoiceLine, purchase_today
from .serializers import refresh_prices

ZERO = Decimal(0)
def money(v): return v.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)

def supplier_balance(name):
    from system_settings.models import TreasuryEntry
    paid = sum((e.amount for e in TreasuryEntry.objects.filter(direction='OUT',party_name=name)), ZERO)
    return money(sum((p.total_cost for p in Purchase.objects.filter(supplier=name).prefetch_related('expenses')), ZERO)-paid)

class LineInput(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal('.001'))
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=ZERO)
    is_gift = serializers.BooleanField(default=False)
    order_item = serializers.IntegerField(required=False)

class Input(serializers.Serializer):
    client_reference = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=['PURCHASE', 'RETURN'])
    supplier = serializers.CharField(max_length=200)
    source = serializers.PrimaryKeyRelatedField(queryset=PurchaseInvoice.objects.filter(kind='PURCHASE'), required=False)
    date = serializers.DateField()
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=ZERO, max_value=100, default=ZERO)
    tax_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=ZERO, max_value=100, default=ZERO)
    items = LineInput(many=True, allow_empty=False)
    def validate(self, attrs):
        if attrs['date'] > purchase_today(): raise serializers.ValidationError('تاریخ آینده مجاز نیست.')
        source = attrs.get('source')
        if attrs['kind'] == 'RETURN':
            if not source or source.supplier != attrs['supplier']: raise serializers.ValidationError('فاکتور خرید همین تأمین‌کننده را انتخاب کنید.')
            if attrs['date'] < source.date: raise serializers.ValidationError('تاریخ مرجوعی قبل از خرید است.')
        elif source: raise serializers.ValidationError('فاکتور خرید مبنا ندارد.')
        if len(attrs['items']) > 200: raise serializers.ValidationError('حداکثر ۲۰۰ قلم مجاز است.')
        return attrs

def representation(row):
    return {
        'id': row.pk, 'number': row.number, 'kind': row.kind, 'supplier': row.supplier,
        'customer': row.supplier, 'customer_name': row.supplier, 'date': str(row.date),
        'source': row.source_id, 'source_number': row.source.number if row.source_id else None,
        **{k: str(getattr(row, k)) for k in ['discount_percent','tax_percent','subtotal','discount_amount','tax_amount','total','previous_balance']},
        'returnable': row.kind == 'PURCHASE',
        'items': [{'product': l.purchase.product_id, 'product_name': l.purchase.product.name, 'unit': l.purchase.product.unit,
                   'quantity': str(l.quantity), 'unit_price': str(l.unit_price), 'line_total': str(money(l.quantity*l.unit_price)),
                   'is_gift': l.is_gift, 'order_item': l.purchase_id,
                   'remaining_quantity': str(l.purchase.quantity-l.purchase.returned_quantity) if row.kind == 'PURCHASE' else None} for l in row.items.all()],
    }

class Pages(PageNumberPagination): page_size = 25

class PurchaseInvoiceViewSet(viewsets.GenericViewSet):
    authentication_classes = [VersionedJWTAuthentication]
    permission_classes = [IsManager]
    serializer_class = Input
    pagination_class = Pages
    queryset = PurchaseInvoice.objects.select_related('source').prefetch_related('items__purchase__product')
    def list(self, request):
        rows = self.get_queryset()
        search = request.query_params.get('search', '').strip()
        if search: rows = rows.filter(Q(number__icontains=search)|Q(supplier__icontains=search))
        if request.query_params.get('customer'): rows = rows.filter(supplier=request.query_params['customer'])
        if request.query_params.get('kind'): rows = rows.filter(kind=request.query_params['kind'])
        return self.get_paginated_response([representation(r) for r in self.paginate_queryset(rows)])
    def retrieve(self, request, pk=None): return Response(representation(self.get_object()))
    @action(detail=False, methods=['get'])
    def options_data(self, request):
        search = request.query_params.get('search', '').strip()
        suppliers = Purchase.objects.filter(supplier__icontains=search).order_by('supplier').values_list('supplier', flat=True).distinct()[:50]
        products = Product.objects.filter(is_active=True, name__icontains=search)[:50]
        return Response({'customers': [{'id': s, 'name': s} for s in suppliers], 'products': [{'id': p.pk, 'name': p.name, 'sale_price': str(p.cost_price)} for p in products]})
    @action(detail=False, methods=['get'])
    def customer_balance(self, request):
        name = serializers.CharField(max_length=200).run_validation(request.query_params.get('customer'))
        return Response({'balance': str(supplier_balance(name)), 'balance_basis': 'recorded_purchases_no_payment_ledger'})
    @transaction.atomic
    def create(self, request):
        serializer = Input(data=request.data); serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        digest = hashlib.sha256(json.dumps(request.data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        existing = PurchaseInvoice.objects.filter(client_reference=data['client_reference']).first()
        if existing:
            if existing.created_by_id != request.user.pk or existing.request_hash != digest: raise serializers.ValidationError('شناسه درخواست قبلاً با اطلاعات دیگری ثبت شده است.')
            return Response(representation(existing), status=200)
        lines = data.pop('items'); source = data.get('source')
        products = {p.pk:p for p in Product.objects.select_for_update().filter(pk__in=[l['product'].pk for l in lines]).order_by('pk')}
        discount, tax = data['discount_percent'], data['tax_percent']
        originals = {}
        if data['kind'] == 'RETURN':
            source = PurchaseInvoice.objects.select_for_update().get(pk=source.pk)
            originals = {l.purchase_id:l for l in source.items.select_related('purchase')}
            discount, tax = source.discount_percent, source.tax_percent
        seen = set(); required = defaultdict(lambda: ZERO)
        for line in lines:
            product = products[line['product'].pk]
            if product.stock_quantity is None: raise serializers.ValidationError('ابتدا موجودی فعلی محصول را در بخش خرید ثبت کنید.')
            if data['kind'] == 'RETURN':
                original = originals.get(line.get('order_item'))
                if not original or original.purchase.product_id != product.pk or original.purchase_id in seen: raise serializers.ValidationError('قلم مرجوعی باید از فاکتور مبنا انتخاب شود و تکراری نباشد.')
                seen.add(original.purchase_id)
                purchase = Purchase.objects.select_for_update().get(pk=original.purchase_id)
                if line['quantity'] > purchase.quantity-purchase.returned_quantity: raise serializers.ValidationError('مقدار مرجوعی بیش از باقی‌مانده خرید است.')
                line.update(unit_price=original.unit_price, is_gift=original.is_gift, purchase=purchase)
            elif not product.is_active: raise serializers.ValidationError('محصول غیرفعال است.')
            if line['is_gift']: line['unit_price'] = ZERO
            required[product.pk] += line['quantity']
        if data['kind'] == 'RETURN' and any(products[pk].stock_quantity < qty for pk, qty in required.items()): raise serializers.ValidationError('موجودی برای برگشت کافی نیست.')
        subtotal = sum((money(l['quantity']*l['unit_price']) for l in lines), ZERO)
        net = sum((money(l['quantity']*(l['unit_price']-money(l['unit_price']*discount/100))) for l in lines), ZERO)
        tax_amount = money(net*tax/100)
        if subtotal > Decimal('999999999999999999.99') or net+tax_amount > Decimal('999999999999999999.99'): raise serializers.ValidationError('مبلغ فاکتور بیش از سقف مجاز است.')
        previous = supplier_balance(data['supplier'])
        row = PurchaseInvoice.objects.create(**data, number=f'TMP-{uuid4().hex}', request_hash=digest, subtotal=subtotal, discount_amount=subtotal-net, tax_amount=tax_amount, total=net+tax_amount, previous_balance=previous, created_by=request.user)
        row.number = f'{"P" if row.kind == "PURCHASE" else "PR"}-{row.pk:06d}'
        row.discount_percent, row.tax_percent = discount, tax
        row.save(update_fields=['number','discount_percent','tax_percent'])
        for line in lines:
            product = products[line['product'].pk]
            unit_net = line['unit_price']-money(line['unit_price']*discount/100)
            if row.kind == 'PURCHASE':
                purchase = Purchase.objects.create(supplier=row.supplier, product=product, invoice_number=row.number, purchased_at=row.date, quantity=line['quantity'], unit_price=unit_net, sale_price=product.sale_price, created_by=request.user)
            else:
                purchase = line['purchase']; purchase.returned_quantity += line['quantity']; purchase.save(update_fields=['returned_quantity'])
                purchase.expenses.all().delete()
            tax_line = money((purchase.quantity-purchase.returned_quantity)*unit_net*tax/100)
            if tax_line: PurchaseExpense.objects.create(purchase=purchase, kind='TAX', amount=tax_line)
            PurchaseInvoiceLine.objects.create(invoice=row, purchase=purchase, quantity=line['quantity'], unit_price=line['unit_price'], is_gift=line['is_gift'])
        for pk, qty in required.items():
            product = products[pk]; product.stock_quantity += qty if row.kind == 'PURCHASE' else -qty
            product.save(update_fields=['stock_quantity'])
            refresh_prices(product)
        return Response(representation(row), status=201)
