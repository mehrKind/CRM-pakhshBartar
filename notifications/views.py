from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from accounts.authentication import VersionedJWTAuthentication as JWTAuthentication
from accounts.permissions import IsManager
from customers.models import Customer
from .models import Notification, NotificationRead
class NotificationSerializer(serializers.ModelSerializer):
    is_read = serializers.BooleanField(read_only=True)
    sender = serializers.SerializerMethodField()
    def get_sender(self, obj):
        return str(obj.created_by)
    class Meta:
        model = Notification
        fields = ['id','title','content','kind','audience','customer','publish_at','created_at','is_read','sender']
        read_only_fields = ['created_at']
class Pages(PageNumberPagination):
    page_size = 20
class NotificationViewSet(viewsets.ModelViewSet):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsManager]
    serializer_class = NotificationSerializer
    pagination_class = Pages
    http_method_names = ['get','post','patch','delete','head','options']
    def get_queryset(self):
        qs = Notification.objects.select_related('created_by').annotate(is_read=Exists(NotificationRead.objects.filter(notification=OuterRef('pk'),user=self.request.user))).order_by('-publish_at','-pk')
        if self.action == 'list':
            search = self.request.query_params.get('search','').strip()
            if search: qs = qs.filter(Q(title__icontains=search)|Q(content__icontains=search))
            kind = self.request.query_params.get('kind')
            if kind: qs = qs.filter(kind=kind)
        return qs
    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)
    @action(detail=False, methods=['get'])
    def unread_count(self, request):
        # A scheduled notification must not light the badge before publication.
        rows = self.get_queryset().filter(
            publish_at__lte=timezone.now(), is_read=False,
        ).filter(Q(audience='ALL') | Q(audience=request.user.role))
        return Response({'unread_count': rows.count()}, headers={'Cache-Control': 'no-store'})
    @action(detail=True, methods=['post'])
    def read(self, request, pk=None):
        item = self.get_object()
        if item.publish_at > timezone.now(): raise ValidationError('زمان انتشار هنوز نرسیده است.')
        NotificationRead.objects.get_or_create(notification=item,user=request.user)
        return Response({'is_read':True})
    @action(detail=False, methods=['get'])
    def customers(self, request):
        qs = Customer.objects.filter(store_name__icontains=request.query_params.get('search','')).order_by('store_name','pk')
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([{'id':c.pk,'name':c.store_name} for c in page])
