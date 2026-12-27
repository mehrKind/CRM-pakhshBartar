from django.contrib import admin
from django.urls import path, include
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

from system_settings.releases import LatestReleaseView, ReleaseDownloadView

urlpatterns = [
    path('api/treasury/', include('system_settings.treasury_urls')),
    path("api/integrations/accounting/", include("reports.integration_urls")),
    path('api/app/releases/latest/', LatestReleaseView.as_view(), name='app-release-latest'),
    path('api/app/releases/<int:pk>/download/', ReleaseDownloadView.as_view(), name='app-release-download'),
    path("api/settings/", include("system_settings.urls")),
    path("api/notifications/", include("notifications.urls")),
    path("api/purchases/", include("purchases.urls")),
    path("api/sales/", include("sales.urls")),
    path("api/reports/", include("reports.urls")),
    path("admin/", admin.site.urls),
    path("api/auth/token/", TokenObtainPairView.as_view()),
    path("api/auth/token/refresh/", TokenRefreshView.as_view()),
    path("api/accounts/", include("accounts.urls")),
    path("api/customers/", include("customers.urls")),
    path("api/activities/", include("activities.urls")),
]
