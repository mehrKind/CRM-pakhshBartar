from django.urls import path
from rest_framework.routers import DefaultRouter
from .views import MeView, PasswordView, LogoutAllView, UsersViewSet, AuditViewSet
router=DefaultRouter()
router.register('users',UsersViewSet,basename='settings-users')
router.register('audit',AuditViewSet,basename='settings-audit')
urlpatterns=[path('me/',MeView.as_view()),path('password/',PasswordView.as_view()),path('logout-all/',LogoutAllView.as_view())]+router.urls
