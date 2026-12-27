from rest_framework.routers import DefaultRouter
from .treasury import TreasuryViewSet
router = DefaultRouter()
router.register('', TreasuryViewSet, basename='treasury')
urlpatterns = router.urls
