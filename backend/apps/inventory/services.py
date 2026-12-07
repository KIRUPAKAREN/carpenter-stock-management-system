from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import uuid

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.commerce.models import Invoice, Purchase, PurchaseItem
from apps.inventory.models import (
    Inventory,
    Product,
    ProductionConsumption,
    ProductionRecord,
    StockMovement,
    convert_compatible_quantity,
)

TWO_PLACES = Decimal('0.01')


def money(value):
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def ensure_product_inventory(product):
    """Return or create the Inventory row for a Product inside its shop."""
    inventory, _ = Inventory.objects.get_or_create(
        product=product,
        defaults={'shop': product.shop, 'quantity_on_hand': Decimal('0.00')},
    )
    return inventory


def generate_code(shop, model_class, field_name, prefix):
    """Generate a permanent unique per-shop code (e.g. STK-20261205-0001)."""
    today_tag = timezone.localdate().strftime('%Y%m%d')
    day_prefix = f'{prefix}-{today_tag}-'
    existing = model_class.objects.for_shop(shop).filter(
        **{f'{field_name}__startswith': day_prefix}
    )
    max_seq = 0
    for code in existing.values_list(field_name, flat=True):
        suffix = code[len(day_prefix):]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))

    for step in range(1, 50):
        candidate = f'{day_prefix}{max_seq + step:04d}'
        if not model_class.objects.for_shop(shop).filter(**{field_name: candidate}).exists():
            return candidate
    return f'{day_prefix}{uuid.uuid4().hex[:6].upper()}'


def get_inventory_overview(shop):
    """Calculate live storage and inventory metrics strictly for the given shop."""
    products_qs = Product.objects.for_shop(shop).filter(is_active=True)
    inv_qs = Inventory.objects.for_shop(shop).filter(product__is_active=True).select_related('product')

    total_products = products_qs.count()
    raw_materials_count = products_qs.filter(product_type=Product.ProductType.RAW_MATERIAL).count()
    finished_products_count = products_qs.filter(product_type=Product.ProductType.FINISHED_PRODUCT).count()

    total_stock_quantity = inv_qs.aggregate(
        total=Coalesce(Sum('quantity_on_hand'), Decimal('0.00'))
    )['total']

    low_stock_count = inv_qs.filter(
        quantity_on_hand__gt=Decimal('0.00'),
        quantity_on_hand__lte=F('reorder_level'),
    ).count()
    out_of_stock_count = (
        inv_qs.filter(quantity_on_hand__lte=Decimal('0.00')).count()
        + products_qs.filter(inventory__isnull=True).count()
    )

    valuation_expr = ExpressionWrapper(
        F('quantity_on_hand') * F('product__cost_price'),
        output_field=DecimalField(max_digits=16, decimal_places=2),
    )
    raw_material_value = inv_qs.filter(
        product__product_type=Product.ProductType.RAW_MATERIAL
    ).aggregate(total=Coalesce(Sum(valuation_expr), Decimal('0.00')))['total']
    finished_goods_value = inv_qs.filter(
        product__product_type=Product.ProductType.FINISHED_PRODUCT
    ).aggregate(total=Coalesce(Sum(valuation_expr), Decimal('0.00')))['total']
    total_valuation = money(raw_material_value + finished_goods_value)

    storage_capacity = shop.storage_capacity or Decimal('100.00')
    method = shop.capacity_measurement_method
    if method == shop.CapacityMethod.STORAGE_LOCATIONS:
        capacity_used = Decimal(
            inv_qs.filter(quantity_on_hand__gt=0)
            .exclude(storage_location='')
            .values('storage_location')
            .distinct()
            .count()
        )
    elif method == shop.CapacityMethod.PRODUCT_SLOTS:
        capacity_used = Decimal(inv_qs.filter(quantity_on_hand__gt=0).count())
    else:
        capacity_used = total_stock_quantity

    utilization_pct = (
        money((capacity_used / storage_capacity) * Decimal('100'))
        if storage_capacity > 0
        else Decimal('0.00')
    )

    return {
        'total_products': total_products,
        'total_stock_quantity': money(total_stock_quantity),
        'raw_materials_count': raw_materials_count,
        'finished_products_count': finished_products_count,
        'low_stock_count': low_stock_count,
        'out_of_stock_count': out_of_stock_count,
        'raw_material_value': money(raw_material_value),
        'finished_goods_value': money(finished_goods_value),
        'total_valuation': total_valuation,
        'storage_capacity': money(storage_capacity),
        'capacity_measurement_method': method,
        'capacity_measurement_label': shop.get_capacity_measurement_method_display(),
        'capacity_used': money(capacity_used),
        'utilization_percentage': utilization_pct,
        'utilization_bar_percentage': min(Decimal('100.00'), utilization_pct),
    }


