from rest_framework import serializers, viewsets

from apps.core.permissions import IsShopManagerOrReadOnly, SameShopObjectPermission


class ShopScopedSerializerMixin:
    """Helpers for serializers whose models belong to a single Shop."""

    def get_request_shop(self):
        request = self.context.get('request')
        if request is None or not getattr(request, 'user', None) or not request.user.is_authenticated:
            return None
        return request.user.shop

    def validate_same_shop_object(self, obj, field_label):
        shop = self.get_request_shop()
        if obj is not None and (shop is None or getattr(obj, 'shop_id', None) != shop.id):
            raise serializers.ValidationError(
                f'Selected {field_label} does not belong to your shop.'
            )
        return obj


class ShopScopedModelViewSet(viewsets.ModelViewSet):
    """Base ModelViewSet enforcing strict server-side shop isolation.

    - Filters every queryset by request.user.shop (never trusting query params).
    - Forces shop=request.user.shop on create and update (never trusting payload).
    - Enforces object-level SameShopObjectPermission.
    """

    permission_classes = [IsShopManagerOrReadOnly, SameShopObjectPermission]

    def get_queryset(self):
        base_qs = super().get_queryset()
        user = self.request.user
        if not user.is_authenticated or not user.shop_id:
            return base_qs.none()
        return base_qs.for_shop(user.shop_id)

    def perform_create(self, serializer):
        serializer.save(shop=self.request.user.shop)

    def perform_update(self, serializer):
        serializer.save(shop=self.request.user.shop)
