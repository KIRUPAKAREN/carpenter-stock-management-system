import base64
import json
from decimal import Decimal
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.mixins import ShopScopedModelViewSet
from apps.inventory.models import Inventory, Product
from apps.inventory.services import deduct_invoice_stock
from apps.commerce.models import Invoice, InvoiceItem, NotificationLog, Purchase, PurchaseItem, Quotation, QuotationItem, ReturnRequest, Sale, SaleItem, Vendor
from apps.commerce.serializers import (
    InvoiceSerializer, NotificationLogSerializer, PurchaseSerializer, QuotationSerializer,
    ReturnRequestSerializer, SaleSerializer, VendorSerializer,
)


TWO_PLACES = Decimal('0.01')


def money(value):
    return value.quantize(TWO_PLACES)


def calculate(subtotal, discount_percentage, gst_percentage):
    subtotal = Decimal(subtotal or 0)
    discount = subtotal * Decimal(discount_percentage or 0) / Decimal('100')
    taxable = subtotal - discount
    gst = taxable * Decimal(gst_percentage or 0) / Decimal('100')
    return money(subtotal), money(discount), money(gst), money(taxable + gst)


class VendorViewSet(ShopScopedModelViewSet):
    queryset = Vendor.objects.all()
    serializer_class = VendorSerializer


class PurchaseViewSet(ShopScopedModelViewSet):
    queryset = Purchase.objects.select_related('shop', 'vendor').prefetch_related('items').all()
    serializer_class = PurchaseSerializer

    def create(self, request, *args, **kwargs):
        items_data = request.data.get('items', [])
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not items_data:
            return Response({'items': 'At least one purchase item is required.'}, status=400)

        with transaction.atomic():
            subtotal = Decimal('0')
            clean_items = []
            for item in items_data:
                product_record = Inventory.objects.select_related('product').select_for_update().get(product_id=item['product'])
                if product_record.shop_id != request.user.shop_id:
                    return Response({'items': 'A product does not belong to your shop.'}, status=400)
                quantity = Decimal(str(item['quantity']))
                unit_cost = Decimal(str(item['unit_cost']))
                if quantity <= 0:
                    return Response({'items': 'Purchase quantities must be greater than zero.'}, status=400)
                line_total = money(quantity * unit_cost)
                subtotal += line_total
                clean_items.append((product_record.product, quantity, unit_cost, line_total))

            gst_percentage = request.user.shop.gst_percentage
            _, discount, gst, total = calculate(subtotal, 0, gst_percentage)
            purchase = Purchase.objects.create(
                shop=request.user.shop,
                vendor=serializer.validated_data['vendor'],
                purchase_number=serializer.validated_data['purchase_number'],
                purchase_date=serializer.validated_data['purchase_date'],
                reference_number=serializer.validated_data.get('reference_number', ''),
                status=Purchase.Status.RECEIVED,
                notes=serializer.validated_data.get('notes', ''),
                subtotal=money(subtotal), discount_amount=discount, gst_amount=gst, total_amount=total,
            )
            for product, quantity, unit_cost, line_total in clean_items:
                PurchaseItem.objects.create(purchase=purchase, product=product, quantity=quantity, unit_cost=unit_cost, line_total=line_total)
                inventory = Inventory.objects.select_for_update().get(product=product)
                inventory.quantity_on_hand = money(inventory.quantity_on_hand + quantity)
                inventory.last_restocked_at = timezone.now()
                inventory.save(update_fields=['quantity_on_hand', 'last_restocked_at', 'updated_at'])

        return Response(PurchaseSerializer(purchase).data, status=status.HTTP_201_CREATED)


