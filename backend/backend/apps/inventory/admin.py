from django.contrib import admin

from apps.inventory.models import Inventory, Product, ProductCategory


@admin.register(ProductCategory)
class ProductCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'shop', 'is_active', 'created_at')
    list_filter = ('shop', 'is_active')
    search_fields = ('name',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        'sku',
        'name',
        'shop',
        'category',
        'unit',
        'cost_price',
        'selling_price',
        'is_active',
    )
    list_filter = ('shop', 'category', 'unit', 'is_active')
    search_fields = ('sku', 'name', 'material_type')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Inventory)
class InventoryAdmin(admin.ModelAdmin):
    list_display = (
        'product',
        'shop',
        'quantity_on_hand',
        'reorder_level',
        'storage_location',
        'last_restocked_at',
    )
    list_filter = ('shop',)
    search_fields = ('product__name', 'product__sku', 'storage_location')
    readonly_fields = ('created_at', 'updated_at')
