from django.urls import path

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
    path('csrf/', CSRFTokenView.as_view(), name='csrf'),
    path('register/', ShopOwnerRegisterView.as_view(), name='register'),
    path('register/customer/', CustomerRegisterView.as_view(), name='customer-register'),
    path('login/', LoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('me/', CurrentUserView.as_view(), name='me'),
    path('users/', ShopUserListCreateView.as_view(), name='shop-user-list-create'),
    path('users/<int:pk>/', ShopUserDetailView.as_view(), name='shop-user-detail'),
]
