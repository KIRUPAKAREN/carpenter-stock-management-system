from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import F, Q
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.decorators import (
    anonymous_redirect,
    customer_required,
    get_dashboard_url_name,
    owner_required,
)
from apps.accounts.forms import (
    CustomerRegistrationForm,
    OwnerRegistrationForm,
    RoleLoginForm,
)
from apps.commerce.models import Invoice, NotificationLog, Quotation, ReturnRequest
from apps.customers.models import Customer
from apps.employees.models import Employee
from apps.inventory.models import Inventory, ProductionRecord, StockMovement
from apps.inventory.services import get_inventory_overview

User = get_user_model()


def index(request):
    """Account portal: redirect signed-in owners/customers or show the UI portal."""
    if request.user.is_authenticated and request.user.role in (
        User.Role.SHOP_OWNER,
        User.Role.CUSTOMER,
    ):
        return redirect(get_dashboard_url_name(request.user))
    return render(request, 'accounts/index.html')


def _get_safe_redirect_url(request):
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
            login(request, user, backend='apps.accounts.backends.EmailInsensitiveBackend')
            messages.success(
                request,
                f'Welcome, {user.full_name}! Your shop account is ready.',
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
            login(request, user, backend='apps.accounts.backends.EmailInsensitiveBackend')
            messages.success(
                request,
                f'Welcome, {user.full_name}! Your customer account has been created.',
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
            expected_role=User.Role.SHOP_OWNER,
            request=request,
            data=request.POST,
        )
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, f'Signed in as {user.full_name}.')
            safe_next = _get_safe_redirect_url(request)
            if safe_next and not safe_next.startswith('/accounts/customer/'):
                return redirect(safe_next)
            return redirect('accounts:owner_dashboard')
    else:
        form = RoleLoginForm(expected_role=User.Role.SHOP_OWNER, request=request)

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
            expected_role=User.Role.CUSTOMER,
            request=request,
            data=request.POST,
        )
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, f'Signed in as {user.full_name}.')
            safe_next = _get_safe_redirect_url(request)
            if safe_next and safe_next.startswith('/accounts/customer/'):
                return redirect(safe_next)
            return redirect('accounts:customer_dashboard')
    else:
        form = RoleLoginForm(expected_role=User.Role.CUSTOMER, request=request)

    return render(
        request,
        'accounts/customer_login.html',
        {'form': form, 'next': request.GET.get('next', '')},
    )


@owner_required
def owner_dashboard(request):
    """Protected Owner Workshop Dashboard with live shop metrics and recent documents."""
    shop = request.user.shop
    recent_quotations = (
        Quotation.objects.for_shop(shop)
        .select_related('customer')
        .order_by('-quotation_date', '-id')[:5]
    )
    recent_invoices = (
        Invoice.objects.for_shop(shop)
        .select_related('customer', 'sale', 'sale__customer')
        .order_by('-issued_at', '-id')[:5]
    )
    inventory_overview = get_inventory_overview(shop)
    low_stock_alerts = (
        Inventory.objects.for_shop(shop)
        .filter(product__is_active=True, quantity_on_hand__gt=0, quantity_on_hand__lte=F('reorder_level'))
        .select_related('product')
        .order_by('quantity_on_hand')[:5]
    )
    out_of_stock_alerts = (
        Inventory.objects.for_shop(shop)
        .filter(product__is_active=True, quantity_on_hand__lte=0)
        .select_related('product')[:5]
    )
    recent_stock_in = (
        StockMovement.objects.for_shop(shop)
        .filter(direction=StockMovement.Direction.IN)
        .select_related('product', 'vendor')[:5]
    )
    recent_stock_out = (
        StockMovement.objects.for_shop(shop)
        .filter(direction=StockMovement.Direction.OUT)
        .select_related('product', 'customer', 'invoice')[:5]
    )
    recent_productions = (
        ProductionRecord.objects.for_shop(shop)
        .select_related('finished_product')[:5]
    )
    recent_sale_deductions = (
        StockMovement.objects.for_shop(shop)
        .filter(movement_type=StockMovement.MovementType.SALE_OUT)
        .select_related('product', 'invoice', 'customer')[:5]
    )
    context = {
        'owner_profile': shop,
        'user_profile': request.user,
        'total_customers': Customer.objects.for_shop(shop).filter(is_active=True).count(),
        'total_employees': Employee.objects.for_shop(shop).filter(is_active=True).count(),
        'total_quotations': Quotation.objects.for_shop(shop).count(),
        'total_invoices': Invoice.objects.for_shop(shop).count(),
        'recent_quotations': recent_quotations,
        'recent_invoices': recent_invoices,
        'inventory_overview': inventory_overview,
        'low_stock_alerts': low_stock_alerts,
        'out_of_stock_alerts': out_of_stock_alerts,
        'recent_stock_in': recent_stock_in,
        'recent_stock_out': recent_stock_out,
        'recent_productions': recent_productions,
        'recent_sale_deductions': recent_sale_deductions,
    }
    return render(request, 'accounts/owner_dashboard.html', context)


