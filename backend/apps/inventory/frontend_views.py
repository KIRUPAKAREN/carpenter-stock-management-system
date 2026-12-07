import csv
from datetime import date
from decimal import Decimal, InvalidOperation
import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.deletion import ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.accounts.decorators import owner_required
from apps.commerce.models import Vendor
from apps.inventory.models import (
    Inventory,
    Product,
    ProductCategory,
    ProductionRecord,
    StockMovement,
)
from apps.inventory.services import (
    ensure_product_inventory,
    get_inventory_overview,
    money,
    record_production_run,
    record_stock_in,
    record_stock_out,
)
from apps.shops.models import Shop

CARPENTER_MATERIAL_PRESETS = [
    'Teak wood',
    'Rosewood',
    'Plywood',
    'MDF',
    'Particle board',
    'Laminates',
    'Hinges',
    'Screws',
    'Handles',
    'Adhesives',
    'Paint',
    'Polish',
    'Other',
]

STOCK_OUT_CHOICES = [
    (StockMovement.MovementType.SALE_OUT, 'Confirmed Sales'),
    (StockMovement.MovementType.PRODUCTION_OUT, 'Production Consumption'),
    (StockMovement.MovementType.DAMAGED_OUT, 'Damaged Products'),
    (StockMovement.MovementType.WASTAGE_OUT, 'Wastage'),
    (StockMovement.MovementType.ADJUSTMENT_OUT, 'Manual Stock Adjustment'),
    (StockMovement.MovementType.OTHER_OUT, 'Other Authorized Stock Reduction'),
]


def _get_or_create_category(shop, category_id, new_category_name, default_name='General'):
    if new_category_name:
        existing = ProductCategory.objects.for_shop(shop).filter(
            name__iexact=new_category_name.strip()
        ).first()
        if existing:
            return existing
        return ProductCategory.objects.create(shop=shop, name=new_category_name.strip())
    if category_id:
        cat = ProductCategory.objects.for_shop(shop).filter(pk=category_id).first()
        if cat:
            return cat
    existing = ProductCategory.objects.for_shop(shop).filter(name__iexact=default_name).first()
    if existing:
        return existing
    return ProductCategory.objects.create(shop=shop, name=default_name)


def _generate_sku(shop, name, prefix='PRD'):
    clean = ''.join(ch for ch in name.upper() if ch.isalnum())[:4] or prefix
    for i in range(1, 500):
        candidate = f'{clean}-{Product.objects.for_shop(shop).count() + i:04d}'
        if not Product.objects.for_shop(shop).filter(sku=candidate).exists():
            return candidate
    return f'{clean}-{uuid.uuid4().hex[:6].upper()}'


