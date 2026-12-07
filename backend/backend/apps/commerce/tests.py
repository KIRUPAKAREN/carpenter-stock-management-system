from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.commerce.models import Invoice, NotificationLog
from apps.customers.models import Customer
from apps.inventory.models import Inventory, Product, ProductCategory
from apps.shops.models import Shop

User = get_user_model()


class CommerceWorkflowTests(APITestCase):
    def setUp(self):
        self.shop = Shop.objects.create(
            name='Oak Workshop', code='oak-workshop', owner_name='Owner',
            phone='9876500000', gst_percentage=Decimal('18'), default_discount_percentage=Decimal('5'),
        )
        self.owner = User.objects.create_user(
            email='owner@oak.test', full_name='Owner', password='StrongPassword!123',
            shop=self.shop, role=User.Role.SHOP_OWNER,
        )
        self.customer = Customer.objects.create(shop=self.shop, name='Customer', phone='9876500001')
        category = ProductCategory.objects.create(shop=self.shop, name='Furniture')
        self.product = Product.objects.create(
            shop=self.shop, category=category, sku='TAB-001', name='Table',
            cost_price=Decimal('1000'), selling_price=Decimal('1500'),
        )
        self.inventory = Inventory.objects.create(
            shop=self.shop, product=self.product, quantity_on_hand=Decimal('10'), reorder_level=Decimal('2'),
        )
        self.client.force_authenticate(self.owner)

    def test_sale_deducts_stock_and_creates_invoice(self):
        response = self.client.post(reverse('commerce:sale-list'), {
            'customer': self.customer.id,
            'sale_number': 'SALE-001',
            'sale_date': '2026-12-05',
            'status': 'paid',
            'paid_amount': '1425.00',
            'items': [{
                'product': self.product.id,
                'quantity': '2',
                'unit_price': '1500.00',
                'discount_percentage': '0',
            }],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.inventory.refresh_from_db()
        self.assertEqual(self.inventory.quantity_on_hand, Decimal('8.00'))
        self.assertTrue(Invoice.objects.filter(sale__sale_number='SALE-001', shop=self.shop).exists())

    def test_invoice_sms_without_credentials_is_logged_as_failed(self):
        sale_response = self.client.post(reverse('commerce:sale-list'), {
            'customer': self.customer.id,
            'sale_number': 'SALE-NOTIFY',
            'sale_date': '2026-12-05',
            'status': 'paid',
            'paid_amount': '1770.00',
            'items': [{
                'product': self.product.id,
                'quantity': '1',
                'unit_price': '1500.00',
                'discount_percentage': '0',
            }],
        }, format='json')
        self.assertEqual(sale_response.status_code, 201, sale_response.data)
        invoice = Invoice.objects.get(sale__sale_number='SALE-NOTIFY')

        response = self.client.post(
            f'/api/v1/commerce/invoices/{invoice.pk}/send/',
            {'channel': 'sms'},
            format='json',
        )
        self.assertEqual(response.status_code, 502)
        log = NotificationLog.objects.get(pk=response.data['id'])
        self.assertEqual(log.status, NotificationLog.Status.FAILED)
        self.assertIn('TWILIO', log.provider_response)
