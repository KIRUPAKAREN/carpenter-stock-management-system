from rest_framework import serializers

from apps.core.mixins import ShopScopedSerializerMixin
from apps.inventory.models import Inventory, Product, ProductCategory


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

    class Meta:
        model = Product
        fields = (
            'id',
            'shop',
            'category',
            'category_name',
            'sku',
            'name',
            'description',
            'unit',
            'material_type',
            'cost_price',
            'selling_price',
            'image',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'shop', 'created_at', 'updated_at')

    def validate_category(self, value):
        return self.validate_same_shop_object(value, 'category')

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
    unit = serializers.CharField(source='product.unit', read_only=True)
    is_low_stock = serializers.BooleanField(read_only=True)

    class Meta:
        model = Inventory
        fields = (
            'id',
            'shop',
            'product',
            'product_name',
            'product_sku',
            'unit',
            'quantity_on_hand',
            'reorder_level',
            'is_low_stock',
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