@owner_required
def storage_dashboard(request):
    """Main Storage / Inventory Management dashboard and product table."""
    shop = request.user.shop

    if request.method == 'POST':
        action = request.POST.get('action', 'save_product').strip()

        if action == 'update_capacity':
            try:
                capacity = Decimal(request.POST.get('storage_capacity', '100'))
                method = request.POST.get('capacity_measurement_method', shop.capacity_measurement_method)
                if capacity < Decimal('1'):
                    raise ValueError('Storage capacity must be at least 1.')
                if method not in {c[0] for c in Shop.CapacityMethod.choices}:
                    raise ValueError('Invalid capacity measurement method.')
                shop.storage_capacity = money(capacity)
                shop.capacity_measurement_method = method
                shop.save(update_fields=['storage_capacity', 'capacity_measurement_method', 'updated_at'])
                messages.success(request, 'Storage capacity settings updated.')
            except (InvalidOperation, ValueError) as exc:
                messages.error(request, str(exc))
            return redirect('inventory:storage')

        if action == 'save_category':
            cat_name = request.POST.get('category_name', '').strip()
            cat_desc = request.POST.get('category_description', '').strip()
            if not cat_name:
                messages.error(request, 'Category name is required.')
            elif ProductCategory.objects.for_shop(shop).filter(name__iexact=cat_name).exists():
                messages.error(request, f'Category "{cat_name}" already exists.')
            else:
                ProductCategory.objects.create(shop=shop, name=cat_name, description=cat_desc)
                messages.success(request, f'Category "{cat_name}" created.')
            return redirect('inventory:storage')

        if action == 'delete_product':
            product_id = request.POST.get('id', '').strip()
            product = get_object_or_404(Product.objects.for_shop(shop), pk=product_id)
            try:
                name = product.name
                product.delete()
                messages.success(request, f'Product "{name}" deleted.')
            except ProtectedError:
                product.is_active = False
                product.save(update_fields=['is_active', 'updated_at'])
                messages.warning(
                    request,
                    f'Product "{product.name}" has stock/document history and was deactivated instead.',
                )
            return redirect('inventory:storage')

        # Create or edit product
        record_id = request.POST.get('id', '').strip()
        try:
            name = request.POST.get('name', '').strip()
            sku = request.POST.get('sku', '').strip()
            if not name:
                raise ValueError('Product name is required.')
            if not sku:
                sku = _generate_sku(shop, name)

            product_type = request.POST.get('product_type', Product.ProductType.FINISHED_PRODUCT)
            if product_type not in {c[0] for c in Product.ProductType.choices}:
                product_type = Product.ProductType.FINISHED_PRODUCT

            unit = request.POST.get('unit', Product.Unit.PIECE)
            if unit not in {c[0] for c in Product.Unit.choices}:
                unit = Product.Unit.PIECE

            cost_price = money(Decimal(request.POST.get('cost_price', '0') or '0'))
            selling_price = money(Decimal(request.POST.get('selling_price', '0') or '0'))
            reorder_level = money(Decimal(request.POST.get('reorder_level', '5') or '5'))
            if cost_price < 0 or selling_price < 0 or reorder_level < 0:
                raise ValueError('Prices and minimum stock level cannot be negative.')

            category = _get_or_create_category(
                shop,
                request.POST.get('category_id', '').strip(),
                request.POST.get('new_category_name', '').strip(),
                default_name='Raw Materials'
                if product_type == Product.ProductType.RAW_MATERIAL
                else 'Finished Products',
            )
            supplier = None
            supplier_id = request.POST.get('default_supplier_id', '').strip()
            if supplier_id:
                supplier = Vendor.objects.for_shop(shop).filter(pk=supplier_id).first()

            material_type = request.POST.get('material_type', '').strip()
            storage_location = request.POST.get('storage_location', '').strip()
            description = request.POST.get('description', '').strip()
            image = request.FILES.get('image')

            with transaction.atomic():
                if record_id:
                    product = get_object_or_404(Product.objects.for_shop(shop), pk=record_id)
                    product.category = category
                    product.product_type = product_type
                    product.default_supplier = supplier
                    product.sku = sku
                    product.name = name
                    product.unit = unit
                    product.material_type = material_type
                    product.cost_price = cost_price
                    product.selling_price = selling_price
                    product.description = description
                    if image:
                        product.image = image
                    product.full_clean()
                    product.save()
                    inv = ensure_product_inventory(product)
                    inv.reorder_level = reorder_level
                    inv.storage_location = storage_location
                    inv.save(update_fields=['reorder_level', 'storage_location', 'updated_at'])
                    messages.success(request, f'Product "{product.name}" updated.')
                else:
                    product = Product.objects.create(
                        shop=shop,
                        category=category,
                        product_type=product_type,
                        default_supplier=supplier,
                        sku=sku,
                        name=name,
                        unit=unit,
                        material_type=material_type,
                        cost_price=cost_price,
                        selling_price=selling_price,
                        description=description,
                        image=image,
                    )
                    initial_qty = money(Decimal(request.POST.get('initial_quantity', '0') or '0'))
                    inv = Inventory.objects.create(
                        shop=shop,
                        product=product,
                        quantity_on_hand=Decimal('0.00'),
                        reorder_level=reorder_level,
                        storage_location=storage_location,
                    )
                    if initial_qty > 0:
                        record_stock_in(
                            shop=shop,
                            product=product,
                            quantity=initial_qty,
                            unit=unit,
                            unit_cost=cost_price,
                            vendor=supplier,
                            reason='Initial opening stock',
                            user=request.user,
                            create_purchase=False,
                        )
                    messages.success(request, f'Product "{product.name}" added to storage.')
        except (ValidationError, InvalidOperation, ValueError, IntegrityError) as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            messages.error(request, msg)

        return redirect('inventory:storage')

    overview = get_inventory_overview(shop)
    products_qs = (
        Product.objects.for_shop(shop)
        .filter(is_active=True)
        .select_related('category', 'inventory', 'default_supplier')
        .order_by('name')
    )

    search = request.GET.get('search', '').strip()
    category_filter = request.GET.get('category', '').strip()
    type_filter = request.GET.get('product_type', '').strip()
    stock_filter = request.GET.get('stock_status', '').strip()

    if search:
        products_qs = products_qs.filter(
            Q(name__icontains=search) | Q(sku__icontains=search) | Q(material_type__icontains=search)
        )
    if category_filter:
        products_qs = products_qs.filter(category_id=category_filter)
    if type_filter in {c[0] for c in Product.ProductType.choices}:
        products_qs = products_qs.filter(product_type=type_filter)
    if stock_filter == 'low_stock':
        products_qs = products_qs.filter(
            inventory__quantity_on_hand__gt=0,
            inventory__quantity_on_hand__lte=F('inventory__reorder_level'),
        )
    elif stock_filter == 'out_of_stock':
        products_qs = products_qs.filter(
            Q(inventory__isnull=True) | Q(inventory__quantity_on_hand__lte=0)
        )

    paginator = Paginator(products_qs, 12)
    page_obj = paginator.get_page(request.GET.get('page'))

    categories = ProductCategory.objects.for_shop(shop).filter(is_active=True).order_by('name')
    vendors = Vendor.objects.for_shop(shop).filter(is_active=True).order_by('name')

    return render(
        request,
        'inventory/storage.html',
        {
            'overview': overview,
            'page_obj': page_obj,
            'products': page_obj.object_list,
            'categories': categories,
            'vendors': vendors,
            'unit_choices': Product.Unit.choices,
            'product_type_choices': Product.ProductType.choices,
            'capacity_methods': Shop.CapacityMethod.choices,
            'search': search,
            'category_filter': category_filter,
            'type_filter': type_filter,
            'stock_filter': stock_filter,
        },
    )


