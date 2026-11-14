from system_settings.policy import explicitly_allowed
from rest_framework.permissions import BasePermission


class IsManager(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and (request.user.role == "MANAGER" or explicitly_allowed(request))
        )


class IsManagerOrSecretary(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role in {"MANAGER", "SECRETARY"}
        )
