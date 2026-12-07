from django.contrib import admin

from apps.customers.models import Customer


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('name', 'phone', 'shop', 'email', 'is_active', 'created_at')
    list_filter = ('shop', 'is_active')
    search_fields = ('name', 'phone', 'email', 'gst_number')
    readonly_fields = ('created_at', 'updated_at')
