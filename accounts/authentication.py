from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.tokens import RefreshToken
from .models import User

class VersionedJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if validated_token.get('ver', 0) != user.token_version:
            raise AuthenticationFailed('نشست شما پایان یافته است. دوباره وارد شوید.')
        return user
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None:
            user, token = result
            if user.role != 'MANAGER':
                from system_settings.models import AccessPolicy
                policy = AccessPolicy.objects.filter(user=user).first()
                from system_settings.policy import resource_for, operation_for
                resources = {resource_for(request.path)}
                if request.path == "/api/accounts/dashboard/":
                    resources.add("customers")
                section = request.query_params.get('section')
                if '/profile/' in request.path and section in {'customers','activities'}:
                    resources.add(section)
                if '/history/' in request.path and request.query_params.get('kind') == 'activities':
                    resources.add('activities')
                action = operation_for(request)
                if policy and any(resource in policy.matrix and not policy.matrix[resource].get(action, False) for resource in resources):
                    raise PermissionDenied('مدیر دسترسی این عملیات را غیرفعال کرده است.')
        return result

class VersionedTokenSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['ver'] = user.token_version
        return token

class VersionedRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        token = RefreshToken(attrs['refresh'])
        user = User.objects.filter(pk=token['user_id'],is_active=True).first()
        if user is None or token.get('ver',0) != user.token_version:
            raise InvalidToken('نشست پایان یافته است.')
        return super().validate(attrs)
