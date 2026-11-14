from system_settings.policy import explicitly_allowed
from django.db import transaction
from rest_framework import permissions, viewsets, filters
from rest_framework.pagination import PageNumberPagination
from accounts.authentication import VersionedJWTAuthentication as JWTAuthentication
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.exceptions import ValidationError
from rest_framework.exceptions import PermissionDenied
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.models import User
from .models import Customer, CustomerNote
from .serializers import CustomerSerializer, CustomerNoteSerializer


class CustomerPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class CustomerViewSet(viewsets.ModelViewSet):
    serializer_class = CustomerSerializer
    permission_classes = [permissions.IsAuthenticated]
    authentication_classes = [JWTAuthentication]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter, DjangoFilterBackend]
    pagination_class = CustomerPagination
    ordering = ["-created_at", "-id"]

    search_fields = [
        "store_name",
        "manager_name",
        "phone_number",
        "alternate_phone",
    ]
    filterset_fields = ["status", "assigned_marketer"]
    ordering_fields = ["created_at", "store_name", "manual_score"]

    def _base_queryset(self):
        user = self.request.user

        queryset = Customer.objects.select_related(
            "assigned_marketer",
            "created_by",
        )

        if user.role == User.Role.MARKETER:
            return queryset.filter(assigned_marketer=user)

        if user.role in {
            User.Role.MANAGER,
            User.Role.SECRETARY,
        }:
            return queryset

        return queryset.none()

    def _analytics(self):
        if not hasattr(self, "_customer_analytics"):
            from .analytics import CustomerAnalytics
            self._customer_analytics = CustomerAnalytics(self.request.query_params, list(self._base_queryset()))
        return self._customer_analytics

    def get_queryset(self):
        queryset = self._base_queryset()
        category = self.request.query_params.get("category", "ALL")
        if category not in {"ALL", "NEW", "ACTIVE", "INACTIVE", "VIP", "CHURN"}:
            raise ValidationError({"category": "دسته‌بندی معتبر نیست."})
        if self.action == "list" and category != "ALL":
            queryset = queryset.filter(pk__in=self._analytics().ids(category))
        return queryset

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if self.action in {"list", "retrieve"}:
            context["customer_analytics"] = self._analytics().rows
        return context

    @action(detail=False, methods=["get"])
    def overview(self, request):
        analytics = self._analytics()
        return Response({"categories": {key: len(analytics.ids(key)) for key in ["ALL", "NEW", "ACTIVE", "INACTIVE", "VIP", "CHURN"]}, "meta": analytics.context.meta()})

    @action(detail=False, methods=["get"], url_path="form-options")
    def form_options(self, request):
        marketers = User.objects.filter(role="MARKETER", is_active=True).order_by("username", "id")
        if request.user.role == "MARKETER":
            marketers = marketers.filter(pk=request.user.pk)
        elif request.user.role not in {"MANAGER", "SECRETARY"}:
            raise PermissionDenied("اجازه ثبت مشتری ندارید.")
        search = request.query_params.get("search", "").strip()
        if search:
            from django.db.models import Q
            marketers = marketers.filter(Q(username__icontains=search) | Q(first_name__icontains=search) | Q(last_name__icontains=search))
        return Response({"marketers": [{"id": u.id, "name": u.get_full_name() or u.username} for u in marketers[:200]]})

    @action(detail=True, methods=["get"], url_path="profile-history")
    def profile_history(self, request, pk=None):
        from datetime import timedelta
        from decimal import Decimal
        from django.utils import timezone
        from sales.serializers import OrderSerializer
        from activities.serializers import ActivitySerializer
        customer = self.get_object()
        try:
            days = int(request.query_params.get("days", 30))
            if days not in {30, 90, 365}: raise ValueError
        except ValueError:
            raise ValidationError({"days": "بازه معتبر نیست."})
        kind = request.query_params.get("kind", "purchases")
        since = timezone.now() - timedelta(days=days)
        if kind == "purchases":
            orders = customer.sales_orders.filter(occurred_at__gte=since, occurred_at__lte=timezone.now()).prefetch_related("items").order_by("-occurred_at", "-id")
            confirmed = orders.filter(status="CONFIRMED")
            total = sum(((i.quantity - i.returned_quantity) * (i.unit_price - i.unit_discount) for o in confirmed for i in o.items.all()), Decimal(0))
            summary = {"order_count": confirmed.count(), "total_purchase": str(total)}
            page = self.paginate_queryset(orders)
            data = OrderSerializer(page, many=True).data
        elif kind == "activities":
            rows = customer.activities.filter(occurred_at__gte=since, occurred_at__lte=timezone.now()).select_related("marketer", "customer").prefetch_related("attachments").order_by("-occurred_at", "-id")
            page = self.paginate_queryset(rows)
            data = ActivitySerializer(page, many=True, context={"request": request}).data
            summary = {}
        else:
            raise ValidationError({"kind": "نوع سابقه معتبر نیست."})
        response = self.get_paginated_response(data)
        response.data["summary"] = summary
        return response

    def perform_create(self, serializer):
        user = self.request.user
        marketer = serializer.validated_data["assigned_marketer"]

        if user.role == User.Role.MARKETER:
            if marketer != user:
                raise PermissionDenied(
                    "فقط می‌توانی مشتری را به خودت اختصاص بدهی."
                )
        elif user.role not in {
            User.Role.MANAGER,
            User.Role.SECRETARY,
        }:
            raise PermissionDenied("اجازه ثبت مشتری نداری.")

        if user.role != User.Role.MANAGER and not explicitly_allowed(self.request):
            if "manual_score" in serializer.validated_data:
                raise PermissionDenied(
                    "تعیین امتیاز دستی فقط برای مدیر مجاز است."
                )

        with transaction.atomic():
            customer = serializer.save(created_by=user)

            from .models import CustomerAssignmentHistory
            CustomerAssignmentHistory.objects.create(
                customer=customer,
                marketer=marketer,
                assigned_by=user,
            )

    def perform_update(self, serializer):
        from django.utils import timezone
        from .models import CustomerAssignmentHistory

        user = self.request.user
        instance = self.get_object()
        old_marketer = instance.assigned_marketer
        data = serializer.validated_data

        new_marketer = data.get("assigned_marketer", old_marketer)

        if user.role == User.Role.MARKETER and not explicitly_allowed(self.request):
            if new_marketer != user:
                raise PermissionDenied("تغییر بازاریاب مسئول مجاز نیست.")
            if "manual_score" in data or "status" in data:
                raise PermissionDenied("تغییر این فیلدها مجاز نیست.")

        elif user.role == User.Role.SECRETARY and not explicitly_allowed(self.request):
            if "manual_score" in data:
                raise PermissionDenied("تغییر امتیاز فقط برای مدیر مجاز است.")

        elif user.role != User.Role.MANAGER and not explicitly_allowed(self.request):
            raise PermissionDenied("اجازه ویرایش مشتری را نداری.")

        with transaction.atomic():
            customer = serializer.save()

            if new_marketer != old_marketer:
                CustomerAssignmentHistory.objects.filter(
                    customer=customer,
                    ended_at__isnull=True,
                ).update(ended_at=timezone.now())

                CustomerAssignmentHistory.objects.create(
                    customer=customer,
                    marketer=new_marketer,
                    assigned_by=user,
                )

    def perform_destroy(self, instance):
        if self.request.user.role != User.Role.MANAGER and not explicitly_allowed(self.request):
            raise PermissionDenied(
                "فقط مدیر اجازه حذف مشتری را دارد."
            )
        instance.delete()

    @action(detail=True, methods=["get", "post"], url_path="notes")
    def notes(self, request, pk=None):
        if request.user.role != User.Role.MANAGER and not explicitly_allowed(request):
            raise PermissionDenied(
                "یادداشت‌های مدیریتی فقط برای مدیر قابل دسترسی است."
            )

        customer = self.get_object()

        if request.method == "GET":
            notes = customer.notes.select_related("author").all()
            page = self.paginate_queryset(notes)

            serializer = CustomerNoteSerializer(
                page if page is not None else notes,
                many=True,
            )

            if page is not None:
                return self.get_paginated_response(serializer.data)

            return Response(serializer.data)

        serializer = CustomerNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(customer=customer, author=request.user)

        return Response(serializer.data, status=201)
