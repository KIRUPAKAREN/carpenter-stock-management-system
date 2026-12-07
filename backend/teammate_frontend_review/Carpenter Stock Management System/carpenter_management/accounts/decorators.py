from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .models import UserProfile


def get_user_role(user):
    """Safely return the user's role string or None if no profile exists."""
    if not user or not user.is_authenticated:
        return None
    profile = getattr(user, 'profile', None)
    if profile is None:
        return None
    return profile.role


def get_dashboard_url_name(user):
    """Return the target dashboard URL name for the authenticated user."""
    role = get_user_role(user)
    if role == UserProfile.ROLE_OWNER:
        return 'accounts:owner_dashboard'
    if role == UserProfile.ROLE_CUSTOMER:
        return 'accounts:customer_dashboard'
    if user.is_staff or user.is_superuser:
        return 'admin:index'
    return 'accounts:profile'


def role_required(*allowed_roles):
    """Restrict a view to authenticated users having one of allowed_roles."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            role = get_user_role(request.user)
            if role in allowed_roles:
                return view_func(request, *args, **kwargs)

            messages.error(
                request,
                'You do not have permission to view that page.',
            )
            return render(
                request,
                'accounts/403.html',
                {'required_roles': allowed_roles},
                status=403,
            )

        return _wrapped

    return decorator


owner_required = role_required(UserProfile.ROLE_OWNER)
customer_required = role_required(UserProfile.ROLE_CUSTOMER)


def anonymous_redirect(view_func):
    """Redirect already-authenticated users to their own role dashboard."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(get_dashboard_url_name(request.user))
        return view_func(request, *args, **kwargs)

    return _wrapped
