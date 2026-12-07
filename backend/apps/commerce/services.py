from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
import uuid

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.commerce.models import Invoice, InvoiceItem, Quotation

TWO_PLACES = Decimal('0.01')


def money(value):
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def parse_builder_items(post_data, shop=None, prefix='items'):
    """Parse line items submitted by the document builder form (supporting optional inventory product)."""
    from apps.inventory.models import Product

    try:
        total_forms = int(post_data.get(f'{prefix}-TOTAL_FORMS', '0') or 0)
    except ValueError as exc:
        raise ValueError('Invalid line item count.') from exc

    items = []
    for index in range(max(total_forms, 0)):
        product_id = (post_data.get(f'{prefix}-{index}-product') or '').strip()
        description = (post_data.get(f'{prefix}-{index}-description') or '').strip()
        qty_text = (post_data.get(f'{prefix}-{index}-quantity') or '').strip()
        rate_text = (post_data.get(f'{prefix}-{index}-rate') or '').strip()
        if not product_id and not description and not qty_text and not rate_text:
            continue

        product = None
        if product_id:
            if shop is None:
                raise ValueError('Shop context is required for product line items.')
            product = Product.objects.for_shop(shop).filter(pk=product_id, is_active=True).first()
            if product is None:
                raise ValueError('Selected product does not belong to your shop or is inactive.')
            if not description:
                description = product.name

        if not description:
            raise ValueError('Each work item must have a description.')
        try:
            quantity = Decimal(qty_text or '0')
            rate = Decimal(rate_text or '0')
        except (InvalidOperation, ValueError) as exc:
            raise ValueError('Quantity and rate must be valid decimal numbers.') from exc
        if quantity <= 0:
            raise ValueError('Item quantity must be greater than zero.')
        if rate < 0:
            raise ValueError('Item rate cannot be negative.')
        line_total = money(quantity * rate)
        items.append((product, description[:200], quantity, rate, line_total))

    if not items:
        raise ValueError('At least one work item is required.')
    return items


def calculate_document_totals(items, gst_rate_raw, discount_amount_raw):
    """Server-side decimal calculation of subtotal, discount, GST, and grand total."""
    try:
        gst_rate = Decimal(str(gst_rate_raw if gst_rate_raw not in (None, '') else '0'))
        discount_input = Decimal(
            str(discount_amount_raw if discount_amount_raw not in (None, '') else '0')
        )
    except (InvalidOperation, ValueError) as exc:
        raise ValueError('GST rate and discount must be valid numbers.') from exc

    if gst_rate < 0 or gst_rate > 100:
        raise ValueError('GST percentage must be between 0 and 100.')
    if discount_input < 0:
        raise ValueError('Discount amount cannot be negative.')

    subtotal = money(sum((item[-1] for item in items), Decimal('0.00')))
    discount_amount = money(min(discount_input, subtotal))
    taxable = subtotal - discount_amount
    gst_amount = money(taxable * gst_rate / Decimal('100'))
    total_amount = money(taxable + gst_amount)
    return gst_rate, subtotal, discount_amount, gst_amount, total_amount


def generate_document_number(shop, model_class, field_name, prefix):
    """Generate a permanent, unique per-shop document number (e.g., QT-20261205-0001)."""
    today_tag = timezone.localdate().strftime('%Y%m%d')
    day_prefix = f'{prefix}-{today_tag}-'
    existing = model_class.objects.for_shop(shop).filter(
        **{f'{field_name}__startswith': day_prefix}
    )
    max_seq = 0
    for number in existing.values_list(field_name, flat=True):
        suffix = number[len(day_prefix):]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))

    for step in range(1, 50):
        candidate = f'{day_prefix}{max_seq + step:04d}'
        if not model_class.objects.for_shop(shop).filter(**{field_name: candidate}).exists():
            return candidate
    return f'{day_prefix}{uuid.uuid4().hex[:6].upper()}'


