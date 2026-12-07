from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TimeStampedModel
from apps.core.validators import phone_validator


class UserManager(BaseUserManager):
    """Custom manager for email-authenticated User accounts."""

    def create_user(self, email, full_name, password=None, **extra_fields):
        if not email:
            raise ValueError('Users must have an email address.')
        if not full_name:
            raise ValueError('Users must have a full name.')

        email = self.normalize_email(email)
        user = self.model(email=email, full_name=full_name.strip(), **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.full_clean()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, full_name, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('role', User.Role.PLATFORM_ADMIN)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')
        if not password:
            raise ValueError('Superuser must have a password.')

        return self.create_user(email, full_name, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, TimeStampedModel):
    """Custom User model supporting multi-shop assignment and role-based access."""

    class Role(models.TextChoices):
        PLATFORM_ADMIN = 'platform_admin', 'Platform Admin'
        SHOP_OWNER = 'owner', 'Shop Owner'
        MANAGER = 'manager', 'Shop Manager'
        STAFF = 'staff', 'Shop Staff / Carpenter'
        CUSTOMER = 'customer', 'Customer'

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    phone = models.CharField(
        max_length=20,
        blank=True,
        validators=[phone_validator],
    )
    shop = models.ForeignKey(
        'shops.Shop',
        on_delete=models.PROTECT,
        related_name='users',
        null=True,
        blank=True,
        help_text='Required for all shop owners, managers, and staff.',
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.STAFF,
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        ordering = ['full_name', 'email']

    def clean(self):
        super().clean()
        if self.role == self.Role.PLATFORM_ADMIN and not self.is_superuser:
            raise ValidationError(
                {'role': 'Only superusers can hold the Platform Admin role.'}
            )
        if self.role == self.Role.CUSTOMER:
            if not self.shop_id:
                raise ValidationError({'shop': 'Customer accounts must be assigned to a shop.'})
            return
        if self.role != self.Role.PLATFORM_ADMIN and not self.shop_id:
            raise ValidationError(
                {'shop': 'Shop owners, managers, and staff must be assigned to a shop.'}
            )

    @property
    def is_shop_owner(self):
        return self.role == self.Role.SHOP_OWNER

    @property
    def is_shop_manager(self):
        return self.role == self.Role.MANAGER

    @property
    def profile(self):
        return self

    @property
    def owner_profile(self):
        return self.shop if self.is_shop_owner else None

    @property
    def is_owner(self):
        return self.is_shop_owner

    @property
    def is_customer(self):
        return self.role == self.Role.CUSTOMER

    @property
    def phone_number(self):
        return self.phone

    @property
    def username(self):
        return self.email

    @property
    def has_shop_management_access(self):
        return self.role in (self.Role.SHOP_OWNER, self.Role.MANAGER)

    def __str__(self):
        shop_label = self.shop.code if self.shop_id else 'platform'
        return f'{self.full_name} <{self.email}> [{self.role} @ {shop_label}]'
