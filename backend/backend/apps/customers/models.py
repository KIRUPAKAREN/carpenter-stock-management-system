from django.db import models

from apps.core.models import ShopOwnedModel
from apps.core.validators import phone_validator


class Customer(ShopOwnedModel):
    """Represents a customer belonging to a specific carpenter shop."""

    user = models.OneToOneField(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='customer_profile',
    )
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, validators=[phone_validator])
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    gst_number = models.CharField(max_length=30, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['shop', 'phone'],
                name='unique_customer_phone_per_shop',
            ),
        ]

    @property
    def phone_number(self):
        return self.phone

    def clean(self):
        super().clean()
        if self.user_id and self.shop_id and self.user.shop_id != self.shop_id:
            raise models.ValidationError({'user': 'Customer user must belong to the same shop.'})

    def save(self, *args, **kwargs):
        self.full_clean(exclude=['shop'])
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} ({self.phone})'