def convert_quotation_to_invoice(quotation, user=None):
    """Create a linked Invoice from an existing Quotation without altering the Quotation items."""
    with transaction.atomic():
        locked_quotation = (
            Quotation.objects.select_for_update()
            .select_related('shop', 'customer')
            .get(pk=quotation.pk)
        )
        existing_invoice = (
            Invoice.objects.for_shop(locked_quotation.shop)
            .filter(Q(quotation=locked_quotation) | Q(sale__quotation=locked_quotation))
            .first()
        )
        if existing_invoice:
            return existing_invoice, False

        invoice_number = generate_document_number(
            locked_quotation.shop,
            Invoice,
            'invoice_number',
            'INV',
        )
        invoice = Invoice.objects.create(
            shop=locked_quotation.shop,
            customer=locked_quotation.customer,
            quotation=locked_quotation,
            invoice_number=invoice_number,
            invoice_date=date.today(),
            status=Invoice.Status.CONFIRMED,
            gst_percentage=locked_quotation.gst_percentage,
            subtotal=locked_quotation.subtotal,
            discount_amount=locked_quotation.discount_amount,
            gst_amount=locked_quotation.gst_amount,
            total_amount=locked_quotation.total_amount,
            notes=locked_quotation.notes,
            created_by=user,
        )
        for item in locked_quotation.items.select_related('product'):
            InvoiceItem.objects.create(
                invoice=invoice,
                product=item.product,
                description=item.description or (item.product.name if item.product_id else 'Work item'),
                quantity=item.quantity,
                rate=item.unit_price,
                line_total=item.line_total,
            )
        from django.core.exceptions import ValidationError as DjangoValidationError
        from apps.inventory.services import deduct_invoice_stock
        try:
            deduct_invoice_stock(invoice, user=user)
        except DjangoValidationError:
            invoice.status = Invoice.Status.DRAFT
            invoice.save(update_fields=['status', 'updated_at'])
        locked_quotation.status = Quotation.Status.ACCEPTED
        locked_quotation.save(update_fields=['status', 'updated_at'])
        return invoice, True


