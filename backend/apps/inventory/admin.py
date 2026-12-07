from django.contrib import admin

from apps.inventory.models import (
    Inventory,
    Product,
    ProductCategory,
    ProductionConsumption,
    ProductionRecord,
    StockMovement,
)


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
        'product_type',
        'category',
        'unit',
        'cost_price',
        'selling_price',
        'is_active',
    )
    list_filter = ('shop', 'product_type', 'category', 'unit', 'is_active')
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


class ProductionConsumptionInline(admin.TabularInline):
    model = ProductionConsumption
    extra = 0


@admin.register(ProductionRecord)
class ProductionRecordAdmin(admin.ModelAdmin):
    list_display = (
        'production_number',
        'shop',
        'finished_product',
        'quantity_produced',
        'total_cost',
        'production_date',
    )
    list_filter = ('shop', 'production_date')
    search_fields = ('production_number', 'finished_product__name')
    inlines = [ProductionConsumptionInline]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        'movement_code',
        'shop',
        'product',
        'direction',
        'movement_type',
        'quantity_added',
        'quantity_removed',
        'previous_balance',
        'updated_balance',
        'transaction_date',
    )
    list_filter = ('shop', 'direction', 'movement_type', 'transaction_date')
    search_fields = ('movement_code', 'product__name', 'product__sku', 'reference_number')
    readonly_fields = ('created_at', 'updated_at')
