from django.urls import path

from apps.commerce.frontend_views import convert_quotation_view
from apps.core.forms_views import (
    dashboard,
    favicon,
    manifest,
    offline_page,
    service_worker,
)

urlpatterns = [
    path('', dashboard, name='dashboard'),
    path('favicon.ico', favicon, name='favicon'),
    path('manifest.webmanifest', manifest, name='manifest'),
    path('sw.js', service_worker, name='service_worker'),
    path('offline/', offline_page, name='offline'),
    path('quotations/<int:pk>/convert/', convert_quotation_view, name='frontend-convert-quotation'),
]
