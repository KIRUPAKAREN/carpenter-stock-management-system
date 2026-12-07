from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.employees import frontend_views
from apps.employees.views import EmployeeViewSet

app_name = 'employees'

router = DefaultRouter()
router.register('', EmployeeViewSet, basename='employee')

urlpatterns = [
    path('employees/', frontend_views.index, name='index'),
    path('api/v1/employees/', include(router.urls)),
]
