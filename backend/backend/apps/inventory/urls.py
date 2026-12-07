from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.inventory.views import (
    InventoryViewSet,
    ProductCategoryViewSet,
    ProductViewSet,
)

app_name = 'inventory'

router = DefaultRouter()
router.register('categories', ProductCategoryViewSet, basename='category')
router.register('products', ProductViewSet, basename='product')
router.register('stock', InventoryViewSet, basename='stock')

urlpatterns = [
    path('', include(router.urls)),
]
