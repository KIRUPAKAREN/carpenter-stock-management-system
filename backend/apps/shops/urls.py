from django.urls import path

from apps.shops.views import CurrentShopDetailView

app_name = 'shops'

urlpatterns = [
    path('my-shop/', CurrentShopDetailView.as_view(), name='my-shop'),
]
