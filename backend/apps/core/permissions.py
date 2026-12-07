from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsActiveShopUser(BasePermission):
    """Allows access only to active users attached to an active shop (or superusers)."""

    message = 'Active shop membership is required to access this resource.'

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.is_superuser:
            return True
        return bool(user.shop_id and user.shop.is_active)


class IsShopOwner(IsActiveShopUser):
    """Allows access only to users with the Shop Owner role."""

    message = 'Only shop owners can perform this action.'

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return request.user.is_shop_owner


class IsShopManagerOrOwner(IsActiveShopUser):
    """Allows access to Shop Owners and Shop Managers."""

    message = 'Shop owner or manager role is required.'

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return request.user.has_shop_management_access


class IsShopManagerOrReadOnly(IsActiveShopUser):
    """Allows read access to all shop staff, and write access to owners/managers."""

    message = 'Only shop owners or managers can create, update, or delete records.'

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.method in SAFE_METHODS:
            return True
        return request.user.has_shop_management_access


class SameShopObjectPermission(IsActiveShopUser):
    """Object-level guard verifying the target record belongs to the user's shop."""

    message = 'You do not have permission to access another shop\'s data.'

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser:
            return True
        obj_shop_id = getattr(obj, 'shop_id', None)
        return obj_shop_id is not None and obj_shop_id == user.shop_id
