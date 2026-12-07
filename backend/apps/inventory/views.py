from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import F, Q
from rest_framework import status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.commerce.models import Vendor
from apps.core.mixins import ShopScopedModelViewSet
from apps.core.permissions import (
    IsActiveShopUser,
    IsShopManagerOrReadOnly,
    SameShopObjectPermission,
)
from apps.inventory.models import (
    Inventory,
    Product,
    ProductCategory,
    ProductionRecord,
    StockMovement,
)
from apps.inventory.serializers import (
    InventorySerializer,
    ProductCategorySerializer,
    ProductSerializer,
    ProductionRecordSerializer,
    StockMovementSerializer,
)
from apps.inventory.services import (
    ensure_product_inventory,
    get_inventory_overview,
    record_production_run,
    record_stock_in,
    record_stock_out,
)


class ProductCategoryViewSet(ShopScopedModelViewSet):
    """Manage product categories strictly within the authenticated user's shop."""

    queryset = ProductCategory.objects.select_related('shop').all()
    serializer_class = ProductCategorySerializer


class ProductViewSet(ShopScopedModelViewSet):
    """Manage products strictly within the authenticated user's shop."""

    queryset = Product.objects.select_related('shop', 'category', 'inventory', 'default_supplier').all()
    serializer_class = ProductSerializer

    def perform_create(self, serializer):
        product = serializer.save(shop=self.request.user.shop)
        ensure_product_inventory(product)


class RawMaterialViewSet(ShopScopedModelViewSet):
    """Manage raw materials strictly within the authenticated user's shop."""

    queryset = Product.objects.select_related('shop', 'category', 'inventory', 'default_supplier').filter(
        product_type=Product.ProductType.RAW_MATERIAL
    )
    serializer_class = ProductSerializer

    def perform_create(self, serializer):
        product = serializer.save(
            shop=self.request.user.shop,
            product_type=Product.ProductType.RAW_MATERIAL,
        )
        ensure_product_inventory(product)


class InventoryViewSet(ShopScopedModelViewSet):
    """Manage inventory stock levels strictly within the authenticated user's shop."""

    queryset = Inventory.objects.select_related('shop', 'product', 'product__category').all()
    serializer_class = InventorySerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.query_params.get('low_stock') == 'true':
            queryset = queryset.filter(
                quantity_on_hand__gt=0,
                quantity_on_hand__lte=F('reorder_level'),
            )
        if self.request.query_params.get('out_of_stock') == 'true':
            queryset = queryset.filter(quantity_on_hand__lte=0)
        return queryset


class InventoryOverviewAPIView(APIView):
    """Return real-time storage metrics, valuations, and capacity utilization."""

    permission_classes = [IsActiveShopUser]

    def get(self, request):
        overview = get_inventory_overview(request.user.shop)
        payload = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in overview.items()}
        return Response(payload, status=status.HTTP_200_OK)


class ProductSearchAPIView(APIView):
    """Search active shop products for Quotations, Invoices, Stock In, and Stock Out."""

    permission_classes = [IsActiveShopUser]

    def get(self, request):
        shop = request.user.shop
        query = (request.query_params.get('q') or '').strip()
        product_type = (request.query_params.get('product_type') or '').strip()

        qs = (
            Product.objects.for_shop(shop)
            .filter(is_active=True)
            .select_related('category', 'inventory')
        )
        if product_type in (Product.ProductType.RAW_MATERIAL, Product.ProductType.FINISHED_PRODUCT):
            qs = qs.filter(product_type=product_type)
        if query:
            qs = qs.filter(
                Q(name__icontains=query)
                | Q(sku__icontains=query)
                | Q(material_type__icontains=query)
                | Q(category__name__icontains=query)
            )

        results = []
        for product in qs.order_by('name')[:30]:
            inv = getattr(product, 'inventory', None)
            avail = inv.quantity_on_hand if inv else Decimal('0.00')
            results.append(
                {
                    'id': product.id,
                    'name': product.name,
                    'sku': product.sku,
                    'category': product.category.name if product.category_id else '',
                    'product_type': product.product_type,
                    'product_type_label': product.get_product_type_display(),
                    'unit': product.unit,
                    'unit_label': product.get_unit_display(),
                    'cost_price': str(product.cost_price),
                    'selling_price': str(product.selling_price),
                    'available_quantity': str(avail),
                    'stock_status': inv.stock_status if inv else 'out_of_stock',
                    'image_url': request.build_absolute_uri(product.image.url) if product.image else '',
                }
            )
        return Response({'results': results}, status=status.HTTP_200_OK)


