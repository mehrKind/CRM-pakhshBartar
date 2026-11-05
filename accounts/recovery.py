from datetime import timedelta
import re
import secrets
from django.contrib.auth.hashers import make_password, check_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import override
from rest_framework import serializers
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.exceptions import APIException, ValidationError, Throttled
from rest_framework.throttling import SimpleRateThrottle
from .models import User, PasswordResetChallenge
from .API_instructor import ApiInstructor

class DeliveryUnavailable(APIException):
    status_code = 503
    default_detail = 'ارسال کد بازیابی فعلاً در دسترس نیست. با مدیر سیستم تماس بگیرید.'

class RecoveryThrottle(SimpleRateThrottle):
    scope = 'password_reset_request'
    rate = '10/hour'
    def get_cache_key(self, request, view):
        return self.cache_format % {'scope':self.scope,'ident':self.get_ident(request)}
class ConfirmThrottle(RecoveryThrottle):
    scope = 'password_reset_confirm'
    rate = '30/hour'

def normalize_phone(value):
    value = str(value).translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789'))
    value = re.sub(r'[\s()-]', '', value)
    if value.startswith('+98'): value = '0'+value[3:]
    elif value.startswith('98') and len(value)==12: value='0'+value[2:]
    return value

class RequestSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=User.Role.choices)
    phone = serializers.CharField(max_length=30)
    def validate_phone(self, value):
        value=normalize_phone(value)
        if not re.fullmatch(r'09[0-9]{9}',value): raise serializers.ValidationError('شماره همراه معتبر وارد کنید.')
        return value
class ConfirmSerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    code = serializers.RegexField(r'^[0-9]{6}$')
    new_password = serializers.CharField(min_length=8,max_length=128,trim_whitespace=False)
    confirm_password = serializers.CharField(max_length=128,trim_whitespace=False)
    def validate(self, data):
        if data['new_password']!=data['confirm_password']: raise serializers.ValidationError({'confirm_password':'تکرار رمز مطابقت ندارد.'})
        return data

class ResetRequestView(APIView):
    authentication_classes=[]
    permission_classes=[AllowAny]
    throttle_classes=[RecoveryThrottle]
    def post(self, request):
        serializer=RequestSerializer(data=request.data);serializer.is_valid(raise_exception=True)
        data=serializer.validated_data
        if not ApiInstructor.is_sms_ready(): raise DeliveryUnavailable('سرویس پیامک بازیابی هنوز تنظیم نشده است. با مدیر سیستم تماس بگیرید.')
        now=timezone.now()
        if PasswordResetChallenge.objects.filter(phone=data['phone'],created_at__gt=now-timedelta(seconds=60)).exists(): raise Throttled(wait=60)
        users=[u for u in User.objects.filter(role=data['role'],is_active=True) if normalize_phone(u.phone_number)==data['phone']]
        user=users[0] if len(users)==1 else None
        code=f'{secrets.randbelow(1000000):06d}'
        challenge=PasswordResetChallenge.objects.create(user=user,phone=data['phone'],role=data['role'],code_hash=make_password(code),token_version=user.token_version if user else 0,expires_at=now+timedelta(minutes=5))
        if user:
            try: ApiInstructor.send_reset_sms(data['phone'],code)
            except Exception:
                # Never return panel credentials, codes or raw provider responses.
                challenge.used_at=now;challenge.save(update_fields=['used_at'])
                raise DeliveryUnavailable()
        return Response({'challenge_id':str(challenge.pk),'expires_in':300,'retry_after':60,'detail':'اگر اطلاعات با حساب فعال مطابقت داشته باشد، کد بازیابی ارسال می‌شود.'})

class ResetConfirmView(APIView):
    authentication_classes=[]
    permission_classes=[AllowAny]
    throttle_classes=[ConfirmThrottle]
    def post(self, request):
        serializer=ConfirmSerializer(data=request.data);serializer.is_valid(raise_exception=True)
        data=serializer.validated_data;error=None
        with transaction.atomic():
            item=PasswordResetChallenge.objects.select_for_update().filter(pk=data['challenge_id']).first()
            now=timezone.now()
            if item is None or item.used_at or item.expires_at<=now or item.attempts>=5:
                error='کد بازیابی نامعتبر یا منقضی شده است.'
            else:
                item.attempts+=1;item.save(update_fields=['attempts'])
                user=User.objects.select_for_update().filter(pk=item.user_id,is_active=True).first()
                correct_code=check_password(data['code'],item.code_hash)
                if user is None or not correct_code or user.token_version!=item.token_version or normalize_phone(user.phone_number)!=item.phone or user.role!=item.role:
                    error='کد بازیابی نامعتبر یا منقضی شده است.'
                else:
                    try:
                        with override('fa'): validate_password(data['new_password'],user)
                    except DjangoValidationError as e: error=' '.join(e.messages)
                    if not error:
                        user.set_password(data['new_password']);user.token_version+=1;user.save(update_fields=['password','token_version'])
                        item.used_at=now;item.save(update_fields=['used_at'])
                        from system_settings.models import AuditEvent
                        AuditEvent.objects.create(actor=user,actor_name=str(user),action='PASSWORD_CHANGE',resource='accounts.User',object_id=str(user.pk),after={'message':'رمز با کد بازیابی تغییر کرد.'})
        if error: raise ValidationError({'detail':error})
        return Response({'detail':'رمز عبور تغییر کرد. با رمز جدید وارد شوید.'})
