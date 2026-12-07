from rest_framework import serializers

from apps.core.mixins import ShopScopedSerializerMixin
from apps.commerce.models import Invoice, InvoiceItem, NotificationLog, Purchase, PurchaseItem, Quotation, QuotationItem, ReturnRequest, Sale, SaleItem, Vendor


class VendorSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = Vendor
        fields = ('id', 'shop', 'name', 'phone', 'email', 'address', 'gst_number', 'is_active', 'created_at', 'updated_at')
        read_only_fields = ('id', 'shop', 'created_at', 'updated_at')


class PurchaseItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseItem
        fields = ('id', 'product', 'quantity', 'unit_cost', 'line_total')
        read_only_fields = ('id', 'line_total')


class PurchaseSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    items = PurchaseItemSerializer(many=True)

    class Meta:
        model = Purchase
        fields = ('id', 'shop', 'vendor', 'purchase_number', 'purchase_date', 'reference_number', 'status', 'subtotal', 'discount_amount', 'gst_amount', 'total_amount', 'notes', 'items', 'created_at', 'updated_at')
        read_only_fields = ('id', 'shop', 'subtotal', 'discount_amount', 'gst_amount', 'total_amount', 'created_at', 'updated_at')

    def validate_vendor(self, value):
        return self.validate_same_shop_object(value, 'vendor')

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError('At least one purchase item is required.')
        return value


class QuotationItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuotationItem
        fields = ('id', 'product', 'description', 'quantity', 'unit_price', 'discount_percentage', 'line_total')
        read_only_fields = ('id', 'line_total')


class QuotationSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    items = QuotationItemSerializer(many=True)

    class Meta:
        model = Quotation
        fields = ('id', 'shop', 'customer', 'quotation_number', 'quotation_date', 'valid_until', 'status', 'discount_percentage', 'gst_percentage', 'subtotal', 'discount_amount', 'gst_amount', 'total_amount', 'notes', 'items', 'created_at', 'updated_at')
        read_only_fields = ('id', 'shop', 'subtotal', 'discount_amount', 'gst_amount', 'total_amount', 'created_at', 'updated_at')

    def validate_customer(self, value):
        return self.validate_same_shop_object(value, 'customer')


class SaleItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleItem
        fields = ('id', 'product', 'description', 'quantity', 'unit_price', 'discount_percentage', 'line_total')
        read_only_fields = ('id', 'line_total')


class SaleSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    items = SaleItemSerializer(many=True)

    class Meta:
        model = Sale
        fields = ('id', 'shop', 'customer', 'quotation', 'sale_number', 'sale_date', 'status', 'discount_percentage', 'gst_percentage', 'subtotal', 'discount_amount', 'gst_amount', 'total_amount', 'paid_amount', 'notes', 'items', 'created_at', 'updated_at')
        read_only_fields = ('id', 'shop', 'subtotal', 'discount_amount', 'gst_amount', 'total_amount', 'created_at', 'updated_at')

    def validate_customer(self, value):
        return self.validate_same_shop_object(value, 'customer')


class InvoiceItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceItem
        fields = ('id', 'product', 'description', 'quantity', 'rate', 'line_total')
        read_only_fields = ('id', 'line_total')


class InvoiceSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    items = InvoiceItemSerializer(many=True, required=False)

    class Meta:
        model = Invoice
        fields = (
            'id',
            'shop',
            'sale',
            'quotation',
            'customer',
            'invoice_number',
            'invoice_date',
            'due_date',
            'status',
            'stock_deducted',
            'gst_percentage',
            'subtotal',
            'discount_amount',
            'gst_amount',
            'total_amount',
            'payment_status',
            'paid_amount',
            'notes',
            'issued_at',
            'pdf',
            'items',
        )
        read_only_fields = (
            'id',
            'shop',
            'stock_deducted',
            'subtotal',
            'discount_amount',
            'gst_amount',
            'total_amount',
            'issued_at',
            'pdf',
        )


class NotificationLogSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = NotificationLog
        fields = ('id', 'shop', 'customer', 'invoice', 'channel', 'recipient', 'message', 'status', 'provider_response', 'created_at', 'updated_at')
        read_only_fields = ('id', 'shop', 'status', 'provider_response', 'created_at', 'updated_at')


class ReturnRequestSerializer(ShopScopedSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = ReturnRequest
        fields = ('id', 'shop', 'customer', 'sale', 'reason', 'status', 'created_at', 'updated_at')
        read_only_fields = ('id', 'shop', 'created_at', 'updated_at')