class StockInAPIView(APIView):
    """List recent Stock In movements and record atomic Stock In entries."""

    permission_classes = [IsShopManagerOrReadOnly]

    def get(self, request):
        movements = (
            StockMovement.objects.for_shop(request.user.shop)
            .filter(direction=StockMovement.Direction.IN)
            .select_related('product', 'vendor', 'created_by')[:50]
        )
        return Response(StockMovementSerializer(movements, many=True).data)

    def post(self, request):
        shop = request.user.shop
        product_id = request.data.get('product')
        product = Product.objects.for_shop(shop).filter(pk=product_id).first()
        if not product:
            return Response({'product': 'Valid shop product is required.'}, status=400)

        vendor = None
        vendor_id = request.data.get('vendor')
        if vendor_id:
            vendor = Vendor.objects.for_shop(shop).filter(pk=vendor_id).first()
            if not vendor:
                return Response({'vendor': 'Selected supplier does not belong to your shop.'}, status=400)

        try:
            movement, inventory, created = record_stock_in(
                shop=shop,
                product=product,
                quantity=request.data.get('quantity'),
                unit=request.data.get('unit') or product.unit,
                unit_cost=request.data.get('unit_cost'),
                transaction_date=request.data.get('transaction_date') or date.today(),
                vendor=vendor,
                supplier_invoice_number=str(request.data.get('supplier_invoice_number', '')).strip(),
                reference_number=str(request.data.get('reference_number', '')).strip(),
                notes=str(request.data.get('notes', '')).strip(),
                idempotency_key=str(request.data.get('idempotency_key', '')).strip(),
                user=request.user,
            )
        except (DjangoValidationError, InvalidOperation, ValueError, TypeError) as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            return Response({'detail': msg}, status=400)

        return Response(
            {
                'created': created,
                'movement': StockMovementSerializer(movement).data,
                'inventory': InventorySerializer(inventory).data,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class StockOutAPIView(APIView):
    """List recent Stock Out movements and record atomic Stock Out entries."""

    permission_classes = [IsShopManagerOrReadOnly]

    def get(self, request):
        movements = (
            StockMovement.objects.for_shop(request.user.shop)
            .filter(direction=StockMovement.Direction.OUT)
            .select_related('product', 'customer', 'invoice', 'created_by')[:50]
        )
        return Response(StockMovementSerializer(movements, many=True).data)

    def post(self, request):
        shop = request.user.shop
        product_id = request.data.get('product')
        product = Product.objects.for_shop(shop).filter(pk=product_id).first()
        if not product:
            return Response({'product': 'Valid shop product is required.'}, status=400)

        movement_type = request.data.get('movement_type') or StockMovement.MovementType.ADJUSTMENT_OUT
        valid_out_types = {
            StockMovement.MovementType.SALE_OUT,
            StockMovement.MovementType.PRODUCTION_OUT,
            StockMovement.MovementType.DAMAGED_OUT,
            StockMovement.MovementType.WASTAGE_OUT,
            StockMovement.MovementType.ADJUSTMENT_OUT,
            StockMovement.MovementType.OTHER_OUT,
        }
        if movement_type not in valid_out_types:
            return Response({'movement_type': 'Invalid stock-out type.'}, status=400)

        try:
            movement, inventory, created = record_stock_out(
                shop=shop,
                product=product,
                quantity=request.data.get('quantity'),
                unit=request.data.get('unit') or product.unit,
                movement_type=movement_type,
                transaction_date=request.data.get('transaction_date') or date.today(),
                reference_number=str(request.data.get('reference_number', '')).strip(),
                reason=str(request.data.get('reason', '')).strip(),
                notes=str(request.data.get('notes', '')).strip(),
                idempotency_key=str(request.data.get('idempotency_key', '')).strip(),
                user=request.user,
            )
        except (DjangoValidationError, InvalidOperation, ValueError, TypeError) as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            return Response({'detail': msg}, status=400)

        return Response(
            {
                'created': created,
                'movement': StockMovementSerializer(movement).data,
                'inventory': InventorySerializer(inventory).data,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ProductionViewSet(ShopScopedModelViewSet):
    """List production history and execute atomic raw-material-to-finished-goods conversion."""

    queryset = ProductionRecord.objects.select_related('shop', 'finished_product').prefetch_related(
        'consumptions__raw_material'
    )
    serializer_class = ProductionRecordSerializer
    http_method_names = ['get', 'post', 'head', 'options']

    def create(self, request, *args, **kwargs):
        shop = request.user.shop
        finished_id = request.data.get('finished_product')
        finished_product = Product.objects.for_shop(shop).filter(pk=finished_id).first()
        if not finished_product:
            return Response({'finished_product': 'Valid shop finished product is required.'}, status=400)

        raw_consumptions = request.data.get('consumptions') or []
        parsed_consumptions = []
        for item in raw_consumptions:
            mat = Product.objects.for_shop(shop).filter(pk=item.get('raw_material')).first()
            if not mat:
                return Response({'consumptions': 'Every raw material must belong to your shop.'}, status=400)
            parsed_consumptions.append(
                {
                    'raw_material': mat,
                    'quantity_consumed': item.get('quantity_consumed'),
                    'wastage_quantity': item.get('wastage_quantity', 0),
                    'unit': item.get('unit') or mat.unit,
                }
            )

        try:
            production = record_production_run(
                shop=shop,
                finished_product=finished_product,
                quantity_produced=request.data.get('quantity_produced'),
                consumptions=parsed_consumptions,
                production_date=request.data.get('production_date') or date.today(),
                additional_cost=request.data.get('additional_cost', 0),
                notes=str(request.data.get('notes', '')).strip(),
                user=request.user,
            )
        except (DjangoValidationError, InvalidOperation, ValueError, TypeError) as exc:
            msg = '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)
            return Response({'detail': msg}, status=400)

        return Response(
            ProductionRecordSerializer(production).data,
            status=status.HTTP_201_CREATED,
        )


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    """Immutable shop-scoped Stock Movement Register API."""

    queryset = StockMovement.objects.select_related(
        'shop', 'product', 'vendor', 'customer', 'invoice', 'production', 'created_by'
    )
    serializer_class = StockMovementSerializer
    permission_classes = [IsActiveShopUser, SameShopObjectPermission]

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated or not user.shop_id:
            return StockMovement.objects.none()
        qs = StockMovement.objects.for_shop(user.shop_id).select_related(
            'shop', 'product', 'vendor', 'customer', 'invoice', 'production', 'created_by'
        )
        direction = self.request.query_params.get('direction')
        if direction in (StockMovement.Direction.IN, StockMovement.Direction.OUT):
            qs = qs.filter(direction=direction)
        movement_type = self.request.query_params.get('movement_type')
        if movement_type:
            qs = qs.filter(movement_type=movement_type)
        return qs
