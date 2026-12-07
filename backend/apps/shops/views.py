from rest_framework import generics
from rest_framework.exceptions import NotFound

from apps.core.permissions import IsActiveShopUser, IsShopOwner
from apps.shops.serializers import ShopSerializer


class CurrentShopDetailView(generics.RetrieveUpdateAPIView):
    """Allows active shop users to view their own shop, and owners to update it."""

    serializer_class = ShopSerializer

    def get_permissions(self):
        if self.request.method in ('PUT', 'PATCH'):
            return [IsShopOwner()]
        return [IsActiveShopUser()]

    def get_object(self):
        shop = self.request.user.shop
        if shop is None:
            raise NotFound('No shop is assigned to this account.')
        return shop
