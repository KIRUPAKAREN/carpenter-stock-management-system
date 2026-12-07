from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.customers.models import Customer
from apps.employees.models import Employee
from apps.inventory.models import Inventory, Product, ProductCategory
from apps.shops.models import Shop

User = get_user_model()


class MultiShopIsolationAndAPITests(APITestCase):
    """Verifies multi-shop data isolation, parameter tampering protection, and RBAC across all APIs."""

    def setUp(self):
        self.shop_a = Shop.objects.create(
            name='Oak & Chisel',
            code='oak-chisel',
            owner_name='Ravi',
            phone='9876543210',
            city='Chennai',
        )
        self.shop_b = Shop.objects.create(
            name='Teak Craft',
            code='teak-craft',
            owner_name='Suresh',
            phone='9876543211',
            city='Bengaluru',
        )

        self.owner_a = User.objects.create_user(
            email='owner_a@oak.com',
            full_name='Ravi Owner',
            password='Password@123',
            shop=self.shop_a,
            role=User.Role.SHOP_OWNER,
        )
        self.manager_a = User.objects.create_user(
            email='manager_a@oak.com',
            full_name='Kiran Manager',
            password='Password@123',
            shop=self.shop_a,
            role=User.Role.MANAGER,
        )
        self.staff_a = User.objects.create_user(
            email='staff_a@oak.com',
            full_name='Mani Staff',
            password='Password@123',
            shop=self.shop_a,
            role=User.Role.STAFF,
        )
        self.owner_b = User.objects.create_user(
            email='owner_b@teak.com',
            full_name='Suresh Owner',
            password='Password@123',
            shop=self.shop_b,
            role=User.Role.SHOP_OWNER,
        )

        # Shop A records
        self.emp_a = Employee.objects.create(
            shop=self.shop_a,
            employee_code='OAK-01',
            full_name='Velu',
            phone='9000000001',
            joining_date=date(2026, 1, 5),
        )
        self.cust_a = Customer.objects.create(
            shop=self.shop_a,
            name='Anand Homes',
            phone='9100000001',
        )
        self.cat_a = ProductCategory.objects.create(shop=self.shop_a, name='Plywood')
        self.prod_a = Product.objects.create(
            shop=self.shop_a,
            category=self.cat_a,
            sku='OAK-PLY-1',
            name='18mm Plywood',
            unit=Product.Unit.SHEET,
            cost_price=Decimal('1500.00'),
            selling_price=Decimal('1950.00'),
        )
        self.inv_a = Inventory.objects.create(
            shop=self.shop_a,
            product=self.prod_a,
            quantity_on_hand=Decimal('3.00'),
            reorder_level=Decimal('5.00'),
        )

        # Shop B records
        self.emp_b = Employee.objects.create(
            shop=self.shop_b,
            employee_code='TEK-01',
            full_name='Babu',
            phone='9000000002',
            joining_date=date(2026, 1, 6),
        )
        self.cust_b = Customer.objects.create(
            shop=self.shop_b,
            name='Prestige Builders',
            phone='9100000002',
        )
        self.cat_b = ProductCategory.objects.create(shop=self.shop_b, name='Timber')
        self.prod_b = Product.objects.create(
            shop=self.shop_b,
            category=self.cat_b,
            sku='TEK-TMB-1',
            name='Teak Beam',
            unit=Product.Unit.CFT,
            cost_price=Decimal('4000.00'),
            selling_price=Decimal('5200.00'),
        )
        self.inv_b = Inventory.objects.create(
            shop=self.shop_b,
            product=self.prod_b,
            quantity_on_hand=Decimal('1.00'),
            reorder_level=Decimal('10.00'),
        )

    def test_unauthenticated_requests_rejected_on_all_resource_endpoints(self):
        endpoints = [
            reverse('shops:my-shop'),
            reverse('employees:employee-list'),
            reverse('customers:customer-list'),
            reverse('inventory:category-list'),
            reverse('inventory:product-list'),
            reverse('inventory:stock-list'),
        ]
        for url in endpoints:
            self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

    def test_shop_a_cannot_read_update_or_delete_shop_b_records(self):
        self.client.force_authenticate(user=self.owner_a)

        # List isolation (even with ?shop=shop_b.id parameter tampering)
        checks = [
            (reverse('employees:employee-list'), self.emp_a.id, self.emp_b.id),
            (reverse('customers:customer-list'), self.cust_a.id, self.cust_b.id),
            (reverse('inventory:category-list'), self.cat_a.id, self.cat_b.id),
            (reverse('inventory:product-list'), self.prod_a.id, self.prod_b.id),
            (reverse('inventory:stock-list'), self.inv_a.id, self.inv_b.id),
        ]
        for list_url, expected_id, forbidden_id in checks:
            res = self.client.get(f'{list_url}?shop={self.shop_b.id}')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            returned_ids = {item['id'] for item in res.data['results']}
            self.assertIn(expected_id, returned_ids)
            self.assertNotIn(forbidden_id, returned_ids)

        # Detail / Update / Delete blocked across shops (returns 404)
        forbidden_details = [
            reverse('employees:employee-detail', kwargs={'pk': self.emp_b.pk}),
            reverse('customers:customer-detail', kwargs={'pk': self.cust_b.pk}),
            reverse('inventory:category-detail', kwargs={'pk': self.cat_b.pk}),
            reverse('inventory:product-detail', kwargs={'pk': self.prod_b.pk}),
            reverse('inventory:stock-detail', kwargs={'pk': self.inv_b.pk}),
        ]
        for detail_url in forbidden_details:
            self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(
                self.client.patch(detail_url, {'name': 'Tampered'}, format='json').status_code,
                status.HTTP_404_NOT_FOUND,
            )
            self.assertEqual(self.client.delete(detail_url).status_code, status.HTTP_404_NOT_FOUND)

    def test_client_supplied_shop_id_and_cross_shop_fks_are_blocked(self):
        self.client.force_authenticate(user=self.owner_a)

        # Client tries to pass shop=shop_b.id when creating a customer -> forced to shop_a
        cust_res = self.client.post(
            reverse('customers:customer-list'),
            {
                'shop': self.shop_b.id,
                'name': 'Sri Interiors',
                'phone': '9222233333',
            },
            format='json',
        )
        self.assertEqual(cust_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(cust_res.data['shop'], self.shop_a.id)

        # Client tries to link Shop B's category when creating a Product in Shop A -> 400
        bad_product = self.client.post(
            reverse('inventory:product-list'),
            {
                'category': self.cat_b.id,
                'sku': 'CROSS-01',
                'name': 'Cross Shop Product',
                'cost_price': '100.00',
                'selling_price': '150.00',
            },
            format='json',
        )
        self.assertEqual(bad_product.status_code, status.HTTP_400_BAD_REQUEST)

        # Client tries to link Shop B's product when creating Inventory in Shop A -> 400
        bad_inventory = self.client.post(
            reverse('inventory:stock-list'),
            {
                'product': self.prod_b.id,
                'quantity_on_hand': '5.00',
            },
            format='json',
        )
        self.assertEqual(bad_inventory.status_code, status.HTTP_400_BAD_REQUEST)

        # Client tries to link Shop B's user when creating Employee in Shop A -> 400
        bad_employee = self.client.post(
            reverse('employees:employee-list'),
            {
                'user': self.owner_b.id,
                'employee_code': 'OAK-99',
                'full_name': 'Cross User',
                'phone': '9333344444',
                'joining_date': '2026-02-01',
            },
            format='json',
        )
        self.assertEqual(bad_employee.status_code, status.HTTP_400_BAD_REQUEST)

    def test_role_permissions_staff_vs_manager_vs_owner(self):
        # Staff can read products/inventory/customers/my-shop, cannot write, cannot view employees
        self.client.force_authenticate(user=self.staff_a)
        self.assertEqual(self.client.get(reverse('shops:my-shop')).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(reverse('customers:customer-list')).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(reverse('inventory:product-list')).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(reverse('employees:employee-list')).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.post(
                reverse('customers:customer-list'),
                {'name': 'Blocked', 'phone': '9444455555'},
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Manager can view/create employees & stock, cannot edit shop profile
        self.client.force_authenticate(user=self.manager_a)
        self.assertEqual(self.client.get(reverse('employees:employee-list')).status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.patch(reverse('shops:my-shop'), {'city': 'Coimbatore'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Owner can update own shop profile (and never touches Shop B)
        self.client.force_authenticate(user=self.owner_a)
        shop_res = self.client.patch(reverse('shops:my-shop'), {'city': 'Coimbatore'}, format='json')
        self.assertEqual(shop_res.status_code, status.HTTP_200_OK)
        self.assertEqual(shop_res.data['id'], self.shop_a.id)
        self.shop_b.refresh_from_db()
        self.assertEqual(self.shop_b.city, 'Bengaluru')

    def test_low_stock_filter_remains_shop_isolated(self):
        self.client.force_authenticate(user=self.owner_a)
        res = self.client.get(f"{reverse('inventory:stock-list')}?low_stock=true")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        returned_ids = {item['id'] for item in res.data['results']}
        self.assertEqual(returned_ids, {self.inv_a.id})
