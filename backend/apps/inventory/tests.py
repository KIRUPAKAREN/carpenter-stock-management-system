from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.commerce.models import Invoice, InvoiceItem, Quotation, QuotationItem, Vendor
from apps.commerce.services import convert_quotation_to_invoice
from apps.customers.models import Customer
from apps.inventory.models import (
    Inventory,
    Product,
    ProductCategory,
    ProductionRecord,
    StockMovement,
)
from apps.inventory.services import deduct_invoice_stock, record_production_run, record_stock_in
from apps.shops.models import Shop

User = get_user_model()


class InventoryWorkflowAPITests(APITestCase):
    """API & service-layer verification for Storage, Stock In/Out, Production, Invoices & Isolation."""

    def setUp(self):
        self.shop = Shop.objects.create(
            name='Heritage Woodworks',
            code='heritage-wood',
            owner_name='Arjun Carpenter',
            phone='9876500010',
            gst_percentage=Decimal('18.00'),
            storage_capacity=Decimal('100.00'),
            capacity_measurement_method=Shop.CapacityMethod.PHYSICAL_UNITS,
        )
        self.other_shop = Shop.objects.create(
            name='Rival Millwork',
            code='rival-mill',
            owner_name='Rival Owner',
            phone='9876509990',
        )
        self.owner = User.objects.create_user(
            email='owner@heritage.test',
            full_name='Arjun Carpenter',
            password='StrongPassword!123',
            shop=self.shop,
            role=User.Role.SHOP_OWNER,
        )
        self.other_owner = User.objects.create_user(
            email='owner@rival.test',
            full_name='Rival Owner',
            password='StrongPassword!123',
            shop=self.other_shop,
            role=User.Role.SHOP_OWNER,
        )
        self.customer = Customer.objects.create(shop=self.shop, name='Meera Sharma', phone='9876500022')
        self.vendor = Vendor.objects.create(shop=self.shop, name='Timber Depot', phone='9876500033')
        self.category = ProductCategory.objects.create(shop=self.shop, name='Hardwood')

        self.teak = Product.objects.create(
            shop=self.shop,
            category=self.category,
            sku='RAW-TEAK-01',
            name='Seasoned Teak Plank',
            product_type=Product.ProductType.RAW_MATERIAL,
            unit=Product.Unit.PIECE,
            cost_price=Decimal('400.00'),
            selling_price=Decimal('550.00'),
            default_supplier=self.vendor,
        )
        self.teak_inv = Inventory.objects.create(
            shop=self.shop, product=self.teak, quantity_on_hand=Decimal('0.00'), reorder_level=Decimal('5.00')
        )

        self.polish = Product.objects.create(
            shop=self.shop,
            category=self.category,
            sku='RAW-POL-01',
            name='Wood Polish Satin',
            product_type=Product.ProductType.RAW_MATERIAL,
            unit=Product.Unit.LITRE,
            cost_price=Decimal('600.00'),
            selling_price=Decimal('750.00'),
        )
        self.polish_inv = Inventory.objects.create(
            shop=self.shop, product=self.polish, quantity_on_hand=Decimal('10.00'), reorder_level=Decimal('2.00')
        )

        self.chair = Product.objects.create(
            shop=self.shop,
            category=self.category,
            sku='FIN-CHAIR-01',
            name='Teak Dining Chair',
            product_type=Product.ProductType.FINISHED_PRODUCT,
            unit=Product.Unit.PIECE,
            cost_price=Decimal('1500.00'),
            selling_price=Decimal('2800.00'),
        )
        self.chair_inv = Inventory.objects.create(
            shop=self.shop, product=self.chair, quantity_on_hand=Decimal('0.00'), reorder_level=Decimal('3.00')
        )

        other_category = ProductCategory.objects.create(shop=self.other_shop, name='Other Furniture')
        self.other_product = Product.objects.create(
            shop=self.other_shop,
            category=other_category,
            sku='RIVAL-01',
            name='Rival Cabinet',
            product_type=Product.ProductType.FINISHED_PRODUCT,
            unit=Product.Unit.PIECE,
            cost_price=Decimal('1000.00'),
            selling_price=Decimal('2000.00'),
        )
        Inventory.objects.create(
            shop=self.other_shop, product=self.other_product, quantity_on_hand=Decimal('50.00'), reorder_level=Decimal('5.00')
        )

        self.client.force_authenticate(self.owner)

    def test_1_stock_in_adds_quantity_and_writes_immutable_ledger(self):
        response = self.client.post(
            reverse('inventory:stock-in-api'),
            {
                'product': self.chair.id,
                'vendor': self.vendor.id,
                'quantity': '20',
                'unit': 'pcs',
                'unit_cost': '1450.00',
                'transaction_date': '2026-12-05',
                'supplier_invoice_number': 'SUP-1001',
                'reference_number': 'GRN-01',
                'notes': 'Opening finished batch',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('20.00'))

        movement = StockMovement.objects.get(shop=self.shop, product=self.chair)
        self.assertEqual(movement.direction, StockMovement.Direction.IN)
        self.assertEqual(movement.movement_type, StockMovement.MovementType.PURCHASE_IN)
        self.assertEqual(movement.previous_balance, Decimal('0.00'))
        self.assertEqual(movement.updated_balance, Decimal('20.00'))

        # Verify ledger rows are immutable
        movement.notes = 'Tampered note'
        with self.assertRaises(ValidationError):
            movement.save()

        # Incompatible unit conversion is rejected without altering balance
        bad_res = self.client.post(
            reverse('inventory:stock-in-api'),
            {'product': self.chair.id, 'quantity': '5', 'unit': 'kg', 'unit_cost': '100'},
            format='json',
        )
        self.assertEqual(bad_res.status_code, 400)
        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('20.00'))

    def test_2_quotation_does_not_deduct_stock(self):
        record_stock_in(shop=self.shop, product=self.chair, quantity=Decimal('20'), user=self.owner)

        res = self.client.post(
            reverse('commerce:quotation-list'),
            {
                'customer': self.customer.id,
                'quotation_number': 'QT-INV-001',
                'quotation_date': '2026-12-05',
                'status': Quotation.Status.SENT,
                'items': [
                    {
                        'product': self.chair.id,
                        'description': self.chair.name,
                        'quantity': '4',
                        'unit_price': '2800.00',
                    }
                ],
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('20.00'))
        self.assertFalse(
            StockMovement.objects.filter(
                shop=self.shop, movement_type=StockMovement.MovementType.SALE_OUT
            ).exists()
        )

    def test_3_confirmed_invoice_deducts_stock_and_test_4_prevents_duplicate_deduction(self):
        record_stock_in(shop=self.shop, product=self.chair, quantity=Decimal('20'), user=self.owner)

        res = self.client.post(
            reverse('commerce:invoice-list'),
            {
                'customer': self.customer.id,
                'invoice_number': 'INV-CON-001',
                'invoice_date': '2026-12-05',
                'status': Invoice.Status.CONFIRMED,
                'items': [
                    {
                        'product': self.chair.id,
                        'description': self.chair.name,
                        'quantity': '5',
                        'rate': '2800.00',
                    }
                ],
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201, res.data)
        invoice = Invoice.objects.get(invoice_number='INV-CON-001', shop=self.shop)
        self.assertTrue(invoice.stock_deducted)

        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('15.00'))
        self.assertEqual(
            StockMovement.objects.filter(shop=self.shop, invoice=invoice).count(),
            1,
        )

        # Test 4: Re-confirming via service or API does NOT deduct again
        self.assertFalse(deduct_invoice_stock(invoice, user=self.owner))
        confirm_res = self.client.post(
            f'/api/v1/commerce/invoices/{invoice.id}/confirm/',
            {},
            format='json',
        )
        self.assertEqual(confirm_res.status_code, 200)
        self.assertFalse(confirm_res.data['deducted'])

        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('15.00'))
        self.assertEqual(
            StockMovement.objects.filter(shop=self.shop, invoice=invoice).count(),
            1,
        )

    def test_draft_invoice_waits_for_confirmation_before_deducting(self):
        record_stock_in(shop=self.shop, product=self.chair, quantity=Decimal('10'), user=self.owner)

        res = self.client.post(
            reverse('commerce:invoice-list'),
            {
                'customer': self.customer.id,
                'invoice_number': 'INV-DRF-001',
                'invoice_date': '2026-12-05',
                'status': Invoice.Status.DRAFT,
                'items': [
                    {
                        'product': self.chair.id,
                        'description': self.chair.name,
                        'quantity': '3',
                        'rate': '2800.00',
                    }
                ],
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201, res.data)
        invoice = Invoice.objects.get(invoice_number='INV-DRF-001')
        self.assertFalse(invoice.stock_deducted)
        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('10.00'))

        confirm_res = self.client.post(
            f'/api/v1/commerce/invoices/{invoice.id}/confirm/',
            {},
            format='json',
        )
        self.assertEqual(confirm_res.status_code, 200)
        self.assertTrue(confirm_res.data['deducted'])
        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('7.00'))

    def test_5_insufficient_stock_is_rejected_without_negative_balance(self):
        record_stock_in(shop=self.shop, product=self.chair, quantity=Decimal('4'), user=self.owner)

        res = self.client.post(
            reverse('commerce:invoice-list'),
            {
                'customer': self.customer.id,
                'invoice_number': 'INV-FAIL-001',
                'invoice_date': '2026-12-05',
                'status': Invoice.Status.CONFIRMED,
                'items': [
                    {
                        'product': self.chair.id,
                        'description': self.chair.name,
                        'quantity': '9',
                        'rate': '2800.00',
                    }
                ],
            },
            format='json',
        )
        self.assertEqual(res.status_code, 400)
        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('4.00'))
        self.assertFalse(Invoice.objects.filter(invoice_number='INV-FAIL-001').exists())

        # Quotation conversion with insufficient stock safely creates a Draft invoice without negative stock
        quote = Quotation.objects.create(
            shop=self.shop,
            customer=self.customer,
            quotation_number='QT-LOW-001',
            quotation_date='2026-12-05',
            total_amount=Decimal('25200.00'),
        )
        QuotationItem.objects.create(
            quotation=quote,
            product=self.chair,
            description=self.chair.name,
            quantity=Decimal('9.00'),
            unit_price=Decimal('2800.00'),
            line_total=Decimal('25200.00'),
        )
        inv, created = convert_quotation_to_invoice(quote, user=self.owner)
        self.assertTrue(created)
        self.assertEqual(inv.status, Invoice.Status.DRAFT)
        self.assertFalse(inv.stock_deducted)
        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('4.00'))

    def test_6_production_consumes_raw_materials_with_wastage_and_unit_conversion(self):
        record_stock_in(shop=self.shop, product=self.teak, quantity=Decimal('50'), user=self.owner)

        res = self.client.post(
            reverse('inventory:production-api-list'),
            {
                'finished_product': self.chair.id,
                'quantity_produced': '3',
                'additional_cost': '900.00',
                'notes': 'Workshop batch B1',
                'consumptions': [
                    {
                        'raw_material': self.teak.id,
                        'quantity_consumed': '6',
                        'wastage_quantity': '1.5',
                        'unit': 'pcs',
                    },
                    {
                        'raw_material': self.polish.id,
                        'quantity_consumed': '500',
                        'wastage_quantity': '0',
                        'unit': 'ml',
                    },
                ],
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201, res.data)

        self.teak_inv.refresh_from_db()
        self.polish_inv.refresh_from_db()
        self.chair_inv.refresh_from_db()
        self.assertEqual(self.teak_inv.quantity_on_hand, Decimal('42.50'))
        self.assertEqual(self.polish_inv.quantity_on_hand, Decimal('9.50'))
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('3.00'))

        production = ProductionRecord.objects.get(shop=self.shop)
        self.assertEqual(
            StockMovement.objects.filter(
                shop=self.shop, production=production, movement_type=StockMovement.MovementType.PRODUCTION_OUT
            ).count(),
            2,
        )
        self.assertEqual(
            StockMovement.objects.filter(
                shop=self.shop, production=production, movement_type=StockMovement.MovementType.PRODUCTION_IN
            ).count(),
            1,
        )

        # Exceeding raw material rolls back everything atomically
        with self.assertRaises(ValidationError):
            record_production_run(
                shop=self.shop,
                finished_product=self.chair,
                quantity_produced=Decimal('10'),
                consumptions=[
                    {'raw_material': self.teak, 'quantity_consumed': Decimal('999'), 'wastage_quantity': Decimal('0')}
                ],
                user=self.owner,
            )
        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('3.00'))

    def test_7_multi_shop_isolation_blocks_cross_tenant_access(self):
        record_stock_in(shop=self.shop, product=self.chair, quantity=Decimal('12'), user=self.owner)

        self.client.force_authenticate(self.other_owner)

        # Rival owner cannot view Heritage movements or products in list endpoints
        list_res = self.client.get(reverse('inventory:movement-api-list'))
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(len(list_res.data['results']), 0)

        # Rival owner cannot stock-in or stock-out Heritage product
        stock_in_res = self.client.post(
            reverse('inventory:stock-in-api'),
            {'product': self.chair.id, 'quantity': '5', 'unit': 'pcs'},
            format='json',
        )
        self.assertEqual(stock_in_res.status_code, 400)

        stock_out_res = self.client.post(
            reverse('inventory:stock-out-api'),
            {'product': self.chair.id, 'quantity': '5', 'reason': 'Steal'},
            format='json',
        )
        self.assertEqual(stock_out_res.status_code, 400)

        # Rival owner cannot produce using Heritage finished product
        prod_res = self.client.post(
            reverse('inventory:production-api-list'),
            {
                'finished_product': self.chair.id,
                'quantity_produced': '1',
                'consumptions': [{'raw_material': self.teak.id, 'quantity_used': '1'}],
            },
            format='json',
        )
        self.assertEqual(prod_res.status_code, 400)

        self.chair_inv.refresh_from_db()
        self.assertEqual(self.chair_inv.quantity_on_hand, Decimal('12.00'))


