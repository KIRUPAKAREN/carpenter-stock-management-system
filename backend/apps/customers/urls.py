from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.customers import frontend_views
from apps.customers.views import CustomerViewSet

app_name = 'customers'

router = DefaultRouter()
router.register('', CustomerViewSet, basename='customer')

urlpatterns = [
    path('customers/', frontend_views.index, name='index'),
    path('api/v1/customers/', include(router.urls)),
]
