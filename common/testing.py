"""Small test helpers shared across apps."""

from decimal import Decimal

from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import Organisation, User
from customers.models import Customer
from orders.models import Order, OrderItem

DEFAULT_PASSWORD = "TestPass@123"


def make_organisation(name="Acme Retail"):
    return Organisation.objects.create(name=name)


def make_user(organisation, role=User.Role.ADMIN, email=None, password=DEFAULT_PASSWORD):
    if email is None:
        email = f"{role}-{organisation.pk}@example.test"
    return User.objects.create_user(
        email=email, password=password, organisation=organisation, role=role
    )


def make_customer(organisation, name="Test Customer", **extra_fields):
    return Customer.objects.create(organisation=organisation, name=name, **extra_fields)


def make_order(organisation, customer, items=None, status=Order.Status.PENDING):
    """Create an order directly through the ORM for test setup.

    Workflow and edit-lock tests need orders that already sit in a given status,
    so this helper deliberately bypasses the service layer.
    """
    if items is None:
        items = [{"product_name": "Notebook", "quantity": 2, "unit_price": Decimal("50.00")}]
    order = Order.objects.create(organisation=organisation, customer=customer, status=status)
    OrderItem.objects.bulk_create(OrderItem(order=order, **item) for item in items)
    order.total_amount = sum((item.line_total for item in order.items.all()), Decimal("0.00"))
    order.save(update_fields=["total_amount", "updated_at"])
    return order


def order_payload(customer, items=None):
    """Build a valid JSON payload for creating a pending order."""
    if items is None:
        items = [{"product_name": "Notebook", "quantity": 2, "unit_price": "50.00"}]
    return {"customer": customer.pk, "items": items}


def bearer_token(user):
    return f"Bearer {AccessToken.for_user(user)}"


class AuthenticatedAPITestCase(APITestCase):
    def authenticate(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=bearer_token(user))
