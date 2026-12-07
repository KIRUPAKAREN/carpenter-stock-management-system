from datetime import date
from decimal import Decimal, InvalidOperation
import urllib.parse

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.decorators import owner_required
from apps.commerce.models import Invoice, InvoiceItem, Quotation, QuotationItem
from apps.commerce.services import (
    calculate_document_totals,
    convert_quotation_to_invoice,
    generate_document_number,
    generate_invoice_pdf_bytes,
    money,
    parse_builder_items,
)
from apps.customers.models import Customer
from apps.inventory.models import Product
from apps.inventory.services import deduct_invoice_stock


def _build_document_payload(doc, doc_type):
    """Build JSON-serializable payload for preloading saved quotation/invoice in the UI."""
    customer = doc.customer
    if customer is None and getattr(doc, 'sale_id', None):
        customer = doc.sale.customer

    if doc_type == 'quotation':
        doc_number = doc.quotation_number
        doc_date = doc.quotation_date
        valid_or_due = doc.valid_until
        gst_rate = doc.gst_percentage
        items = [
            {
                'product_id': item.product_id or '',
                'product_sku': item.product.sku if item.product_id else '',
                'available_quantity': str(item.product.available_quantity) if item.product_id else '',
                'unit': item.product.unit if item.product_id else '',
                'description': item.description,
                'quantity': str(item.quantity),
                'rate': str(item.unit_price),
                'line_total': str(item.line_total),
            }
            for item in doc.items.select_related('product', 'product__inventory')
        ]
        status_value = doc.status
        doc_status = doc.status
    else:
        doc_number = doc.invoice_number
        doc_date = doc.invoice_date or doc.issued_at.date()
        valid_or_due = doc.due_date
        gst_rate = doc.gst_percentage or (doc.sale.gst_percentage if doc.sale_id else Decimal('0.00'))
        if doc.items.exists():
            items = [
                {
                    'product_id': item.product_id or '',
                    'product_sku': item.product.sku if item.product_id else '',
                    'available_quantity': str(item.product.available_quantity) if item.product_id else '',
                    'unit': item.product.unit if item.product_id else '',
                    'description': item.description,
                    'quantity': str(item.quantity),
                    'rate': str(item.rate),
                    'line_total': str(item.line_total),
                }
                for item in doc.items.select_related('product', 'product__inventory')
            ]
        elif doc.sale_id:
            items = [
                {
                    'product_id': item.product_id or '',
                    'product_sku': item.product.sku if item.product_id else '',
                    'available_quantity': str(item.product.available_quantity) if item.product_id else '',
                    'unit': item.product.unit if item.product_id else '',
                    'description': item.description or (item.product.name if item.product_id else 'Work item'),
                    'quantity': str(item.quantity),
                    'rate': str(item.unit_price),
                    'line_total': str(item.line_total),
                }
                for item in doc.sale.items.select_related('product', 'product__inventory')
            ]
        else:
            items = []
        status_value = doc.payment_status
        doc_status = doc.status

    customer_phone = ''.join(ch for ch in (customer.phone if customer else '') if ch.isdigit())
    return {
        'id': doc.id,
        'number': doc_number,
        'customer_id': customer.id if customer else '',
        'customer_name': customer.name if customer else 'Customer',
        'customer_phone': customer_phone,
        'date': doc_date.isoformat() if doc_date else '',
        'secondary_date': valid_or_due.isoformat() if valid_or_due else '',
        'gst_rate': str(gst_rate),
        'discount_amount': str(doc.discount_amount),
        'subtotal': str(doc.subtotal),
        'gst_amount': str(doc.gst_amount),
        'total_amount': str(doc.total_amount),
        'notes': doc.notes,
        'status': status_value,
        'doc_status': doc_status,
        'items': items,
    }


