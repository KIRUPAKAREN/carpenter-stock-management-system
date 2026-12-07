from django.urls import path

from apps.accounts import frontend_views
from apps.accounts.views import (
    CSRFTokenView,
    CustomerRegisterView,
    CurrentUserView,
    LoginView,
    LogoutView,
    ShopOwnerRegisterView,
    ShopUserDetailView,
    ShopUserListCreateView,
)

app_name = 'accounts'

urlpatterns = [
    # Frontend portal, registration, login, dashboards, and profile
    path('accounts/', frontend_views.index, name='index'),
    path('accounts/owner/register/', frontend_views.owner_register, name='owner_register'),
    path('accounts/owner/login/', frontend_views.owner_login, name='owner_login'),
    path('accounts/owner/dashboard/', frontend_views.owner_dashboard, name='owner_dashboard'),
    path('accounts/customer/register/', frontend_views.customer_register, name='customer_register'),
    path('accounts/customer/login/', frontend_views.customer_login, name='customer_login'),
    path('accounts/customer/dashboard/', frontend_views.customer_dashboard, name='customer_dashboard'),
    path('accounts/profile/', frontend_views.profile, name='profile'),
    path('accounts/logout/', frontend_views.logout_view, name='logout'),
    # REST API authentication endpoints
    path('api/v1/auth/csrf/', CSRFTokenView.as_view(), name='csrf'),
    path('api/v1/auth/register/', ShopOwnerRegisterView.as_view(), name='register'),
    path('api/v1/auth/register/customer/', CustomerRegisterView.as_view(), name='customer-register'),
    path('api/v1/auth/login/', LoginView.as_view(), name='login'),
    path('api/v1/auth/logout/', LogoutView.as_view(), name='logout-api'),
    path('api/v1/auth/me/', CurrentUserView.as_view(), name='me'),
    path('api/v1/auth/users/', ShopUserListCreateView.as_view(), name='shop-user-list-create'),
    path('api/v1/auth/users/<int:pk>/', ShopUserDetailView.as_view(), name='shop-user-detail'),
]
