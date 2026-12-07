from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.inventory import frontend_views
from apps.inventory.views import (
    InventoryOverviewAPIView,
    InventoryViewSet,
    ProductCategoryViewSet,
    ProductSearchAPIView,
    ProductViewSet,
    ProductionViewSet,
    RawMaterialViewSet,
    StockInAPIView,
    StockMovementViewSet,
    StockOutAPIView,
)

app_name = 'inventory'

router = DefaultRouter()
router.register('categories', ProductCategoryViewSet, basename='category')
router.register('products', ProductViewSet, basename='product')
router.register('raw-materials', RawMaterialViewSet, basename='raw-material')
router.register('stock', InventoryViewSet, basename='stock')
router.register('productions', ProductionViewSet, basename='production-api')
router.register('movements', StockMovementViewSet, basename='movement-api')

urlpatterns = [
    # Frontend Storage, Stock In/Out, Raw Materials, Production, and Ledger pages
    path('inventory/', frontend_views.storage_dashboard, name='storage'),
    path('inventory/stock-in/', frontend_views.stock_in_page, name='stock_in'),
    path('inventory/stock-out/', frontend_views.stock_out_page, name='stock_out'),
    path('inventory/raw-materials/', frontend_views.raw_materials_page, name='raw_materials'),
    path('inventory/production/', frontend_views.production_page, name='production'),
    path('inventory/movements/', frontend_views.stock_movements_page, name='movements'),
    # REST API endpoints
    path('api/v1/inventory/overview/', InventoryOverviewAPIView.as_view(), name='overview'),
    path('api/v1/inventory/products/search/', ProductSearchAPIView.as_view(), name='product-search'),
    path('api/v1/inventory/stock-in/', StockInAPIView.as_view(), name='stock-in-api'),
    path('api/v1/inventory/stock-out/', StockOutAPIView.as_view(), name='stock-out-api'),
    path('api/v1/inventory/', include(router.urls)),
]
