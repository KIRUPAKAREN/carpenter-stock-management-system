from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.commerce.frontend_urls import invoices_urlpatterns, sales_urlpatterns
from apps.core.views import HealthCheckView

urlpatterns = [
    path('', include('apps.core.urls')),
    path('', include('apps.accounts.urls')),
    path('', include('apps.customers.urls')),
    path('', include('apps.employees.urls')),
    path('', include('apps.inventory.urls')),
    path('shop/', include('apps.shops.frontend_urls')),
    path('sales/', include(sales_urlpatterns)),
    path('invoices/', include(invoices_urlpatterns)),
    path('admin/', admin.site.urls),
    path('api-auth/', include('rest_framework.urls')),
    path('api/v1/health/', HealthCheckView.as_view(), name='api-health-check'),
    path('api/v1/shops/', include('apps.shops.urls')),
    path('api/v1/commerce/', include('apps.commerce.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
