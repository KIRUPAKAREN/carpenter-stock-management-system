from apps.core.mixins import ShopScopedModelViewSet
from apps.core.permissions import IsShopManagerOrOwner, SameShopObjectPermission
from apps.employees.models import Employee
from apps.employees.serializers import EmployeeSerializer


class EmployeeViewSet(ShopScopedModelViewSet):
    """Manage employees strictly within the authenticated user's shop."""

    queryset = Employee.objects.select_related('shop', 'user').all()
    serializer_class = EmployeeSerializer
    permission_classes = [IsShopManagerOrOwner, SameShopObjectPermission]
