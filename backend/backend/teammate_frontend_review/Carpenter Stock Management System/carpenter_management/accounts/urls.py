from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.index, name='index'),
    path('owner/register/', views.owner_register, name='owner_register'),
    path('owner/login/', views.owner_login, name='owner_login'),
    path('owner/dashboard/', views.owner_dashboard, name='owner_dashboard'),
    path('customer/register/', views.customer_register, name='customer_register'),
    path('customer/login/', views.customer_login, name='customer_login'),
    path('customer/dashboard/', views.customer_dashboard, name='customer_dashboard'),
    path('profile/', views.profile, name='profile'),
    path('logout/', views.logout_view, name='logout'),
]