@owner_required
def stock_in_page(request):
    """Dedicated Stock In entry screen and recent Stock In history."""
    shop = request.user.shop

    if request.method == 'POST':
        try:
            product_mode = request.POST.get('product_mode', 'existing').strip()
            vendor_id = request.POST.get('vendor_id', '').strip()
            new_vendor_name = request.POST.get('new_vendor_name', '').strip()
            new_vendor_phone = request.POST.get('new_vendor_phone', '').strip()

            vendor = None
            if new_vendor_name:
                vendor = Vendor.objects.create(
                    shop=shop,
                    name=new_vendor_name,
                    phone=new_vendor_phone,
                )
            elif vendor_id:
                vendor = Vendor.objects.for_shop(shop).filter(pk=vendor_id).first()
                if not vendor:
                    raise ValueError('Selected supplier does not belong to your shop.')

            purchase_price = money(Decimal(request.POST.get('purchase_price', '0') or '0'))
            quantity = Decimal(request.POST.get('quantity', '0') or '0')
            unit = request.POST.get('unit', '').strip()

            with transaction.atomic():
                if product_mode == 'new':
                    new_name = request.POST.get('new_product_name', '').strip()
                    if not new_name:
                        raise ValueError('New product name is required.')
                    new_sku = request.POST.get('new_product_sku', '').strip() or _generate_sku(shop, new_name)
                    new_type = request.POST.get('new_product_type', Product.ProductType.RAW_MATERIAL)
                    if new_type not in {c[0] for c in Product.ProductType.choices}:
                        new_type = Product.ProductType.FINISHED_PRODUCT
                    new_unit = unit or Product.Unit.PIECE
                    if new_unit not in {c[0] for c in Product.Unit.choices}:
                        new_unit = Product.Unit.PIECE
                    selling_price = money(
                        Decimal(request.POST.get('new_selling_price', '') or purchase_price)
                    )
                    reorder_level = money(
                        Decimal(request.POST.get('new_reorder_level', '5') or '5')
                    )
                    category = _get_or_create_category(
                        shop,
                        request.POST.get('new_category_id', '').strip(),
                        request.POST.get('new_category_name', '').strip(),
                        default_name='Raw Materials'
                        if new_type == Product.ProductType.RAW_MATERIAL
                        else 'Finished Products',
                    )
                    product = Product.objects.create(
                        shop=shop,
                        category=category,
                        product_type=new_type,
                        default_supplier=vendor,
                        sku=new_sku,
                        name=new_name,
                        unit=new_unit,
                        material_type=request.POST.get('new_material_type', '').strip(),
                        cost_price=purchase_price,
                        selling_price=selling_price,
                    )
                    Inventory.objects.create(
                        shop=shop,
                        product=product,
                        quantity_on_hand=Decimal('0.00'),
                        reorder_level=reorder_level,
                        storage_location=request.POST.get('new_storage_location', '').strip(),
                    )
                    unit = new_unit
                else:
                    product_id = request.POST.get('product_id', '').strip()
                    product = Product.objects.for_shop(shop).filter(pk=product_id, is_active=True).first()
                    if not product:
                        raise ValueError('Select a valid product.')
                    unit = unit or product.unit

                purchase_date_str = request.POST.get('purchase_date', '').strip()
                tx_date = date.fromisoformat(purchase_date_str) if purchase_date_str else date.today()
                movement, inventory, created = record_stock_in(
                    shop=shop,
                    product=product,
                    quantity=quantity,
                    unit=unit,
                    unit_cost=purchase_price,
                    transaction_date=tx_date,
                    vendor=vendor,
                    supplier_invoice_number=request.POST.get('supplier_invoice_number', '').strip(),
                    reference_number=request.POST.get('reference_number', '').strip(),
                    reason='Stock In',
                    notes=request.POST.get('notes', '').strip(),
                    supporting_document=request.FILES.get('supporting_document'),
                    idempotency_key=request.POST.get('idempotency_key', '').strip(),
                    user=request.user,
                )

            if created:
                messages.success(
                    request,
                    f'Stock In {movement.movement_code}: {product.name} updated from '
                    f'{movement.previous_balance} to {movement.updated_balance} {product.unit}.',
                )
            else:
                messages.info(
                    request,
                    f'Duplicate submission ignored; existing entry {movement.movement_code} already recorded.',
                )
            return redirect('inventory:stock_in')
        except (ValidationError, InvalidOperation, ValueError, IntegrityError) as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            messages.error(request, msg)

    products = (
        Product.objects.for_shop(shop)
        .filter(is_active=True)
        .select_related('category', 'inventory')
        .order_by('name')
    )
    categories = ProductCategory.objects.for_shop(shop).filter(is_active=True).order_by('name')
    vendors = Vendor.objects.for_shop(shop).filter(is_active=True).order_by('name')
    recent_ins = (
        StockMovement.objects.for_shop(shop)
        .filter(direction=StockMovement.Direction.IN)
        .select_related('product', 'vendor', 'created_by')[:20]
    )

    return render(
        request,
        'inventory/stock_in.html',
        {
            'products': products,
            'categories': categories,
            'vendors': vendors,
            'unit_choices': Product.Unit.choices,
            'product_type_choices': Product.ProductType.choices,
            'recent_movements': recent_ins,
            'today_iso': date.today().isoformat(),
            'idempotency_key': uuid.uuid4().hex,
            'preselected_product': request.GET.get('product', ''),
        },
    )


