from decimal import Decimal

from common.testing import make_order
from orders.models import Order, OrderItem
from orders.tests.base import OrderAPITestCase

Status = Order.Status


class OrderEditTests(OrderAPITestCase):
    def setUp(self):
        super().setUp()
        self.authenticate(self.admin_a)
        self.order = make_order(self.org_a, self.customer_a)

    def patch(self, payload, order=None):
        return self.client.patch(self.order_url(order or self.order), payload, format="json")

    def test_admin_can_replace_items_of_pending_order_and_total_is_recalculated(self):
        response = self.patch(
            {
                "items": [
                    {"product_name": "Sketchbook", "quantity": 3, "unit_price": "12.50"},
                    {"product_name": "Gel Pen", "quantity": 1, "unit_price": "4.99"},
                ]
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(response.data["total_amount"], "42.49")
        self.assertEqual(
            [
                (item["product_name"], item["quantity"], item["unit_price"], item["line_total"])
                for item in response.data["items"]
            ],
            [("Sketchbook", 3, "12.50", "37.50"), ("Gel Pen", 1, "4.99", "4.99")],
        )
        self.order.refresh_from_db()
        self.assertEqual(self.order.total_amount, Decimal("42.49"))
        self.assertEqual(
            list(OrderItem.objects.filter(order=self.order).values_list("product_name", flat=True)),
            ["Sketchbook", "Gel Pen"],
        )

    def test_admin_can_change_customer_of_pending_order(self):
        response = self.patch({"customer": self.customer_a2.pk})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["customer"]["id"], self.customer_a2.pk)
        self.assertEqual(response.data["customer"]["name"], "Arjun Mehta")
        self.assertEqual(response.data["total_amount"], "100.00")
        self.order.refresh_from_db()
        self.assertEqual(self.order.customer, self.customer_a2)

    def test_patch_requires_at_least_one_updatable_field(self):
        for payload in ({}, {"total_amount": "0.01"}, {"status": Status.CONFIRMED}):
            with self.subTest(payload=payload):
                response = self.patch(payload)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.data["non_field_errors"],
                    ["Provide at least one of 'customer' or 'items'."],
                )
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Status.PENDING)

    def test_client_supplied_total_is_ignored_on_patch(self):
        response = self.patch(
            {
                "items": [{"product_name": "Pen", "quantity": 5, "unit_price": "5.00"}],
                "total_amount": "0.01",
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_amount"], "25.00")
        self.order.refresh_from_db()
        self.assertEqual(self.order.total_amount, Decimal("25.00"))

    def test_invalid_items_are_rejected_and_existing_items_are_kept(self):
        invalid_item_lists = [
            [],
            [{"product_name": "Pen", "quantity": 0, "unit_price": "1.00"}],
            [{"product_name": "Pen", "quantity": 1, "unit_price": "1.999"}],
        ]

        for items in invalid_item_lists:
            with self.subTest(items=items):
                response = self.patch({"items": items})
                self.assertEqual(response.status_code, 400)
                self.assertIn("items", response.data)

        self.order.refresh_from_db()
        self.assertEqual(self.order.total_amount, Decimal("100.00"))
        self.assertEqual(
            list(OrderItem.objects.filter(order=self.order).values_list("product_name", flat=True)),
            ["Notebook"],
        )

    def test_non_pending_orders_are_locked(self):
        new_items = [{"product_name": "Hijacked", "quantity": 1, "unit_price": "1.00"}]

        for status in (Status.CONFIRMED, Status.SHIPPED, Status.DELIVERED, Status.CANCELLED):
            order = make_order(self.org_a, self.customer_a, status=status)
            with self.subTest(status=status):
                items_response = self.patch({"items": new_items}, order=order)
                customer_response = self.patch({"customer": self.customer_a2.pk}, order=order)

                for response in (items_response, customer_response):
                    self.assertEqual(response.status_code, 409)
                    self.assertEqual(
                        response.data,
                        {
                            "detail": (
                                f"Order in status '{status}' can no longer be modified. "
                                "Only pending orders can be edited."
                            ),
                            "code": "order_locked",
                            "current_status": status,
                        },
                    )
                order.refresh_from_db()
                self.assertEqual(order.customer, self.customer_a)
                self.assertEqual(order.total_amount, Decimal("100.00"))
                remaining_items = list(
                    OrderItem.objects.filter(order=order).values_list("product_name", flat=True)
                )
                self.assertEqual(remaining_items, ["Notebook"])

    def test_put_and_delete_are_not_exposed(self):
        put_response = self.client.put(
            self.order_url(self.order), {"customer": self.customer_a.pk}, format="json"
        )
        delete_response = self.client.delete(self.order_url(self.order))

        self.assertEqual(put_response.status_code, 405)
        self.assertEqual(delete_response.status_code, 405)
        self.assertTrue(Order.objects.filter(pk=self.order.pk).exists())

    def test_patching_a_missing_order_returns_404(self):
        for url in ("/api/orders/999999/", "/api/orders/not-an-id/"):
            with self.subTest(url=url):
                response = self.client.patch(url, {"customer": self.customer_a.pk}, format="json")
                self.assertEqual(response.status_code, 404)
