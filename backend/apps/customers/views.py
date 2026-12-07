from apps.core.mixins import ShopScopedModelViewSet
from apps.customers.models import Customer
from apps.customers.serializers import CustomerSerializer


class CustomerViewSet(ShopScopedModelViewSet):
    """Manage customers strictly within the authenticated user's shop."""

    queryset = Customer.objects.select_related('shop').all()
    serializer_class = CustomerSerializer
