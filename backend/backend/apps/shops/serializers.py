from rest_framework import serializers

from apps.shops.models import Shop


class ShopSerializer(serializers.ModelSerializer):
    """Serializer for viewing and updating the authenticated user's own shop."""

    class Meta:
        model = Shop
        fields = (
            'id',
            'name',
            'code',
            'owner_name',
            'phone',
            'email',
            'address',
            'city',
            'state',
            'postal_code',
            'gst_number',
            'gst_percentage',
            'default_discount_percentage',
            'logo',
            'is_active',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'code', 'is_active', 'created_at', 'updated_at')

    def validate_gst_number(self, value):
        cleaned = value.strip()
        if cleaned:
            qs = Shop.objects.filter(gst_number=cleaned)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError('A shop with this GST number already exists.')
        return cleaned
