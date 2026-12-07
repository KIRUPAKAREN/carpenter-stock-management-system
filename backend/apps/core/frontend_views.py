from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.shortcuts import redirect, render

from apps.core.permissions import IsShopOwner
from apps.customers.models import Customer
from apps.employees.models import Employee
from apps.commerce.models import Invoice, InvoiceItem, Quotation, QuotationItem


def owner_only(view):
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('login')
        if not getattr(request.user, 'is_shop_owner', False):
            return redirect('customer-portal')
        return view(request, *args, **kwargs)
    return wrapped


@owner_only
def customers_page(request):
    shop = request.user.shop
    if request.method == 'POST':
        record_id = request.POST.get('id')
        action = request.POST.get('action')
        if action == 'delete' and record_id:
            Customer.objects.for_shop(shop).filter(pk=record_id).delete()
            messages.success(request, 'Customer deleted.')
            return redirect('frontend-customers')

        name = request.POST.get('name', '').strip()
        phone = request.POST.get('phone_number', '').strip()
        email = request.POST.get('email', '').strip()
        address = request.POST.get('address', '').strip()
        notes = request.POST.get('notes', '').strip()
        if not name or not phone:
            messages.error(request, 'Customer name and phone number are required.')
            return redirect('frontend-customers')
        try:
            if record_id:
                customer = Customer.objects.for_shop(shop).get(pk=record_id)
                customer.name = name
                customer.phone = phone
                customer.email = email
                customer.address = address
                customer.notes = notes
                customer.save()
            else:
                customer = Customer.objects.create(shop=shop, name=name, phone=phone, email=email, address=address, notes=notes)
            messages.success(request, 'Customer saved.' if record_id else 'Customer added.')
        except Exception as exc:
            messages.error(request, str(exc))
        return redirect('frontend-customers')

    search = request.GET.get('search', '').strip()
    customers = Customer.objects.for_shop(shop).all()
    if search:
        customers = customers.filter(name__icontains=search) | customers.filter(phone__icontains=search)
    return render(request, 'frontend/customers.html', {'customers': customers, 'search': search})


@owner_only
def employees_page(request):
    shop = request.user.shop
    if request.method == 'POST':
        record_id = request.POST.get('id')
        action = request.POST.get('action')
        if action == 'delete' and record_id:
            Employee.objects.for_shop(shop).filter(pk=record_id).delete()
            messages.success(request, 'Employee deleted.')
            return redirect('frontend-employees')

        name = request.POST.get('name', '').strip()
        role = request.POST.get('role', '').strip()
        phone = request.POST.get('phone_number', '').strip()
        email = request.POST.get('email', '').strip()
        notes = request.POST.get('notes', '').strip()
        address = request.POST.get('address', '').strip()
        if not name:
            messages.error(request, 'Employee name is required.')
            return redirect('frontend-employees')

        designation = Employee.Designation.CARPENTER
        role_lookup = {label.lower(): value for value, label in Employee.Designation.choices}
        if role.lower() in role_lookup:
            designation = role_lookup[role.lower()]
        elif role:
            designation = Employee.Designation.CARPENTER

        try:
            if record_id:
                employee = Employee.objects.for_shop(shop).get(pk=record_id)
                employee.full_name = name
                employee.phone = phone or employee.phone
                employee.email = email
                employee.designation = designation
                employee.address = address
                employee.notes = notes
                employee.save()
            else:
                code = f"EMP-{Employee.objects.for_shop(shop).count() + 1:04d}"
                employee = Employee.objects.create(
                    shop=shop, employee_code=code, full_name=name,
                    phone=phone or '', email=email,
                    designation=designation, joining_date=date.today(), address=address, notes=notes,
                )
            messages.success(request, 'Employee saved.' if record_id else 'Employee added.')
        except Exception as exc:
            messages.error(request, str(exc))
        return redirect('frontend-employees')

    search = request.GET.get('search', '').strip()
    employees = Employee.objects.for_shop(shop).all()
    if search:
        employees = employees.filter(full_name__icontains=search) | employees.filter(phone__icontains=search)
    return render(request, 'frontend/employees.html', {'employees': employees, 'search': search})


