from django.urls import path

from apps.core.forms_views import (
    customer_portal,
    customer_register_page,
    favicon,
    manifest,
    dashboard,
    login_page,
    logout_page,
    offline_page,
    register_page,
    root_redirect,
    service_worker,
)
from apps.core.frontend_views import (
    convert_quotation,
    customers_page,
    employees_page,
    invoices_page,
    owner_dashboard,
    quotations_page,
)

urlpatterns = [
    path('', root_redirect, name='root'),
    path('favicon.ico', favicon, name='favicon'),
    path('manifest.webmanifest', manifest, name='manifest'),
    path('sw.js', service_worker, name='service-worker'),
    path('offline/', offline_page, name='offline'),
    path('login/', login_page, name='login'),
    path('register/', register_page, name='register'),
    path('customer/register/', customer_register_page, name='customer-register-page'),
    path('logout/', logout_page, name='logout'),
    path('dashboard/', dashboard, name='dashboard'),
    path('portal/', customer_portal, name='customer-portal'),
    path('customers/', customers_page, name='frontend-customers'),
    path('employees/', employees_page, name='frontend-employees'),
    path('sales/', quotations_page, name='frontend-quotations'),
    path('invoices/', invoices_page, name='frontend-invoices'),
    path('quotations/<int:pk>/convert/', convert_quotation, name='frontend-convert-quotation'),
    path('owner/dashboard/', owner_dashboard, name='frontend-owner-dashboard'),
]
