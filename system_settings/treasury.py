import hashlib
import json
from django.db.models import Q
from datetime import datetime, time
from zoneinfo import ZoneInfo
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from accounts.authentication import VersionedJWTAuthentication
from accounts.permissions import IsManager
from customers.models import Customer
from purchases.models import Purchase
from .models import TreasuryEntry, AccountingReceipt

class EntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = TreasuryEntry
        exclude = ['request_hash']
        read_only_fields = ['id','receipt','created_by','created_at']
    def validate(self, data):
        today = timezone.localdate(timezone=ZoneInfo('Asia/Tehran'))
        if data['date'] > today: raise serializers.ValidationError('تاریخ ثبت نمی‌تواند در آینده باشد.')
        if data['method'] == 'CHEQUE':
            if not data.get('due_date') or not data.get('sayad_id') or not data.get('account_number'): raise serializers.ValidationError('سررسید، شناسه صیادی و شماره حساب چک لازم است.')
            if data['due_date'] < data['date']: raise serializers.ValidationError('سررسید قبل از تاریخ ثبت است.')
            if len(data['sayad_id']) != 16 or not data['sayad_id'].isascii() or not data['sayad_id'].isdigit(): raise serializers.ValidationError('شناسه صیادی باید ۱۶ رقم باشد.')
        elif data.get('due_date') or data.get('sayad_id'): raise serializers.ValidationError('سررسید و صیاد فقط برای چک مجاز است.')
        if data['method'] in ['POS','TRANSFER'] and not data.get('reference_number'): raise serializers.ValidationError('شماره پوز یا حواله لازم است.')
        if data['method'] != 'CASH' and not data.get('bank_account'): raise serializers.ValidationError('حساب بانکی را وارد کنید.')
        if data['direction'] == 'IN' and not data.get('customer'): raise serializers.ValidationError('مشتری دریافت را انتخاب کنید.')
        if data['direction'] == 'OUT' and data.get('customer'): raise serializers.ValidationError('پرداخت به تأمین‌کننده با نام طرف حساب ثبت می‌شود.')
        reference = data.get('reference_number') or data.get('sayad_id','')
        if reference and TreasuryEntry.objects.filter(Q(reference_number=reference)|Q(sayad_id=reference),direction=data['direction'],method=data['method']).exists(): raise serializers.ValidationError('این شماره قبلاً ثبت شده است.')
        if data['direction']=='IN' and reference and AccountingReceipt.objects.filter(method=data['method'],bank='OTHER',reference_number=reference).exists(): raise serializers.ValidationError('این شماره قبلاً در حسابداری ثبت شده است.')
        return data

class Pages(PageNumberPagination): page_size = 25
class TreasuryViewSet(viewsets.GenericViewSet):
    authentication_classes = [VersionedJWTAuthentication]
    permission_classes = [IsManager]
    serializer_class = EntrySerializer
    pagination_class = Pages
    queryset = TreasuryEntry.objects.all()
    def list(self, request):
        return self.get_paginated_response(self.get_serializer(self.paginate_queryset(self.get_queryset()), many=True).data)
    def retrieve(self, request, pk=None): return Response(self.get_serializer(self.get_object()).data)
    @action(detail=False, methods=['get'])
    def parties(self, request):
        search=request.query_params.get('search','')
        return Response({'customers':[{'id':c.pk,'name':f'{c.manager_name} / {c.store_name}'} for c in Customer.objects.filter(store_name__icontains=search)[:100]],'suppliers':list(Purchase.objects.filter(supplier__icontains=search).order_by('supplier').values_list('supplier',flat=True).distinct()[:100])})
    @transaction.atomic
    def create(self, request):
        # Check replay before the ModelSerializer unique validator.
        from uuid import UUID
        try: reference=UUID(str(request.data.get('client_reference')))
        except ValueError: raise serializers.ValidationError('شناسه ثبت معتبر نیست.')
        digest=hashlib.sha256(json.dumps(request.data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        existing=TreasuryEntry.objects.filter(client_reference=reference).first()
        if existing:
            if existing.created_by_id!=request.user.pk or existing.request_hash!=digest: raise serializers.ValidationError('شناسه ثبت قبلاً استفاده شده است.')
            return Response(self.get_serializer(existing).data)
        serializer=self.get_serializer(data=request.data); serializer.is_valid(raise_exception=True)
        data=serializer.validated_data
        if data.get('customer'): Customer.objects.select_for_update().get(pk=data['customer'].pk)
        receipt=None
        if data['direction']=='IN':
            receipt=AccountingReceipt.objects.create(customer=data['customer'],payer_name=data['party_name'],method=data['method'],amount=data['amount'],bank='OTHER' if data['method']!='CASH' else '',other_bank_name=data.get('bank_account',''),reference_number=data.get('reference_number') or data.get('sayad_id',''),received_at=datetime.combine(data['date'],time.min,tzinfo=ZoneInfo('Asia/Tehran')),due_date=data.get('due_date'),description=data.get('description',''))
        row=serializer.save(created_by=request.user,request_hash=digest,receipt=receipt)
        return Response(self.get_serializer(row).data,status=201)
