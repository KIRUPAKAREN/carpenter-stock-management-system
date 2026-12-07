from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.core.models import ShopOwnedModel


UNIT_CONVERSION_GROUPS = {
    'cft': ('volume_cft', Decimal('1')),
    'sqft': ('area_sqft', Decimal('1')),
    'feet': ('length', Decimal('1')),
    'meter': ('length', Decimal('3.28084')),
    'kg': ('weight', Decimal('1000')),
    'gram': ('weight', Decimal('1')),
    'litre': ('liquid', Decimal('1000')),
    'ml': ('liquid', Decimal('1')),
    'sheet': ('sheet', Decimal('1')),
    'pcs': ('count', Decimal('1')),
    'box': ('box', Decimal('1')),
    'set': ('set', Decimal('1')),
}


def convert_compatible_quantity(quantity, from_unit, to_unit):
    """Convert quantity between compatible units, or raise ValidationError on mismatch."""
    qty = Decimal(quantity)
    if from_unit == to_unit:
        return qty
    from_info = UNIT_CONVERSION_GROUPS.get(from_unit)
    to_info = UNIT_CONVERSION_GROUPS.get(to_unit)
    if not from_info or not to_info or from_info[0] != to_info[0]:
        raise ValidationError(
            f'Incompatible measurement unit "{from_unit}" for product unit "{to_unit}".'
        )
    base_qty = qty * from_info[1]
    return (base_qty / to_info[1]).quantize(Decimal('0.01'))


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

    class ProductType(models.TextChoices):
        RAW_MATERIAL = 'raw_material', 'Raw Material'
        FINISHED_PRODUCT = 'finished_product', 'Finished Product'

    class Unit(models.TextChoices):
        PIECE = 'pcs', 'Pieces'
        SQFT = 'sqft', 'Square Feet'
        CFT = 'cft', 'Cubic Feet'
        FEET = 'feet', 'Feet'
        SHEET = 'sheet', 'Sheets'
        METER = 'meter', 'Meters'
        KG = 'kg', 'Kilograms'
        GRAM = 'gram', 'Grams'
        LITRE = 'litre', 'Litres'
        ML = 'ml', 'Millilitres'
        BOX = 'box', 'Boxes'
        SET = 'set', 'Sets'

    category = models.ForeignKey(
        ProductCategory,
        on_delete=models.PROTECT,
        related_name='products',
    )
    product_type = models.CharField(
        max_length=20,
        choices=ProductType.choices,
        default=ProductType.FINISHED_PRODUCT,
        db_index=True,
    )
    default_supplier = models.ForeignKey(
        'commerce.Vendor',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='supplied_products',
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
        help_text='e.g. Teak wood, Rosewood, Plywood, MDF, Brass Hardware',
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
        if self.default_supplier_id and self.shop_id and self.default_supplier.shop_id != self.shop_id:
            raise ValidationError(
                {'default_supplier': 'Default supplier must belong to the same shop.'}
            )

    def clean(self):
        super().clean()
        self._validate_shop_consistency()

    def save(self, *args, **kwargs):
        self._validate_shop_consistency()
        super().save(*args, **kwargs)

    @property
    def is_raw_material(self):
        return self.product_type == self.ProductType.RAW_MATERIAL

    @property
    def available_quantity(self):
        inv = getattr(self, 'inventory', None)
        return inv.quantity_on_hand if inv else Decimal('0.00')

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
    reserved_quantity = models.DecimalField(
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
                condition=Q(quantity_on_hand__gte=0)
                & Q(reorder_level__gte=0)
                & Q(reserved_quantity__gte=0),
                name='inventory_non_negative_stock',
            ),
        ]

    @property
    def is_out_of_stock(self):
        return self.quantity_on_hand <= Decimal('0')

    @property
    def is_low_stock(self):
        return self.quantity_on_hand <= self.reorder_level

    @property
    def stock_status(self):
        if self.quantity_on_hand <= Decimal('0'):
            return 'out_of_stock'
        if self.quantity_on_hand <= self.reorder_level:
            return 'low_stock'
        return 'in_stock'

    @property
    def stock_status_label(self):
        if self.quantity_on_hand <= Decimal('0'):
            return 'Out of Stock'
        if self.quantity_on_hand <= self.reorder_level:
            return 'Low Stock'
        return 'In Stock'

    @property
    def valuation(self):
        return (self.quantity_on_hand * self.product.cost_price).quantize(Decimal('0.01'))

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