def record_stock_in(
    *,
    shop,
    product,
    quantity,
    unit=None,
    unit_cost=None,
    transaction_date=None,
    vendor=None,
    supplier_invoice_number='',
    reference_number='',
    reason='Stock In',
    notes='',
    supporting_document=None,
    idempotency_key='',
    user=None,
    movement_type=StockMovement.MovementType.PURCHASE_IN,
    production=None,
    create_purchase=True,
):
    """Atomically record a Stock In transaction, update Inventory balance, and log ledger entry."""
    if product.shop_id != shop.id:
        raise ValidationError('Product does not belong to your shop.')
    if vendor is not None and vendor.shop_id != shop.id:
        raise ValidationError('Selected supplier does not belong to your shop.')

    qty_input = Decimal(str(quantity))
    if qty_input <= 0:
        raise ValidationError('Quantity received must be greater than zero.')

    cost_input = money(Decimal(str(unit_cost if unit_cost is not None else product.cost_price)))
    if cost_input < 0:
        raise ValidationError('Purchase price cannot be negative.')

    target_unit = unit or product.unit
    converted_qty = convert_compatible_quantity(qty_input, target_unit, product.unit)
    if converted_qty <= 0:
        raise ValidationError('Converted quantity must be greater than zero.')

    tx_date = transaction_date or date.today()
    clean_idem = (idempotency_key or '').strip()[:100]

    with transaction.atomic():
        if clean_idem:
            existing = StockMovement.objects.for_shop(shop).filter(idempotency_key=clean_idem).first()
            if existing:
                inv = ensure_product_inventory(product)
                return existing, inv, False

        inventory, _ = Inventory.objects.select_for_update().get_or_create(
            product=product,
            defaults={'shop': shop, 'quantity_on_hand': Decimal('0.00')},
        )
        previous_balance = inventory.quantity_on_hand
        updated_balance = money(previous_balance + converted_qty)
        inventory.quantity_on_hand = updated_balance
        inventory.last_restocked_at = timezone.now()
        inventory.save(update_fields=['quantity_on_hand', 'last_restocked_at', 'updated_at'])

        if movement_type == StockMovement.MovementType.PURCHASE_IN and unit_cost is not None:
            product.cost_price = cost_input
            product.save(update_fields=['cost_price', 'updated_at'])

        total_value = money(qty_input * cost_input)
        purchase = None
        if vendor is not None and create_purchase and movement_type == StockMovement.MovementType.PURCHASE_IN:
            purchase_number = generate_code(shop, Purchase, 'purchase_number', 'PUR')
            purchase = Purchase.objects.create(
                shop=shop,
                vendor=vendor,
                purchase_number=purchase_number,
                purchase_date=tx_date,
                reference_number=supplier_invoice_number or reference_number,
                status=Purchase.Status.RECEIVED,
                subtotal=total_value,
                total_amount=total_value,
                notes=notes,
            )
            PurchaseItem.objects.create(
                purchase=purchase,
                product=product,
                quantity=converted_qty,
                unit_cost=cost_input,
                line_total=total_value,
            )

        movement = StockMovement.objects.create(
            shop=shop,
            movement_code=generate_code(shop, StockMovement, 'movement_code', 'STK'),
            product=product,
            direction=StockMovement.Direction.IN,
            movement_type=movement_type,
            quantity_added=converted_qty,
            quantity_removed=Decimal('0.00'),
            unit=product.unit,
            unit_cost=cost_input,
            total_value=total_value,
            previous_balance=previous_balance,
            updated_balance=updated_balance,
            transaction_date=tx_date,
            reference_number=reference_number,
            supplier_invoice_number=supplier_invoice_number,
            vendor=vendor,
            production=production,
            purchase=purchase,
            reason=reason,
            notes=notes,
            supporting_document=supporting_document,
            idempotency_key=clean_idem,
            created_by=user,
        )
        return movement, inventory, True


