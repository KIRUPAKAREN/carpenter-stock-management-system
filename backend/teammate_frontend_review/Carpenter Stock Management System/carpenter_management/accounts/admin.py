from django.contrib import admin

from .models import CustomerProfile, OwnerProfile, UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'user', 'role', 'phone_number', 'created_at')
    list_filter = ('role',)
    search_fields = ('full_name', 'user__email', 'phone_number')


@admin.register(OwnerProfile)
class OwnerProfileAdmin(admin.ModelAdmin):
    list_display = ('shop_name', 'user', 'gst_number', 'shop_address', 'created_at')
    search_fields = ('shop_name', 'gst_number', 'shop_address', 'user__email')


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'created_at')
    search_fields = ('user__email', 'user__first_name')
