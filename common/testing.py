"""Small test helpers shared across apps."""

from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import Organisation, User
from customers.models import Customer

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


def bearer_token(user):
    return f"Bearer {AccessToken.for_user(user)}"


class AuthenticatedAPITestCase(APITestCase):
    def authenticate(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=bearer_token(user))