@owner_required
def stock_out_page(request):
    """Dedicated Stock Out page supporting all authorized stock reduction reasons."""
    shop = request.user.shop

    if request.method == 'POST':
        try:
            product_id = request.POST.get('product_id', '').strip()
            product = Product.objects.for_shop(shop).filter(pk=product_id, is_active=True).first()
            if not product:
                raise ValueError('Select a valid product.')

            movement_type = request.POST.get('movement_type', StockMovement.MovementType.ADJUSTMENT_OUT).strip()
            if movement_type not in {c[0] for c in STOCK_OUT_CHOICES}:
                raise ValueError('Select a valid stock-out reason.')

            quantity = Decimal(request.POST.get('quantity', '0') or '0')
            tx_date_str = request.POST.get('transaction_date', '').strip()
            tx_date = date.fromisoformat(tx_date_str) if tx_date_str else date.today()

            movement, _, created = record_stock_out(
                shop=shop,
                product=product,
                quantity=quantity,
                unit=request.POST.get('unit', '').strip() or product.unit,
                movement_type=movement_type,
                transaction_date=tx_date,
                reference_number=request.POST.get('reference_number', '').strip(),
                reason=request.POST.get('reason', '').strip() or dict(STOCK_OUT_CHOICES).get(movement_type, ''),
                notes=request.POST.get('notes', '').strip(),
                idempotency_key=request.POST.get('idempotency_key', '').strip(),
                user=request.user,
            )
            if created:
                messages.success(
                    request,
                    f'Stock Out {movement.movement_code}: {product.name} updated from '
                    f'{movement.previous_balance} to {movement.updated_balance} {product.unit}.',
                )
            else:
                messages.info(request, f'Duplicate submission ignored ({movement.movement_code}).')
            return redirect('inventory:stock_out')
        except (ValidationError, InvalidOperation, ValueError) as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            messages.error(request, msg)

    products = (
        Product.objects.for_shop(shop)
        .filter(is_active=True)
        .select_related('category', 'inventory')
        .order_by('name')
    )
    recent_outs = (
        StockMovement.objects.for_shop(shop)
        .filter(direction=StockMovement.Direction.OUT)
        .select_related('product', 'customer', 'invoice', 'production', 'created_by')[:20]
    )

    return render(
        request,
        'inventory/stock_out.html',
        {
            'products': products,
            'stock_out_choices': STOCK_OUT_CHOICES,
            'unit_choices': Product.Unit.choices,
            'recent_movements': recent_outs,
            'today_iso': date.today().isoformat(),
            'idempotency_key': uuid.uuid4().hex,
            'preselected_product': request.GET.get('product', ''),
        },
    )


