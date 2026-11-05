from rest_framework.views import APIView
from rest_framework.response import Response
from accounts.authentication import VersionedJWTAuthentication as JWTAuthentication
from rest_framework.permissions import BasePermission

class CanViewReport(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role in {"MANAGER","MARKETER","SECRETARY"}
from .services import ReportContext


class ReportView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [CanViewReport]
    report_kind = "customers"

    def get(self, request):
        context = ReportContext(request.query_params, marketer=request.user if request.user.role=='MARKETER' else None)
        return Response(getattr(context, f"{self.report_kind}_report")(request.query_params))


class CustomersReport(ReportView):
    report_kind = "customers"


class MarketersReport(ReportView):
    report_kind = "marketers"


class SalesReport(ReportView):
    report_kind = "sales"
