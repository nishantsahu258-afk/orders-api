from decimal import Decimal

from rest_framework import serializers

from customers.models import Customer
from orders.models import Order, OrderItem

# Validation limits. Together they bound the largest possible order total:
# 100 items x 100,000 quantity x 9,999,999,999.99 = 99,999,999,999,900,000.00,
# which fits in Order.total_amount (max_digits=20, decimal_places=2).
MAX_ITEMS_PER_ORDER = 100
MIN_QUANTITY = 1
MAX_QUANTITY = 100_000
MIN_UNIT_PRICE = Decimal("0.01")
MAX_UNIT_PRICE = Decimal("9999999999.99")


class OrderItemInputSerializer(serializers.Serializer):
    product_name = serializers.CharField(max_length=255)
    quantity = serializers.IntegerField(min_value=MIN_QUANTITY, max_value=MAX_QUANTITY)
    # DecimalField rejects values with more than two decimal places instead of rounding them.
    unit_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=MIN_UNIT_PRICE,
        max_value=MAX_UNIT_PRICE,
    )


class OrderWriteSerializer(serializers.Serializer):
    """Validated input for creating an order or editing a pending one.

    Organisation, status and totals are deliberately not accepted from the
    client: the organisation comes from the authenticated user, new orders are
    always pending, and totals are calculated by the server.
    """

    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.none())
    items = OrderItemInputSerializer(many=True, allow_empty=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None:
            # Restricting the queryset to the caller's organisation makes a
            # foreign customer ID fail exactly like a non-existent one.
            self.fields["customer"].queryset = Customer.objects.filter(
                organisation=request.user.organisation
            )
        if self.partial:
            self.fields["items"].required = False

    def validate_items(self, value):
        if len(value) > MAX_ITEMS_PER_ORDER:
            raise serializers.ValidationError(
                f"An order can contain at most {MAX_ITEMS_PER_ORDER} line items."
            )
        return value

    def validate(self, attrs):
        if self.partial and not attrs:
            raise serializers.ValidationError("Provide at least one of 'customer' or 'items'.")
        return attrs


class OrderCustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = ["id", "name", "email"]


class OrderItemSerializer(serializers.ModelSerializer):
    line_total = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)

    class Meta:
        model = OrderItem
        fields = ["id", "product_name", "quantity", "unit_price", "line_total"]


class OrderSerializer(serializers.ModelSerializer):
    customer = OrderCustomerSerializer(read_only=True)
    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = ["id", "customer", "status", "total_amount", "items", "created_at", "updated_at"]


class OrderListSerializer(serializers.ModelSerializer):
    customer = OrderCustomerSerializer(read_only=True)
    item_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "customer",
            "status",
            "total_amount",
            "item_count",
            "created_at",
            "updated_at",
        ]


class TransitionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Order.Status.choices)
