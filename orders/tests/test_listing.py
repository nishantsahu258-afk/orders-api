from decimal import Decimal

from common.testing import make_order
from orders.models import Order
from orders.tests.base import OrderAPITestCase

ORDERS_URL = "/api/orders/"
Status = Order.Status


class OrderListingTests(OrderAPITestCase):
    def setUp(self):
        super().setUp()
        self.authenticate(self.admin_a)

    def bulk_create_orders(self, count, status=Status.PENDING):
        Order.objects.bulk_create(
            [
                Order(organisation=self.org_a, customer=self.customer_a, status=status)
                for _ in range(count)
            ]
        )

    def ids_newest_first(self):
        return list(
            Order.objects.filter(organisation=self.org_a)
            .order_by("-created_at", "-id")
            .values_list("id", flat=True)
        )

    def test_default_page_size_is_20_with_newest_first_ordering(self):
        self.bulk_create_orders(25)
        expected_ids = self.ids_newest_first()

        response = self.client.get(ORDERS_URL)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 25)
        self.assertEqual([row["id"] for row in response.data["results"]], expected_ids[:20])
        self.assertIsNotNone(response.data["next"])
        self.assertIsNone(response.data["previous"])

    def test_second_page_returns_remaining_orders(self):
        self.bulk_create_orders(25)
        expected_ids = self.ids_newest_first()

        response = self.client.get(f"{ORDERS_URL}?page=2")

        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.data["results"]], expected_ids[20:])
        self.assertIsNone(response.data["next"])
        self.assertIsNotNone(response.data["previous"])

    def test_page_size_parameter_is_capped_at_100(self):
        self.bulk_create_orders(105)

        response = self.client.get(f"{ORDERS_URL}?page_size=500")

        self.assertEqual(response.data["count"], 105)
        self.assertEqual(len(response.data["results"]), 100)
        self.assertIsNotNone(response.data["next"])

    def test_invalid_page_numbers_return_404(self):
        self.bulk_create_orders(3)

        for query in ("page=0", "page=abc", "page=99"):
            with self.subTest(query=query):
                response = self.client.get(f"{ORDERS_URL}?{query}")
                self.assertEqual(response.status_code, 404)

    def test_filter_by_status_returns_only_matching_orders(self):
        self.bulk_create_orders(2, Status.PENDING)
        self.bulk_create_orders(3, Status.CONFIRMED)
        self.bulk_create_orders(1, Status.CANCELLED)

        responses = {
            status: self.client.get(f"{ORDERS_URL}?status={status}")
            for status in ("pending", "confirmed", "cancelled")
        }

        for status, response in responses.items():
            with self.subTest(status=status):
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    {row["status"] for row in response.data["results"]}, {status}
                )
        self.assertEqual(responses["pending"].data["count"], 2)
        self.assertEqual(responses["confirmed"].data["count"], 3)
        self.assertEqual(responses["cancelled"].data["count"], 1)

    def test_filter_combines_with_pagination(self):
        self.bulk_create_orders(2, Status.PENDING)
        self.bulk_create_orders(3, Status.CONFIRMED)

        first_page = self.client.get(f"{ORDERS_URL}?status=confirmed&page_size=2")
        second_page = self.client.get(f"{ORDERS_URL}?status=confirmed&page_size=2&page=2")

        self.assertEqual(first_page.data["count"], 3)
        self.assertEqual(len(first_page.data["results"]), 2)
        self.assertIsNotNone(first_page.data["next"])
        self.assertEqual(len(second_page.data["results"]), 1)
        self.assertIsNotNone(second_page.data["previous"])

        rows = first_page.data["results"] + second_page.data["results"]
        self.assertEqual(len({row["id"] for row in rows}), 3)
        self.assertEqual({row["status"] for row in rows}, {"confirmed"})

    def test_invalid_status_filter_is_rejected(self):
        response = self.client.get(f"{ORDERS_URL}?status=refunded")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["status"],
            [
                "Invalid status 'refunded'. "
                "Valid values: pending, confirmed, shipped, delivered, cancelled."
            ],
        )

    def test_list_returns_item_count_and_customer_summary(self):
        make_order(
            self.org_a,
            self.customer_a,
            items=[
                {"product_name": "Notebook", "quantity": 1, "unit_price": Decimal("10.00")},
                {"product_name": "Pen", "quantity": 2, "unit_price": Decimal("5.00")},
            ],
        )

        response = self.client.get(ORDERS_URL)

        row = response.data["results"][0]
        self.assertEqual(
            set(row),
            {"id", "customer", "status", "total_amount", "item_count", "created_at", "updated_at"},
        )
        self.assertEqual(row["item_count"], 2)
        self.assertEqual(row["total_amount"], "20.00")
        self.assertEqual(
            row["customer"],
            {"id": self.customer_a.pk, "name": "Riya Sharma", "email": "riya@example.test"},
        )