class QuotationViewSet(ShopScopedModelViewSet):
    queryset = Quotation.objects.select_related('shop', 'customer').prefetch_related('items').all()
    serializer_class = QuotationSerializer

    def create(self, request, *args, **kwargs):
        items_data = request.data.get('items', [])
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not items_data:
            return Response({'items': 'At least one quotation item is required.'}, status=400)
        with transaction.atomic():
            subtotal = Decimal('0')
            clean_items = []
            for item in items_data:
                product = None
                product_id = item.get('product')
                if product_id:
                    from apps.inventory.models import Product
                    product = Product.objects.select_for_update().filter(shop=request.user.shop, pk=product_id).first()
                    if not product:
                        return Response({'items': 'A product does not belong to your shop.'}, status=400)
                quantity = Decimal(str(item['quantity']))
                unit_price = Decimal(str(item.get('unit_price', product.selling_price if product else '0')))
                item_discount = Decimal(str(item.get('discount_percentage', request.data.get('discount_percentage', 0))))
                if quantity <= 0:
                    return Response({'items': 'Quotation quantities must be greater than zero.'}, status=400)
                line = quantity * unit_price * (Decimal('1') - item_discount / Decimal('100'))
                line = money(line)
                subtotal += line
                description = str(item.get('description', '')).strip()
                clean_items.append((product, description, quantity, unit_price, item_discount, line))

            discount_percentage = Decimal(str(request.data.get('discount_percentage', request.user.shop.default_discount_percentage)))
            gst_percentage = Decimal(str(request.data.get('gst_percentage', request.user.shop.gst_percentage)))
            _, discount, gst, total = calculate(subtotal, discount_percentage, gst_percentage)
            quotation = Quotation.objects.create(
                shop=request.user.shop,
                customer=serializer.validated_data['customer'],
                quotation_number=serializer.validated_data['quotation_number'],
                quotation_date=serializer.validated_data['quotation_date'],
                valid_until=serializer.validated_data.get('valid_until'),
                status=serializer.validated_data.get('status', Quotation.Status.DRAFT),
                discount_percentage=discount_percentage,
                gst_percentage=gst_percentage,
                subtotal=money(subtotal), discount_amount=discount, gst_amount=gst, total_amount=total,
                notes=serializer.validated_data.get('notes', ''),
            )
            for product, description, quantity, unit_price, item_discount, line in clean_items:
                QuotationItem.objects.create(quotation=quotation, product=product, description=description, quantity=quantity, unit_price=unit_price, discount_percentage=item_discount, line_total=line)
        return Response(QuotationSerializer(quotation).data, status=201)

    @action(detail=True, methods=['post'])
    def convert_to_sale(self, request, pk=None):
        quotation = self.get_object()
        with transaction.atomic():
            if quotation.status == Quotation.Status.ACCEPTED and Sale.objects.filter(quotation=quotation).exists():
                return Response({'detail': 'This quotation has already been converted.'}, status=400)
            sale_number = request.data.get('sale_number')
            if not sale_number:
                sale_number = f"SALE-{timezone.now().strftime('%Y%m%d%H%M%S')}"
            sale = Sale.objects.create(
                shop=quotation.shop, customer=quotation.customer, quotation=quotation,
                sale_number=sale_number, sale_date=timezone.now().date(),
                discount_percentage=quotation.discount_percentage, gst_percentage=quotation.gst_percentage,
                subtotal=quotation.subtotal, discount_amount=quotation.discount_amount,
                gst_amount=quotation.gst_amount, total_amount=quotation.total_amount,
            )
            for quotation_item in QuotationItem.objects.select_related('product').filter(quotation=quotation):
                inventory = Inventory.objects.select_for_update().get(product=quotation_item.product)
                if inventory.quantity_on_hand < quotation_item.quantity:
                    raise serializers.ValidationError({'items': f'Insufficient stock for {quotation_item.product.name}.',})
                inventory.quantity_on_hand -= quotation_item.quantity
                inventory.save(update_fields=['quantity_on_hand', 'updated_at'])
                SaleItem.objects.create(sale=sale, product=quotation_item.product, quantity=quotation_item.quantity,
                                        unit_price=quotation_item.unit_price,
                                        discount_percentage=quotation_item.discount_percentage,
                                        line_total=quotation_item.line_total)
            quotation.status = Quotation.Status.ACCEPTED
            quotation.save(update_fields=['status', 'updated_at'])
            Invoice.objects.create(shop=quotation.shop, sale=sale, invoice_number=f"INV-{sale.sale_number}")
        return Response(SaleSerializer(sale).data, status=201)


