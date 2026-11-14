from system_settings.policy import explicitly_allowed
from datetime import datetime, time
from zoneinfo import ZoneInfo
from pathlib import Path
from django.conf import settings
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import permissions, viewsets, filters, serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from accounts.authentication import VersionedJWTAuthentication as JWTAuthentication
from accounts.models import User
from customers.models import Customer
from .models import Activity, ActivityAttachment
from .serializers import ActivitySerializer, AttachmentSerializer, AttachmentUploadSerializer


class ActivityPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class ActivityFilters(serializers.Serializer):
    activity_type = serializers.ChoiceField(choices=Activity.ActivityType.choices, required=False)
    outcome = serializers.ChoiceField(choices=Activity.Outcome.choices, required=False)
    marketer = serializers.IntegerField(min_value=1, required=False)
    customer = serializers.IntegerField(min_value=1, required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    start_at = serializers.DateTimeField(required=False)
    end_at = serializers.DateTimeField(required=False)

    def validate(self, attrs):
        if "start_date" in attrs and "end_date" in attrs and attrs["start_date"] >= attrs["end_date"]:
            raise serializers.ValidationError("پایان بازه باید بعد از شروع آن باشد.")
        if "start_at" in attrs and "end_at" in attrs and attrs["start_at"] >= attrs["end_at"]:
            raise serializers.ValidationError("پایان بازه زمانی باید بعد از شروع آن باشد.")
        return attrs


class ActivityViewSet(viewsets.ModelViewSet):
    serializer_class = ActivitySerializer
    authentication_classes = [JWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = ActivityPagination
    filter_backends = [filters.SearchFilter]
    search_fields = ["title", "description", "customer__store_name", "marketer__username", "marketer__first_name", "marketer__last_name"]

    def get_queryset(self):
        user = self.request.user
        queryset = Activity.objects.select_related("marketer", "customer", "order").prefetch_related("attachments")
        if user.role == "MARKETER":
            queryset = queryset.filter(marketer=user)
        elif user.role == "SECRETARY":
            queryset = queryset.filter(customer__isnull=False)
        elif user.role != "MANAGER":
            return queryset.none()
        # Detail/attachment access is scoped by ownership, independent of list filters.
        if self.action != "list":
            return queryset
        query = ActivityFilters(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        data = dict(query.validated_data)
        tz = ZoneInfo(settings.REPORT_POLICY["timezone"])
        for name, lookup in [("start_date", "occurred_at__gte"), ("end_date", "occurred_at__lt")]:
            if name in data:
                queryset = queryset.filter(**{lookup: datetime.combine(data.pop(name), time.min, tzinfo=tz)})
        for name, lookup in [("start_at", "occurred_at__gte"), ("end_at", "occurred_at__lt")]:
            if name in data:
                queryset = queryset.filter(**{lookup: data.pop(name)})
        return queryset.filter(**data)

    def _ensure_write(self, instance=None):
        user = self.request.user
        if user.role == "MANAGER" or explicitly_allowed(self.request):
            return
        if user.role == "MARKETER" and (instance is None or instance.marketer_id == user.id):
            return
        raise PermissionDenied("اجازه تغییر فعالیت را ندارید.")

    def perform_create(self, serializer):
        self._ensure_write()
        serializer.save()

    def perform_update(self, serializer):
        self._ensure_write(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._ensure_write(instance)
        instance.delete()

    @action(detail=False, methods=["get"], url_path="form-options")
    def form_options(self, request):
        customers = Customer.objects.all().order_by("store_name", "id")
        marketers = User.objects.filter(role="MARKETER", is_active=True).order_by("first_name", "username", "id")
        if request.user.role == "MARKETER":
            customers = customers.filter(assigned_marketer=request.user)
            marketers = marketers.filter(pk=request.user.pk)
        elif request.user.role != "MANAGER" and not explicitly_allowed(request):
            raise PermissionDenied("اجازه ثبت فعالیت ندارید.")
        q = request.query_params.get("search", "").strip()
        if q:
            customers = customers.filter(Q(store_name__icontains=q) | Q(manager_name__icontains=q))
            marketers = marketers.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(username__icontains=q))
        return Response({
            "activity_types": [{"value": key, "label": label} for key, label in Activity.ActivityType.choices if key != "ORDER"],
            "outcomes": [{"value": key, "label": label} for key, label in Activity.Outcome.choices],
            "customers": [{"id": c.id, "name": c.store_name} for c in customers[:200]],
            "marketers": [{"id": u.id, "name": u.get_full_name() or u.username} for u in marketers[:200]],
            "can_create": True,
        })

    @action(detail=True, methods=["post"], url_path="attachments")
    def attachments(self, request, pk=None):
        activity = self.get_object()
        self._ensure_write(activity)
        if activity.attachments.count() >= 10:
            raise ValidationError("حداکثر ۱۰ پیوست برای هر فعالیت مجاز است.")
        serializer = AttachmentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        upload = serializer.validated_data["file"]
        attachment = ActivityAttachment.objects.create(activity=activity, file=upload, original_name=Path(upload.name).name[:255], uploaded_by=request.user)
        return Response(AttachmentSerializer(attachment).data, status=201)

    @action(detail=True, methods=["get", "delete"], url_path=r"attachments/(?P<attachment_id>\d+)")
    def attachment_file(self, request, pk=None, attachment_id=None):
        activity = self.get_object()
        attachment = get_object_or_404(ActivityAttachment, pk=attachment_id, activity=activity)
        if request.method == "DELETE":
            self._ensure_write(activity)
            attachment.delete()
            return Response(status=204)
        try:
            return FileResponse(attachment.file.open("rb"), as_attachment=True, filename=attachment.original_name)
        except FileNotFoundError:
            raise NotFound("فایل روی سرور موجود نیست.")
