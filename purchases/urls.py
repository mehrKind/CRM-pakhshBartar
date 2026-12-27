from rest_framework.routers import DefaultRouter
from .views import PurchaseViewSet
router=DefaultRouter()
from .invoices import PurchaseInvoiceViewSet
router.register('invoices',PurchaseInvoiceViewSet,basename='purchase-invoice')
router.register('',PurchaseViewSet,basename='purchase')
urlpatterns=router.urls