class SaleViewSet(ShopScopedModelViewSet):
    queryset = Sale.objects.select_related('shop', 'customer', 'quotation').prefetch_related('items').all()
    serializer_class = SaleSerializer

    def create(self, request, *args, **kwargs):
        items_data = request.data.get('items', [])
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not items_data:
            return Response({'items': 'At least one sale item is required.'}, status=400)
        with transaction.atomic():
            subtotal = Decimal('0')
            clean_items = []
            for item in items_data:
                product = None
                product_id = item.get('product')
                if product_id:
                    from apps.inventory.models import Product
                    product = Product.objects.select_for_update().filter(shop=request.user.shop, pk=product_id).first()
                    if not product:
                        return Response({'items': 'A product does not belong to your shop.'}, status=400)
                quantity = Decimal(str(item['quantity']))
                unit_price = Decimal(str(item.get('unit_price', product.selling_price if product else '0')))
                item_discount = Decimal(str(item.get('discount_percentage', 0)))
                if product:
                    inventory = Inventory.objects.select_for_update().get(product=product)
                    if quantity <= 0 or inventory.quantity_on_hand < quantity:
                        raise serializers.ValidationError({'items': f'Invalid quantity or insufficient stock for {product.name}.'})
                elif quantity <= 0:
                    raise serializers.ValidationError({'items': 'Sale quantities must be greater than zero.'})
                line = money(quantity * unit_price * (Decimal('1') - item_discount / Decimal('100')))
                subtotal += line
                description = str(item.get('description', '')).strip()
                clean_items.append((product, description, quantity, unit_price, item_discount, line))

            discount_percentage = Decimal(str(request.data.get('discount_percentage', request.user.shop.default_discount_percentage)))
            gst_percentage = Decimal(str(request.data.get('gst_percentage', request.user.shop.gst_percentage)))
            _, discount, gst, total = calculate(subtotal, discount_percentage, gst_percentage)
            sale = Sale.objects.create(
                shop=request.user.shop, customer=serializer.validated_data['customer'],
                quotation=serializer.validated_data.get('quotation'), sale_number=serializer.validated_data['sale_number'],
                sale_date=serializer.validated_data['sale_date'], status=serializer.validated_data.get('status', Sale.Status.UNPAID),
                discount_percentage=discount_percentage, gst_percentage=gst_percentage,
                subtotal=money(subtotal), discount_amount=discount, gst_amount=gst, total_amount=total,
                paid_amount=serializer.validated_data.get('paid_amount', 0), notes=serializer.validated_data.get('notes', ''),
            )
            for product, description, quantity, unit_price, item_discount, line in clean_items:
                if product:
                    inventory = Inventory.objects.select_for_update().get(product=product)
                    inventory.quantity_on_hand -= quantity
                    inventory.save(update_fields=['quantity_on_hand', 'updated_at'])
                SaleItem.objects.create(sale=sale, product=product, description=description, quantity=quantity, unit_price=unit_price,
                                        discount_percentage=item_discount, line_total=line)
            Invoice.objects.create(shop=request.user.shop, sale=sale, invoice_number=f"INV-{sale.sale_number}")
        return Response(SaleSerializer(sale).data, status=201)


