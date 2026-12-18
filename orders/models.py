from decimal import Decimal

from django.db import models

from accounts.models import Organisation
from customers.models import Customer


class Order(models.Model):
    """An order placed by a customer of one organisation.

    ``total_amount`` is always calculated by the server from the line items.
    Its 20 digits are sized for the validation limits: at most 100 items, each
    with quantity <= 100,000 and unit_price <= 9,999,999,999.99, gives a
    maximum total of 99,999,999,999,900,000.00 (17 integer digits).
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        SHIPPED = "shipped", "Shipped"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    organisation = models.ForeignKey(Organisation, on_delete=models.PROTECT, related_name="orders")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    total_amount = models.DecimalField(max_digits=20, decimal_places=2, default=Decimal("0.00"))
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # Mirrors Status.choices; Meta cannot reference the nested class directly.
            models.CheckConstraint(
                condition=models.Q(
                    status__in=["pending", "confirmed", "shipped", "delivered", "cancelled"]
                ),
                name="orders_order_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(total_amount__gte=0),
                name="orders_order_total_non_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="orders_org_status_idx"),
            models.Index(
                fields=["organisation", "-created_at", "-id"], name="orders_org_created_idx"
            ),
        ]

    def __str__(self):
        return f"Order {self.pk} ({self.status})"


class OrderItem(models.Model):
    """A line item snapshot: product name and unit price are captured at order time."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product_name = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1),
                name="orders_orderitem_quantity_gte_1",
            ),
            models.CheckConstraint(
                condition=models.Q(unit_price__gt=0),
                name="orders_orderitem_unit_price_gt_0",
            ),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.product_name}"

    @property
    def line_total(self):
        return self.unit_price * self.quantity
