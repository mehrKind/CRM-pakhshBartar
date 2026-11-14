from system_settings.policy import explicitly_allowed
from django.db import transaction
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from accounts.authentication import VersionedJWTAuthentication as JWTAuthentication
from .models import Product, Order, Lead
from .serializers import ProductSerializer, OrderSerializer, LeadSerializer


class IsManager(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and (request.user.role == "MANAGER" or explicitly_allowed(request)))


class ManagerViewSet(viewsets.ModelViewSet):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsManager]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]


class ProductViewSet(ManagerViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer


class OrderViewSet(ManagerViewSet):
    queryset = Order.objects.select_related("customer", "marketer").prefetch_related("items__product")
    serializer_class = OrderSerializer

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def cancel(self, request, pk=None):
        order = Order.objects.select_for_update().get(pk=self.get_object().pk)
        if order.status == Order.Status.CONFIRMED:
            from .inventory import apply_order
            apply_order(order, reverse=True)
        order.status = Order.Status.CANCELLED
        order.save(update_fields=["status"])
        from activities.models import Activity
        Activity.objects.filter(order=order).update(outcome="UNSUCCESSFUL")
        return Response(self.get_serializer(order).data)


class LeadViewSet(ManagerViewSet):
    queryset = Lead.objects.select_related("customer", "marketer").order_by("-qualified_at", "-id")
    serializer_class = LeadSerializer


from rest_framework.views import APIView
class SalesInsightsView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsManager]
    def get(self, request):
        from .insights import insights
        return Response(insights(request.query_params))


class SalesNoticeView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsManager]
    def patch(self, request, key):
        from rest_framework import serializers
        from .models import SalesNotice
        class Input(serializers.Serializer):
            title=serializers.CharField(max_length=200, required=False)
            detail=serializers.CharField(max_length=2000, required=False, allow_blank=True)
        data=Input(data=request.data);data.is_valid(raise_exception=True)
        row,_=SalesNotice.objects.get_or_create(key=key)
        for field,value in data.validated_data.items(): setattr(row,field,value)
        row.save()
        return Response({'key':row.key,'title':row.title,'detail':row.detail})
    def delete(self, request, key):
        from .models import SalesNotice
        row,_=SalesNotice.objects.get_or_create(key=key)
        row.hidden=True;row.save(update_fields=['hidden','updated_at'])
        return Response(status=204)