@customer_required
def customer_dashboard(request):
    """Protected Customer Portal Dashboard strictly isolated to the logged-in customer."""
    shop = request.user.shop
    customer = Customer.objects.for_shop(shop).filter(user=request.user).first()

    if request.method == 'POST':
        if customer is None:
            messages.error(request, 'No customer profile is linked to your account.')
            return redirect('accounts:customer_dashboard')
        reason = request.POST.get('reason', '').strip()
        invoice_id = request.POST.get('invoice_id')
        if not reason:
            messages.error(request, 'Please describe the reason for your return request.')
            return redirect('accounts:customer_dashboard')

        sale = None
        if invoice_id:
            linked_invoice = (
                Invoice.objects.for_shop(shop)
                .filter(pk=invoice_id)
                .filter(Q(customer=customer) | Q(sale__customer=customer))
                .select_related('sale')
                .first()
            )
            if linked_invoice and linked_invoice.sale_id:
                sale = linked_invoice.sale
        ReturnRequest.objects.create(
            shop=shop,
            customer=customer,
            sale=sale,
            reason=reason,
        )
        messages.success(request, 'Return request submitted to the workshop.')
        return redirect('accounts:customer_dashboard')

    if customer is not None:
        quotations = (
            Quotation.objects.for_shop(shop)
            .filter(customer=customer)
            .prefetch_related('items')
            .order_by('-quotation_date', '-id')
        )
        invoices = (
            Invoice.objects.for_shop(shop)
            .filter(Q(customer=customer) | Q(sale__customer=customer))
            .select_related('sale', 'quotation')
            .prefetch_related('items')
            .order_by('-issued_at', '-id')
        )
        return_requests = ReturnRequest.objects.for_shop(shop).filter(customer=customer)
        notifications = (
            NotificationLog.objects.for_shop(shop)
            .filter(customer=customer)
            .select_related('invoice')[:10]
        )
    else:
        quotations = Quotation.objects.none()
        invoices = Invoice.objects.none()
        return_requests = ReturnRequest.objects.none()
        notifications = NotificationLog.objects.none()

    context = {
        'customer_profile': customer,
        'user_profile': request.user,
        'quotations': quotations,
        'invoices': invoices,
        'return_requests': return_requests,
        'notifications': notifications,
    }
    return render(request, 'accounts/customer_dashboard.html', context)


@login_required
def profile(request):
    """Protected profile page showing only the logged-in user's details."""
    customer = (
        Customer.objects.for_shop(request.user.shop).filter(user=request.user).first()
        if request.user.is_customer and request.user.shop_id
        else None
    )
    return render(
        request,
        'accounts/profile.html',
        {
            'user_profile': request.user,
            'owner_profile': request.user.owner_profile,
            'customer_profile': customer,
        },
    )


@require_POST
def logout_view(request):
    """Sign out the current user via POST and redirect to the auth portal."""
    logout(request)
    messages.info(request, 'You have been signed out safely.')
    return redirect('accounts:index')
