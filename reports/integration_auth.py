from dataclasses import dataclass
from hmac import compare_digest
from django.utils import timezone
from django.conf import settings
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.throttling import SimpleRateThrottle
from system_settings.models import IntegrationToken

@dataclass(frozen=True)
class ReportReader:
    pk: int
    name: str
    role: str = 'ACCOUNTING_READER'
    is_authenticated: bool = True
    is_anonymous: bool = False
    is_active: bool = True

class AccountingTokenAuthentication(BaseAuthentication):
    def authenticate_header(self, request): return 'Bearer'
    def authenticate(self, request):
        if getattr(settings, 'ACCOUNTING_API_REQUIRE_HTTPS', not settings.DEBUG) and not request.is_secure():
            raise AuthenticationFailed('این API در محیط عملیاتی فقط از طریق HTTPS قابل استفاده است.')
        parts = get_authorization_header(request).split()
        error = 'توکن گزارش معتبر نیست یا غیرفعال/منقضی شده است.'
        if not parts: return None
        if len(parts) != 2 or parts[0].lower() != b'bearer': raise AuthenticationFailed(error)
        try: secret = parts[1].decode('ascii')
        except UnicodeDecodeError: raise AuthenticationFailed(error)
        if not 32 <= len(secret) <= 256: raise AuthenticationFailed(error)
        digest = IntegrationToken.digest(secret)
        token = IntegrationToken.objects.filter(token_digest=digest,is_active=True).first()
        if token is None or not compare_digest(digest, token.token_digest) or (token.expires_at and token.expires_at <= timezone.now()):
            raise AuthenticationFailed(error)
        IntegrationToken.objects.filter(pk=token.pk).update(last_used_at=timezone.now())
        return ReportReader(token.pk,token.name), token

class AccountingTokenThrottle(SimpleRateThrottle):
    scope = 'accounting-integration'
    rate = '60/min'
    def get_cache_key(self, request, view):
        return self.cache_format % {'scope':self.scope,'ident':request.auth.pk}