@owner_required
def raw_materials_page(request):
    """Dedicated Raw Material Management directory and form."""
    shop = request.user.shop

    if request.method == 'POST':
        action = request.POST.get('action', 'save').strip()
        record_id = request.POST.get('id', '').strip()

        if action == 'delete' and record_id:
            material = get_object_or_404(
                Product.objects.for_shop(shop),
                pk=record_id,
                product_type=Product.ProductType.RAW_MATERIAL,
            )
            try:
                name = material.name
                material.delete()
                messages.success(request, f'Raw material "{name}" deleted.')
            except ProtectedError:
                material.is_active = False
                material.save(update_fields=['is_active', 'updated_at'])
                messages.warning(
                    request,
                    f'Raw material "{material.name}" has movement history and was archived instead.',
                )
            return redirect('inventory:raw_materials')

        try:
            name = request.POST.get('name', '').strip()
            if not name:
                raise ValueError('Material name is required.')
            sku = request.POST.get('sku', '').strip() or _generate_sku(shop, name, prefix='MAT')
            unit = request.POST.get('unit', Product.Unit.CFT).strip()
            if unit not in {c[0] for c in Product.Unit.choices}:
                raise ValueError('Select a valid measurement unit.')

            cost_price = money(Decimal(request.POST.get('cost_price', '0') or '0'))
            reorder_level = money(Decimal(request.POST.get('reorder_level', '5') or '5'))
            if cost_price < 0 or reorder_level < 0:
                raise ValueError('Purchase price and minimum stock level cannot be negative.')

            material_type = request.POST.get('material_type', '').strip()
            storage_location = request.POST.get('storage_location', '').strip()
            description = request.POST.get('description', '').strip()
            category = _get_or_create_category(
                shop,
                request.POST.get('category_id', '').strip(),
                request.POST.get('new_category_name', '').strip(),
                default_name='Raw Materials',
            )
            supplier = None
            supplier_id = request.POST.get('default_supplier_id', '').strip()
            if supplier_id:
                supplier = Vendor.objects.for_shop(shop).filter(pk=supplier_id).first()

            with transaction.atomic():
                if record_id:
                    material = get_object_or_404(
                        Product.objects.for_shop(shop),
                        pk=record_id,
                        product_type=Product.ProductType.RAW_MATERIAL,
                    )
                    material.name = name
                    material.sku = sku
                    material.category = category
                    material.unit = unit
                    material.material_type = material_type
                    material.cost_price = cost_price
                    material.selling_price = material.selling_price or cost_price
                    material.default_supplier = supplier
                    material.description = description
                    material.full_clean()
                    material.save()
                    inv = ensure_product_inventory(material)
                    inv.reorder_level = reorder_level
                    inv.storage_location = storage_location
                    inv.save(update_fields=['reorder_level', 'storage_location', 'updated_at'])
                    messages.success(request, f'Raw material "{material.name}" updated.')
                else:
                    material = Product.objects.create(
                        shop=shop,
                        category=category,
                        product_type=Product.ProductType.RAW_MATERIAL,
                        default_supplier=supplier,
                        sku=sku,
                        name=name,
                        unit=unit,
                        material_type=material_type,
                        cost_price=cost_price,
                        selling_price=cost_price,
                        description=description,
                    )
                    Inventory.objects.create(
                        shop=shop,
                        product=material,
                        quantity_on_hand=Decimal('0.00'),
                        reorder_level=reorder_level,
                        storage_location=storage_location,
                    )
                    initial_qty = money(Decimal(request.POST.get('initial_quantity', '0') or '0'))
                    if initial_qty > 0:
                        record_stock_in(
                            shop=shop,
                            product=material,
                            quantity=initial_qty,
                            unit=unit,
                            unit_cost=cost_price,
                            vendor=supplier,
                            reason='Opening raw material stock',
                            user=request.user,
                            create_purchase=False,
                        )
                    messages.success(request, f'Raw material "{material.name}" added.')
        except (ValidationError, InvalidOperation, ValueError, IntegrityError) as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            messages.error(request, msg)

        return redirect('inventory:raw_materials')

    search = request.GET.get('search', '').strip()
    materials = (
        Product.objects.for_shop(shop)
        .filter(is_active=True, product_type=Product.ProductType.RAW_MATERIAL)
        .select_related('category', 'inventory', 'default_supplier')
        .order_by('name')
    )
    if search:
        materials = materials.filter(
            Q(name__icontains=search) | Q(sku__icontains=search) | Q(material_type__icontains=search)
        )

    categories = ProductCategory.objects.for_shop(shop).filter(is_active=True).order_by('name')
    vendors = Vendor.objects.for_shop(shop).filter(is_active=True).order_by('name')

    return render(
        request,
        'inventory/raw_materials.html',
        {
            'materials': materials,
            'categories': categories,
            'vendors': vendors,
            'unit_choices': Product.Unit.choices,
            'material_presets': CARPENTER_MATERIAL_PRESETS,
            'search': search,
        },
    )


