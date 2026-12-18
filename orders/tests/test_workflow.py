from common.testing import make_order
from orders.models import Order
from orders.tests.base import OrderAPITestCase

Status = Order.Status

VALID_TRANSITIONS = [
    (Status.PENDING, Status.CONFIRMED),
    (Status.PENDING, Status.CANCELLED),
    (Status.CONFIRMED, Status.SHIPPED),
    (Status.CONFIRMED, Status.CANCELLED),
    (Status.SHIPPED, Status.DELIVERED),
]
INVALID_TRANSITIONS = [
    (source, target)
    for source in Status.values
    for target in Status.values
    if (source, target) not in VALID_TRANSITIONS
]
EXPECTED_ALLOWED_NEXT = {
    "pending": ["confirmed", "cancelled"],
    "confirmed": ["shipped", "cancelled"],
    "shipped": ["delivered"],
    "delivered": [],
    "cancelled": [],
}


class OrderWorkflowTests(OrderAPITestCase):
    def setUp(self):
        super().setUp()
        self.authenticate(self.admin_a)

    def post_transition(self, order, status):
        return self.client.post(self.transition_url(order), {"status": status}, format="json")

    def test_every_valid_transition_succeeds(self):
        for source, target in VALID_TRANSITIONS:
            with self.subTest(source=source, target=target):
                order = make_order(self.org_a, self.customer_a, status=source)

                response = self.post_transition(order, target)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["status"], target)
                self.assertEqual(response.data["id"], order.pk)
                self.assertEqual(response.data["total_amount"], "100.00")
                order.refresh_from_db()
                self.assertEqual(order.status, target)

    def test_transition_response_contains_the_full_order(self):
        order = make_order(self.org_a, self.customer_a)

        response = self.post_transition(order, Status.CONFIRMED)

        self.assertEqual(
            set(response.data),
            {"id", "customer", "status", "total_amount", "items", "created_at", "updated_at"},
        )
        self.assertEqual(response.data["customer"]["id"], self.customer_a.pk)
        self.assertEqual(len(response.data["items"]), 1)
        self.assertEqual(response.data["items"][0]["line_total"], "100.00")

    def test_every_invalid_transition_is_rejected(self):
        self.assertEqual(len(INVALID_TRANSITIONS), 20)

        for source, target in INVALID_TRANSITIONS:
            with self.subTest(source=source, target=target):
                order = make_order(self.org_a, self.customer_a, status=source)

                response = self.post_transition(order, target)

                self.assertEqual(response.status_code, 409)
                self.assertEqual(
                    response.data,
                    {
                        "detail": f"Cannot transition order from '{source}' to '{target}'.",
                        "code": "invalid_transition",
                        "current_status": source,
                        "requested_status": target,
                        "allowed_transitions": EXPECTED_ALLOWED_NEXT[source],
                    },
                )
                order.refresh_from_db()
                self.assertEqual(order.status, source)

    def test_terminal_states_have_no_outgoing_transitions(self):
        for terminal_status in (Status.DELIVERED, Status.CANCELLED):
            for target in Status.values:
                with self.subTest(terminal_status=terminal_status, target=target):
                    order = make_order(self.org_a, self.customer_a, status=terminal_status)

                    response = self.post_transition(order, target)

                    self.assertEqual(response.status_code, 409)
                    self.assertEqual(response.data["allowed_transitions"], [])
                    order.refresh_from_db()
                    self.assertEqual(order.status, terminal_status)

    def test_unknown_or_missing_status_is_rejected(self):
        order = make_order(self.org_a, self.customer_a)
        url = self.transition_url(order)

        unknown = self.client.post(url, {"status": "refunded"}, format="json")
        missing = self.client.post(url, {}, format="json")

        self.assertEqual(unknown.status_code, 400)
        self.assertIn("status", unknown.data)
        self.assertEqual(missing.status_code, 400)
        self.assertIn("status", missing.data)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.PENDING)

    def test_viewer_cannot_transition_orders(self):
        order = make_order(self.org_a, self.customer_a)
        self.authenticate(self.viewer_a)

        response = self.post_transition(order, Status.CONFIRMED)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["detail"], "Admin role is required for this action.")
        order.refresh_from_db()
        self.assertEqual(order.status, Status.PENDING)

    def test_transition_of_missing_order_returns_404(self):
        missing = self.client.post(
            "/api/orders/999999/transition/", {"status": "confirmed"}, format="json"
        )
        malformed = self.client.post(
            "/api/orders/not-an-id/transition/", {"status": "confirmed"}, format="json"
        )

        self.assertEqual(missing.status_code, 404)
        self.assertEqual(malformed.status_code, 404)

    def test_status_cannot_be_changed_through_patch(self):
        order = make_order(self.org_a, self.customer_a)

        status_only = self.client.patch(
            self.order_url(order), {"status": Status.SHIPPED}, format="json"
        )

        self.assertEqual(status_only.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.PENDING)

    def test_patch_ignores_status_when_updating_allowed_fields(self):
        order = make_order(self.org_a, self.customer_a)

        response = self.client.patch(
            self.order_url(order),
            {
                "status": Status.SHIPPED,
                "items": [{"product_name": "Pen", "quantity": 1, "unit_price": "10.00"}],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], Status.PENDING)
        self.assertEqual(response.data["total_amount"], "10.00")
        order.refresh_from_db()
        self.assertEqual(order.status, Status.PENDING)
