from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.customers.models import Customer
from apps.employees.models import Employee
from apps.inventory.models import Inventory, Product, ProductCategory
from apps.shops.models import Shop

User = get_user_model()


class Task2ModelsTests(TestCase):
    """Verifies Day 1 database models, constraints, timestamps, and shop isolation."""

    def setUp(self):
        self.shop_a = Shop.objects.create(
            name='Oak & Chisel Carpentry',
            code='oak-chisel',
            owner_name='Ravi Kumar',
            phone='+919876543210',
            city='Chennai',
        )
        self.shop_b = Shop.objects.create(
            name='Teak Craft Studio',
            code='teak-craft',
            owner_name='Suresh Nair',
            phone='+919876543211',
            city='Bengaluru',
        )

    def test_custom_user_password_hashing_and_shop_validation(self):
        owner = User.objects.create_user(
            email='ravi@oakchisel.com',
            full_name='Ravi Kumar',
            password='StrongPassword!2026',
            shop=self.shop_a,
            role=User.Role.SHOP_OWNER,
        )
        self.assertNotEqual(owner.password, 'StrongPassword!2026')
        self.assertTrue(owner.check_password('StrongPassword!2026'))
        self.assertTrue(owner.is_shop_owner)
        self.assertIsNotNone(owner.created_at)
        self.assertIsNotNone(owner.updated_at)

        with self.assertRaises(ValidationError):
            User.objects.create_user(
                email='orphan@example.com',
                full_name='Orphan Staff',
                password='StrongPassword!2026',
                role=User.Role.STAFF,
            )

    def test_per_shop_uniqueness_allows_same_codes_across_different_shops(self):
        cat_a = ProductCategory.objects.create(shop=self.shop_a, name='Plywood')
        cat_b = ProductCategory.objects.create(shop=self.shop_b, name='Plywood')

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductCategory.objects.create(shop=self.shop_a, name='plywood')

        prod_a = Product.objects.create(
            shop=self.shop_a,
            category=cat_a,
            sku='PLY-18MM',
            name='18mm Marine Plywood',
            unit=Product.Unit.SHEET,
            cost_price=Decimal('1800.00'),
            selling_price=Decimal('2250.00'),
        )
        prod_b = Product.objects.create(
            shop=self.shop_b,
            category=cat_b,
            sku='PLY-18MM',
            name='18mm BWR Plywood',
            unit=Product.Unit.SHEET,
            cost_price=Decimal('1750.00'),
            selling_price=Decimal('2150.00'),
        )
        self.assertNotEqual(prod_a.pk, prod_b.pk)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Product.objects.create(
                    shop=self.shop_a,
                    category=cat_a,
                    sku='PLY-18MM',
                    name='Duplicate SKU in Shop A',
                    cost_price=Decimal('100.00'),
                    selling_price=Decimal('120.00'),
                )

        Customer.objects.create(shop=self.shop_a, name='Arun', phone='9000011111')
        Customer.objects.create(shop=self.shop_b, name='Arun', phone='9000011111')

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Customer.objects.create(shop=self.shop_a, name='Duplicate Phone', phone='9000011111')

    def test_cross_shop_foreign_keys_are_rejected(self):
        user_b = User.objects.create_user(
            email='staff@teakcraft.com',
            full_name='Meena',
            password='StrongPassword!2026',
            shop=self.shop_b,
            role=User.Role.STAFF,
        )
        cat_b = ProductCategory.objects.create(shop=self.shop_b, name='Timber')
        prod_b = Product.objects.create(
            shop=self.shop_b,
            category=cat_b,
            sku='TMB-001',
            name='Burma Teak Plank',
            unit=Product.Unit.CFT,
            cost_price=Decimal('4500.00'),
            selling_price=Decimal('5500.00'),
        )

        with self.assertRaises(ValidationError):
            Employee.objects.create(
                shop=self.shop_a,
                user=user_b,
                employee_code='EMP-01',
                full_name='Meena',
                phone='9111122222',
                joining_date=date(2026, 1, 10),
            )

        with self.assertRaises(ValidationError):
            Product.objects.create(
                shop=self.shop_a,
                category=cat_b,
                sku='TMB-002',
                name='Cross-shop Category Product',
                cost_price=Decimal('100.00'),
                selling_price=Decimal('150.00'),
            )

        with self.assertRaises(ValidationError):
            Inventory.objects.create(
                shop=self.shop_a,
                product=prod_b,
                quantity_on_hand=Decimal('10.00'),
            )

    def test_inventory_low_stock_and_for_shop_isolation(self):
        cat_a = ProductCategory.objects.create(shop=self.shop_a, name='Hardware')
        cat_b = ProductCategory.objects.create(shop=self.shop_b, name='Hardware')
        prod_a = Product.objects.create(
            shop=self.shop_a,
            category=cat_a,
            sku='HNG-01',
            name='Soft Close Hinge',
            unit=Product.Unit.PIECE,
            cost_price=Decimal('120.00'),
            selling_price=Decimal('180.00'),
        )
        prod_b = Product.objects.create(
            shop=self.shop_b,
            category=cat_b,
            sku='HNG-02',
            name='Brass Hinge',
            unit=Product.Unit.PIECE,
            cost_price=Decimal('200.00'),
            selling_price=Decimal('280.00'),
        )
        inv_a = Inventory.objects.create(
            shop=self.shop_a,
            product=prod_a,
            quantity_on_hand=Decimal('4.00'),
            reorder_level=Decimal('5.00'),
        )
        Inventory.objects.create(
            shop=self.shop_b,
            product=prod_b,
            quantity_on_hand=Decimal('25.00'),
            reorder_level=Decimal('5.00'),
        )

        self.assertTrue(inv_a.is_low_stock)
        self.assertEqual(list(Product.objects.for_shop(self.shop_a)), [prod_a])
        self.assertEqual(list(Product.objects.for_shop(self.shop_b)), [prod_b])
        self.assertEqual(Product.objects.for_shop(None).count(), 0)