class InvoiceViewSet(ShopScopedModelViewSet):
    queryset = Invoice.objects.select_related('shop', 'sale', 'sale__customer', 'customer').prefetch_related('sale__items', 'items').all()
    serializer_class = InvoiceSerializer
    http_method_names = ['get', 'post', 'head', 'options']

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        items_data = request.data.get('items', [])
        if not items_data:
            return Response({'items': 'At least one invoice item is required.'}, status=400)

        subtotal = Decimal('0')
        clean_items = []
        for item in items_data:
            product = None
            product_id = item.get('product')
            if product_id:
                product = Product.objects.for_shop(request.user.shop).filter(pk=product_id).first()
                if not product:
                    return Response({'items': 'A product does not belong to your shop.'}, status=400)
            description = str(item.get('description') or (product.name if product else '')).strip()
            quantity = Decimal(str(item['quantity']))
            rate = Decimal(str(item.get('rate', product.selling_price if product else 0)))
            if not description:
                return Response({'items': 'Each invoice item requires a description.'}, status=400)
            if quantity <= 0 or rate < 0:
                return Response({'items': 'Invoice quantities and rates must be valid.'}, status=400)
            line_total = money(quantity * rate)
            subtotal += line_total
            clean_items.append((product, description, quantity, rate, line_total))

        gst_rate = Decimal(str(request.data.get('gst_rate', request.data.get('gst_percentage', 0))))
        discount_amount = Decimal(str(request.data.get('discount_amount', request.data.get('discount_percentage', 0))))
        discount_amount = discount_amount if 'discount_amount' in request.data else subtotal * discount_amount / Decimal('100')
        discount_amount = min(discount_amount, subtotal)
        taxable = subtotal - discount_amount
        gst_amount = taxable * gst_rate / Decimal('100') if taxable > 0 else Decimal('0')
        total = taxable + gst_amount

        customer = serializer.validated_data.get('customer')
        if customer is None:
            customer_id = request.data.get('customer_id') or request.data.get('customer')
            if customer_id:
                from apps.customers.models import Customer
                customer = Customer.objects.for_shop(request.user.shop).filter(pk=customer_id).first()
                if not customer:
                    return Response({'customer': 'Customer does not belong to your shop.'}, status=400)
        if customer is None:
            return Response({'customer': 'A same-shop customer is required.'}, status=400)

        invoice_status = serializer.validated_data.get('status', Invoice.Status.CONFIRMED)
        try:
            with transaction.atomic():
                invoice_number = str(request.data.get('invoice_number') or f"INV-{timezone.now().strftime('%Y%m%d%H%M%S')}")
                invoice = Invoice.objects.create(
                    shop=request.user.shop,
                    customer=customer,
                    invoice_number=invoice_number,
                    invoice_date=serializer.validated_data.get('invoice_date'),
                    due_date=serializer.validated_data.get('due_date'),
                    status=invoice_status,
                    gst_percentage=gst_rate,
                    subtotal=money(subtotal),
                    discount_amount=money(discount_amount),
                    gst_amount=money(gst_amount),
                    total_amount=money(total),
                    payment_status=serializer.validated_data.get('payment_status', Invoice.PaymentStatus.UNPAID),
                    paid_amount=serializer.validated_data.get('paid_amount', 0),
                    notes=serializer.validated_data.get('notes', ''),
                    created_by=request.user,
                )
                for product, description, quantity, rate, line_total in clean_items:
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
        except DjangoValidationError as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            return Response({'detail': msg}, status=400)
        return Response(InvoiceSerializer(invoice).data, status=201)

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        invoice = self.get_object()
        try:
            with transaction.atomic():
                locked = Invoice.objects.select_for_update().get(pk=invoice.pk)
                if locked.status == Invoice.Status.DRAFT:
                    locked.status = Invoice.Status.CONFIRMED
                    locked.save(update_fields=['status', 'updated_at'])
                deducted = deduct_invoice_stock(locked, user=request.user)
        except DjangoValidationError as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            return Response({'detail': msg}, status=400)
        locked.refresh_from_db()
        return Response({'deducted': deducted, 'invoice': InvoiceSerializer(locked).data}, status=200)

    @action(detail=True, methods=['get'], url_path='pdf')
    def pdf(self, request, pk=None):
        invoice = self.get_object()
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
            from io import BytesIO
            buffer = BytesIO()
            pdf = canvas.Canvas(buffer, pagesize=A4)
            pdf.setTitle(invoice.invoice_number)
            pdf.drawString(50, 810, invoice.shop.name)
            pdf.drawString(50, 795, f"GSTIN: {invoice.shop.gst_number or '-'}")
            pdf.drawString(50, 760, f"Invoice: {invoice.invoice_number}")
            customer = invoice.customer or (invoice.sale.customer if invoice.sale_id else None)
            pdf.drawString(50, 745, f"Customer: {customer.name if customer else 'Customer'}")
            y = 710
            items = invoice.items.all()
            if not items.exists() and invoice.sale_id:
                for item in invoice.sale.items.select_related('product'):
                    description = item.description or (item.product.name if item.product_id else 'Work item')
                    pdf.drawString(50, y, f"{description}  x {item.quantity}  {item.unit_price}  {item.line_total}")
                    y -= 22
            else:
                for item in items:
                    pdf.drawString(50, y, f"{item.description}  x {item.quantity}  {item.rate}  {item.line_total}")
                    y -= 22
            subtotal = invoice.subtotal or (invoice.sale.subtotal if invoice.sale_id else 0)
            discount = invoice.discount_amount or (invoice.sale.discount_amount if invoice.sale_id else 0)
            gst = invoice.gst_amount or (invoice.sale.gst_amount if invoice.sale_id else 0)
            total = invoice.total_amount or (invoice.sale.total_amount if invoice.sale_id else 0)
            pdf.drawString(50, y - 20, f"Subtotal: {subtotal}")
            pdf.drawString(50, y - 42, f"Discount: {discount}")
            pdf.drawString(50, y - 64, f"GST: {gst}")
            pdf.drawString(50, y - 86, f"Total: {total}")
            pdf.save()
            response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="{invoice.invoice_number}.pdf"'
            return response
        except ImportError:
            html = f'<html><body><h1>{invoice.invoice_number}</h1><p>Install reportlab to generate PDFs.</p></body></html>'
            return HttpResponse(html, content_type='text/html')

    @action(detail=True, methods=['get'], url_path='whatsapp')
    def whatsapp(self, request, pk=None):
        invoice = self.get_object()
        import urllib.parse
        customer = invoice.customer or (invoice.sale.customer if invoice.sale_id else None)
        phone = ''.join(ch for ch in customer.phone if ch.isdigit()) if customer else ''
        total = invoice.total_amount or (invoice.sale.total_amount if invoice.sale_id else 0)
        text = urllib.parse.quote(f"Invoice {invoice.invoice_number} from {invoice.shop.name}. Total: INR {total}")
        return Response({'url': f'https://wa.me/{phone}?text={text}'})

    @action(detail=True, methods=['post'], url_path='send')
    def send_notification(self, request, pk=None):
        invoice = self.get_object()
        channel = str(request.data.get('channel', 'email')).lower()
        customer = invoice.customer or (invoice.sale.customer if invoice.sale_id else None)
        total = invoice.total_amount or (invoice.sale.total_amount if invoice.sale_id else 0)
        message = f"Invoice {invoice.invoice_number} from {invoice.shop.name}. Total: INR {total}"

        if channel == 'sms':
            recipient = ''.join(ch for ch in customer.phone if ch.isdigit()) if customer else ''
        elif channel == 'whatsapp':
            recipient = ''.join(ch for ch in customer.phone if ch.isdigit()) if customer else ''
        else:
            channel = 'email'
            recipient = customer.email if customer else ''

        log = NotificationLog.objects.create(
            shop=invoice.shop,
            customer=customer,
            invoice=invoice,
            channel=channel,
            recipient=recipient,
            message=message,
        )

        try:
            if channel == 'email':
                if not recipient:
                    raise ValueError('Customer email is missing.')
                from django.core.mail import send_mail
                sent = send_mail(f"Invoice {invoice.invoice_number}", message, settings.DEFAULT_FROM_EMAIL, [recipient], fail_silently=False)
                if sent != 1:
                    raise RuntimeError('Email provider did not accept the message.')
                provider_response = 'Email accepted by configured backend.'

            elif channel == 'sms':
                account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
                auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
                from_number = getattr(settings, 'TWILIO_FROM_NUMBER', '')
                if not all((account_sid, auth_token, from_number, recipient)):
                    raise ValueError('TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER, and customer phone are required.')
                payload = urllib.parse.urlencode({'From': from_number, 'To': recipient, 'Body': message}).encode()
                request_obj = urllib.request.Request(
                    f'https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json',
                    data=payload,
                    method='POST',
                    headers={'Authorization': 'Basic ' + base64.b64encode(f'{account_sid}:{auth_token}'.encode()).decode()},
                )
                with urllib.request.urlopen(request_obj, timeout=15) as response:
                    provider_response = response.read().decode()[:2000]

            else:
                phone_id = getattr(settings, 'WHATSAPP_PHONE_NUMBER_ID', '')
                access_token = getattr(settings, 'WHATSAPP_ACCESS_TOKEN', '')
                if not all((phone_id, access_token, recipient)):
                    raise ValueError('WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_ACCESS_TOKEN, and customer phone are required.')
                payload = json.dumps({'messaging_product':'whatsapp','to':recipient,'type':'text','text':{'body':message}}).encode()
                request_obj = urllib.request.Request(
                    f'https://graph.facebook.com/v22.0/{phone_id}/messages',
                    data=payload,
                    method='POST',
                    headers={'Authorization': f'Bearer {access_token}', 'Content-Type':'application/json'},
                )
                with urllib.request.urlopen(request_obj, timeout=15) as response:
                    provider_response = response.read().decode()[:2000]

            log.status = NotificationLog.Status.SENT
            log.provider_response = provider_response
            log.save(update_fields=['status', 'provider_response', 'updated_at'])
            return Response(NotificationLogSerializer(log).data, status=200)
        except Exception as exc:
            log.status = NotificationLog.Status.FAILED
            log.provider_response = str(exc)
            log.save(update_fields=['status', 'provider_response', 'updated_at'])
            return Response(NotificationLogSerializer(log).data, status=502)


