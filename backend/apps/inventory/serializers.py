from rest_framework import serializers

from apps.core.mixins import ShopScopedSerializerMixin
from apps.inventory.models import (
    Inventory,
    Product,
    ProductCategory,
    ProductionConsumption,
    ProductionRecord,
    StockMovement,
)


class ProductCategorySerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = (
            'id',
            'shop',
            'name',
            'description',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'shop', 'created_at', 'updated_at')

    def validate_name(self, value):
        shop = self.get_request_shop()
        name = value.strip()
        qs = ProductCategory.objects.for_shop(shop).filter(name__iexact=name)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A category with this name already exists in your shop.')
        return name


class ProductSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    available_quantity = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    stock_status = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = (
            'id',
            'shop',
            'category',
            'category_name',
            'product_type',
            'default_supplier',
            'sku',
            'name',
            'description',
            'unit',
            'material_type',
            'cost_price',
            'selling_price',
            'image',
            'image_url',
            'available_quantity',
            'stock_status',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'shop', 'created_at', 'updated_at')

    def get_stock_status(self, obj):
        inv = getattr(obj, 'inventory', None)
        return inv.stock_status if inv else 'out_of_stock'

    def get_image_url(self, obj):
        if obj.image:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.image.url) if request else obj.image.url
        return ''

    def validate_category(self, value):
        return self.validate_same_shop_object(value, 'category')

    def validate_default_supplier(self, value):
        if value is not None:
            return self.validate_same_shop_object(value, 'supplier')
        return value

    def validate_sku(self, value):
        shop = self.get_request_shop()
        sku = value.strip()
        qs = Product.objects.for_shop(shop).filter(sku=sku)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A product with this SKU already exists in your shop.')
        return sku


class InventorySerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_sku = serializers.CharField(source='product.sku', read_only=True)
    product_type = serializers.CharField(source='product.product_type', read_only=True)
    unit = serializers.CharField(source='product.unit', read_only=True)
    is_low_stock = serializers.BooleanField(read_only=True)
    is_out_of_stock = serializers.BooleanField(read_only=True)
    stock_status = serializers.CharField(read_only=True)
    valuation = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = Inventory
        fields = (
            'id',
            'shop',
            'product',
            'product_name',
            'product_sku',
            'product_type',
            'unit',
            'quantity_on_hand',
            'reserved_quantity',
            'reorder_level',
            'is_low_stock',
            'is_out_of_stock',
            'stock_status',
            'valuation',
            'storage_location',
            'last_restocked_at',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'shop', 'created_at', 'updated_at')

    def validate_product(self, value):
        self.validate_same_shop_object(value, 'product')
        qs = Inventory.objects.filter(product=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('Inventory record already exists for this product.')
        return value


class StockMovementSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_sku = serializers.CharField(source='product.sku', read_only=True)
    vendor_name = serializers.CharField(source='vendor.name', read_only=True, default='')
    customer_name = serializers.CharField(source='customer.name', read_only=True, default='')
    created_by_name = serializers.CharField(source='created_by.full_name', read_only=True, default='')

    class Meta:
        model = StockMovement
        fields = (
            'id',
            'shop',
            'movement_code',
            'product',
            'product_name',
            'product_sku',
            'direction',
            'movement_type',
            'quantity_added',
            'quantity_removed',
            'unit',
            'unit_cost',
            'total_value',
            'previous_balance',
            'updated_balance',
            'transaction_date',
            'reference_number',
            'supplier_invoice_number',
            'vendor',
            'vendor_name',
            'customer',
            'customer_name',
            'invoice',
            'production',
            'reason',
            'notes',
            'created_by_name',
            'created_at',
        )
        read_only_fields = fields


class ProductionConsumptionSerializer(serializers.ModelSerializer):
    raw_material_name = serializers.CharField(source='raw_material.name', read_only=True)
    raw_material_sku = serializers.CharField(source='raw_material.sku', read_only=True)

    class Meta:
        model = ProductionConsumption
        fields = (
            'id',
            'raw_material',
            'raw_material_name',
            'raw_material_sku',
            'quantity_consumed',
            'wastage_quantity',
            'unit',
            'unit_cost',
            'line_cost',
        )


class ProductionRecordSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    finished_product_name = serializers.CharField(source='finished_product.name', read_only=True)
    consumptions = ProductionConsumptionSerializer(many=True, read_only=True)

    class Meta:
        model = ProductionRecord
        fields = (
            'id',
            'shop',
            'production_number',
            'finished_product',
            'finished_product_name',
            'quantity_produced',
            'production_date',
            'additional_cost',
            'material_cost',
            'total_cost',
            'status',
            'notes',
            'consumptions',
            'created_at',
        )
        read_only_fields = fields
