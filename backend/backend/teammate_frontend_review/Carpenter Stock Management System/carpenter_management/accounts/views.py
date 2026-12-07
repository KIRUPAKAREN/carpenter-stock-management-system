from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .decorators import (
    anonymous_redirect,
    customer_required,
    get_dashboard_url_name,
    owner_required,
)
from .forms import CustomerRegistrationForm, OwnerRegistrationForm, RoleLoginForm
from .models import UserProfile


def index(request):
    """Account portal: redirect signed-in users or offer Owner/Customer auth options."""
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_name(request.user))
    return render(request, 'accounts/index.html')


def _get_safe_redirect_url(request, user):
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return None


@anonymous_redirect
def owner_register(request):
    """Register a new shop owner account and sign them in."""
    if request.method == 'POST':
        form = OwnerRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user, backend='accounts.backends.EmailOrUsernameBackend')
            messages.success(
                request,
                f'Welcome, {user.profile.full_name}! Your shop account is ready.',
            )
            return redirect('accounts:owner_dashboard')
        messages.error(request, 'Please correct the errors highlighted below.')
    else:
        form = OwnerRegistrationForm()

    return render(request, 'accounts/owner_register.html', {'form': form})


@anonymous_redirect
def customer_register(request):
    """Register a new customer account and sign them in."""
    if request.method == 'POST':
        form = CustomerRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user, backend='accounts.backends.EmailOrUsernameBackend')
            messages.success(
                request,
                f'Welcome, {user.profile.full_name}! Your customer account has been created.',
            )
            return redirect('accounts:customer_dashboard')
        messages.error(request, 'Please correct the errors highlighted below.')
    else:
        form = CustomerRegistrationForm()

    return render(request, 'accounts/customer_register.html', {'form': form})


@anonymous_redirect
def owner_login(request):
    """Authenticate a shop owner and redirect to the Owner dashboard."""
    if request.method == 'POST':
        form = RoleLoginForm(
            expected_role=UserProfile.ROLE_OWNER,
            request=request,
            data=request.POST,
        )
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, f'Signed in as {user.profile.full_name}.')
            safe_next = _get_safe_redirect_url(request, user)
            if safe_next and not safe_next.startswith('/accounts/customer/'):
                return redirect(safe_next)
            return redirect('accounts:owner_dashboard')
    else:
        form = RoleLoginForm(expected_role=UserProfile.ROLE_OWNER, request=request)

    return render(
        request,
        'accounts/owner_login.html',
        {'form': form, 'next': request.GET.get('next', '')},
    )


@anonymous_redirect
def customer_login(request):
    """Authenticate a customer and redirect to the Customer dashboard."""
    if request.method == 'POST':
        form = RoleLoginForm(
            expected_role=UserProfile.ROLE_CUSTOMER,
            request=request,
            data=request.POST,
        )
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, f'Signed in as {user.profile.full_name}.')
            safe_next = _get_safe_redirect_url(request, user)
            if safe_next and safe_next.startswith('/accounts/customer/'):
                return redirect(safe_next)
            return redirect('accounts:customer_dashboard')
    else:
        form = RoleLoginForm(expected_role=UserProfile.ROLE_CUSTOMER, request=request)

    return render(
        request,
        'accounts/customer_login.html',
        {'form': form, 'next': request.GET.get('next', '')},
    )


@owner_required
def owner_dashboard(request):
    """Protected Owner Workshop Dashboard."""
    context = {
        'owner_profile': request.user.owner_profile,
        'user_profile': request.user.profile,
    }
    return render(request, 'accounts/owner_dashboard.html', context)


@customer_required
def customer_dashboard(request):
    """Protected Customer Portal Dashboard."""
    context = {
        'customer_profile': request.user.customer_profile,
        'user_profile': request.user.profile,
    }
    return render(request, 'accounts/customer_dashboard.html', context)


@login_required
def profile(request):
    """Protected profile page showing only the logged-in user's details."""
    return render(
        request,
        'accounts/profile.html',
        {
            'user_profile': getattr(request.user, 'profile', None),
            'owner_profile': getattr(request.user, 'owner_profile', None),
            'customer_profile': getattr(request.user, 'customer_profile', None),
        },
    )


@require_POST
def logout_view(request):
    """Sign out the current user via POST and redirect to the auth portal."""
    logout(request)
    messages.info(request, 'You have been signed out safely.')
    return redirect('accounts:index')
