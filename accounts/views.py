from system_settings.policy import explicitly_allowed
from .staff_dashboard import staff_overview
from django.db.models import Count
from rest_framework import generics, permissions, filters
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from accounts.authentication import VersionedJWTAuthentication as JWTAuthentication
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied

from .models import User, MarketerProfile
from .serializers import MarketerSerializer, MarketerCreateSerializer
from customers.models import Customer
from .serializers import LoginSerializer
from rest_framework.views import APIView
from rest_framework import status


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = LoginSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        return Response(
            serializer.validated_data,
            status=status.HTTP_200_OK,
        )


class MarketerListCreateView(generics.ListCreateAPIView):
    filter_backends = [filters.SearchFilter]
    search_fields = ["user__first_name", "user__last_name", "user__username", "user__phone_number"]
    from rest_framework.pagination import PageNumberPagination
    class Pagination(PageNumberPagination):
        page_size = 20
        page_size_query_param = "page_size"
        max_page_size = 100
    pagination_class = Pagination

    permission_classes = [permissions.IsAuthenticated]
    authentication_classes = [JWTAuthentication]

    def get_queryset(self):
        user = self.request.user

        queryset = MarketerProfile.objects.select_related("user").annotate(
            customer_count=Count("user__assigned_customers")
        ).order_by("-created_at", "-id")

        if user.role == User.Role.MANAGER or explicitly_allowed(self.request):
            return queryset

        if user.role == User.Role.MARKETER:
            return queryset.filter(user=user)

        return queryset.none()

    def get_serializer_class(self):
        if self.request.method == "POST":
            return MarketerCreateSerializer
        return MarketerSerializer

    def create(self, request, *args, **kwargs):
        if request.user.role != User.Role.MANAGER and not explicitly_allowed(request):
            raise PermissionDenied("فقط مدیر می‌تواند بازاریاب بسازد.")
        return super().create(request, *args, **kwargs)


class MarketerDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [permissions.IsAuthenticated]
    authentication_classes = [JWTAuthentication]
    serializer_class = MarketerSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        user = self.request.user

        queryset = MarketerProfile.objects.select_related("user").annotate(
            customer_count=Count("user__assigned_customers")
        ).order_by("-created_at", "-id")

        if user.role == User.Role.MANAGER or explicitly_allowed(self.request):
            return queryset

        if user.role == User.Role.MARKETER:
            return queryset.filter(user=user)

        return queryset.none()

    def get_object(self):
        obj = super().get_object()

        if self.request.method in {"PATCH", "DELETE"}:
            if self.request.user.role != User.Role.MANAGER and not explicitly_allowed(self.request):
                raise PermissionDenied(
                    "فقط مدیر می‌تواند پروفایل بازاریاب را ویرایش کند."
                )

        return obj

    def perform_destroy(self, instance):
        from django.db import transaction
        from django.db.models.deletion import ProtectedError
        from rest_framework.exceptions import ValidationError
        try:
            with transaction.atomic():
                user = instance.user
                instance.delete()
                user.delete()
        except ProtectedError:
            raise ValidationError({"detail": "این بازاریاب سابقه یا مشتری مرتبط دارد؛ به‌جای حذف، او را غیرفعال کنید."})


@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([permissions.IsAuthenticated])
def dashboard(request):
    user = request.user
    customers = Customer.objects.all()

    if user.role == User.Role.MARKETER:
        customers = customers.filter(assigned_marketer=user)
    elif user.role not in {
        User.Role.MANAGER,
        User.Role.SECRETARY,
    }:
        raise PermissionDenied("دسترسی به داشبورد مجاز نیست.")

    stats = {
        "total_customers": customers.count(),
        "new_customers": customers.filter(status="NEW").count(),
        "active_customers": customers.filter(status="ACTIVE").count(),
        "inactive_customers": customers.filter(status="INACTIVE").count(),
    }

    if user.role == User.Role.MANAGER or explicitly_allowed(request):
        stats["total_marketers"] = MarketerProfile.objects.filter(
            is_active=True,
            user__is_active=True,
        ).count()

    from system_settings.policy import base_matrix
    from system_settings.models import AccessPolicy
    access = base_matrix(user.role)
    custom = AccessPolicy.objects.filter(user=user).first()
    if custom and user.role != 'MANAGER': access.update(custom.matrix)
    return Response({
        "access": access,
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.get_full_name() or user.username,
            "role": user.role,
        },
        "stats": stats,
        **({'overview': staff_overview(user)} if user.role in {'MANAGER','MARKETER','SECRETARY'} else {}),
    })