def parse_items(request, prefix='items'):
    total = int(request.POST.get(f'{prefix}-TOTAL_FORMS', '0') or 0)
    items = []
    for index in range(total):
        description = request.POST.get(f'{prefix}-{index}-description', '').strip()
        quantity_text = request.POST.get(f'{prefix}-{index}-quantity', '0')
        rate_text = request.POST.get(f'{prefix}-{index}-rate', '0')
        if not description:
            continue
        try:
            quantity = Decimal(quantity_text)
            rate = Decimal(rate_text)
        except (InvalidOperation, ValueError):
            raise ValueError('Quantity and rate must be valid decimal numbers.')
        if quantity <= 0 or rate < 0:
            raise ValueError('Quantity must be positive and rate cannot be negative.')
        items.append((description, quantity, rate, quantity * rate))
    if not items:
        raise ValueError('At least one work item is required.')
    return items


@owner_only
def quotations_page(request):
    shop = request.user.shop
    customers = Customer.objects.for_shop(shop).filter(is_active=True)
    if request.method == 'POST':
        try:
            customer_id = request.POST.get('customer_id')
            customer = customers.filter(pk=customer_id).first()
            if not customer:
                raise ValueError('Choose a valid customer.')
            document_date = request.POST.get('document_date')
            gst_rate = Decimal(request.POST.get('gst_rate', '0'))
            discount_amount = Decimal(request.POST.get('discount_amount', '0'))
            if gst_rate < 0 or gst_rate > 100:
                raise ValueError('GST must be between 0 and 100.')
            if discount_amount < 0:
                raise ValueError('Discount cannot be negative.')
            items = parse_items(request)
            subtotal = sum((line_total for _, _, _, line_total in items), Decimal('0'))
            discount_amount = min(discount_amount, subtotal)
            gst_amount = (subtotal - discount_amount) * gst_rate / Decimal('100')
            total = subtotal - discount_amount + gst_amount

            with transaction.atomic():
                quotation_number = f"QT-{timezone.now().strftime('%Y%m%d%H%M%S')}"
                quotation = Quotation.objects.create(
                    shop=shop, customer=customer, quotation_number=quotation_number,
                    quotation_date=document_date or date.today(), discount_percentage=Decimal('0'),
                    gst_percentage=gst_rate, subtotal=Decimal('0'), discount_amount=discount_amount,
                    gst_amount=Decimal('0'), total_amount=Decimal('0'), notes=request.POST.get('notes', '').strip(),
                )
                for description, quantity, rate, line_total in items:
                    QuotationItem.objects.create(quotation=quotation, description=description,
                                                 quantity=quantity, unit_price=rate,
                                                 line_total=line_total)
                quotation.subtotal = subtotal
                quotation.gst_amount = gst_amount
                quotation.total_amount = total
                quotation.save(update_fields=['subtotal', 'gst_amount', 'total_amount', 'updated_at'])
            messages.success(request, f'Quotation {quotation_number} saved.')
            return redirect('frontend-quotations')
        except Exception as exc:
            messages.error(request, str(exc))

    quotations = Quotation.objects.for_shop(shop).prefetch_related('items').all()
    return render(request, 'frontend/quotations.html', {'customers': customers, 'quotations': quotations})