def record_stock_out(
    *,
    shop,
    product,
    quantity,
    unit=None,
    movement_type=StockMovement.MovementType.ADJUSTMENT_OUT,
    transaction_date=None,
    reference_number='',
    reason='',
    notes='',
    idempotency_key='',
    user=None,
    invoice=None,
    customer=None,
    production=None,
):
    """Atomically validate available stock, deduct Inventory, and write StockMovement ledger."""
    if product.shop_id != shop.id:
        raise ValidationError('Product does not belong to your shop.')

    qty_input = Decimal(str(quantity))
    if qty_input <= 0:
        raise ValidationError('Quantity to remove must be greater than zero.')

    target_unit = unit or product.unit
    converted_qty = convert_compatible_quantity(qty_input, target_unit, product.unit)
    if converted_qty <= 0:
        raise ValidationError('Converted quantity must be greater than zero.')

    tx_date = transaction_date or date.today()
    clean_idem = (idempotency_key or '').strip()[:100]

    with transaction.atomic():
        if clean_idem:
            existing = StockMovement.objects.for_shop(shop).filter(idempotency_key=clean_idem).first()
            if existing:
                inv = ensure_product_inventory(product)
                return existing, inv, False

        inventory = Inventory.objects.select_for_update().filter(shop=shop, product=product).first()
        if inventory is None:
            raise ValidationError(f'No inventory available for {product.name}.')

        if inventory.quantity_on_hand < converted_qty:
            raise ValidationError(
                f'Insufficient stock for {product.name}: available {inventory.quantity_on_hand} {product.unit}, '
                f'requested {converted_qty} {product.unit}.'
            )

        previous_balance = inventory.quantity_on_hand
        updated_balance = money(previous_balance - converted_qty)
        inventory.quantity_on_hand = updated_balance
        inventory.save(update_fields=['quantity_on_hand', 'updated_at'])

        unit_cost = product.cost_price
        total_value = money(converted_qty * unit_cost)
        movement = StockMovement.objects.create(
            shop=shop,
            movement_code=generate_code(shop, StockMovement, 'movement_code', 'STK'),
            product=product,
            direction=StockMovement.Direction.OUT,
            movement_type=movement_type,
            quantity_added=Decimal('0.00'),
            quantity_removed=converted_qty,
            unit=product.unit,
            unit_cost=unit_cost,
            total_value=total_value,
            previous_balance=previous_balance,
            updated_balance=updated_balance,
            transaction_date=tx_date,
            reference_number=reference_number,
            customer=customer,
            invoice=invoice,
            production=production,
            reason=reason or dict(StockMovement.MovementType.choices).get(movement_type, movement_type),
            notes=notes,
            idempotency_key=clean_idem,
            created_by=user,
        )
        return movement, inventory, True


