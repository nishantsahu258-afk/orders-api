import io
import os
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Organisation, User
from common.testing import make_customer, make_order, make_organisation, make_user
from customers.models import Customer
from orders.models import Order, OrderItem

EXPECTED_ORGANISATIONS = {"Acme Retail", "Globex Traders"}
EXPECTED_STATUSES = {"pending", "confirmed", "cancelled", "shipped", "delivered"}


class SeedDemoCommandTests(TestCase):
    def seed(self):
        call_command("seed_demo", stdout=io.StringIO())

    def test_seed_creates_two_organisations_with_users_roles_and_sample_data(self):
        self.seed()

        self.assertEqual(
            set(Organisation.objects.values_list("name", flat=True)), EXPECTED_ORGANISATIONS
        )
        self.assertEqual(User.objects.count(), 4)
        for organisation in Organisation.objects.all():
            with self.subTest(organisation=organisation.name):
                roles = set(
                    User.objects.filter(organisation=organisation).values_list("role", flat=True)
                )
                self.assertEqual(roles, {"admin", "viewer"})
                self.assertEqual(Customer.objects.filter(organisation=organisation).count(), 3)
                orders = Order.objects.filter(organisation=organisation)
                self.assertEqual(orders.count(), 5)
                self.assertEqual(set(orders.values_list("status", flat=True)), EXPECTED_STATUSES)
                for order in orders:
                    self.assertTrue(order.items.exists())
                    self.assertEqual(order.customer.organisation_id, organisation.pk)
                    item_total = sum(
                        (item.line_total for item in order.items.all()), Decimal("0.00")
                    )
                    self.assertEqual(order.total_amount, item_total)

    def test_seeded_users_can_log_in_with_the_documented_development_credentials(self):
        self.seed()
        client = APIClient()

        admin_login = client.post(
            "/api/auth/login/",
            {"email": "admin@acme.test", "password": "Admin@12345"},
            format="json",
        )
        viewer_login = client.post(
            "/api/auth/login/",
            {"email": "viewer@globex.test", "password": "Viewer@12345"},
            format="json",
        )

        self.assertEqual(admin_login.status_code, 200)
        self.assertEqual(admin_login.data["user"]["role"], "admin")
        self.assertEqual(admin_login.data["user"]["organisation"]["name"], "Acme Retail")
        self.assertEqual(viewer_login.status_code, 200)
        self.assertEqual(viewer_login.data["user"]["role"], "viewer")
        self.assertEqual(viewer_login.data["user"]["organisation"]["name"], "Globex Traders")

    def test_seed_is_idempotent(self):
        self.seed()
        first_counts = (
            Organisation.objects.count(),
            User.objects.count(),
            Customer.objects.count(),
            Order.objects.count(),
            OrderItem.objects.count(),
        )
        self.assertEqual(first_counts[:4], (2, 4, 6, 10))
        self.assertGreater(first_counts[4], 0)

        self.seed()

        second_counts = (
            Organisation.objects.count(),
            User.objects.count(),
            Customer.objects.count(),
            Order.objects.count(),
            OrderItem.objects.count(),
        )
        self.assertEqual(first_counts, second_counts)

    def test_seed_does_not_touch_organisations_that_already_have_orders(self):
        organisation = make_organisation("Acme Retail")
        make_user(organisation, role=User.Role.ADMIN, email="owner@acme.test")
        customer = make_customer(organisation, name="Existing Customer")
        make_order(organisation, customer)

        self.seed()

        self.assertEqual(Order.objects.filter(organisation=organisation).count(), 1)
        self.assertEqual(
            Order.objects.filter(organisation__name="Globex Traders").count(), 5
        )
        self.assertEqual(User.objects.filter(organisation=organisation).count(), 3)

    def test_seed_reads_passwords_from_environment(self):
        overrides = {
            "DEMO_ADMIN_PASSWORD": "CustomAdmin@2026",
            "DEMO_VIEWER_PASSWORD": "CustomViewer@2026",
        }
        with mock.patch.dict(os.environ, overrides):
            self.seed()

        admin = User.objects.get(email="admin@globex.test")
        viewer = User.objects.get(email="viewer@globex.test")
        self.assertTrue(admin.check_password("CustomAdmin@2026"))
        self.assertTrue(viewer.check_password("CustomViewer@2026"))
        self.assertEqual(admin.role, User.Role.ADMIN)
        self.assertEqual(viewer.role, User.Role.VIEWER)