@owner_required
def quotations_index(request):
    """Create, edit, update status, delete, print, and convert shop quotations."""
    shop = request.user.shop
    customers = Customer.objects.for_shop(shop).filter(is_active=True).order_by('name')

    if request.method == 'POST':
        action = request.POST.get('action', 'save').strip()
        record_id = request.POST.get('document_id', '').strip() or request.POST.get('id', '').strip()

        if action == 'update_status' and record_id:
            quotation = get_object_or_404(Quotation.objects.for_shop(shop), pk=record_id)
            new_status = request.POST.get('status', '').strip()
            valid_statuses = {choice[0] for choice in Quotation.Status.choices}
            if new_status in valid_statuses:
                quotation.status = new_status
                quotation.save(update_fields=['status', 'updated_at'])
                messages.success(
                    request,
                    f'Quotation {quotation.quotation_number} marked as {quotation.get_status_display()}.',
                )
            else:
                messages.error(request, 'Invalid quotation status.')
            return redirect('sales:index')

        if action == 'delete' and record_id:
            quotation = get_object_or_404(Quotation.objects.for_shop(shop), pk=record_id)
            if quotation.invoices.exists() or quotation.sales.exists():
                messages.error(
                    request,
                    f'Quotation {quotation.quotation_number} is already linked to an invoice and cannot be deleted.',
                )
            else:
                number = quotation.quotation_number
                quotation.delete()
                messages.success(request, f'Quotation {number} deleted.')
            return redirect('sales:index')

        try:
            customer_id = request.POST.get('customer_id', '').strip()
            customer = customers.filter(pk=customer_id).first()
            if not customer:
                raise ValueError('Choose a valid customer.')

            document_date = request.POST.get('document_date', '').strip() or date.today().isoformat()
            valid_until = request.POST.get('valid_until', '').strip() or None
            notes = request.POST.get('notes', '').strip()
            status_choice = request.POST.get('status', Quotation.Status.DRAFT).strip()
            if status_choice not in {c[0] for c in Quotation.Status.choices}:
                status_choice = Quotation.Status.DRAFT

            items = parse_builder_items(request.POST, shop=shop)
            gst_rate, subtotal, discount_amount, gst_amount, total_amount = calculate_document_totals(
                items,
                request.POST.get('gst_rate', shop.gst_percentage),
                request.POST.get('discount_amount', '0'),
            )

            low_stock_warnings = []
            with transaction.atomic():
                if record_id:
                    quotation = get_object_or_404(
                        Quotation.objects.for_shop(shop).select_for_update(),
                        pk=record_id,
                    )
                    quotation.customer = customer
                    quotation.quotation_date = document_date
                    quotation.valid_until = valid_until
                    quotation.status = status_choice
                    quotation.gst_percentage = gst_rate
                    quotation.subtotal = subtotal
                    quotation.discount_amount = discount_amount
                    quotation.gst_amount = gst_amount
                    quotation.total_amount = total_amount
                    quotation.notes = notes
                    quotation.save()
                    quotation.items.all().delete()
                else:
                    quotation_number = generate_document_number(
                        shop, Quotation, 'quotation_number', 'QT'
                    )
                    quotation = Quotation.objects.create(
                        shop=shop,
                        customer=customer,
                        quotation_number=quotation_number,
                        quotation_date=document_date,
                        valid_until=valid_until,
                        status=status_choice,
                        discount_percentage=Decimal('0'),
                        gst_percentage=gst_rate,
                        subtotal=subtotal,
                        discount_amount=discount_amount,
                        gst_amount=gst_amount,
                        total_amount=total_amount,
                        notes=notes,
                        created_by=request.user,
                    )

                for product, description, quantity, rate, line_total in items:
                    QuotationItem.objects.create(
                        quotation=quotation,
                        product=product,
                        description=description,
                        quantity=quantity,
                        unit_price=rate,
                        line_total=line_total,
                    )
                    if product is not None and quantity > product.available_quantity:
                        low_stock_warnings.append(
                            f'{product.name} (requested {quantity}, available {product.available_quantity} {product.unit})'
                        )

            messages.success(
                request,
                f'Quotation {quotation.quotation_number} saved (Total: ₹{quotation.total_amount}). Stock was not deducted.',
            )
            if low_stock_warnings:
                messages.warning(
                    request,
                    'Stock availability warning: ' + '; '.join(low_stock_warnings),
                )
            return redirect(f"{reverse('sales:index')}?view={quotation.id}")
        except Exception as exc:
            messages.error(request, str(exc))

    edit_id = request.GET.get('edit') or request.GET.get('view')
    active_quotation = None
    active_document = None
    if edit_id:
        active_quotation = (
            Quotation.objects.for_shop(shop)
            .select_related('customer')
            .prefetch_related('items__product__inventory')
            .filter(pk=edit_id)
            .first()
        )
        if active_quotation:
            active_document = _build_document_payload(active_quotation, 'quotation')

    quotations = (
        Quotation.objects.for_shop(shop)
        .select_related('customer')
        .prefetch_related('items', 'invoices')
        .order_by('-quotation_date', '-id')
    )
    inventory_products = (
        Product.objects.for_shop(shop)
        .filter(is_active=True)
        .select_related('category', 'inventory')
        .order_by('name')
    )
    return render(
        request,
        'sales/index.html',
        {
            'customers': customers,
            'quotations': quotations,
            'inventory_products': inventory_products,
            'active_quotation': active_quotation,
            'active_document': active_document,
            'default_gst': shop.gst_percentage,
            'status_choices': Quotation.Status.choices,
        },
    )