@owner_required
def production_page(request):
    """Production & Raw Material Conversion module."""
    shop = request.user.shop

    if request.method == 'POST':
        try:
            finished_mode = request.POST.get('finished_mode', 'existing').strip()
            quantity_produced = Decimal(request.POST.get('quantity_produced', '0') or '0')
            additional_cost = Decimal(request.POST.get('additional_cost', '0') or '0')
            prod_date_str = request.POST.get('production_date', '').strip()
            prod_date = date.fromisoformat(prod_date_str) if prod_date_str else date.today()
            notes = request.POST.get('notes', '').strip()

            total_rows = int(request.POST.get('materials-TOTAL_FORMS', '0') or 0)
            consumptions = []
            for idx in range(total_rows):
                mat_id = request.POST.get(f'materials-{idx}-raw_material', '').strip()
                qty_raw = request.POST.get(f'materials-{idx}-quantity_consumed', '').strip()
                waste_raw = request.POST.get(f'materials-{idx}-wastage_quantity', '0').strip() or '0'
                if not mat_id and not qty_raw:
                    continue
                mat = Product.objects.for_shop(shop).filter(pk=mat_id, is_active=True).first()
                if not mat:
                    raise ValueError('Every consumed raw material must be a valid item in your shop.')
                consumptions.append(
                    {
                        'raw_material': mat,
                        'quantity_consumed': Decimal(qty_raw or '0'),
                        'wastage_quantity': Decimal(waste_raw),
                        'unit': mat.unit,
                    }
                )

            with transaction.atomic():
                if finished_mode == 'new':
                    new_name = request.POST.get('new_product_name', '').strip()
                    if not new_name:
                        raise ValueError('Finished product name is required.')
                    new_sku = request.POST.get('new_product_sku', '').strip() or _generate_sku(
                        shop, new_name, prefix='FIN'
                    )
                    new_unit = request.POST.get('new_product_unit', Product.Unit.PIECE).strip()
                    if new_unit not in {c[0] for c in Product.Unit.choices}:
                        new_unit = Product.Unit.PIECE
                    selling_price = money(Decimal(request.POST.get('new_selling_price', '0') or '0'))
                    category = _get_or_create_category(
                        shop,
                        request.POST.get('new_category_id', '').strip(),
                        request.POST.get('new_category_name', '').strip(),
                        default_name='Finished Products',
                    )
                    finished_product = Product.objects.create(
                        shop=shop,
                        category=category,
                        product_type=Product.ProductType.FINISHED_PRODUCT,
                        sku=new_sku,
                        name=new_name,
                        unit=new_unit,
                        cost_price=Decimal('0.00'),
                        selling_price=selling_price,
                    )
                    Inventory.objects.create(
                        shop=shop,
                        product=finished_product,
                        quantity_on_hand=Decimal('0.00'),
                    )
                else:
                    finished_id = request.POST.get('finished_product_id', '').strip()
                    finished_product = Product.objects.for_shop(shop).filter(
                        pk=finished_id,
                        is_active=True,
                    ).first()
                    if not finished_product:
                        raise ValueError('Select a valid finished product.')

                production = record_production_run(
                    shop=shop,
                    finished_product=finished_product,
                    quantity_produced=quantity_produced,
                    consumptions=consumptions,
                    production_date=prod_date,
                    additional_cost=additional_cost,
                    notes=notes,
                    user=request.user,
                )

            messages.success(
                request,
                f'Production {production.production_number} confirmed: produced '
                f'{production.quantity_produced} {finished_product.unit} of {finished_product.name} '
                f'(Total cost: ₹{production.total_cost}).',
            )
            return redirect('inventory:production')
        except (ValidationError, InvalidOperation, ValueError, IntegrityError) as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            messages.error(request, msg)

    finished_products = (
        Product.objects.for_shop(shop)
        .filter(is_active=True, product_type=Product.ProductType.FINISHED_PRODUCT)
        .select_related('category', 'inventory')
        .order_by('name')
    )
    raw_materials = (
        Product.objects.for_shop(shop)
        .filter(is_active=True, product_type=Product.ProductType.RAW_MATERIAL)
        .select_related('category', 'inventory')
        .order_by('name')
    )
    categories = ProductCategory.objects.for_shop(shop).filter(is_active=True).order_by('name')
    productions = (
        ProductionRecord.objects.for_shop(shop)
        .select_related('finished_product', 'created_by')
        .prefetch_related('consumptions__raw_material')[:25]
    )

    return render(
        request,
        'inventory/production.html',
        {
            'finished_products': finished_products,
            'raw_materials': raw_materials,
            'categories': categories,
            'unit_choices': Product.Unit.choices,
            'productions': productions,
            'today_iso': date.today().isoformat(),
        },
    )


