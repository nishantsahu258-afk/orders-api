from decimal import Decimal

from common.testing import make_order, order_payload
from orders.models import Order
from orders.tests.base import OrderAPITestCase

ORDERS_URL = "/api/orders/"


class OrderIsolationTests(OrderAPITestCase):
    def setUp(self):
        super().setUp()
        self.order_a = make_order(self.org_a, self.customer_a)
        self.order_a_confirmed = make_order(
            self.org_a, self.customer_a2, status=Order.Status.CONFIRMED
        )
        self.order_b = make_order(self.org_b, self.customer_b)

    def test_list_only_contains_orders_of_callers_organisation(self):
        self.authenticate(self.admin_a)
        org_a_response = self.client.get(ORDERS_URL)

        self.assertEqual(org_a_response.data["count"], 2)
        self.assertEqual(
            {row["id"] for row in org_a_response.data["results"]},
            {self.order_a.pk, self.order_a_confirmed.pk},
        )

        self.authenticate(self.admin_b)
        org_b_response = self.client.get(ORDERS_URL)

        self.assertEqual(org_b_response.data["count"], 1)
        self.assertEqual(
            [row["id"] for row in org_b_response.data["results"]], [self.order_b.pk]
        )

    def test_retrieving_another_organisations_order_looks_like_a_missing_order(self):
        self.authenticate(self.admin_a)

        foreign_response = self.client.get(self.order_url(self.order_b))
        missing_response = self.client.get(f"{ORDERS_URL}999999/")

        self.assertEqual(foreign_response.status_code, 404)
        self.assertEqual(missing_response.status_code, 404)
        self.assertEqual(foreign_response.data, missing_response.data)
        self.assertNotIn("Globex Buyer", str(foreign_response.data))

    def test_viewer_of_another_organisation_cannot_read_the_order(self):
        self.authenticate(self.viewer_a)

        response = self.client.get(self.order_url(self.order_b))

        self.assertEqual(response.status_code, 404)

    def test_another_organisations_order_cannot_be_edited(self):
        self.authenticate(self.admin_a)

        items_response = self.client.patch(
            self.order_url(self.order_b),
            {"items": [{"product_name": "Hijacked", "quantity": 1, "unit_price": "1.00"}]},
            format="json",
        )
        customer_response = self.client.patch(
            self.order_url(self.order_b), {"customer": self.customer_a.pk}, format="json"
        )

        self.assertEqual(items_response.status_code, 404)
        self.assertEqual(customer_response.status_code, 404)
        self.order_b.refresh_from_db()
        self.assertEqual(self.order_b.customer, self.customer_b)
        self.assertEqual(self.order_b.total_amount, Decimal("100.00"))
        self.assertEqual(
            list(self.order_b.items.values_list("product_name", flat=True)), ["Notebook"]
        )

    def test_another_organisations_order_cannot_be_transitioned(self):
        self.authenticate(self.admin_a)

        response = self.client.post(
            self.transition_url(self.order_b), {"status": "confirmed"}, format="json"
        )

        self.assertEqual(response.status_code, 404)
        self.order_b.refresh_from_db()
        self.assertEqual(self.order_b.status, Order.Status.PENDING)

    def test_order_cannot_reference_another_organisations_customer_on_create(self):
        self.authenticate(self.admin_a)

        response = self.client.post(ORDERS_URL, order_payload(self.customer_b), format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("customer", response.data)
        self.assertEqual(Order.objects.filter(customer=self.customer_b).count(), 1)
        self.assertEqual(Order.objects.filter(organisation=self.org_a).count(), 2)
        self.assertNotIn("Globex Buyer", str(response.data))

    def test_order_cannot_reference_another_organisations_customer_on_update(self):
        self.authenticate(self.admin_a)

        response = self.client.patch(
            self.order_url(self.order_a), {"customer": self.customer_b.pk}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("customer", response.data)
        self.order_a.refresh_from_db()
        self.assertEqual(self.order_a.customer, self.customer_a)

    def test_client_supplied_organisation_is_ignored_on_create(self):
        self.authenticate(self.admin_a)
        payload = {**order_payload(self.customer_a), "organisation": self.org_b.pk}

        response = self.client.post(ORDERS_URL, payload, format="json")

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get(pk=response.data["id"])
        self.assertEqual(order.organisation, self.org_a)
        self.assertNotIn("organisation", response.data)

    def test_status_filter_never_returns_another_organisations_orders(self):
        self.authenticate(self.admin_a)

        pending = self.client.get(f"{ORDERS_URL}?status=pending")
        confirmed = self.client.get(f"{ORDERS_URL}?status=confirmed")

        self.assertEqual([row["id"] for row in pending.data["results"]], [self.order_a.pk])
        self.assertEqual(
            [row["id"] for row in confirmed.data["results"]], [self.order_a_confirmed.pk]
        )
