from rest_framework import serializers

from apps.core.mixins import ShopScopedSerializerMixin
from apps.employees.models import Employee


class EmployeeSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = Employee
        fields = (
            'id',
            'shop',
            'user',
            'employee_code',
            'full_name',
            'phone',
            'email',
            'designation',
            'daily_wage',
            'monthly_salary',
            'joining_date',
            'address',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'shop', 'created_at', 'updated_at')

    def validate_user(self, value):
        if value is not None:
            self.validate_same_shop_object(value, 'user account')
            qs = Employee.objects.filter(user=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError('This user account is already linked to an employee.')
        return value

    def validate_employee_code(self, value):
        shop = self.get_request_shop()
        code = value.strip()
        qs = Employee.objects.for_shop(shop).filter(employee_code=code)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('An employee with this code already exists in your shop.')
        return code

    def validate_phone(self, value):
        shop = self.get_request_shop()
        phone = value.strip()
        qs = Employee.objects.for_shop(shop).filter(phone=phone)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('An employee with this phone already exists in your shop.')
        return phone
