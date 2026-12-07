from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.commerce.models import Invoice, Quotation, ReturnRequest
from apps.customers.models import Customer
from apps.employees.models import Employee
from apps.shops.models import Shop

User = get_user_model()


class FrontendBackendWorkflowTests(TestCase):
    """End-to-end integration tests for all teammate UI routes, forms, and workflows."""

    def setUp(self):
        self.shop = Shop.objects.create(
            name='Adapter Shop',
            code='adapter-shop',
            owner_name='Owner',
            phone='9876500000',
            gst_number='27ABCDE1234F1Z5',
            gst_percentage=Decimal('18.00'),
        )
        self.other_shop = Shop.objects.create(
            name='Other Shop',
            code='other-shop',
            owner_name='Other Owner',
            phone='9876509999',
            gst_number='29ABCDE1234F1Z9',
        )
        self.owner = User.objects.create_user(
            email='adapter-owner@example.com',
            full_name='Owner',
            password='StrongPassword!123',
            shop=self.shop,
            role=User.Role.SHOP_OWNER,
        )
        self.other_owner = User.objects.create_user(
            email='other-owner@example.com',
            full_name='Other Owner',
            password='StrongPassword!123',
            shop=self.other_shop,
            role=User.Role.SHOP_OWNER,
        )

    def test_public_auth_and_pwa_pages_render(self):
        for url in [
            reverse('accounts:index'),
            reverse('accounts:owner_login'),
            reverse('accounts:owner_register'),
            reverse('accounts:customer_login'),
            reverse('accounts:customer_register'),
            reverse('manifest'),
            reverse('service_worker'),
            reverse('offline'),
        ]:
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200, f'Failed URL: {url}')

    def test_superuser_visiting_root_or_login_sees_frontend_ui(self):
        superuser = User.objects.create_superuser(
            email='super@example.com',
            full_name='Super Admin',
            password='StrongPassword!123',
        )
        self.client.force_login(superuser)
        self.assertRedirects(self.client.get('/'), reverse('accounts:index'))
        self.assertEqual(self.client.get(reverse('accounts:index')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts:owner_login')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts:owner_register')).status_code, 200)

    def test_owner_and_customer_registration_and_role_access(self):
        # Register new shop owner via UI form
        reg_res = self.client.post(
            reverse('accounts:owner_register'),
            {
                'owner_name': 'Karthik Sharma',
                'shop_name': 'Sharma Woodworks',
                'email': 'karthik@sharmawood.com',
                'phone_number': '+919876511111',
                'gst_number': '33ABCDE1234F1Z2',
                'shop_address': '12 Timber Market, Madurai',
                'password': 'StrongPassword!999',
                'confirm_password': 'StrongPassword!999',
            },
        )
        self.assertRedirects(reg_res, reverse('accounts:owner_dashboard'))
        self.assertEqual(self.client.get(reverse('shop:index')).status_code, 200)

        # Logout and register a customer linked to that shop
        self.client.post(reverse('accounts:logout'))
        new_shop = Shop.objects.get(gst_number='33ABCDE1234F1Z2')
        cust_res = self.client.post(
            reverse('accounts:customer_register'),
            {
                'shop': new_shop.id,
                'customer_name': 'Meena Iyer',
                'email': 'meena@customer.com',
                'phone_number': '+919876522222',
                'password': 'StrongPassword!999',
                'confirm_password': 'StrongPassword!999',
            },
        )
        self.assertRedirects(cust_res, reverse('accounts:customer_dashboard'))

        # Customer is blocked from owner-only pages (403)
        for forbidden_url in [
            reverse('accounts:owner_dashboard'),
            reverse('shop:index'),
            reverse('customers:index'),
            reverse('employees:index'),
            reverse('sales:index'),
            reverse('invoices:index'),
        ]:
            self.assertEqual(self.client.get(forbidden_url).status_code, 403, forbidden_url)

    def test_shop_profile_update_persists(self):
        self.client.force_login(self.owner)
        res = self.client.post(
            reverse('shop:index'),
            {
                'shop_name': 'Adapter Woodcraft Updated',
                'owner_name': 'Ravi Owner',
                'phone_number': '9876500001',
                'email': 'shop@adapter.com',
                'gst_number': '27ABCDE1234F1Z5',
                'gst_percentage': '12.00',
                'default_discount_percentage': '5.00',
                'city': 'Chennai',
                'shop_address': '45 Carpenter Street, Chennai',
            },
        )
        self.assertRedirects(res, reverse('shop:index'))
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.name, 'Adapter Woodcraft Updated')
        self.assertEqual(self.shop.gst_percentage, Decimal('12.00'))
        self.assertEqual(self.shop.default_discount_percentage, Decimal('5.00'))

    def test_customer_employee_create_edit_toggle_and_delete(self):
        self.client.force_login(self.owner)

        # Customer add, search, edit, delete
        res = self.client.post(
            reverse('customers:index'),
            {
                'action': 'save',
                'name': 'Ravi Customer',
                'phone_number': '9876500100',
                'email': 'ravi@example.com',
                'address': 'Chennai',
                'notes': 'Regular',
            },
        )
        self.assertRedirects(res, reverse('customers:index'))
        customer = Customer.objects.get(shop=self.shop, phone='9876500100')

        search_res = self.client.get(f"{reverse('customers:index')}?search=9876500100")
        self.assertContains(search_res, 'Ravi Customer')

        res = self.client.post(
            reverse('customers:index'),
            {
                'action': 'save',
                'id': customer.id,
                'name': 'Ravi Updated',
                'phone_number': '9876500100',
                'email': 'ravi@example.com',
                'address': 'Coimbatore',
                'notes': 'Updated',
            },
        )
        self.assertRedirects(res, reverse('customers:index'))
        customer.refresh_from_db()
        self.assertEqual(customer.name, 'Ravi Updated')
        self.assertEqual(customer.address, 'Coimbatore')

        # Employee add (including one without phone), edit, toggle status, delete
        res = self.client.post(
            reverse('employees:index'),
            {
                'action': 'save',
                'name': 'Velu Carpenter',
                'role': 'Senior Carpenter',
                'phone_number': '9876500200',
                'email': 'velu@example.com',
                'address': 'Chennai',
                'status': 'active',
                'notes': 'Woodwork',
            },
        )
        self.assertRedirects(res, reverse('employees:index'))
        employee = Employee.objects.get(shop=self.shop, phone='9876500200')
        self.assertEqual(employee.full_name, 'Velu Carpenter')
        self.assertEqual(employee.role, 'Senior Carpenter')

        # Second employee without phone number succeeds cleanly
        self.client.post(
            reverse('employees:index'),
            {'action': 'save', 'name': 'Apprentice One', 'role': 'Helper', 'status': 'active'},
        )
        self.client.post(
            reverse('employees:index'),
            {'action': 'save', 'name': 'Apprentice Two', 'role': 'Helper', 'status': 'active'},
        )
        self.assertEqual(Employee.objects.for_shop(self.shop).count(), 3)

        self.client.post(
            reverse('employees:index'),
            {'action': 'toggle_status', 'id': employee.id},
        )
        employee.refresh_from_db()
        self.assertFalse(employee.is_active)

        # Delete customer without documents removes record
        self.client.post(
            reverse('customers:index'),
            {'action': 'delete', 'id': customer.id},
        )
        self.assertFalse(Customer.objects.filter(pk=customer.id).exists())

    def test_quotation_invoice_totals_conversion_pdf_and_whatsapp(self):
        self.client.force_login(self.owner)
        customer = Customer.objects.create(shop=self.shop, name='Arun', phone='9876500300')

        response = self.client.post(
            reverse('sales:index'),
            {
                'customer_id': customer.id,
                'document_date': '2026-12-05',
                'valid_until': '2026-12-20',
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
            },
        )
        self.assertEqual(response.status_code, 302)
        quotation = Quotation.objects.get(shop=self.shop)
        self.assertTrue(quotation.quotation_number.startswith('QT-'))
        self.assertEqual(quotation.subtotal, Decimal('10500.00'))
        self.assertEqual(quotation.discount_amount, Decimal('100.00'))
        self.assertEqual(quotation.gst_amount, Decimal('1872.00'))
        self.assertEqual(quotation.total_amount, Decimal('12272.00'))
        self.assertEqual(quotation.created_by, self.owner)

        # Convert quotation to invoice -> original quotation preserved, linked invoice created
        conv_res = self.client.post(f'/quotations/{quotation.id}/convert/')
        self.assertEqual(conv_res.status_code, 302)
        quotation.refresh_from_db()
        self.assertEqual(quotation.status, Quotation.Status.ACCEPTED)
        invoice = Invoice.objects.get(shop=self.shop, quotation=quotation)
        self.assertTrue(invoice.invoice_number.startswith('INV-'))
        self.assertEqual(invoice.total_amount, quotation.total_amount)
        self.assertEqual(invoice.items.count(), 2)

        # Converting again does NOT create a duplicate invoice
        self.client.post(reverse('sales:convert', kwargs={'pk': quotation.id}))
        self.assertEqual(Invoice.objects.filter(shop=self.shop, quotation=quotation).count(), 1)

        # Deleting a customer who has saved quotations/invoices safely archives instead of crashing
        self.client.post(reverse('customers:index'), {'action': 'delete', 'id': customer.id})
        customer.refresh_from_db()
        self.assertFalse(customer.is_active)

        # Download PDF returns valid PDF bytes
        pdf_res = self.client.get(reverse('invoices:pdf', kwargs={'pk': invoice.id}))
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res['Content-Type'], 'application/pdf')
        self.assertTrue(pdf_res.content.startswith(b'%PDF-'))

        # Invoice detail view exposes saved invoice number and customer's WhatsApp link
        inv_page = self.client.get(f"{reverse('invoices:index')}?view={invoice.id}")
        self.assertContains(inv_page, invoice.invoice_number)
        self.assertContains(inv_page, 'https://wa.me/9876500300?text=')

        # Payment status update works
        self.client.post(
            reverse('invoices:index'),
            {'action': 'update_payment', 'document_id': invoice.id, 'payment_status': 'paid'},
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.payment_status, Invoice.PaymentStatus.PAID)
        self.assertEqual(invoice.paid_amount, invoice.total_amount)

        # Owner dashboard shows accurate counts and recent documents
        dash_res = self.client.get(reverse('accounts:owner_dashboard'))
        self.assertEqual(dash_res.status_code, 200)
        self.assertContains(dash_res, quotation.quotation_number)
        self.assertContains(dash_res, invoice.invoice_number)

    def test_invoice_direct_creation_edit_and_customer_portal_isolation(self):
        self.client.force_login(self.owner)
        cust_a_user = User.objects.create_user(
            email='custa@example.com',
            full_name='Customer A',
            password='StrongPassword!123',
            phone='9876500400',
            shop=self.shop,
            role=User.Role.CUSTOMER,
        )
        cust_a = Customer.objects.create(
            shop=self.shop, user=cust_a_user, name='Customer A', phone='9876500400'
        )
        cust_b_user = User.objects.create_user(
            email='custb@example.com',
            full_name='Customer B',
            password='StrongPassword!123',
            phone='9876500401',
            shop=self.shop,
            role=User.Role.CUSTOMER,
        )
        cust_b = Customer.objects.create(
            shop=self.shop, user=cust_b_user, name='Customer B', phone='9876500401'
        )

        # Create invoice for Customer A
        response = self.client.post(
            reverse('invoices:index'),
            {
                'customer_id': cust_a.id,
                'document_date': '2026-12-05',
                'gst_rate': '18',
                'discount_amount': '50',
                'items-TOTAL_FORMS': '1',
                'items-0-description': 'Table repair',
                'items-0-quantity': '1',
                'items-0-rate': '1000',
            },
        )
        self.assertEqual(response.status_code, 302)
        inv_a = Invoice.objects.get(shop=self.shop, customer=cust_a)
        self.assertEqual(inv_a.subtotal, Decimal('1000.00'))
        self.assertEqual(inv_a.discount_amount, Decimal('50.00'))
        self.assertEqual(inv_a.gst_amount, Decimal('171.00'))
        self.assertEqual(inv_a.total_amount, Decimal('1121.00'))

        # Create invoice for Customer B
        self.client.post(
            reverse('invoices:index'),
            {
                'customer_id': cust_b.id,
                'document_date': '2026-12-05',
                'gst_rate': '18',
                'discount_amount': '0',
                'items-TOTAL_FORMS': '1',
                'items-0-description': 'Door polish',
                'items-0-quantity': '1',
                'items-0-rate': '2000',
            },
        )
        inv_b = Invoice.objects.get(shop=self.shop, customer=cust_b)

        # Log in as Customer A -> sees inv_a ONLY, cannot see or download inv_b
        self.client.logout()
        self.client.force_login(cust_a_user)
        portal_res = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertEqual(portal_res.status_code, 200)
        self.assertContains(portal_res, inv_a.invoice_number)
        self.assertNotContains(portal_res, inv_b.invoice_number)

        self.assertEqual(
            self.client.get(reverse('invoices:pdf', kwargs={'pk': inv_a.id})).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse('invoices:pdf', kwargs={'pk': inv_b.id})).status_code,
            404,
        )

        # Customer A submits return request
        ret_res = self.client.post(
            reverse('accounts:customer_dashboard'),
            {'invoice_id': inv_a.id, 'reason': 'Minor polish touch-up needed'},
        )
        self.assertRedirects(ret_res, reverse('accounts:customer_dashboard'))
        self.assertTrue(
            ReturnRequest.objects.filter(shop=self.shop, customer=cust_a).exists()
        )

        # Cross-shop owner isolation on UI routes
        self.client.logout()
        self.client.force_login(self.other_owner)
        self.assertEqual(
            self.client.get(reverse('invoices:pdf', kwargs={'pk': inv_a.id})).status_code,
            404,
        )
        self.assertNotContains(
            self.client.get(reverse('invoices:index')),
            inv_a.invoice_number,
        )
