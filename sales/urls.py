from rest_framework.routers import DefaultRouter
from .views import ProductViewSet, OrderViewSet, LeadViewSet, SalesInsightsView, SalesNoticeView
from django.urls import path
router = DefaultRouter()
router.register("products", ProductViewSet)
router.register("orders", OrderViewSet)
router.register("leads", LeadViewSet)
urlpatterns = [path("notices/<slug:key>/", SalesNoticeView.as_view(), name="sales-notice"),path("insights/", SalesInsightsView.as_view(), name="sales-insights")] + router.urls