class ProductionRecord(ShopOwnedModel):
    """Records conversion of raw materials into finished carpentry products."""

    class Status(models.TextChoices):
        CONFIRMED = 'confirmed', 'Confirmed'

    production_number = models.CharField(max_length=50)
    finished_product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='production_runs',
    )
    quantity_produced = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    production_date = models.DateField()
    additional_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    material_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CONFIRMED,
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='production_records',
    )

    class Meta:
        ordering = ['-production_date', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['shop', 'production_number'],
                name='unique_production_number_per_shop',
            ),
        ]

    def __str__(self):
        return f'{self.production_number} ({self.finished_product.name} x {self.quantity_produced})'


class ProductionConsumption(models.Model):
    """Raw material consumption and wastage line item for a ProductionRecord."""

    production = models.ForeignKey(
        ProductionRecord,
        on_delete=models.CASCADE,
        related_name='consumptions',
    )
    raw_material = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='production_consumptions',
    )
    quantity_consumed = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    wastage_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    unit = models.CharField(max_length=20)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    def __str__(self):
        return f'{self.raw_material.name}: {self.quantity_consumed} (+{self.wastage_quantity} wastage)'


class StockMovement(ShopOwnedModel):
    """Immutable audit ledger recording every Stock In, Stock Out, and Production movement."""

    class Direction(models.TextChoices):
        IN = 'in', 'Stock In'
        OUT = 'out', 'Stock Out'

    class MovementType(models.TextChoices):
        PURCHASE_IN = 'purchase_in', 'Stock In (Purchase / Restock)'
        PRODUCTION_IN = 'production_in', 'Production Output'
        SALE_OUT = 'sale_out', 'Confirmed Sale'
        PRODUCTION_OUT = 'production_out', 'Production Consumption'
        WASTAGE_OUT = 'wastage_out', 'Wastage'
        DAMAGED_OUT = 'damaged_out', 'Damaged Products'
        ADJUSTMENT_OUT = 'adjustment_out', 'Manual Stock Adjustment'
        OTHER_OUT = 'other_out', 'Other Authorized Reduction'

    movement_code = models.CharField(max_length=50)
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='stock_movements',
    )
    direction = models.CharField(max_length=10, choices=Direction.choices, db_index=True)
    movement_type = models.CharField(
        max_length=30,
        choices=MovementType.choices,
        db_index=True,
    )
    quantity_added = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    quantity_removed = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    unit = models.CharField(max_length=20)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    previous_balance = models.DecimalField(max_digits=12, decimal_places=2)
    updated_balance = models.DecimalField(max_digits=12, decimal_places=2)
    transaction_date = models.DateField(db_index=True)
    reference_number = models.CharField(max_length=80, blank=True)
    supplier_invoice_number = models.CharField(max_length=80, blank=True)
    vendor = models.ForeignKey(
        'commerce.Vendor',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_movements',
    )
    customer = models.ForeignKey(
        'customers.Customer',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_movements',
    )
    invoice = models.ForeignKey(
        'commerce.Invoice',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_movements',
    )
    production = models.ForeignKey(
        ProductionRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_movements',
    )
    purchase = models.ForeignKey(
        'commerce.Purchase',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_movements',
    )
    reason = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    supporting_document = models.FileField(
        upload_to='inventory/documents/',
        blank=True,
        null=True,
    )
    idempotency_key = models.CharField(max_length=100, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_movements',
    )

    class Meta:
        ordering = ['-transaction_date', '-created_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['shop', 'movement_code'],
                name='unique_movement_code_per_shop',
            ),
            models.UniqueConstraint(
                fields=['shop', 'idempotency_key'],
                condition=~Q(idempotency_key=''),
                name='unique_stock_idempotency_per_shop',
            ),
            models.CheckConstraint(
                condition=Q(quantity_added__gte=0)
                & Q(quantity_removed__gte=0)
                & Q(previous_balance__gte=0)
                & Q(updated_balance__gte=0),
                name='stock_movement_non_negative_quantities',
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError('Stock movement ledger entries are immutable and cannot be edited.')
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.movement_code}: {self.product.name} ({self.get_movement_type_display()})'
