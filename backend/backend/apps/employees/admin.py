from django.contrib import admin

from apps.employees.models import Employee


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = (
        'employee_code',
        'full_name',
        'shop',
        'designation',
        'phone',
        'is_active',
    )
    list_filter = ('shop', 'designation', 'is_active')
    search_fields = ('employee_code', 'full_name', 'phone', 'email')
    readonly_fields = ('created_at', 'updated_at')