class CustomerPortalView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.role != request.user.Role.CUSTOMER:
            return Response({'detail': 'Customer account required.'}, status=403)
        customer = getattr(request.user, 'customer_profile', None)
        if customer is None:
            return Response({'detail': 'Customer profile is not linked.'}, status=404)
        quotations = Quotation.objects.filter(shop=request.user.shop, customer=customer)
        sales = Sale.objects.filter(shop=request.user.shop, customer=customer)
        invoices = Invoice.objects.filter(shop=request.user.shop, sale__customer=customer)
        returns = ReturnRequest.objects.filter(shop=request.user.shop, customer=customer)
        return Response({
            'customer': {'id': customer.id, 'name': customer.name, 'phone': customer.phone, 'email': customer.email},
            'quotations': [{'id': q.id, 'quotation_number': q.quotation_number, 'status': q.status, 'total_amount': str(q.total_amount)} for q in quotations],
            'sales': [{'id': s.id, 'sale_number': s.sale_number, 'status': s.status, 'total_amount': str(s.total_amount)} for s in sales],
            'invoices': [{'id': i.id, 'invoice_number': i.invoice_number, 'sale_number': i.sale.sale_number, 'total_amount': str(i.sale.total_amount)} for i in invoices],
            'returns': [{'id': r.id, 'reason': r.reason, 'status': r.status} for r in returns],
        })

    def post(self, request):
        if request.user.role != request.user.Role.CUSTOMER:
            return Response({'detail': 'Customer account required.'}, status=403)
        customer = getattr(request.user, 'customer_profile', None)
        if customer is None:
            return Response({'detail': 'Customer profile is not linked.'}, status=404)
        reason = str(request.data.get('reason', '')).strip()
        if not reason:
            return Response({'reason': 'Reason is required.'}, status=400)
        record = ReturnRequest.objects.create(shop=request.user.shop, customer=customer, reason=reason)
        return Response({'id': record.id, 'reason': record.reason, 'status': record.status}, status=201)


class NotificationLogViewSet(ShopScopedModelViewSet):
    queryset = NotificationLog.objects.select_related('shop', 'customer', 'invoice').all()
    serializer_class = NotificationLogSerializer
    http_method_names = ['get', 'head', 'options']


class ReturnRequestViewSet(ShopScopedModelViewSet):
    queryset = ReturnRequest.objects.select_related('shop', 'customer', 'sale').all()
    serializer_class = ReturnRequestSerializer
