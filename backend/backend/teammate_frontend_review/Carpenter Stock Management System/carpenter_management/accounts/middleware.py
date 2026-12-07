from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse

from .decorators import get_user_role
from .models import UserProfile


class RoleAccessMiddleware:
    """Protect workshop module routes without altering unrelated apps."""

    OWNER_ONLY_PREFIXES = (
        '/shop/',
        '/employees/',
        '/customers/',
        '/products/',
        '/sales/',
        '/invoices/',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if any(path.startswith(prefix) for prefix in self.OWNER_ONLY_PREFIXES):
            if not request.user.is_authenticated:
                login_url = reverse('accounts:index')
                return redirect(f'{login_url}?next={path}')

            role = get_user_role(request.user)
            if role != UserProfile.ROLE_OWNER and not request.user.is_superuser:
                messages.error(
                    request,
                    'Only shop owners can access workshop management modules.',
                )
                return render(request, 'accounts/403.html', status=403)

        return self.get_response(request)