class MarketerProfileView(MarketerDetailView):
    http_method_names = ["get", "head", "options"]
    pagination_class = MarketerListCreateView.Pagination

    def get(self, request, *args, **kwargs):
        from datetime import timedelta
        from django.utils import timezone
        from django.db.models import Min, Max, Q
        from rest_framework.exceptions import ValidationError
        from activities.serializers import ActivitySerializer
        profile = self.get_object()
        user = profile.user
        section = request.query_params.get("section", "summary")
        now = timezone.now()
        activities = user.crm_activities.filter(occurred_at__lte=now).select_related("customer", "marketer", "order").prefetch_related("attachments").order_by("-occurred_at", "-id")
        if section == "summary":
            start = activities.aggregate(value=Min("occurred_at"))["value"]
            return Response({
                "profile": MarketerSerializer(profile).data,
                "stats": {
                    "customer_count": user.assigned_customers.count(),
                    "order_count": user.sales_orders.filter(status="CONFIRMED", occurred_at__lte=now).count(),
                    "completed_activities": activities.exclude(outcome="PENDING").count(),
                    "started_at": start.isoformat() if start else None,
                },
                "recent_activities": ActivitySerializer(activities[:3], many=True, context={"request": request}).data,
            })
        if section == "customers":
            rows = user.assigned_customers.annotate(last_purchase=Max("sales_orders__occurred_at", filter=Q(sales_orders__status="CONFIRMED", sales_orders__occurred_at__lte=now))).order_by("-created_at", "-id")
            page = self.paginate_queryset(rows)
            from reports.scoring import current_scores
            scores = current_scores()["customers"]
            return self.get_paginated_response([{
                "id": c.id, "store_name": c.store_name,
                "display_score": scores.get(c.id, "0.00"),
                "last_purchase_at": c.last_purchase.isoformat() if c.last_purchase else None,
            } for c in page])
        if section == "activities":
            try:
                days = int(request.query_params.get("days", 30))
                if days not in {30, 90, 365}: raise ValueError
            except ValueError:
                raise ValidationError({"days": "بازه معتبر نیست."})
            rows = activities.filter(occurred_at__gte=now-timedelta(days=days))
            page = self.paginate_queryset(rows)
            return self.get_paginated_response(ActivitySerializer(page, many=True, context={"request": request}).data)
        raise ValidationError({"section": "بخش معتبر نیست."})


class MarketerNotesView(MarketerDetailView):
    http_method_names = ["get", "post", "head", "options"]
    pagination_class = MarketerListCreateView.Pagination

    def _profile(self):
        if self.request.user.role != User.Role.MANAGER and not explicitly_allowed(self.request):
            raise PermissionDenied("یادداشت‌های مدیریتی فقط برای مدیر قابل دسترسی است.")
        return self.get_object()

    def get(self, request, *args, **kwargs):
        from .serializers import MarketerNoteSerializer
        profile = self._profile()
        from datetime import timedelta
        from django.utils import timezone
        from rest_framework.exceptions import ValidationError
        rows = profile.notes.select_related("author").all()
        raw_days = request.query_params.get("days")
        if raw_days is not None:
            try:
                days = int(raw_days)
                if days not in {30, 90, 365}: raise ValueError
            except ValueError:
                raise ValidationError({"days": "بازه معتبر نیست."})
            rows = rows.filter(created_at__gte=timezone.now()-timedelta(days=days))
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(MarketerNoteSerializer(page, many=True).data)

    def post(self, request, *args, **kwargs):
        from .serializers import MarketerNoteSerializer
        profile = self._profile()
        serializer = MarketerNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(marketer=profile, author=request.user)
        return Response(serializer.data, status=201)


class MarketerNoteDetailView(MarketerNotesView):
    http_method_names = ["patch", "delete", "head", "options"]

    def _note(self):
        from django.shortcuts import get_object_or_404
        return get_object_or_404(self._profile().notes.all(), pk=self.kwargs["note_id"])

    def patch(self, request, *args, **kwargs):
        from .serializers import MarketerNoteSerializer
        serializer = MarketerNoteSerializer(self._note(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, *args, **kwargs):
        self._note().delete()
        return Response(status=204)


@api_view(['GET'])
@authentication_classes([JWTAuthentication])
@permission_classes([permissions.IsAuthenticated])
def current_account(request):
    user=request.user
    profile=MarketerProfile.objects.filter(user=user).first() if user.role=='MARKETER' else None
    return Response({'id':user.pk,'username':user.username,'full_name':str(user),'role':user.role,'phone_number':user.phone_number,'national_id':user.national_id,'address':user.address,'description':user.description,'profile_id':profile.pk if profile else None})
