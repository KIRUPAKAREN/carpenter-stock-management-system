from django.urls import path

from apps.commerce import frontend_views

sales_urlpatterns = (
    [
        path('', frontend_views.quotations_index, name='index'),
        path('<int:pk>/convert/', frontend_views.convert_quotation_view, name='convert'),
    ],
    'sales',
)

invoices_urlpatterns = (
    [
        path('', frontend_views.invoices_index, name='index'),
        path('<int:pk>/pdf/', frontend_views.invoice_pdf_view, name='pdf'),
    ],
    'invoices',
)