class InventoryFrontendUITests(TestCase):
    """Test 8 — End-to-end UI tests for Storage, Stock In/Out, Raw Materials, Production, Movements, Dashboard & Invoices."""

    def setUp(self):
        self.shop = Shop.objects.create(
            name='Craft Studio',
            code='craft-studio',
            owner_name='Vikram',
            phone='9876511111',
            gst_percentage=Decimal('18.00'),
        )
        self.other_shop = Shop.objects.create(
            name='Other Studio',
            code='other-studio',
            owner_name='Other',
            phone='9876522222',
        )
        self.owner = User.objects.create_user(
            email='vikram@craft.test',
            full_name='Vikram',
            password='StrongPassword!123',
            shop=self.shop,
            role=User.Role.SHOP_OWNER,
        )
        self.other_owner = User.objects.create_user(
            email='other@craft.test',
            full_name='Other',
            password='StrongPassword!123',
            shop=self.other_shop,
            role=User.Role.SHOP_OWNER,
        )
        self.customer = Customer.objects.create(shop=self.shop, name='Ananya Rao', phone='9876544444')
        self.vendor = Vendor.objects.create(shop=self.shop, name='Ply Mart', phone='9876555555')
        self.category = ProductCategory.objects.create(shop=self.shop, name='Plywood')
        self.ply = Product.objects.create(
            shop=self.shop,
            category=self.category,
            sku='PLY-18MM',
            name='18mm Marine Plywood',
            product_type=Product.ProductType.RAW_MATERIAL,
            unit=Product.Unit.SHEET,
            cost_price=Decimal('1800.00'),
            selling_price=Decimal('2200.00'),
        )
        Inventory.objects.create(shop=self.shop, product=self.ply, quantity_on_hand=Decimal('15.00'), reorder_level=Decimal('4.00'))
        self.wardrobe = Product.objects.create(
            shop=self.shop,
            category=self.category,
            sku='FIN-WARD-01',
            name='Modular Wardrobe',
            product_type=Product.ProductType.FINISHED_PRODUCT,
            unit=Product.Unit.PIECE,
            cost_price=Decimal('12000.00'),
            selling_price=Decimal('18000.00'),
        )
        Inventory.objects.create(shop=self.shop, product=self.wardrobe, quantity_on_hand=Decimal('0.00'), reorder_level=Decimal('2.00'))

        self.client.force_login(self.owner)

    def test_8_all_storage_inventory_ui_pages_and_forms_work(self):
        # 1. Storage dashboard + filters + capacity update
        storage_res = self.client.get(reverse('inventory:storage'))
        self.assertEqual(storage_res.status_code, 200)
        self.assertContains(storage_res, '18mm Marine Plywood')
        self.assertContains(storage_res, 'Modular Wardrobe')

        cap_res = self.client.post(
            reverse('inventory:storage'),
            {'action': 'update_capacity', 'storage_capacity': '120', 'capacity_measurement_method': 'physical_units'},
            follow=True,
        )
        self.assertEqual(cap_res.status_code, 200)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.storage_capacity, Decimal('120.00'))

        # 2. Stock In via UI (existing product + add new product inline)
        in_res = self.client.post(
            reverse('inventory:stock_in'),
            {
                'product_mode': 'existing',
                'product_id': self.wardrobe.id,
                'vendor_id': self.vendor.id,
                'quantity': '8',
                'unit': 'pcs',
                'purchase_price': '12000.00',
                'purchase_date': '2026-12-05',
                'supplier_invoice_number': 'INV-SUP-99',
                'reference_number': 'SI-UI-01',
                'notes': 'UI stock entry',
            },
            follow=True,
        )
        self.assertEqual(in_res.status_code, 200)
        in_msgs = [str(m) for m in in_res.context.get('messages', [])]
        self.assertEqual(
            Inventory.objects.get(product=self.wardrobe).quantity_on_hand,
            Decimal('8.00'),
            in_msgs,
        )

        new_prod_in = self.client.post(
            reverse('inventory:stock_in'),
            {
                'product_mode': 'new',
                'new_product_name': 'Brass Hinges Pack',
                'new_product_sku': 'RAW-HINGE-01',
                'new_product_type': 'raw_material',
                'new_selling_price': '450.00',
                'new_reorder_level': '2',
                'quantity': '6',
                'unit': 'box',
                'purchase_price': '320.00',
                'purchase_date': '2026-12-05',
            },
            follow=True,
        )
        self.assertEqual(new_prod_in.status_code, 200)
        self.assertTrue(Product.objects.filter(shop=self.shop, sku='RAW-HINGE-01').exists())

        # 3. Stock Out via UI
        out_res = self.client.post(
            reverse('inventory:stock_out'),
            {
                'product_id': self.wardrobe.id,
                'quantity': '1',
                'unit': 'pcs',
                'movement_type': StockMovement.MovementType.DAMAGED_OUT,
                'transaction_date': '2026-12-05',
                'reason': 'Corner scratch during handling',
            },
            follow=True,
        )
        self.assertEqual(out_res.status_code, 200)
        self.assertEqual(Inventory.objects.get(product=self.wardrobe).quantity_on_hand, Decimal('7.00'))

        # 4. Raw Materials page (GET + add raw material)
        raw_res = self.client.post(
            reverse('inventory:raw_materials'),
            {
                'name': 'Fevicol Adhesive',
                'sku': 'RAW-GLUE-01',
                'unit': 'kg',
                'cost_price': '250',
                'reorder_level': '3',
                'initial_quantity': '10',
            },
            follow=True,
        )
        self.assertEqual(raw_res.status_code, 200)
        self.assertContains(raw_res, 'Fevicol Adhesive')

        # 5. Production page via UI
        prod_res = self.client.post(
            reverse('inventory:production'),
            {
                'finished_mode': 'existing',
                'finished_product_id': self.wardrobe.id,
                'quantity_produced': '2',
                'production_date': '2026-12-05',
                'additional_cost': '2500.00',
                'materials-TOTAL_FORMS': '1',
                'materials-0-raw_material': self.ply.id,
                'materials-0-quantity_consumed': '4',
                'materials-0-wastage_quantity': '0.5',
            },
            follow=True,
        )
        self.assertEqual(prod_res.status_code, 200)
        self.assertEqual(Inventory.objects.get(product=self.ply).quantity_on_hand, Decimal('10.50'))
        self.assertEqual(Inventory.objects.get(product=self.wardrobe).quantity_on_hand, Decimal('9.00'))

        # 6. Digital Stock Register page + CSV export
        reg_res = self.client.get(reverse('inventory:movements'))
        self.assertEqual(reg_res.status_code, 200)
        self.assertContains(reg_res, 'Modular Wardrobe')

        csv_res = self.client.get(reverse('inventory:movements') + '?export=csv')
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn('text/csv', csv_res['Content-Type'])
        self.assertIn('Transaction ID', csv_res.content.decode('utf-8'))
        self.assertIn('STK-', csv_res.content.decode('utf-8'))

        # 7. Quotation & Confirmed Invoice UI flow with inventory product selector
        quote_res = self.client.post(
            reverse('sales:index'),
            {
                'action': 'save',
                'customer_id': self.customer.id,
                'document_date': '2026-12-05',
                'gst_rate': '18',
                'discount_amount': '0',
                'status': Quotation.Status.SENT,
                'items-TOTAL_FORMS': '1',
                'items-0-product': self.wardrobe.id,
                'items-0-description': self.wardrobe.name,
                'items-0-quantity': '2',
                'items-0-rate': '18000',
            },
            follow=True,
        )
        self.assertEqual(quote_res.status_code, 200)
        self.assertEqual(Inventory.objects.get(product=self.wardrobe).quantity_on_hand, Decimal('9.00'))

        inv_res = self.client.post(
            reverse('invoices:index'),
            {
                'action': 'save',
                'customer_id': self.customer.id,
                'document_date': '2026-12-05',
                'gst_rate': '18',
                'discount_amount': '0',
                'invoice_status': 'confirmed',
                'payment_status': 'unpaid',
                'items-TOTAL_FORMS': '1',
                'items-0-product': self.wardrobe.id,
                'items-0-description': self.wardrobe.name,
                'items-0-quantity': '3',
                'items-0-rate': '18000',
            },
            follow=True,
        )
        self.assertEqual(inv_res.status_code, 200)
        self.assertEqual(Inventory.objects.get(product=self.wardrobe).quantity_on_hand, Decimal('6.00'))

        # 8. Owner Dashboard renders Inventory & Storage summary & alerts
        dash_res = self.client.get(reverse('accounts:owner_dashboard'))
        self.assertEqual(dash_res.status_code, 200)
        self.assertContains(dash_res, 'Inventory &amp; Storage Summary')
        self.assertContains(dash_res, 'Modular Wardrobe')
