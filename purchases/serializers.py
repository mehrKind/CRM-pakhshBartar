from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
from zoneinfo import ZoneInfo
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from sales.models import Product
from .models import Purchase, PurchaseExpense


def expense_total(expense, quantity, cartons):
    basis = expense.get('basis', 'TOTAL')
    if basis == 'CARTON' and not cartons:
        raise serializers.ValidationError({'package_count':'برای هزینه به‌ازای کارتن، تعداد کارتن را وارد کنید.'})
    return (expense['amount'] * (quantity if basis == 'KG' else cartons if basis == 'CARTON' else 1)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def refresh_prices(product):
    from django.db.models import F
    latest=product.purchases.filter(quantity__gt=F('returned_quantity')).order_by('-purchased_at','-id').prefetch_related('expenses').first()
    if latest:
        invoice_line = latest.invoice_lines.filter(invoice__kind='PURCHASE').first()
        batch = list(Purchase.objects.filter(invoice_lines__invoice=invoice_line.invoice, product=product).prefetch_related('expenses')) if invoice_line else [latest]
        net_quantity = sum((p.quantity-p.returned_quantity for p in batch), Decimal(0))
        product.cost_price=(sum((p.total_cost for p in batch), Decimal(0))/net_quantity).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        product.sale_price=latest.sale_price
        product.save(update_fields=['cost_price','sale_price'])


class ExpenseSerializer(serializers.ModelSerializer):
    total_amount=serializers.DecimalField(max_digits=18,decimal_places=2,read_only=True)
    class Meta:
        model=PurchaseExpense
        fields=['id','kind','amount','basis','total_amount','description']
        read_only_fields=['id']


class PurchaseSerializer(serializers.ModelSerializer):
    unit_price=serializers.DecimalField(max_digits=18,decimal_places=2,min_value=0,required=False)
    client_reference=serializers.UUIDField(required=False)
    product=serializers.PrimaryKeyRelatedField(queryset=Product.objects.all(),required=False)
    product_name=serializers.CharField(max_length=200,required=False)
    unit=serializers.CharField(source='product.unit',read_only=True)
    stock=serializers.DecimalField(source='product.stock_quantity',max_digits=14,decimal_places=3,read_only=True,allow_null=True)
    opening_stock=serializers.DecimalField(max_digits=14,decimal_places=3,min_value=0,write_only=True,required=False)
    expenses=ExpenseSerializer(many=True,required=False)
    calculations=serializers.SerializerMethodField()
    has_image=serializers.SerializerMethodField()
    class Meta:
        model=Purchase
        fields=['id','client_reference','supplier','product','product_name','unit','stock','opening_stock','invoice_number','purchased_at','quantity','package_count','unit_price','sale_price','expenses','calculations','has_image','created_at','updated_at']
        read_only_fields=['id','created_at','updated_at']
    def get_has_image(self,obj): return bool(obj.image)
    def get_calculations(self,obj):
        cost=obj.total_cost;sale=(obj.quantity*obj.sale_price).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP);profit=sale-cost
        return {'base_cost':str(obj.base_cost),'extra_cost':str(obj.extra_cost),'total_cost':str(cost),'potential_sales':str(sale),'estimated_profit':str(profit),'margin':str((profit/sale*100).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)) if sale else None}
    def to_representation(self,obj):
        data=super().to_representation(obj);data['product_name']=obj.product.name;return data
    def validate_purchased_at(self,value):
        if value>timezone.now().astimezone(ZoneInfo('Asia/Tehran')).date(): raise serializers.ValidationError('تاریخ خرید نمی‌تواند در آینده باشد.')
        return value
    def validate(self,attrs):
        if self.instance and self.instance.invoice_lines.exists():
            raise serializers.ValidationError('خرید مرتبط با فاکتور قطعی قابل ویرایش نیست؛ برگشت از خرید ثبت کنید.')
        if self.instance and 'client_reference' in attrs and attrs['client_reference']!=self.instance.client_reference:
            raise serializers.ValidationError({'client_reference':'شناسه ثبت قابل تغییر نیست.'})
        if not self.instance and not attrs.get('product') and not attrs.get('product_name'):
            raise serializers.ValidationError({'product':'محصول را انتخاب یا نام محصول جدید را وارد کنید.'})
        request=self.context.get('request')
        if request and request.user.role != 'MANAGER':
            product=attrs.get('product',self.instance.product if self.instance else None)
            if not product:
                raise serializers.ValidationError({'product':'محصول جدید و قیمت خرید را مدیر باید ثبت کند.'})
            attrs['unit_price']=self.instance.unit_price if self.instance else product.cost_price
        if not self.instance and 'unit_price' not in attrs:
            raise serializers.ValidationError({'unit_price':'قیمت خرید را وارد کنید.'})
        quantity=attrs.get('quantity',self.instance.quantity if self.instance else Decimal(0))
        price=attrs.get('unit_price',self.instance.unit_price if self.instance else Decimal(0))
        expenses=attrs.get('expenses',None)
        if expenses is None and self.instance:
            expenses=list(self.instance.expenses.values('kind','amount','basis','description'))
        extra=sum(((-1 if e['kind']=='DISCOUNT' else 1)*expense_total(e, quantity, attrs.get('package_count',self.instance.package_count if self.instance else 0)) for e in expenses),Decimal(0)) if expenses is not None else self.instance.extra_cost if self.instance else Decimal(0)
        if (quantity*price).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)+extra<0: raise serializers.ValidationError({'expenses':'تخفیف نمی‌تواند از کل هزینه خرید بیشتر باشد.'})
        return attrs
    @transaction.atomic
    def create(self,data):
        expenses=data.pop('expenses',[]);opening=data.pop('opening_stock',None);name=data.pop('product_name',None)
        if 'product' not in data:
            data['product']=Product.objects.create(name=name,sku=f'purchase-{uuid4().hex}',sale_price=data['sale_price'],cost_price=data['unit_price'],stock_quantity=0)
        product=Product.objects.select_for_update().get(pk=data['product'].pk)
        if not product.is_active: raise serializers.ValidationError({'product':'محصول غیرفعال است.'})
        if product.stock_quantity is None:
            if opening is None: raise serializers.ValidationError({'opening_stock':'موجودی اولیه محصول نامشخص است؛ آن را وارد کنید.'})
            product.stock_quantity=opening
        product.stock_quantity+=data['quantity'];product.save(update_fields=['stock_quantity'])
        purchase=Purchase.objects.create(**data,created_by=self.context['request'].user)
        PurchaseExpense.objects.bulk_create([PurchaseExpense(purchase=purchase,**e) for e in expenses])
        refresh_prices(product)
        purchase.product=product
        return purchase
    @transaction.atomic
    def update(self,instance,data):
        instance=Purchase.objects.select_for_update().get(pk=instance.pk)
        current_expenses=data.get('expenses')
        extra=sum(((-1 if e['kind']=='DISCOUNT' else 1)*expense_total(e, data.get('quantity',instance.quantity),data.get('package_count',instance.package_count)) for e in current_expenses),Decimal(0)) if current_expenses is not None else instance.extra_cost
        if (data.get('quantity',instance.quantity)*data.get('unit_price',instance.unit_price)).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)+extra<0:
            raise serializers.ValidationError({'expenses':'تخفیف از بهای خرید بیشتر است.'})
        old_id=instance.product_id;new_id=data.get('product',instance.product).pk
        products={p.pk:p for p in Product.objects.select_for_update().filter(pk__in=[old_id,new_id]).order_by('id')}
        old=products[old_id];new=products[new_id];opening=data.pop('opening_stock',None);data.pop('product_name',None)
        qty=data.get('quantity',instance.quantity)
        if old.stock_quantity is None: raise serializers.ValidationError({'product':'ابتدا موجودی فعلی محصول را ثبت کنید.'})
        if old_id==new_id:
            balance=old.stock_quantity-instance.quantity+qty
            if balance<0: raise serializers.ValidationError({'quantity':'بخشی از خرید مصرف شده؛ کاهش مقدار از موجودی بیشتر است.'})
            old.stock_quantity=balance;old.save(update_fields=['stock_quantity'])
        else:
            if old.stock_quantity<instance.quantity: raise serializers.ValidationError({'product':'خرید مصرف‌شده را نمی‌توان به محصول دیگری منتقل کرد.'})
            if new.stock_quantity is None:
                if opening is None: raise serializers.ValidationError({'opening_stock':'موجودی اولیه محصول جدید را وارد کنید.'})
                new.stock_quantity=opening
            old.stock_quantity-=instance.quantity;new.stock_quantity+=qty
            old.save(update_fields=['stock_quantity']);new.save(update_fields=['stock_quantity'])
        expenses=data.pop('expenses',None)
        for key,value in data.items():setattr(instance,key,value)
        instance.save()
        if expenses is not None:
            instance.expenses.all().delete();PurchaseExpense.objects.bulk_create([PurchaseExpense(purchase=instance,**e) for e in expenses])
        refresh_prices(old)
        if old_id!=new_id:refresh_prices(new)
        instance.product=new
        return instance