def record_production_run(
    *,
    shop,
    finished_product,
    quantity_produced,
    consumptions,
    production_date=None,
    additional_cost=Decimal('0.00'),
    notes='',
    user=None,
):
    """Atomically consume raw materials (plus wastage), produce finished goods, and log ledger."""
    if finished_product.shop_id != shop.id:
        raise ValidationError('Finished product does not belong to your shop.')

    qty_produced = Decimal(str(quantity_produced))
    if qty_produced <= 0:
        raise ValidationError('Production quantity must be greater than zero.')

    extra_cost = money(Decimal(str(additional_cost or '0')))
    if extra_cost < 0:
        raise ValidationError('Additional production cost cannot be negative.')

    if not consumptions:
        raise ValidationError('At least one raw material consumption row is required.')

    prod_date = production_date or date.today()

    with transaction.atomic():
        # Validate and aggregate required quantities per raw material before locking
        required_totals = defaultdict(Decimal)
        parsed_rows = []
        for row in consumptions:
            raw_material = row['raw_material']
            if raw_material.shop_id != shop.id:
                raise ValidationError('Raw material does not belong to your shop.')
            qty_consumed = Decimal(str(row['quantity_consumed']))
            wastage_qty = Decimal(str(row.get('wastage_quantity') or '0'))
            row_unit = row.get('unit') or raw_material.unit
            if qty_consumed <= 0:
                raise ValidationError(f'Consumed quantity for {raw_material.name} must be greater than zero.')
            if wastage_qty < 0:
                raise ValidationError(f'Wastage quantity for {raw_material.name} cannot be negative.')

            consumed_in_unit = convert_compatible_quantity(qty_consumed, row_unit, raw_material.unit)
            wastage_in_unit = convert_compatible_quantity(wastage_qty, row_unit, raw_material.unit)
            required_totals[raw_material.id] += consumed_in_unit + wastage_in_unit
            parsed_rows.append((raw_material, consumed_in_unit, wastage_in_unit))

        # Lock raw material inventories in deterministic PK order
        locked_inventories = {
            inv.product_id: inv
            for inv in Inventory.objects.select_for_update()
            .filter(shop=shop, product_id__in=sorted(required_totals.keys()))
        }
        for mat_id, needed in required_totals.items():
            inv = locked_inventories.get(mat_id)
            if inv is None or inv.quantity_on_hand < needed:
                mat = Product.objects.get(pk=mat_id)
                avail = inv.quantity_on_hand if inv else Decimal('0.00')
                raise ValidationError(
                    f'Insufficient stock for raw material "{mat.name}": available {avail} {mat.unit}, '
                    f'required {needed} {mat.unit}.'
                )

        prod_number = generate_code(shop, ProductionRecord, 'production_number', 'PRD')
        production = ProductionRecord.objects.create(
            shop=shop,
            production_number=prod_number,
            finished_product=finished_product,
            quantity_produced=qty_produced,
            production_date=prod_date,
            additional_cost=extra_cost,
            notes=notes,
            created_by=user,
        )

        material_cost = Decimal('0.00')
        for raw_material, consumed_qty, wastage_qty in parsed_rows:
            line_cost = money((consumed_qty + wastage_qty) * raw_material.cost_price)
            material_cost += line_cost
            ProductionConsumption.objects.create(
                production=production,
                raw_material=raw_material,
                quantity_consumed=consumed_qty,
                wastage_quantity=wastage_qty,
                unit=raw_material.unit,
                unit_cost=raw_material.cost_price,
                line_cost=line_cost,
            )
            record_stock_out(
                shop=shop,
                product=raw_material,
                quantity=consumed_qty,
                unit=raw_material.unit,
                movement_type=StockMovement.MovementType.PRODUCTION_OUT,
                transaction_date=prod_date,
                reference_number=prod_number,
                reason=f'Consumed in {prod_number} ({finished_product.name})',
                notes=notes,
                production=production,
                user=user,
            )
            if wastage_qty > 0:
                record_stock_out(
                    shop=shop,
                    product=raw_material,
                    quantity=wastage_qty,
                    unit=raw_material.unit,
                    movement_type=StockMovement.MovementType.WASTAGE_OUT,
                    transaction_date=prod_date,
                    reference_number=prod_number,
                    reason=f'Wastage in {prod_number} ({finished_product.name})',
                    notes=notes,
                    production=production,
                    user=user,
                )

        total_cost = money(material_cost + extra_cost)
        production.material_cost = money(material_cost)
        production.total_cost = total_cost
        production.save(update_fields=['material_cost', 'total_cost', 'updated_at'])

        unit_production_cost = money(total_cost / qty_produced)
        record_stock_in(
            shop=shop,
            product=finished_product,
            quantity=qty_produced,
            unit=finished_product.unit,
            unit_cost=unit_production_cost,
            transaction_date=prod_date,
            reference_number=prod_number,
            reason=f'Produced via {prod_number}',
            notes=notes,
            movement_type=StockMovement.MovementType.PRODUCTION_IN,
            production=production,
            create_purchase=False,
            user=user,
        )
        return production


def deduct_invoice_stock(invoice, user=None):
    """Atomically deduct inventory for confirmed invoice items; idempotent against double runs."""
    with transaction.atomic():
        locked_invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if locked_invoice.status == Invoice.Status.DRAFT or locked_invoice.stock_deducted:
            return False

        product_items = list(
            locked_invoice.items.filter(product__isnull=False)
            .select_related('product')
            .order_by('product_id')
        )
        if not product_items:
            locked_invoice.stock_deducted = True
            locked_invoice.save(update_fields=['stock_deducted', 'updated_at'])
            return True

        required_by_product = defaultdict(Decimal)
        products_by_id = {}
        for item in product_items:
            required_by_product[item.product_id] += item.quantity
            products_by_id[item.product_id] = item.product

        locked_inventories = {
            inv.product_id: inv
            for inv in Inventory.objects.select_for_update()
            .filter(shop=locked_invoice.shop, product_id__in=sorted(required_by_product.keys()))
        }
        for prod_id, needed in required_by_product.items():
            product = products_by_id[prod_id]
            inv = locked_inventories.get(prod_id)
            avail = inv.quantity_on_hand if inv else Decimal('0.00')
            if inv is None or avail < needed:
                raise ValidationError(
                    f'Insufficient stock for "{product.name}": available {avail} {product.unit}, '
                    f'requested {needed} {product.unit}.'
                )

        inv_date = locked_invoice.invoice_date or timezone.localdate()
        for item in product_items:
            record_stock_out(
                shop=locked_invoice.shop,
                product=item.product,
                quantity=item.quantity,
                unit=item.product.unit,
                movement_type=StockMovement.MovementType.SALE_OUT,
                transaction_date=inv_date,
                reference_number=locked_invoice.invoice_number,
                reason=f'Confirmed sale invoice {locked_invoice.invoice_number}',
                invoice=locked_invoice,
                customer=locked_invoice.customer,
                user=user or locked_invoice.created_by,
            )

        locked_invoice.stock_deducted = True
        locked_invoice.save(update_fields=['stock_deducted', 'updated_at'])
        return True
