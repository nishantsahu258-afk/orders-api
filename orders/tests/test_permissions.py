from decimal import Decimal

from common.testing import make_order, order_payload
from orders.models import Order
from orders.tests.base import OrderAPITestCase

ORDERS_URL = "/api/orders/"


class OrderPermissionTests(OrderAPITestCase):
    def setUp(self):
        super().setUp()
        self.order = make_order(self.org_a, self.customer_a)

    def test_viewer_can_list_and_retrieve_own_orders(self):
        self.authenticate(self.viewer_a)

        list_response = self.client.get(ORDERS_URL)
        detail_response = self.client.get(self.order_url(self.order))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.data["count"], 1)
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.data["id"], self.order.pk)
        self.assertEqual(detail_response.data["items"][0]["product_name"], "Notebook")

    def test_viewer_cannot_create_or_edit_orders(self):
        self.authenticate(self.viewer_a)

        create_response = self.client.post(
            ORDERS_URL, order_payload(self.customer_a), format="json"
        )
        patch_response = self.client.patch(
            self.order_url(self.order),
            {"items": [{"product_name": "Pen", "quantity": 1, "unit_price": "1.00"}]},
            format="json",
        )

        for response in (create_response, patch_response):
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.data["detail"], "Admin role is required for this action.")
        self.assertEqual(Order.objects.count(), 1)
        self.order.refresh_from_db()
        self.assertEqual(self.order.total_amount, Decimal("100.00"))

    def test_unauthenticated_requests_are_rejected(self):
        responses = {
            "list": self.client.get(ORDERS_URL),
            "create": self.client.post(ORDERS_URL, order_payload(self.customer_a), format="json"),
            "detail": self.client.get(self.order_url(self.order)),
            "transition": self.client.post(
                self.transition_url(self.order), {"status": "confirmed"}, format="json"
            ),
        }

        for name, response in responses.items():
            with self.subTest(request=name):
                self.assertEqual(response.status_code, 401)
