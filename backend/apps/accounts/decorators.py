from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

User = get_user_model()


def get_user_role(user):
    """Return the authenticated user's role or None."""
    if not user or not user.is_authenticated:
        return None
    return getattr(user, 'role', None)


def get_dashboard_url_name(user):
    """Return the target dashboard URL name for an authenticated user."""
    role = get_user_role(user)
    if role == User.Role.SHOP_OWNER:
        return 'accounts:owner_dashboard'
    if role == User.Role.CUSTOMER:
        return 'accounts:customer_dashboard'
    return 'accounts:index'


def role_required(*allowed_roles):
    """Restrict a view to authenticated users having one of allowed_roles."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            role = get_user_role(request.user)
            if role in allowed_roles:
                if not request.user.is_superuser and (
                    not request.user.shop_id or not request.user.shop.is_active
                ):
                    messages.error(request, 'Your assigned shop is currently inactive.')
                    return render(request, 'accounts/403.html', status=403)
                return view_func(request, *args, **kwargs)

            messages.error(request, 'You do not have permission to view that page.')
            return render(
                request,
                'accounts/403.html',
                {'required_roles': allowed_roles},
                status=403,
            )

        return _wrapped

    return decorator


owner_required = role_required(User.Role.SHOP_OWNER)
customer_required = role_required(User.Role.CUSTOMER)


def anonymous_redirect(view_func):
    """Redirect already-authenticated shop owners or customers to their own dashboard."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if request.user.is_authenticated and get_user_role(request.user) in (
            User.Role.SHOP_OWNER,
            User.Role.CUSTOMER,
        ):
            return redirect(get_dashboard_url_name(request.user))
        return view_func(request, *args, **kwargs)

    return _wrapped
