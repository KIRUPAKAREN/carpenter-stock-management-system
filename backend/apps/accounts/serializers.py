from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from apps.core.validators import phone_validator
from apps.shops.models import Shop
from apps.customers.models import Customer

User = get_user_model()


class ShopSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Shop
        fields = ('id', 'name', 'code', 'city', 'is_active')
        read_only_fields = fields


class UserSerializer(serializers.ModelSerializer):
    shop = ShopSummarySerializer(read_only=True)

    class Meta:
        model = User
        fields = (
            'id',
            'email',
            'full_name',
            'phone',
            'role',
            'shop',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'role', 'shop', 'is_active', 'created_at', 'updated_at')


class ShopOwnerRegisterSerializer(serializers.Serializer):
    """Registers a new Shop together with its initial Shop Owner account."""

    shop_name = serializers.CharField(max_length=150)
    shop_code = serializers.SlugField(max_length=50)
    shop_phone = serializers.CharField(max_length=20)
    shop_city = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    shop_address = serializers.CharField(required=False, allow_blank=True, default='')

    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default='')
    password = serializers.CharField(write_only=True, min_length=8)

    def validate_shop_code(self, value):
        normalized = value.strip().lower()
        if Shop.objects.filter(code=normalized).exists():
            raise serializers.ValidationError('A shop with this code already exists.')
        return normalized

    def validate_email(self, value):
        normalized = User.objects.normalize_email(value)
        if User.objects.filter(email__iexact=normalized).exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return normalized

    def validate_shop_phone(self, value):
        try:
            phone_validator(value.strip())
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value.strip()

    def validate_phone(self, value):
        cleaned = value.strip()
        if cleaned:
            try:
                phone_validator(cleaned)
            except DjangoValidationError as exc:
                raise serializers.ValidationError(list(exc.messages))
        return cleaned

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    @transaction.atomic
    def validate(self, attrs):
        request = self.context.get('request')
        if self.instance and request and self.instance.pk == request.user.pk:
            raise serializers.ValidationError(
                'You cannot modify your own owner role or active status from this endpoint.'
            )
        return attrs

    def create(self, validated_data):
        shop = Shop(
            name=validated_data['shop_name'].strip(),
            code=validated_data['shop_code'],
            owner_name=validated_data['full_name'].strip(),
            phone=validated_data['shop_phone'].strip(),
            email=validated_data['email'],
            city=validated_data.get('shop_city', '').strip(),
            address=validated_data.get('shop_address', '').strip(),
        )
        shop.full_clean()
        shop.save()

        user = User.objects.create_user(
            email=validated_data['email'],
            full_name=validated_data['full_name'].strip(),
            phone=validated_data.get('phone', '').strip(),
            password=validated_data['password'],
            shop=shop,
            role=User.Role.SHOP_OWNER,
        )
        return user


class CustomerRegisterSerializer(serializers.Serializer):
    shop_code = serializers.SlugField(max_length=50)
    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=20)
    password = serializers.CharField(write_only=True, min_length=8)
    address = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_shop_code(self, value):
        try:
            return Shop.objects.get(code=value.strip().lower(), is_active=True)
        except Shop.DoesNotExist:
            raise serializers.ValidationError('Invalid or inactive shop code.')

    def validate_email(self, value):
        value = User.objects.normalize_email(value)
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return value

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    @transaction.atomic
    def create(self, validated_data):
        shop = validated_data.pop('shop_code')
        address = validated_data.pop('address', '')
        password = validated_data.pop('password')
        phone = validated_data.pop('phone')
        email = validated_data['email']
        full_name = validated_data['full_name'].strip()
        user = User.objects.create_user(
            email=email,
            full_name=full_name,
            phone=phone,
            password=password,
            shop=shop,
            role=User.Role.CUSTOMER,
        )
        Customer.objects.create(
            shop=shop,
            user=user,
            name=full_name,
            phone=phone,
            email=email,
            address=address,
        )
        return user


class ShopUserManageSerializer(serializers.ModelSerializer):
    """Used by a Shop Owner to create or update manager/staff accounts within their own shop."""

    password = serializers.CharField(write_only=True, min_length=8, required=True)
    role = serializers.ChoiceField(
        choices=[
            (User.Role.MANAGER, 'Shop Manager'),
            (User.Role.STAFF, 'Shop Staff / Carpenter'),
        ],
        default=User.Role.STAFF,
    )

    class Meta:
        model = User
        fields = (
            'id',
            'email',
            'full_name',
            'phone',
            'role',
            'password',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'created_at', 'updated_at')

    def validate_email(self, value):
        normalized = User.objects.normalize_email(value)
        qs = User.objects.filter(email__iexact=normalized)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return normalized

    def validate_shop_phone(self, value):
        try:
            phone_validator(value.strip())
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value.strip()

    def validate_phone(self, value):
        cleaned = value.strip()
        if cleaned:
            try:
                phone_validator(cleaned)
            except DjangoValidationError as exc:
                raise serializers.ValidationError(list(exc.messages))
        return cleaned

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def validate(self, attrs):
        request = self.context.get('request')
        if self.instance and request and self.instance.pk == request.user.pk:
            raise serializers.ValidationError(
                'You cannot modify your own owner role or active status from this endpoint.'
            )
        return attrs

    def create(self, validated_data):
        shop = self.context['request'].user.shop
        password = validated_data.pop('password')
        return User.objects.create_user(
            password=password,
            shop=shop,
            **validated_data,
        )

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.full_clean()
        instance.save()
        return instance


class ShopUserUpdateSerializer(ShopUserManageSerializer):
    """Allows partial updates to a shop user without requiring password every time."""

    password = serializers.CharField(write_only=True, min_length=8, required=False)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        request = self.context.get('request')
        email = User.objects.normalize_email(attrs['email'])
        password = attrs['password']

        user = authenticate(request=request, username=email, password=password)
        if not user:
            raise serializers.ValidationError('Invalid email or password.')
        if not user.is_active:
            raise serializers.ValidationError('This user account is inactive.')
        if not user.is_superuser and (not user.shop_id or not user.shop.is_active):
            raise serializers.ValidationError('Your assigned shop is inactive or missing.')

        attrs['user'] = user
        return attrs