@owner_required
@require_POST
def convert_quotation_view(request, pk):
    """Convert an existing quotation into a permanent linked invoice."""
    quotation = get_object_or_404(Quotation.objects.for_shop(request.user.shop), pk=pk)
    invoice, created = convert_quotation_to_invoice(quotation, user=request.user)
    if created:
        if invoice.status == Invoice.Status.DRAFT:
            messages.warning(
                request,
                f'Invoice {invoice.invoice_number} created as Draft from quotation {quotation.quotation_number} '
                'because available stock is insufficient for one or more items.',
            )
        else:
            messages.success(
                request,
                f'Invoice {invoice.invoice_number} created from quotation {quotation.quotation_number}.',
            )
    else:
        messages.info(
            request,
            f'Quotation {quotation.quotation_number} was already converted to {invoice.invoice_number}.',
        )
    return redirect(f"{reverse('invoices:index')}?view={invoice.id}")


@owner_required
def invoices_index(request):
    """Create, edit, confirm stock deduction, track payment, print, download PDF, and share saved shop invoices."""
    shop = request.user.shop
    customers = Customer.objects.for_shop(shop).filter(is_active=True).order_by('name')

    if request.method == 'POST':
        action = request.POST.get('action', 'save').strip()
        record_id = request.POST.get('document_id', '').strip() or request.POST.get('id', '').strip()

        if action == 'confirm_invoice' and record_id:
            invoice = get_object_or_404(Invoice.objects.for_shop(shop), pk=record_id)
            try:
                with transaction.atomic():
                    locked = Invoice.objects.select_for_update().get(pk=invoice.pk)
                    if locked.status == Invoice.Status.DRAFT:
                        locked.status = Invoice.Status.CONFIRMED
                        locked.save(update_fields=['status', 'updated_at'])
                    deducted = deduct_invoice_stock(locked, user=request.user)
                if deducted:
                    messages.success(
                        request,
                        f'Invoice {invoice.invoice_number} confirmed and inventory stock deducted.',
                    )
                else:
                    messages.info(
                        request,
                        f'Invoice {invoice.invoice_number} was already confirmed; stock was not deducted twice.',
                    )
            except ValidationError as exc:
                msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
                messages.error(request, msg)
            return redirect(f"{reverse('invoices:index')}?view={invoice.id}")

        if action == 'update_payment' and record_id:
            invoice = get_object_or_404(Invoice.objects.for_shop(shop), pk=record_id)
            payment_status = request.POST.get('payment_status', '').strip()
            valid_statuses = {c[0] for c in Invoice.PaymentStatus.choices}
            if payment_status not in valid_statuses:
                messages.error(request, 'Invalid payment status.')
                return redirect('invoices:index')

            paid_raw = request.POST.get('paid_amount', '').strip()
            if paid_raw:
                try:
                    paid_amount = money(Decimal(paid_raw))
                except (InvalidOperation, ValueError):
                    messages.error(request, 'Invalid paid amount.')
                    return redirect('invoices:index')
                if paid_amount < 0:
                    messages.error(request, 'Paid amount cannot be negative.')
                    return redirect('invoices:index')
                invoice.paid_amount = min(paid_amount, invoice.total_amount)
            elif payment_status == Invoice.PaymentStatus.PAID:
                invoice.paid_amount = invoice.total_amount
            elif payment_status == Invoice.PaymentStatus.UNPAID:
                invoice.paid_amount = Decimal('0.00')

            invoice.payment_status = payment_status
            invoice.save(update_fields=['payment_status', 'paid_amount', 'updated_at'])
            messages.success(
                request,
                f'Invoice {invoice.invoice_number} updated to {invoice.get_payment_status_display()}.',
            )
            return redirect(f"{reverse('invoices:index')}?view={invoice.id}")

        if action == 'delete' and record_id:
            invoice = get_object_or_404(Invoice.objects.for_shop(shop), pk=record_id)
            if invoice.sale_id or invoice.stock_deducted:
                messages.error(request, 'Confirmed invoices with deducted stock or linked sales cannot be deleted.')
            else:
                number = invoice.invoice_number
                invoice.delete()
                messages.success(request, f'Invoice {number} deleted.')
            return redirect('invoices:index')

        try:
            customer_id = request.POST.get('customer_id', '').strip()
            customer = customers.filter(pk=customer_id).first()
            if not customer:
                raise ValueError('Choose a valid customer.')

            document_date = request.POST.get('document_date', '').strip() or date.today().isoformat()
            due_date = request.POST.get('due_date', '').strip() or None
            notes = request.POST.get('notes', '').strip()
            payment_status = request.POST.get('payment_status', Invoice.PaymentStatus.UNPAID).strip()
            if payment_status not in {c[0] for c in Invoice.PaymentStatus.choices}:
                payment_status = Invoice.PaymentStatus.UNPAID

            invoice_status = request.POST.get('invoice_status', Invoice.Status.CONFIRMED).strip()
            if invoice_status not in {c[0] for c in Invoice.Status.choices}:
                invoice_status = Invoice.Status.CONFIRMED

            items = parse_builder_items(request.POST, shop=shop)
            gst_rate, subtotal, discount_amount, gst_amount, total_amount = calculate_document_totals(
                items,
                request.POST.get('gst_rate', shop.gst_percentage),
                request.POST.get('discount_amount', '0'),
            )

            with transaction.atomic():
                if record_id:
                    invoice = get_object_or_404(
                        Invoice.objects.for_shop(shop).select_for_update(),
                        pk=record_id,
                    )
                    if invoice.stock_deducted:
                        # Preserve stock ledger consistency: already-deducted invoices update non-stock metadata or payment only
                        invoice.customer = customer
                        invoice.invoice_date = document_date
                        invoice.due_date = due_date
                        invoice.payment_status = payment_status
                        if payment_status == Invoice.PaymentStatus.PAID:
                            invoice.paid_amount = invoice.total_amount
                        invoice.notes = notes
                        invoice.save()
                        messages.info(
                            request,
                            f'Invoice {invoice.invoice_number} details updated (line items locked because stock was already deducted).',
                        )
                        return redirect(f"{reverse('invoices:index')}?view={invoice.id}")

                    invoice.customer = customer
                    invoice.invoice_date = document_date
                    invoice.due_date = due_date
                    invoice.status = invoice_status
                    invoice.gst_percentage = gst_rate
                    invoice.subtotal = subtotal
                    invoice.discount_amount = discount_amount
                    invoice.gst_amount = gst_amount
                    invoice.total_amount = total_amount
                    invoice.payment_status = payment_status
                    if payment_status == Invoice.PaymentStatus.PAID:
                        invoice.paid_amount = total_amount
                    invoice.notes = notes
                    invoice.save()
                    invoice.items.all().delete()
                else:
                    invoice_number = generate_document_number(
                        shop, Invoice, 'invoice_number', 'INV'
                    )
                    paid_amount = (
                        total_amount if payment_status == Invoice.PaymentStatus.PAID else Decimal('0.00')
                    )
                    invoice = Invoice.objects.create(
                        shop=shop,
                        customer=customer,
                        invoice_number=invoice_number,
                        invoice_date=document_date,
                        due_date=due_date,
                        status=invoice_status,
                        gst_percentage=gst_rate,
                        subtotal=subtotal,
                        discount_amount=discount_amount,
                        gst_amount=gst_amount,
                        total_amount=total_amount,
                        payment_status=payment_status,
                        paid_amount=paid_amount,
                        notes=notes,
                        created_by=request.user,
                    )

                for product, description, quantity, rate, line_total in items:
                    InvoiceItem.objects.create(
                        invoice=invoice,
                        product=product,
                        description=description,
                        quantity=quantity,
                        rate=rate,
                        line_total=line_total,
                    )

                if invoice.status == Invoice.Status.CONFIRMED:
                    deduct_invoice_stock(invoice, user=request.user)

            status_note = 'Stock deducted.' if invoice.stock_deducted else 'Saved as Draft (stock unchanged).'
            messages.success(
                request,
                f'Invoice {invoice.invoice_number} saved (Total: ₹{invoice.total_amount}). {status_note}',
            )
            return redirect(f"{reverse('invoices:index')}?view={invoice.id}")
        except (ValidationError, ValueError, InvalidOperation) as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            messages.error(request, msg)

    edit_id = request.GET.get('edit') or request.GET.get('view')
    active_invoice = None
    active_document = None
    whatsapp_share_url = ''
    if edit_id:
        active_invoice = (
            Invoice.objects.for_shop(shop)
            .select_related('customer', 'sale', 'sale__customer', 'quotation')
            .prefetch_related('items__product__inventory', 'sale__items__product__inventory')
            .filter(pk=edit_id)
            .first()
        )
        if active_invoice:
            active_document = _build_document_payload(active_invoice, 'invoice')
            customer = active_invoice.customer or (
                active_invoice.sale.customer if active_invoice.sale_id else None
            )
            phone = ''.join(ch for ch in (customer.phone if customer else '') if ch.isdigit())
            share_text = urllib.parse.quote(
                f"Hello {active_document['customer_name']}, please find invoice "
                f"{active_invoice.invoice_number} for INR {active_invoice.total_amount} "
                f"from {shop.name}. Thank you."
            )
            whatsapp_share_url = f'https://wa.me/{phone}?text={share_text}'

    invoices_qs = (
        Invoice.objects.for_shop(shop)
        .select_related('customer', 'sale', 'sale__customer', 'quotation')
        .prefetch_related('items', 'sale__items')
        .order_by('-issued_at', '-id')
    )
    invoice_rows = []
    for inv in invoices_qs:
        cust = inv.customer or (inv.sale.customer if inv.sale_id else None)
        inv_total = inv.total_amount or (inv.sale.total_amount if inv.sale_id else Decimal('0.00'))
        phone_digits = ''.join(ch for ch in (cust.phone if cust else '') if ch.isdigit())
        wa_msg = urllib.parse.quote(
            f"Hello {cust.name if cust else 'Customer'}, please find invoice "
            f"{inv.invoice_number} for INR {inv_total} from {shop.name}."
        )
        invoice_rows.append(
            {
                'id': inv.id,
                'invoice_number': inv.invoice_number,
                'invoice_date': inv.invoice_date or inv.issued_at.date(),
                'customer': cust,
                'display_customer': cust.name if cust else 'Customer',
                'customer_phone': cust.phone if cust else '',
                'display_total': inv_total,
                'status': inv.status,
                'status_display': inv.get_status_display(),
                'stock_deducted': inv.stock_deducted,
                'payment_status': inv.payment_status,
                'payment_status_display': inv.get_payment_status_display(),
                'paid_amount': inv.paid_amount,
                'quotation_number': inv.quotation.quotation_number if inv.quotation_id else '',
                'whatsapp_url': f'https://wa.me/{phone_digits}?text={wa_msg}',
            }
        )

    inventory_products = (
        Product.objects.for_shop(shop)
        .filter(is_active=True)
        .select_related('category', 'inventory')
        .order_by('name')
    )
    return render(
        request,
        'invoices/index.html',
        {
            'customers': customers,
            'invoices': invoice_rows,
            'inventory_products': inventory_products,
            'active_invoice': active_invoice,
            'active_document': active_document,
            'whatsapp_share_url': whatsapp_share_url,
            'default_gst': shop.gst_percentage,
            'payment_status_choices': Invoice.PaymentStatus.choices,
            'invoice_status_choices': Invoice.Status.choices,
        },
    )


@login_required
def invoice_pdf_view(request, pk):
    """Download or preview a saved invoice PDF (authorized owner or owning customer only)."""
    user = request.user
    if not user.shop_id:
        raise Http404()

    qs = Invoice.objects.for_shop(user.shop).select_related(
        'shop', 'customer', 'sale', 'sale__customer'
    ).prefetch_related('items', 'sale__items__product')

    if user.is_shop_owner:
        invoice = qs.filter(pk=pk).first()
    elif user.is_customer:
        invoice = qs.filter(pk=pk).filter(
            Q(customer__user=user) | Q(sale__customer__user=user)
        ).first()
    else:
        invoice = None

    if invoice is None:
        raise Http404('Invoice not found.')

    pdf_bytes = generate_invoice_pdf_bytes(invoice)
    disposition = 'inline' if request.GET.get('inline') == '1' else 'attachment'
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'{disposition}; filename="{invoice.invoice_number}.pdf"'
    return response
