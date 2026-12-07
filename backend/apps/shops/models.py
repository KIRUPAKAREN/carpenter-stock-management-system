from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.core.validators import phone_validator


class Shop(TimeStampedModel):
    """Represents an individual carpenter shop tenant in the system."""

    class CapacityMethod(models.TextChoices):
        PHYSICAL_UNITS = 'physical_units', 'Total Physical Units'
        STORAGE_LOCATIONS = 'storage_locations', 'Storage Locations Occupied'
        PRODUCT_SLOTS = 'product_slots', 'Active Stocked Items'

    name = models.CharField(max_length=150)
    code = models.SlugField(
        max_length=50,
        unique=True,
        help_text='Unique short identifier for the shop (e.g. oak-craft-01).',
    )
    owner_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, validators=[phone_validator])
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    gst_number = models.CharField(max_length=30, blank=True)
    gst_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=18,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    default_discount_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    storage_capacity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('100.00'),
        validators=[MinValueValidator(Decimal('1.00'))],
    )
    capacity_measurement_method = models.CharField(
        max_length=30,
        choices=CapacityMethod.choices,
        default=CapacityMethod.PHYSICAL_UNITS,
    )
    logo = models.ImageField(upload_to='shops/logos/', blank=True, null=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['gst_number'],
                condition=~Q(gst_number=''),
                name='unique_non_empty_shop_gst',
            ),
        ]

    @property
    def shop_name(self):
        return self.name

    @property
    def shop_address(self):
        return self.address

    def __str__(self):
        return f'{self.name} ({self.code})'
