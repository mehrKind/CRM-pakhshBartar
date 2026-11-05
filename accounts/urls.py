from .recovery import ResetRequestView, ResetConfirmView
from django.urls import path
from .views import (
    MarketerListCreateView,
    MarketerDetailView,
    MarketerProfileView, MarketerNotesView, MarketerNoteDetailView,
    dashboard, current_account,
    LoginView
)

urlpatterns = [
    path("me/", current_account, name="current-account"),
    path("password-reset/request/", ResetRequestView.as_view()),
    path("password-reset/confirm/", ResetConfirmView.as_view()),
    path("marketers/<int:pk>/notes/<int:note_id>/", MarketerNoteDetailView.as_view(), name="marketer-note-detail"),
    path("marketers/<int:pk>/profile/", MarketerProfileView.as_view(), name="marketer-profile"),
    path("marketers/<int:pk>/notes/", MarketerNotesView.as_view(), name="marketer-notes"),
    path("login/", LoginView.as_view(), name="login"),
    path("dashboard/", dashboard, name="dashboard"),
    path("marketers/", MarketerListCreateView.as_view(), name="marketer-list"),
    path(
        "marketers/<int:pk>/",
        MarketerDetailView.as_view(),
        name="marketer-detail",
    ),
]