def _wrap_text(pdf, text, max_width, font_name, font_size):
    words = str(text or '').split()
    if not words:
        return ['—']
    lines = []
    current = words[0]
    for word in words[1:]:
        candidate = f'{current} {word}'
        if pdf.stringWidth(candidate, font_name, font_size) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def generate_invoice_pdf_bytes(invoice):
    """Render a clean, professional A4 PDF invoice using ReportLab."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    margin = 45
    content_width = width - margin * 2

    shop = invoice.shop
    customer = invoice.customer or (invoice.sale.customer if invoice.sale_id else None)
    invoice_date = invoice.invoice_date or invoice.issued_at.date()
    subtotal = invoice.subtotal or (invoice.sale.subtotal if invoice.sale_id else Decimal('0.00'))
    discount = invoice.discount_amount or (invoice.sale.discount_amount if invoice.sale_id else Decimal('0.00'))
    gst = invoice.gst_amount or (invoice.sale.gst_amount if invoice.sale_id else Decimal('0.00'))
    total = invoice.total_amount or (invoice.sale.total_amount if invoice.sale_id else Decimal('0.00'))
    gst_rate = invoice.gst_percentage or (invoice.sale.gst_percentage if invoice.sale_id else Decimal('0.00'))

    pdf.setTitle(invoice.invoice_number)

    def draw_header(continued=False):
        y = height - 48
        pdf.setFillColor(colors.HexColor('#8b5a2b'))
        pdf.rect(margin, y - 34, 6, 40, fill=1, stroke=0)

        pdf.setFillColor(colors.HexColor('#231d19'))
        pdf.setFont('Helvetica-Bold', 18)
        pdf.drawString(margin + 16, y - 6, 'INVOICE (CONTINUED)' if continued else 'INVOICE')
        pdf.setFont('Helvetica-Bold', 12)
        pdf.drawString(margin + 16, y - 24, shop.name)

        pdf.setFont('Helvetica-Bold', 10)
        pdf.drawRightString(width - margin, y - 6, invoice.invoice_number)
        pdf.setFont('Helvetica', 9)
        pdf.setFillColor(colors.HexColor('#5b636e'))
        pdf.drawRightString(width - margin, y - 20, f'Date: {invoice_date.strftime("%d-%m-%Y")}')
        if invoice.due_date:
            pdf.drawRightString(width - margin, y - 33, f'Due: {invoice.due_date.strftime("%d-%m-%Y")}')

        y -= 48
        if not continued:
            pdf.setFont('Helvetica', 9)
            if shop.address:
                for line in _wrap_text(pdf, shop.address, content_width, 'Helvetica', 9)[:2]:
                    pdf.drawString(margin, y, line)
                    y -= 13
            pdf.drawString(
                margin,
                y,
                f'Phone: {shop.phone or "-"}    GSTIN: {shop.gst_number or "-"}',
            )
            y -= 20

            # Customer card
            pdf.setFillColor(colors.HexColor('#faf8f5'))
            pdf.rect(margin, y - 44, content_width, 50, fill=1, stroke=0)
            pdf.setFillColor(colors.HexColor('#5b636e'))
            pdf.setFont('Helvetica-Bold', 8)
            pdf.drawString(margin + 10, y - 6, 'BILLED TO')
            pdf.setFillColor(colors.HexColor('#231d19'))
            pdf.setFont('Helvetica-Bold', 11)
            pdf.drawString(margin + 10, y - 22, customer.name if customer else 'Customer')
            pdf.setFont('Helvetica', 9)
            cust_meta = f'Phone: {customer.phone if customer else "-"}'
            if customer and customer.address:
                cust_meta += f'  |  {customer.address[:70]}'
            pdf.drawString(margin + 10, y - 36, cust_meta)

            pdf.setFont('Helvetica-Bold', 9)
            pdf.drawRightString(width - margin - 10, y - 22, f'Status: {invoice.get_payment_status_display()}')
            y -= 64

        # Table header
        pdf.setFillColor(colors.HexColor('#f5ebe0'))
        pdf.rect(margin, y - 18, content_width, 22, fill=1, stroke=0)
        pdf.setFillColor(colors.HexColor('#5b636e'))
        pdf.setFont('Helvetica-Bold', 8)
        pdf.drawString(margin + 6, y - 10, 'WORK DESCRIPTION')
        pdf.drawRightString(margin + 335, y - 10, 'QTY')
        pdf.drawRightString(margin + 420, y - 10, 'RATE (INR)')
        pdf.drawRightString(width - margin - 6, y - 10, 'AMOUNT (INR)')
        return y - 30

    y = draw_header(continued=False)

    items_list = list(invoice.items.all())
    if not items_list and invoice.sale_id:
        rows = [
            (
                item.description or (item.product.name if item.product_id else 'Work item'),
                item.quantity,
                item.unit_price,
                item.line_total,
            )
            for item in invoice.sale.items.select_related('product')
        ]
    else:
        rows = [
            (item.description, item.quantity, item.rate, item.line_total)
            for item in items_list
        ]

    for description, quantity, rate, line_total in rows:
        desc_lines = _wrap_text(pdf, description, 265, 'Helvetica', 9.5)
        row_height = max(20, len(desc_lines) * 13 + 8)
        if y - row_height < 140:
            pdf.showPage()
            y = draw_header(continued=True)

        pdf.setFillColor(colors.HexColor('#231d19'))
        pdf.setFont('Helvetica', 9.5)
        for idx, line in enumerate(desc_lines):
            pdf.drawString(margin + 6, y - idx * 13, line)
        pdf.drawRightString(margin + 335, y, f'{quantity:.2f}')
        pdf.drawRightString(margin + 420, y, f'{rate:.2f}')
        pdf.setFont('Helvetica-Bold', 9.5)
        pdf.drawRightString(width - margin - 6, y, f'{line_total:.2f}')

        pdf.setStrokeColor(colors.HexColor('#e5dfd5'))
        pdf.line(margin, y - row_height + 10, width - margin, y - row_height + 10)
        y -= row_height

    if y < 160:
        pdf.showPage()
        y = draw_header(continued=True)

    y -= 10
    summary_x = width - margin - 200
    pdf.setFont('Helvetica', 10)
    pdf.setFillColor(colors.HexColor('#231d19'))
    for label, val in [
        ('Subtotal', f'INR {subtotal:.2f}'),
        ('Discount', f'-INR {discount:.2f}'),
        (f'GST ({gst_rate:.2f}%)', f'INR {gst:.2f}'),
    ]:
        pdf.drawString(summary_x, y, label)
        pdf.drawRightString(width - margin - 6, y, val)
        y -= 16

    pdf.setStrokeColor(colors.HexColor('#8b5a2b'))
    pdf.line(summary_x, y + 6, width - margin, y + 6)
    y -= 6
    pdf.setFont('Helvetica-Bold', 12)
    pdf.drawString(summary_x, y, 'Grand Total')
    pdf.drawRightString(width - margin - 6, y, f'INR {total:.2f}')
    y -= 20

    if invoice.paid_amount > 0:
        pdf.setFont('Helvetica', 9)
        pdf.drawString(summary_x, y, 'Paid Amount')
        pdf.drawRightString(width - margin - 6, y, f'INR {invoice.paid_amount:.2f}')
        y -= 16

    if invoice.notes:
        y -= 10
        pdf.setFont('Helvetica-Bold', 9)
        pdf.setFillColor(colors.HexColor('#5b636e'))
        pdf.drawString(margin, y, 'NOTES')
        y -= 14
        pdf.setFont('Helvetica', 9)
        pdf.setFillColor(colors.HexColor('#231d19'))
        for line in _wrap_text(pdf, invoice.notes, content_width, 'Helvetica', 9)[:5]:
            pdf.drawString(margin, y, line)
            y -= 13

    pdf.setFont('Helvetica', 8.5)
    pdf.setFillColor(colors.HexColor('#5b636e'))
    pdf.drawString(margin, 40, f'Generated by {shop.name} — Thank you for your business.')
    pdf.save()
    return buffer.getvalue()
