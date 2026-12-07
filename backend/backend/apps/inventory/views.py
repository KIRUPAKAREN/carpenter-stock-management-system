from django.db.models import F

from apps.core.mixins import ShopScopedModelViewSet
from apps.inventory.models import Inventory, Product, ProductCategory
from apps.inventory.serializers import (
    InventorySerializer,
    ProductCategorySerializer,
    ProductSerializer,
)


class ProductCategoryViewSet(ShopScopedModelViewSet):
    """Manage product categories strictly within the authenticated user's shop."""

    queryset = ProductCategory.objects.select_related('shop').all()
    serializer_class = ProductCategorySerializer


class ProductViewSet(ShopScopedModelViewSet):
    """Manage products strictly within the authenticated user's shop."""

    queryset = Product.objects.select_related('shop', 'category').all()
    serializer_class = ProductSerializer


class InventoryViewSet(ShopScopedModelViewSet):
    """Manage inventory stock levels strictly within the authenticated user's shop."""

    queryset = Inventory.objects.select_related('shop', 'product', 'product__category').all()
    serializer_class = InventorySerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.query_params.get('low_stock') == 'true':
            queryset = queryset.filter(quantity_on_hand__lte=F('reorder_level'))
        return queryset
