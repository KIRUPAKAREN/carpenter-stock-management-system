from rest_framework import serializers

from apps.core.mixins import ShopScopedSerializerMixin
from apps.customers.models import Customer


class CustomerSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = (
            'id',
            'shop',
            'user',
            'name',
            'phone',
            'email',
            'address',
            'gst_number',
            'notes',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'shop', 'created_at', 'updated_at')

    def validate_user(self, value):
        if value is not None:
            self.validate_same_shop_object(value, 'user account')
        return value

    def validate_phone(self, value):
        shop = self.get_request_shop()
        phone = value.strip()
        qs = Customer.objects.for_shop(shop).filter(phone=phone)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A customer with this phone already exists in your shop.')
        return phone
