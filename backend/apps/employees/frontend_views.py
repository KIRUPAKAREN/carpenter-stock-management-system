import re
import uuid
from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.decorators import owner_required
from apps.core.validators import phone_validator
from apps.employees.models import Employee


def _next_employee_code(shop):
    base_num = Employee.objects.for_shop(shop).count() + 1
    for offset in range(100):
        candidate = f'EMP-{base_num + offset:04d}'
        if not Employee.objects.for_shop(shop).filter(employee_code=candidate).exists():
            return candidate
    return f'EMP-{uuid.uuid4().hex[:6].upper()}'


def _map_designation(role_text):
    normalized = (role_text or '').strip().lower()
    for value, label in Employee.Designation.choices:
        if normalized in (value.lower(), label.lower()):
            return value
    if 'helper' in normalized or 'apprentice' in normalized:
        return Employee.Designation.HELPER
    if 'manager' in normalized:
        return Employee.Designation.MANAGER
    if 'account' in normalized:
        return Employee.Designation.ACCOUNTANT
    if 'sale' in normalized:
        return Employee.Designation.SALES
    return Employee.Designation.CARPENTER


@owner_required
def index(request):
    """List, search, create, update, toggle status, and delete shop-scoped employees."""
    shop = request.user.shop

    if request.method == 'POST':
        action = request.POST.get('action', 'save').strip()
        record_id = request.POST.get('id', '').strip()

        if action == 'delete' and record_id:
            employee = get_object_or_404(Employee.objects.for_shop(shop), pk=record_id)
            name = employee.full_name
            employee.delete()
            messages.success(request, f'Employee "{name}" deleted.')
            return redirect('employees:index')

        if action == 'toggle_status' and record_id:
            employee = get_object_or_404(Employee.objects.for_shop(shop), pk=record_id)
            employee.is_active = not employee.is_active
            employee.save(update_fields=['is_active', 'updated_at'])
            state_label = 'activated' if employee.is_active else 'deactivated'
            messages.success(request, f'Employee "{employee.full_name}" {state_label}.')
            return redirect('employees:index')

        name = request.POST.get('name', '').strip()
        role_text = request.POST.get('role', '').strip()
        raw_phone = request.POST.get('phone_number', '').strip()
        phone = re.sub(r'[\s\-()]', '', raw_phone) if raw_phone else ''
        email = request.POST.get('email', '').strip()
        address = request.POST.get('address', '').strip()
        notes = request.POST.get('notes', '').strip()
        status_value = request.POST.get('status', 'active').strip().lower()
        is_active = status_value != 'inactive'

        if not name:
            messages.error(request, 'Employee name is required.')
            return redirect('employees:index')

        try:
            if phone:
                phone_validator(phone)
            if email:
                validate_email(email)

            designation = _map_designation(role_text)
            if record_id:
                employee = get_object_or_404(Employee.objects.for_shop(shop), pk=record_id)
                employee.full_name = name
                employee.job_role = role_text
                employee.designation = designation
                employee.phone = phone
                employee.email = email
                employee.address = address
                employee.notes = notes
                employee.is_active = is_active
                employee.full_clean()
                employee.save()
                messages.success(request, f'Employee "{employee.full_name}" updated.')
            else:
                employee = Employee(
                    shop=shop,
                    employee_code=_next_employee_code(shop),
                    full_name=name,
                    job_role=role_text,
                    designation=designation,
                    phone=phone,
                    email=email,
                    joining_date=date.today(),
                    address=address,
                    notes=notes,
                    is_active=is_active,
                )
                employee.full_clean()
                employee.save()
                messages.success(request, f'Employee "{employee.full_name}" added.')
        except ValidationError as exc:
            error_msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            messages.error(request, error_msg)
        except IntegrityError:
            messages.error(request, 'An employee with this phone number already exists in your shop.')

        return redirect('employees:index')

    search = request.GET.get('search', '').strip()
    employees = Employee.objects.for_shop(shop).order_by('-is_active', 'full_name')
    if search:
        employees = employees.filter(
            Q(full_name__icontains=search)
            | Q(phone__icontains=search)
            | Q(job_role__icontains=search)
            | Q(designation__icontains=search)
        )

    return render(
        request,
        'employees/index.html',
        {'employees': employees, 'search': search},
    )