@owner_required
def stock_movements_page(request):
    """Immutable Digital Stock In / Stock Out / Production Register with CSV export."""
    shop = request.user.shop
    movements = (
        StockMovement.objects.for_shop(shop)
        .select_related(
            'product',
            'product__category',
            'vendor',
            'customer',
            'invoice',
            'production',
            'created_by',
        )
        .order_by('-transaction_date', '-created_at', '-id')
    )

    search = request.GET.get('search', '').strip()
    category_filter = request.GET.get('category', '').strip()
    movement_filter = request.GET.get('type', 'all').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()

    if search:
        movements = movements.filter(
            Q(product__name__icontains=search)
            | Q(product__sku__icontains=search)
            | Q(movement_code__icontains=search)
            | Q(reference_number__icontains=search)
            | Q(supplier_invoice_number__icontains=search)
        )
    if category_filter:
        movements = movements.filter(product__category_id=category_filter)
    if movement_filter == 'stock_in':
        movements = movements.filter(direction=StockMovement.Direction.IN)
    elif movement_filter == 'stock_out':
        movements = movements.filter(direction=StockMovement.Direction.OUT)
    elif movement_filter == 'production':
        movements = movements.filter(
            movement_type__in=[
                StockMovement.MovementType.PRODUCTION_IN,
                StockMovement.MovementType.PRODUCTION_OUT,
                StockMovement.MovementType.WASTAGE_OUT,
            ]
        )
    elif movement_filter in ('sales', 'sale_out'):
        movements = movements.filter(movement_type=StockMovement.MovementType.SALE_OUT)

    if date_from:
        movements = movements.filter(transaction_date__gte=date_from)
    if date_to:
        movements = movements.filter(transaction_date__lte=date_to)

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="stock-movement-register.csv"'
        writer = csv.writer(response)
        writer.writerow([
            'Transaction ID',
            'Date',
            'Product / Material',
            'Code',
            'Type',
            'Qty Added',
            'Qty Removed',
            'Unit',
            'Previous Balance',
            'Updated Balance',
            'Reference',
            'Supplier / Customer',
            'Reason',
            'Recorded By',
        ])
        for m in movements:
            party = m.vendor.name if m.vendor_id else (m.customer.name if m.customer_id else '')
            writer.writerow([
                m.movement_code,
                m.transaction_date.isoformat(),
                m.product.name,
                m.product.sku,
                m.get_movement_type_display(),
                m.quantity_added,
                m.quantity_removed,
                m.unit,
                m.previous_balance,
                m.updated_balance,
                m.reference_number or m.supplier_invoice_number,
                party,
                m.reason,
                m.created_by.full_name if m.created_by_id else '',
            ])
        return response

    paginator = Paginator(movements, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    categories = ProductCategory.objects.for_shop(shop).filter(is_active=True).order_by('name')

    return render(
        request,
        'inventory/movements.html',
        {
            'page_obj': page_obj,
            'movements': page_obj.object_list,
            'categories': categories,
            'search': search,
            'category_filter': category_filter,
            'movement_filter': movement_filter,
            'date_from': date_from,
            'date_to': date_to,
        },
    )
