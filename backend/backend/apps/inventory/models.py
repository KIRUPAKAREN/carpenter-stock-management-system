from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.core.models import ShopOwnedModel


class ProductCategory(ShopOwnedModel):
    """Category for organizing timber, plywood, hardware, and finished furniture."""

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Product categories'
        constraints = [
            models.UniqueConstraint(
                Lower('name'),
                'shop',
                name='unique_category_name_per_shop',
            ),
        ]

    def __str__(self):
        return self.name


class Product(ShopOwnedModel):
    """Product or raw material item managed by a specific shop."""

    class Unit(models.TextChoices):
        PIECE = 'pcs', 'Pieces'
        SQFT = 'sqft', 'Square Feet'
        CFT = 'cft', 'Cubic Feet'
        SHEET = 'sheet', 'Sheets'
        METER = 'meter', 'Meters'
        KG = 'kg', 'Kilograms'
        BOX = 'box', 'Boxes'
        SET = 'set', 'Sets'

    category = models.ForeignKey(
        ProductCategory,
        on_delete=models.PROTECT,
        related_name='products',
    )
    sku = models.CharField(max_length=60)
    name = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    unit = models.CharField(
        max_length=20,
        choices=Unit.choices,
        default=Unit.PIECE,
    )
    material_type = models.CharField(
        max_length=80,
        blank=True,
        help_text='e.g. Teak, Plywood, MDF, Brass Hardware',
    )
    cost_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    selling_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    image = models.ImageField(upload_to='products/images/', blank=True, null=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['shop', 'sku'],
                name='unique_product_sku_per_shop',
            ),
            models.CheckConstraint(
                condition=Q(cost_price__gte=0) & Q(selling_price__gte=0),
                name='product_non_negative_prices',
            ),
        ]

    def _validate_shop_consistency(self):
        if self.category_id and self.shop_id and self.category.shop_id != self.shop_id:
            raise ValidationError(
                {'category': 'Product category must belong to the same shop as the product.'}
            )

    def clean(self):
        super().clean()
        self._validate_shop_consistency()

    def save(self, *args, **kwargs):
        self._validate_shop_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} [{self.sku}]'


class Inventory(ShopOwnedModel):
    """Tracks stock quantity and reorder threshold for a shop's product."""

    product = models.OneToOneField(
        Product,
        on_delete=models.CASCADE,
        related_name='inventory',
    )
    quantity_on_hand = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    reorder_level = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=5,
        validators=[MinValueValidator(0)],
    )
    storage_location = models.CharField(
        max_length=100,
        blank=True,
        help_text='e.g. Rack A-2, Timber Shed',
    )
    last_restocked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['product__name']
        verbose_name_plural = 'Inventories'
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity_on_hand__gte=0) & Q(reorder_level__gte=0),
                name='inventory_non_negative_stock',
            ),
        ]

    @property
    def is_low_stock(self):
        return self.quantity_on_hand <= self.reorder_level

    def _validate_shop_consistency(self):
        if self.product_id and self.shop_id and self.product.shop_id != self.shop_id:
            raise ValidationError(
                {'product': 'Inventory product must belong to the same shop.'}
            )

    def clean(self):
        super().clean()
        self._validate_shop_consistency()

    def save(self, *args, **kwargs):
        self._validate_shop_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.product.name}: {self.quantity_on_hand} {self.product.unit}'
