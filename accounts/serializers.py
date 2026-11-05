from django.db import transaction
from rest_framework import serializers
from django.contrib.auth import authenticate
from .models import User, MarketerProfile
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth.hashers import check_password



class LoginSerializer(serializers.Serializer):
    identifier = serializers.CharField(required=False, allow_blank=True, max_length=150)
    role = serializers.ChoiceField(choices=User.Role.choices)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        role = attrs["role"]
        password = attrs["password"]

        users = User.objects.filter(
            role=role,
            is_active=True,
        )

        identifier = attrs.get('identifier', '').strip()
        if identifier:
            # Exact usernames take priority; phone numbers accept Persian digits/+98.
            exact = users.filter(username=identifier)
            if exact.exists():
                users = exact
            else:
                from .recovery import normalize_phone
                phone = normalize_phone(identifier)
                users = [user for user in users if normalize_phone(user.phone_number) == phone]

        matched_user = None

        for user in users:
            if check_password(password, user.password):
                if matched_user is not None:
                    raise AuthenticationFailed(
                        "چند حساب با این شماره تماس وجود دارد؛ نام کاربری اختصاصی خود را وارد کنید." if identifier else "برای شناسایی حساب، شماره تماس یا نام کاربری اختصاصی خود را وارد کنید."
                    )
                matched_user = user

        if matched_user is None:
            raise AuthenticationFailed(
                "اطلاعات ورود اشتباه است."
            )

        refresh = RefreshToken.for_user(matched_user)
        refresh['ver'] = matched_user.token_version

        return {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "user": {
                "id": matched_user.id,
                "full_name": (
                    matched_user.get_full_name()
                    or matched_user.username
                ),
                "role": matched_user.role,
            },
        }


class UserSummarySerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "full_name",
            "role",
            "phone_number",
        ]

    def get_full_name(self, obj):
        return obj.get_full_name() or obj.username


class MarketerSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(source="user.first_name", required=False, max_length=150)
    last_name = serializers.CharField(source="user.last_name", required=False, max_length=150)

    user_id = serializers.IntegerField(source="user.id", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    full_name = serializers.CharField(required=False, max_length=301)
    phone_number = serializers.CharField(source="user.phone_number")
    national_id = serializers.CharField(source="user.national_id")
    address = serializers.CharField(source="user.address")
    customer_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = MarketerProfile
        fields = [
            "id",
            "user_id",
            "registered_at",
            "username",
            "full_name",
            "first_name", "last_name",
            "phone_number",
            "national_id",
            "address",
            "alternate_phone",
            "is_active",
            "manual_score",
            "performance_score",
            "performance_updated_at",
            "description",
            "customer_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "user_id",
            "username",
            "performance_score",
            "performance_updated_at",
            "customer_count",
            "created_at",
            "updated_at",
        ]

    def to_representation(self, instance):
        result = super().to_representation(instance)
        from reports.scoring import current_scores
        if '_current_scores' not in self.context:
            self.context['_current_scores'] = current_scores()
        result['performance_score'] = self.context['_current_scores']['marketers'].get(instance.user_id, '0.00')
        result['performance_updated_at'] = self.context['_current_scores']['as_of']
        result["full_name"] = instance.user.get_full_name() or instance.user.username
        return result

    def get_full_name(self, obj):
        return obj.user.get_full_name() or obj.user.username

    def validate_full_name(self, value):
        parts = value.strip().split(maxsplit=1)
        if not parts or any(len(part)>150 for part in parts):
            raise serializers.ValidationError("نام یا نام خانوادگی بیش از حد طولانی است.")
        return value.strip()

    def validate_manual_score(self, value):
        if not 0 <= value <= 100:
            raise serializers.ValidationError(
                "امتیاز باید بین صفر تا صد باشد."
            )
        return value

    @transaction.atomic
    def update(self, instance, validated_data):
        full_name = validated_data.pop("full_name", None)
        user_data = validated_data.pop("user", {})
        if full_name is not None:
            parts = full_name.strip().split(maxsplit=1)
            user_data.update(first_name=parts[0], last_name=parts[1] if len(parts)>1 else "")
        if "is_active" in validated_data:
            user_data["is_active"] = validated_data["is_active"]
        user = instance.user

        for field, value in user_data.items():
            setattr(user, field, value)

        if user_data:
            user.save()

        return super().update(instance, validated_data)


class MarketerCreateSerializer(serializers.Serializer):
    def to_representation(self, instance):
        instance.customer_count = instance.user.assigned_customers.count()
        return MarketerSerializer(instance).data

    full_name = serializers.CharField(max_length=301, required=False)
    registered_at = serializers.DateTimeField(required=False)
    username = serializers.CharField(max_length=150, required=False)
    password = serializers.CharField(
        write_only=True,
        min_length=8,
        required=False,
        trim_whitespace=False,
    )
    first_name = serializers.CharField(max_length=150, required=False)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=20)
    national_id = serializers.CharField(max_length=20)
    address = serializers.CharField(required=False, allow_blank=True)
    alternate_phone = serializers.CharField(
        required=False,
        allow_blank=True,
    )
    description = serializers.CharField(required=False, allow_blank=True)
    manual_score = serializers.DecimalField(
        max_digits=6,
        decimal_places=2,
        min_value=0,
        max_value=100,
        required=False,
        default=0,
    )

    def validate_full_name(self, value):
        parts = value.strip().split(maxsplit=1)
        if not parts or any(len(part)>150 for part in parts):
            raise serializers.ValidationError("نام یا نام خانوادگی بیش از حد طولانی است.")
        return value.strip()

    def validate(self, attrs):
        full_name = attrs.pop("full_name", None)
        if full_name:
            parts = full_name.strip().split(maxsplit=1)
            attrs.update(first_name=parts[0], last_name=parts[1] if len(parts)>1 else "")
        if not attrs.get("first_name"):
            raise serializers.ValidationError({"full_name": "نام بازاریاب را وارد کنید."})
        return attrs

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError(
                "این نام کاربری قبلاً ثبت شده است."
            )
        return value

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop("password", None)
        from uuid import uuid4
        validated_data.setdefault("username", f"marketer_{uuid4().hex}")
        registered_at = validated_data.pop("registered_at", None)
        profile_fields = {
            "alternate_phone": validated_data.pop("alternate_phone", ""),
            "description": validated_data.pop("description", ""),
            "manual_score": validated_data.pop("manual_score", 0),
        }

        user = User(
            **validated_data,
            role=User.Role.MARKETER,
        )
        if registered_at is not None:
            profile_fields["registered_at"] = registered_at
        if password is not None:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()

        return MarketerProfile.objects.create(
            user=user,
            **profile_fields,
        )


class MarketerNoteSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    class Meta:
        from .models import MarketerNote
        model = MarketerNote
        fields = ["id", "title", "kind", "outcome", "text", "author_name", "created_at"]
        read_only_fields = ["id", "author_name", "created_at"]
    def get_author_name(self, obj):
        return obj.author.get_full_name() or obj.author.username
    def validate_text(self, value):
        if not value.strip():
            raise serializers.ValidationError("متن یادداشت را وارد کنید.")
        return value.strip()
