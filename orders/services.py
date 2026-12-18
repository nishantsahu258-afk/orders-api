"""Order write operations.

Every function that mutates an order or its items runs in a transaction and
re-derives the order total from the persisted line items. The customer and
organisation supplied here are expected to have been validated already; the
organisation checks below are a second line of defence.
"""

from decimal import Decimal

from django.db import transaction
from django.http import Http404
from rest_framework.exceptions import ValidationError

from common.exceptions import Conflict
from orders.models import Order, OrderItem
from orders.workflow import validate_transition


def _replace_items(order, items):
    OrderItem.objects.filter(order=order).delete()
    OrderItem.objects.bulk_create(
        OrderItem(
            order=order,
            product_name=item["product_name"],
            quantity=item["quantity"],
            unit_price=item["unit_price"],
        )
        for item in items
    )


def _recalculate_total(order):
    """Sum persisted line totals with Decimal arithmetic and store the result."""
    total = sum(
        (item.line_total for item in OrderItem.objects.filter(order=order)),
        Decimal("0.00"),
    )
    order.total_amount = total
    order.save(update_fields=["total_amount", "updated_at"])
    return total


def _ensure_customer_in_organisation(customer, organisation):
    if customer.organisation_id != organisation.pk:
        raise ValidationError(
            {"customer": ["This customer does not belong to your organisation."]}
        )


@transaction.atomic
def create_order(*, organisation, customer, items):
    """Create a pending order for an organisation and calculate its total."""
    _ensure_customer_in_organisation(customer, organisation)
    order = Order.objects.create(
        organisation=organisation, customer=customer, status=Order.Status.PENDING
    )
    _replace_items(order, items)
    _recalculate_total(order)
    return order


@transaction.atomic
def update_pending_order(*, order_id, organisation, customer=None, items=None):
    """Edit the customer and/or replace the line items of a pending order.

    Confirmed orders (and every later status) are locked. The order row is
    locked for the duration of the transaction so a concurrent transition
    cannot interleave with the edit.
    """
    try:
        order = Order.objects.select_for_update().get(pk=order_id, organisation=organisation)
    except Order.DoesNotExist:
        raise Http404 from None

    if order.status != Order.Status.PENDING:
        raise Conflict(
            f"Order in status '{order.status}' can no longer be modified. "
            "Only pending orders can be edited.",
            code="order_locked",
            current_status=str(order.status),
        )

    if customer is not None:
        _ensure_customer_in_organisation(customer, organisation)
        order.customer = customer
        order.save(update_fields=["customer", "updated_at"])

    if items is not None:
        _replace_items(order, items)
        _recalculate_total(order)

    return order


@transaction.atomic
def transition_order(*, order_id, user, new_status):
    """Move an order to ``new_status`` if the workflow and the user's role allow it."""
    try:
        order = Order.objects.select_for_update().get(
            pk=order_id, organisation_id=user.organisation_id
        )
    except Order.DoesNotExist:
        raise Http404 from None

    validate_transition(order.status, new_status, user.role)
    order.status = new_status
    order.save(update_fields=["status", "updated_at"])
    return order
