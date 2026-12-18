from decimal import Decimal

from orders.models import Order, OrderItem
from orders.tests.base import OrderAPITestCase

ORDERS_URL = "/api/orders/"


class OrderTotalsAndValidationTests(OrderAPITestCase):
    def setUp(self):
        super().setUp()
        self.authenticate(self.admin_a)

    def create_order(self, items, **extra_fields):
        payload = {"customer": self.customer_a.pk, "items": items, **extra_fields}
        return self.client.post(ORDERS_URL, payload, format="json")

    def test_total_is_computed_from_all_line_items(self):
        items = [
            {"product_name": "Notebook", "quantity": 3, "unit_price": "19.99"},
            {"product_name": "Pen Set", "quantity": 2, "unit_price": "5.50"},
            {"product_name": "Eraser", "quantity": 1, "unit_price": "0.01"},
        ]

        response = self.create_order(items)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(response.data["total_amount"], "70.98")
        self.assertEqual(
            [(item["product_name"], item["line_total"]) for item in response.data["items"]],
            [("Notebook", "59.97"), ("Pen Set", "11.00"), ("Eraser", "0.01")],
        )
        order = Order.objects.get(pk=response.data["id"])
        self.assertEqual(order.total_amount, Decimal("70.98"))
        self.assertEqual(order.organisation, self.org_a)
        self.assertEqual(order.customer, self.customer_a)

    def test_decimal_arithmetic_avoids_floating_point_errors(self):
        items = [
            {"product_name": "Sticker", "quantity": 3, "unit_price": "0.10"},
            {"product_name": "Bookmark", "quantity": 1, "unit_price": "0.20"},
        ]

        response = self.create_order(items)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["items"][0]["line_total"], "0.30")
        self.assertEqual(response.data["total_amount"], "0.50")

    def test_client_supplied_total_and_status_are_ignored(self):
        items = [{"product_name": "Notebook", "quantity": 2, "unit_price": "50.00"}]

        response = self.create_order(
            items,
            total_amount="0.01",
            status="delivered",
            organisation=self.org_b.pk,
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(response.data["total_amount"], "100.00")
        order = Order.objects.get(pk=response.data["id"])
        self.assertEqual(order.organisation, self.org_a)

    def test_order_requires_at_least_one_line_item(self):
        for items in ([], None):
            with self.subTest(items=items):
                payload = {"customer": self.customer_a.pk}
                if items is not None:
                    payload["items"] = items
                response = self.client.post(ORDERS_URL, payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn("items", response.data)
        self.assertFalse(Order.objects.exists())

    def test_invalid_quantities_are_rejected(self):
        for quantity in (0, -1, 1.5, "1.5", "two", None, 100_001):
            with self.subTest(quantity=quantity):
                response = self.create_order(
                    [{"product_name": "Notebook", "quantity": quantity, "unit_price": "10.00"}]
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("items", response.data)
        self.assertFalse(Order.objects.exists())

    def test_invalid_unit_prices_are_rejected(self):
        for unit_price in (
            "0.00",
            "-5.00",
            "19.999",
            "19.990",
            "abc",
            None,
            "10000000000.00",
            "1e30",
        ):
            with self.subTest(unit_price=unit_price):
                response = self.create_order(
                    [{"product_name": "Notebook", "quantity": 1, "unit_price": unit_price}]
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("items", response.data)
        self.assertFalse(Order.objects.exists())

    def test_product_name_is_required_and_trimmed(self):
        invalid_items = [
            {"quantity": 1, "unit_price": "10.00"},
            {"product_name": "   ", "quantity": 1, "unit_price": "10.00"},
        ]
        for item in invalid_items:
            with self.subTest(item=item):
                response = self.create_order([item])
                self.assertEqual(response.status_code, 400)
                self.assertIn("items", response.data)

        response = self.create_order(
            [{"product_name": "  Notebook  ", "quantity": 1, "unit_price": "10.00"}]
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["items"][0]["product_name"], "Notebook")

    def test_more_than_100_line_items_are_rejected(self):
        item = {"product_name": "Notebook", "quantity": 1, "unit_price": "10.00"}

        rejected = self.create_order([item] * 101)

        self.assertEqual(rejected.status_code, 400)
        self.assertIn("items", rejected.data)
        self.assertFalse(Order.objects.exists())

    def test_maximum_allowed_values_fit_the_total_column(self):
        items = [
            {"product_name": f"Item {n}", "quantity": 100_000, "unit_price": "9999999999.99"}
            for n in range(100)
        ]

        response = self.create_order(items)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["items"][0]["line_total"], "999999999999000.00")
        self.assertEqual(response.data["total_amount"], "99999999999900000.00")
        self.assertEqual(OrderItem.objects.filter(order_id=response.data["id"]).count(), 100)
