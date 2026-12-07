from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.commerce.models import Invoice, Quotation
from apps.customers.models import Customer
from apps.employees.models import Employee
from apps.shops.models import Shop

User = get_user_model()


class FrontendBackendWorkflowTests(TestCase):
    def setUp(self):
        self.shop = Shop.objects.create(name='Adapter Shop', code='adapter-shop', owner_name='Owner', phone='9876500000')
        self.owner = User.objects.create_user(email='adapter-owner@example.com', full_name='Owner', password='StrongPassword!123', shop=self.shop, role=User.Role.SHOP_OWNER)
        self.client.force_login(self.owner)

    def test_customer_employee_create_edit_delete(self):
        response = self.client.post('/customers/', {'name':'Ravi Customer','phone_number':'9876500100','email':'ravi@example.com','address':'Chennai','notes':'Regular'})
        self.assertEqual(response.status_code, 302)
        customer = Customer.objects.get(shop=self.shop, phone='9876500100')

        response = self.client.post('/customers/', {'id':customer.id,'name':'Ravi Updated','phone_number':'9876500100','email':'ravi@example.com','address':'Coimbatore','notes':'Updated'})
        self.assertEqual(response.status_code, 302)
        customer.refresh_from_db()
        self.assertEqual(customer.name, 'Ravi Updated')

        response = self.client.post('/employees/', {'name':'Velu Carpenter','role':'Carpenter','phone_number':'9876500200','email':'velu@example.com','address':'Chennai','notes':'Woodwork'})
        self.assertEqual(response.status_code, 302)
        employee = Employee.objects.get(shop=self.shop, phone='9876500200')
        self.assertEqual(employee.full_name, 'Velu Carpenter')

    def test_quotation_invoice_totals_and_conversion(self):
        customer = Customer.objects.create(shop=self.shop, name='Arun', phone='9876500300')
        response = self.client.post('/sales/', {
            'customer_id': customer.id,
            'document_date': '2026-12-05',
            'gst_rate': '18',
            'discount_amount': '100',
            'notes': 'Interior work',
            'items-TOTAL_FORMS': '2',
            'items-0-description': 'Wardrobe',
            'items-0-quantity': '2',
            'items-0-rate': '5000',
            'items-1-description': 'Delivery',
            'items-1-quantity': '1',
            'items-1-rate': '500',
        })
        self.assertEqual(response.status_code, 302)
        quotation = Quotation.objects.get(shop=self.shop)
        self.assertEqual(quotation.subtotal, Decimal('10500.00'))
        self.assertEqual(quotation.discount_amount, Decimal('100.00'))
        self.assertEqual(quotation.gst_amount, Decimal('1872.00'))
        self.assertEqual(quotation.total_amount, Decimal('12272.00'))

        response = self.client.post(f'/quotations/{quotation.id}/convert/')
        self.assertEqual(response.status_code, 302)
        invoice = Invoice.objects.get(shop=self.shop, customer=customer)
        self.assertEqual(invoice.total_amount, quotation.total_amount)
        self.assertEqual(invoice.items.count(), 2)

    def test_invoice_customer_isolation_and_server_calculation(self):
        customer = Customer.objects.create(shop=self.shop, name='Meena', phone='9876500400')
        response = self.client.post('/invoices/', {
            'customer_id': customer.id,
            'document_date': '2026-12-05',
            'gst_rate': '18',
            'discount_amount': '50',
            'items-TOTAL_FORMS': '1',
            'items-0-description': 'Table repair',
            'items-0-quantity': '1',
            'items-0-rate': '1000',
        })
        self.assertEqual(response.status_code, 302)
        invoice = Invoice.objects.get(shop=self.shop, customer=customer)
        self.assertEqual(invoice.subtotal, Decimal('1000.00'))
        self.assertEqual(invoice.discount_amount, Decimal('50.00'))
        self.assertEqual(invoice.gst_amount, Decimal('171.00'))
        self.assertEqual(invoice.total_amount, Decimal('1121.00'))
