from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

phone_validator = RegexValidator(
    regex=r'^\+?[0-9]{10,15}$',
    message='Enter a valid phone number (10 to 15 digits, optional leading +).',
)

gst_validator = RegexValidator(
    regex=r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$',
    message='Enter a valid 15-character GST number (e.g., 27ABCDE1234F1Z5).',
)


class UserProfile(models.Model):
    """Stores role and shared contact details for each authenticated user."""

    ROLE_OWNER = 'owner'
    ROLE_CUSTOMER = 'customer'
    ROLE_CHOICES = [
        (ROLE_OWNER, 'Shop Owner'),
        (ROLE_CUSTOMER, 'Customer'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    full_name = models.CharField(max_length=150)
    phone_number = models.CharField(
        max_length=16,
        unique=True,
        validators=[phone_validator],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.full_name} ({self.get_role_display()})'

    @property
    def is_owner(self):
        return self.role == self.ROLE_OWNER

    @property
    def is_customer(self):
        return self.role == self.ROLE_CUSTOMER


class OwnerProfile(models.Model):
    """Stores shop-specific registration details for a shop owner."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='owner_profile',
    )
    shop_name = models.CharField(max_length=200)
    shop_address = models.TextField(max_length=500, default='')
    gst_number = models.CharField(
        max_length=15,
        unique=True,
        validators=[gst_validator],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.shop_name} ({self.gst_number})'


class CustomerProfile(models.Model):
    """Stores customer-specific metadata linked to a customer user."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='customer_profile',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Customer: {self.user.email}'
