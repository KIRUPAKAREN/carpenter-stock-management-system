from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.commerce.views import (
    CustomerPortalView,
    InvoiceViewSet,
    NotificationLogViewSet,
    PurchaseViewSet,
    QuotationViewSet,
    ReturnRequestViewSet,
    SaleViewSet,
    VendorViewSet,
)

app_name = 'commerce'
router = DefaultRouter()
router.register('vendors', VendorViewSet, basename='vendor')
router.register('purchases', PurchaseViewSet, basename='purchase')
router.register('quotations', QuotationViewSet, basename='quotation')
router.register('sales', SaleViewSet, basename='sale')
router.register('invoices', InvoiceViewSet, basename='invoice')
router.register('returns', ReturnRequestViewSet, basename='return')
router.register('notifications', NotificationLogViewSet, basename='notification')

urlpatterns = [
    path('portal/', CustomerPortalView.as_view(), name='customer-portal-api'),
    path('', include(router.urls)),
]
