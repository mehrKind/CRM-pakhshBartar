from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from io import BytesIO
from PIL import Image, UnidentifiedImageError
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import filters, viewsets, serializers
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError, NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from accounts.authentication import VersionedJWTAuthentication as JWTAuthentication
from sales.views import IsManager
from sales.models import Product
from sales.serializers import ProductSerializer
from .models import Purchase, PurchaseExpense
from .serializers import PurchaseSerializer, ExpenseSerializer, refresh_prices, expense_total

class Pagination(PageNumberPagination):
    page_size=20
    page_size_query_param='page_size'
    max_page_size=100

class PurchaseViewSet(viewsets.ModelViewSet):
    authentication_classes=[JWTAuthentication]
    permission_classes=[IsManager]
    serializer_class=PurchaseSerializer
    pagination_class=Pagination
    filter_backends=[filters.SearchFilter]
    search_fields=['supplier','invoice_number','product__name']
    queryset=Purchase.objects.select_related('product','created_by').prefetch_related('expenses').all()
    http_method_names=['get','post','patch','delete','head','options']
    def create(self, request, *args, **kwargs):
        from uuid import UUID
        from django.db import IntegrityError
        ref=request.data.get('client_reference')
        if ref:
            try: ref=UUID(str(ref))
            except (ValueError,TypeError,AttributeError):raise ValidationError({'client_reference':'شناسه درخواست معتبر نیست.'})
        def replay(existing):
            if existing.created_by_id!=request.user.pk:raise ValidationError('این شناسه درخواست قبلاً استفاده شده است.')
            incoming=dict(request.data);incoming.pop('client_reference',None)
            serializer=self.get_serializer(existing,data=incoming,partial=True);serializer.is_valid(raise_exception=True)
            for key,value in serializer.validated_data.items():
                if key=='opening_stock':continue
                if key=='product_name':same=value==existing.product.name
                elif key=='expenses':
                    norm=lambda values:[(r['kind'],str(Decimal(str(r['amount'])).normalize()),r.get('description',''),r.get('basis','TOTAL')) for r in values]
                    same=norm(value)==norm(list(existing.expenses.values('kind','amount','description','basis')))
                else:same=getattr(existing,key,None)==value
                if not same:raise ValidationError('این درخواست قبلاً ثبت شده است؛ خرید ذخیره‌شده را از فهرست ویرایش کنید.')
            return Response(self.get_serializer(existing).data,status=200)
        existing=Purchase.objects.filter(client_reference=ref).first() if ref else None
        if existing:return replay(existing)
        try:return super().create(request,*args,**kwargs)
        except IntegrityError:
            existing=Purchase.objects.filter(client_reference=ref).first() if ref else None
            if existing:return replay(existing)
            raise
    def get_queryset(self):
        rows=super().get_queryset()
        product=self.request.query_params.get('product')
        if product:
            try: product=int(product)
            except ValueError:raise ValidationError({'product':'محصول معتبر نیست.'})
            rows=rows.filter(product_id=product)
        return rows
    @transaction.atomic
    def perform_destroy(self,instance):
        if instance.invoice_lines.exists(): raise ValidationError('خرید مرتبط با فاکتور قطعی قابل حذف نیست.')
        instance=Purchase.objects.select_for_update().get(pk=instance.pk)
        product=Product.objects.select_for_update().get(pk=instance.product_id)
        if product.stock_quantity is None or product.stock_quantity<instance.quantity:
            raise ValidationError({'detail':'این خرید مصرف شده یا موجودی نامشخص است؛ ابتدا موجودی را بررسی کنید.'})
        product.stock_quantity-=instance.quantity;product.save(update_fields=['stock_quantity'])
        image=instance.image
        instance.delete();refresh_prices(product)
        if image:transaction.on_commit(lambda:image.storage.delete(image.name))
    @action(detail=False,methods=['get'])
    def overview(self,request):
        today=timezone.now().astimezone(ZoneInfo('Asia/Tehran')).date()
        try:
            start=date.fromisoformat(request.query_params.get('start_date',today.replace(day=1).isoformat()))
            end=date.fromisoformat(request.query_params.get('end_date',(today+timedelta(days=1)).isoformat()))
        except (ValueError,TypeError):raise ValidationError('تاریخ معتبر نیست.')
        if not 0<(end-start).days<=366:raise ValidationError('بازه خرید معتبر نیست.')
        products=list(Product.objects.filter(is_active=True))
        qty=sum((p.stock_quantity for p in products if p.stock_quantity is not None and p.unit=='kg'),Decimal(0))
        value=sum((p.stock_quantity*p.cost_price for p in products if p.stock_quantity is not None),Decimal(0))
        month=list(Purchase.objects.filter(purchased_at__gte=start,purchased_at__lt=end).select_related('product').prefetch_related('expenses'))
        kg=[p for p in month if p.product.unit=='kg']
        bought=sum((p.quantity-p.returned_quantity for p in kg),Decimal(0));cost=sum((p.total_cost for p in kg),Decimal(0))
        return Response({'inventory_value':str(value),'stock_kg':str(qty),'unknown_stock_count':sum(p.stock_quantity is None for p in products),'average_purchase_price_kg':str((cost/bought).quantize(Decimal('0.01'))) if bought else None,'purchased_kg':str(bought),'period_cost':str(sum((p.total_cost for p in month),Decimal(0)))})
    @action(detail=False,methods=['get'],url_path='products')
    def products(self,request):
        rows=Product.objects.filter(is_active=True).order_by('name','id')
        search=request.query_params.get('search','').strip()
        if search:rows=rows.filter(Q(name__icontains=search)|Q(sku__icontains=search))
        page=self.paginate_queryset(rows)
        return self.get_paginated_response(ProductSerializer(page,many=True).data)
    @action(detail=True,methods=['get','post'],url_path='image')
    def image(self,request,pk=None):
        purchase=self.get_object()
        if request.user.role != 'MANAGER':
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('تصویر فاکتور خرید فقط برای مدیر مجاز است.')
        if request.method=='GET':
            if not purchase.image:raise NotFound('تصویری ثبت نشده است.')
            try:response=FileResponse(purchase.image.open('rb'),content_type='application/octet-stream')
            except FileNotFoundError:raise NotFound('فایل تصویر موجود نیست.')
            response['X-Content-Type-Options']='nosniff'
            response['Cache-Control']='private, no-store'
            return response
        file=request.FILES.get('file')
        if not file:raise ValidationError({'file':'تصویر را انتخاب کنید.'})
        if file.size>5*1024*1024:raise ValidationError({'file':'تصویر حداکثر ۵ مگابایت باشد.'})
        try:
            image=Image.open(file)
            if image.format not in {'PNG','JPEG','WEBP'} or image.width*image.height>20000000:raise ValueError
            extension={'PNG':'.png','JPEG':'.jpg','WEBP':'.webp'}[image.format]
            image.verify();file.seek(0)
        except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError):raise ValidationError({'file':'تصویر معتبر PNG/JPG/WEBP لازم است.'})
        file.name='image'+extension
        with transaction.atomic():
            purchase=Purchase.objects.select_for_update().get(pk=purchase.pk)
            old=purchase.image.name;storage=purchase.image.storage
            purchase.image.save(file.name,file)
            if old:transaction.on_commit(lambda:storage.delete(old))
        return Response({'has_image':True})
    @action(detail=True,methods=['post','patch','delete'],url_path=r'expenses(?:/(?P<expense_id>[0-9]+))?')
    @transaction.atomic
    def expenses(self,request,pk=None,expense_id=None):
        purchase=Purchase.objects.select_for_update().get(pk=self.get_object().pk)
        if request.method != 'GET' and purchase.invoice_lines.exists(): raise ValidationError('هزینه فاکتور قطعی قابل تغییر نیست.')
        product=Product.objects.select_for_update().get(pk=purchase.product_id)
        instance=get_object_or_404(purchase.expenses.all(),pk=expense_id) if expense_id else None
        if request.method in {'PATCH','DELETE'} and instance is None:raise NotFound('هزینه را مشخص کنید.')
        old=instance.total_amount*(-1 if instance.kind=='DISCOUNT' else 1) if instance else Decimal(0)
        if request.method=='DELETE':
            if purchase.total_cost-old<0:raise ValidationError('حذف این هزینه باعث منفی شدن بهای خرید می‌شود.')
            instance.delete();refresh_prices(product)
            return Response(status=204)
        serializer=ExpenseSerializer(instance,data=request.data,partial=request.method=='PATCH');serializer.is_valid(raise_exception=True)
        kind=serializer.validated_data.get('kind',instance.kind if instance else None)
        amount=serializer.validated_data.get('amount',instance.amount if instance else Decimal(0))
        amount=expense_total({'amount':amount,'basis':serializer.validated_data.get('basis',instance.basis if instance else 'TOTAL')},purchase.quantity,purchase.package_count)
        if purchase.total_cost-old+amount*(-1 if kind=='DISCOUNT' else 1)<0:raise ValidationError('تخفیف از هزینه خرید بیشتر است.')
        serializer.save(purchase=purchase);refresh_prices(product)
        return Response(serializer.data,status=201 if instance is None else 200)
