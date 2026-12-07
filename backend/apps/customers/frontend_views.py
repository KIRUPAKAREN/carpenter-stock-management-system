import re

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.decorators import owner_required
from apps.core.validators import phone_validator
from apps.customers.models import Customer


@owner_required
def index(request):
    """List, search, create, update, and delete shop-scoped customers."""
    shop = request.user.shop

    if request.method == 'POST':
        action = request.POST.get('action', 'save').strip()
        record_id = request.POST.get('id', '').strip()

        if action == 'delete' and record_id:
            customer = get_object_or_404(Customer.objects.for_shop(shop), pk=record_id)
            try:
                customer.delete()
                messages.success(request, f'Customer "{customer.name}" deleted.')
            except ProtectedError:
                customer.is_active = False
                customer.save(update_fields=['is_active', 'updated_at'])
                messages.warning(
                    request,
                    f'Customer "{customer.name}" has linked quotations/invoices and was marked inactive instead of deleted.',
                )
            return redirect('customers:index')

        name = request.POST.get('name', '').strip()
        raw_phone = request.POST.get('phone_number', '').strip()
        phone = re.sub(r'[\s\-()]', '', raw_phone)
        email = request.POST.get('email', '').strip()
        address = request.POST.get('address', '').strip()
        notes = request.POST.get('notes', '').strip()

        if not name or not phone:
            messages.error(request, 'Customer name and phone number are required.')
            return redirect('customers:index')

        try:
            phone_validator(phone)
            if email:
                validate_email(email)

            if record_id:
                customer = get_object_or_404(Customer.objects.for_shop(shop), pk=record_id)
                customer.name = name
                customer.phone = phone
                customer.email = email
                customer.address = address
                customer.notes = notes
                customer.is_active = True
                customer.save()
                messages.success(request, f'Customer "{customer.name}" updated.')
            else:
                customer = Customer.objects.create(
                    shop=shop,
                    name=name,
                    phone=phone,
                    email=email,
                    address=address,
                    notes=notes,
                )
                messages.success(request, f'Customer "{customer.name}" added.')
        except ValidationError as exc:
            error_msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            messages.error(request, error_msg)
        except IntegrityError:
            messages.error(request, 'A customer with this phone number already exists in your shop.')

        return redirect('customers:index')

    search = request.GET.get('search', '').strip()
    customers = Customer.objects.for_shop(shop).filter(is_active=True)
    if search:
        customers = customers.filter(Q(name__icontains=search) | Q(phone__icontains=search))

    return render(
        request,
        'customers/index.html',
        {'customers': customers, 'search': search},
    )
