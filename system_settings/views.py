from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.views import APIView
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from accounts.authentication import VersionedJWTAuthentication
from accounts.permissions import IsManager
from accounts.models import User, MarketerProfile
from .models import AccessPolicy, AuditEvent
from .policy import RESOURCES, OPERATIONS, base_matrix
from .audit import record
import uuid

class ManagerOnly:
    authentication_classes = [VersionedJWTAuthentication]
    permission_classes = [IsManager]

class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(max_length=150, write_only=True)
    password = serializers.CharField(write_only=True, required=False, min_length=8, trim_whitespace=False)
    class Meta:
        model = User
        fields = ['id','username','full_name','role','national_id','phone_number','address','description','date_joined','is_active','password']
        extra_kwargs = {'username':{'required':False},'date_joined':{'required':False},'is_active':{'default':True}}
    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['full_name'] = str(instance)
        return data
    def validate(self, attrs):
        if self.instance is None and not attrs.get('password'):
            raise ValidationError({'password':'برای کاربر جدید رمز عبور تعیین کنید.'})
        if self.instance is not None:
            if attrs.get('role',self.instance.role) != self.instance.role:
                raise ValidationError({'role':'سمت کاربر پس از ثبت قابل تغییر نیست.'})
            if self.instance.pk == self.context['request'].user.pk and attrs.get('is_active') is False:
                raise ValidationError({'is_active':'نمی‌توانید حساب خود را غیرفعال کنید.'})
            if self.instance.pk == self.context['request'].user.pk and 'password' in attrs:
                raise ValidationError({'password':'برای حساب خود از صفحه تغییر رمز استفاده کنید.'})
        password = attrs.get('password')
        if password:
            try: validate_password(password,self.instance)
            except DjangoValidationError as e: raise ValidationError({'password':e.messages})
        return attrs
    @transaction.atomic
    def create(self, data):
        name=data.pop('full_name').strip(); password=data.pop('password')
        data.setdefault('username','user_'+uuid.uuid4().hex[:16])
        user=User(**data, first_name=name)
        user.set_password(password); user.save()
        if user.role == 'MARKETER': MarketerProfile.objects.create(user=user)
        return user
    @transaction.atomic
    def update(self, instance, data):
        instance=User.objects.select_for_update().get(pk=instance.pk)
        name=data.pop('full_name',None); password=data.pop('password',None)
        if name is not None: instance.first_name=name.strip();instance.last_name=''
        if password: instance.set_password(password); instance.token_version+=1
        if data.get('is_active') is False and instance.is_active: instance.token_version+=1
        for name,value in data.items(): setattr(instance,name,value)
        instance.save()
        if password: record('PASSWORD_CHANGE','accounts.User',instance.pk,{}, {'message':'رمز کاربر توسط مدیر بازنشانی شد.'})
        return instance

class Pages(PageNumberPagination):
    page_size=20

class MeView(ManagerOnly, APIView):
    def get(self, request): return Response(UserSerializer(request.user).data)
    def patch(self, request):
        allowed={'full_name','national_id','phone_number','address','description'}
        if set(request.data)-allowed: raise ValidationError('فیلد غیرمجاز است.')
        serializer=UserSerializer(request.user,data=request.data,partial=True,context={'request':request})
        serializer.is_valid(raise_exception=True);serializer.save()
        return Response(serializer.data)

class PasswordView(ManagerOnly, APIView):
    @transaction.atomic
    def post(self, request):
        user=User.objects.select_for_update().get(pk=request.user.pk)
        current=request.data.get('current_password');new=request.data.get('new_password');confirmation=request.data.get('confirm_password')
        if not isinstance(current,str) or not user.check_password(current): raise ValidationError({'current_password':'رمز فعلی صحیح نیست.'})
        if not isinstance(new,str) or new != confirmation: raise ValidationError({'confirm_password':'تکرار رمز مطابقت ندارد.'})
        if user.check_password(new): raise ValidationError({'new_password':'رمز جدید باید متفاوت باشد.'})
        try: validate_password(new,user)
        except DjangoValidationError as e: raise ValidationError({'new_password':e.messages})
        user.set_password(new);user.token_version+=1;user.save(update_fields=['password','token_version'])
        record('PASSWORD_CHANGE','accounts.User',user.pk,{}, {'message':'رمز عبور تغییر کرد.'})
        return Response({'detail':'رمز تغییر کرد. دوباره وارد شوید.'})

class LogoutAllView(ManagerOnly, APIView):
    @transaction.atomic
    def post(self, request):
        User.objects.filter(pk=request.user.pk).update(token_version=F('token_version')+1)
        record('LOGOUT_ALL','accounts.User',request.user.pk,{}, {'message':'همه نشست‌های حساب پایان یافت.'})
        return Response({'detail':'همه نشست‌ها پایان یافت.'})

class UsersViewSet(ManagerOnly,viewsets.ModelViewSet):
    queryset=User.objects.all().order_by('first_name','username','pk')
    serializer_class=UserSerializer
    pagination_class=Pages
    http_method_names=['get','post','put','patch','head','options']
    def get_queryset(self):
        qs=super().get_queryset()
        if self.action=='list':
            search=self.request.query_params.get('search','').strip()
            if search: qs=qs.filter(Q(first_name__icontains=search)|Q(last_name__icontains=search)|Q(username__icontains=search)|Q(phone_number__icontains=search))
        return qs
    @action(detail=True,methods=['get','put'])
    def access(self, request, pk=None):
        user=self.get_object()
        policy=AccessPolicy.objects.filter(user=user).first()
        matrix=base_matrix(user.role)
        if policy and user.role != 'MANAGER': matrix.update(policy.matrix)
        if request.method=='PUT':
            if user.role=='MANAGER': raise ValidationError('دسترسی کامل مدیر قابل محدود کردن نیست.')
            data=request.data.get('matrix')
            if not isinstance(data,dict) or set(data)!=set(RESOURCES): raise ValidationError('ماتریس دسترسی کامل نیست.')
            base=base_matrix(user.role)
            for name,row in data.items():
                if not isinstance(row,dict) or set(row)!=set(OPERATIONS) or any(type(v) is not bool for v in row.values()): raise ValidationError('دسترسی نامعتبر است.')
                if any(value and not base[name][op] for op,value in row.items()): raise ValidationError('مجوز انتخاب‌شده خارج از دسترسی نقش کاربر است.')
            with transaction.atomic(): AccessPolicy.objects.update_or_create(user=user, defaults={'matrix':data})
            matrix=data
        return Response({'matrix':matrix,'ceiling':base_matrix(user.role),'locked':user.role=='MANAGER','resources':RESOURCES,'operations':OPERATIONS})

class AuditSerializer(serializers.ModelSerializer):
    actor_role=serializers.CharField(source='actor.role',read_only=True,default='')
    class Meta:
        model=AuditEvent
        fields=['id','actor','actor_name','actor_role','action','resource','object_id','before','after','created_at']

class AuditViewSet(ManagerOnly,viewsets.ReadOnlyModelViewSet):
    serializer_class=AuditSerializer
    pagination_class=Pages
    queryset=AuditEvent.objects.select_related('actor').order_by('-created_at','-pk')
    def get_queryset(self):
        qs=super().get_queryset()
        if self.action=='list' and self.request.query_params.get('user'):
            try: user=int(self.request.query_params['user'])
            except (ValueError,TypeError): raise ValidationError('کاربر معتبر انتخاب کنید.')
            qs=qs.filter(actor_id=user)
        return qs