@owner_only
def invoices_page(request):
    shop = request.user.shop
    customers = Customer.objects.for_shop(shop).filter(is_active=True)
    if request.method == 'POST':
        try:
            customer_id = request.POST.get('customer_id')
            customer = customers.filter(pk=customer_id).first()
            if not customer:
                raise ValueError('Choose a valid customer.')
            document_date = request.POST.get('document_date')
            gst_rate = Decimal(request.POST.get('gst_rate', '0'))
            discount_amount = Decimal(request.POST.get('discount_amount', '0'))
            if gst_rate < 0 or gst_rate > 100:
                raise ValueError('GST must be between 0 and 100.')
            if discount_amount < 0:
                raise ValueError('Discount cannot be negative.')
            items = parse_items(request)
            subtotal = sum((line_total for _, _, _, line_total in items), Decimal('0'))
            discount_amount = min(discount_amount, subtotal)
            gst_amount = (subtotal - discount_amount) * gst_rate / Decimal('100')
            total = subtotal - discount_amount + gst_amount

            with transaction.atomic():
                invoice_number = f"INV-{timezone.now().strftime('%Y%m%d%H%M%S')}"
                invoice = Invoice.objects.create(
                    shop=shop, customer=customer, invoice_number=invoice_number,
                    invoice_date=document_date or date.today(), subtotal=subtotal,
                    discount_amount=discount_amount, gst_amount=gst_amount,
                    total_amount=total, notes=request.POST.get('notes', '').strip(),
                )
                for description, quantity, rate, line_total in items:
                    InvoiceItem.objects.create(invoice=invoice, description=description,
                                               quantity=quantity, rate=rate,
                                               line_total=line_total)
            messages.success(request, f'Invoice {invoice_number} saved.')
            return redirect('frontend-invoices')
        except Exception as exc:
            messages.error(request, str(exc))

    invoices = Invoice.objects.for_shop(shop).select_related('customer', 'sale', 'sale__customer').prefetch_related('items').all()
    invoice_rows = []
    for invoice in invoices:
        customer = invoice.customer
        if customer is None and invoice.sale_id:
            customer = invoice.sale.customer
        total = invoice.total_amount
        if total == 0 and invoice.sale_id:
            total = invoice.sale.total_amount
        invoice_rows.append({
            'id': invoice.id,
            'invoice_number': invoice.invoice_number,
            'display_customer': customer.name if customer else 'Customer',
            'display_total': total,
            'payment_status': invoice.payment_status,
        })
    return render(request, 'frontend/invoices.html', {'customers': customers, 'invoices': invoice_rows})


@owner_only
def convert_quotation(request, pk):
    if request.method != 'POST':
        return redirect('frontend-quotations')
    quotation = Quotation.objects.for_shop(request.user.shop).filter(pk=pk).first()
    if quotation is None:
        raise Http404()
    if quotation.status == Quotation.Status.ACCEPTED:
        existing = Invoice.objects.filter(shop=request.user.shop, sale__quotation=quotation).first()
        if existing:
            messages.info(request, 'Quotation already converted.')
            return redirect('frontend-invoices')

    with transaction.atomic():
        invoice_number = f"INV-{timezone.now().strftime('%Y%m%d%H%M%S')}"
        invoice = Invoice.objects.create(
            shop=request.user.shop, customer=quotation.customer,
            invoice_number=invoice_number, invoice_date=date.today(),
            subtotal=quotation.subtotal, discount_amount=quotation.discount_amount,
            gst_amount=quotation.gst_amount, total_amount=quotation.total_amount,
            notes=quotation.notes,
        )
        for item in quotation.items.all():
            InvoiceItem.objects.create(invoice=invoice,
                                       description=item.description or 'Work item',
                                       quantity=item.quantity,
                                       rate=item.unit_price,
                                       line_total=item.line_total)
        quotation.status = Quotation.Status.ACCEPTED
        quotation.save(update_fields=['status', 'updated_at'])
    messages.success(request, f'Invoice {invoice_number} created from quotation.')
    return redirect('frontend-invoices')


@owner_only
def owner_dashboard(request):
    shop = request.user.shop
    recent_invoice_rows = []
    for invoice in Invoice.objects.for_shop(shop).select_related('customer', 'sale', 'sale__customer')[:5]:
        customer = invoice.customer or (invoice.sale.customer if invoice.sale_id else None)
        total = invoice.total_amount or (invoice.sale.total_amount if invoice.sale_id else Decimal('0'))
        recent_invoice_rows.append({'invoice_number': invoice.invoice_number, 'display_customer': customer.name if customer else 'Customer', 'display_total': total})

    context = {
        'customer_count': Customer.objects.for_shop(shop).count(),
        'employee_count': Employee.objects.for_shop(shop).filter(is_active=True).count(),
        'quotation_count': Quotation.objects.for_shop(shop).count(),
        'invoice_count': Invoice.objects.for_shop(shop).count(),
        'recent_quotations': Quotation.objects.for_shop(shop).select_related('customer')[:5],
        'recent_invoices': recent_invoice_rows,
    }
    return render(request, 'frontend/dashboard.html', context)
