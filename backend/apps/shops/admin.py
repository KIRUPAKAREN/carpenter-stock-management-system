from django.contrib import admin

from apps.shops.models import Shop


@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'owner_name', 'phone', 'city', 'is_active', 'created_at')
    list_filter = ('is_active', 'city', 'state')
    search_fields = ('name', 'code', 'owner_name', 'phone', 'gst_number')
    readonly_fields = ('created_at', 'updated_at')
