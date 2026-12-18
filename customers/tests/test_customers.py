from accounts.models import User
from common.testing import (
    AuthenticatedAPITestCase,
    make_customer,
    make_order,
    make_organisation,
    make_user,
)
from customers.models import Customer
from orders.models import Order
from orders.tests.base import OrderAPITestCase

CUSTOMERS_URL = "/api/customers/"


class CustomerAPITestCase(AuthenticatedAPITestCase):
    def setUp(self):
        self.org_a = make_organisation("Acme Retail")
        self.org_b = make_organisation("Globex Traders")
        self.admin_a = make_user(self.org_a, role=User.Role.ADMIN, email="admin@acme.test")
        self.viewer_a = make_user(self.org_a, role=User.Role.VIEWER, email="viewer@acme.test")
        self.admin_b = make_user(self.org_b, role=User.Role.ADMIN, email="admin@globex.test")
        self.customer_a1 = make_customer(
            self.org_a,
            name="Riya Sharma",
            email="riya@example.test",
            phone="+91 90000 00001",
            address="12 MG Road, Bengaluru",
        )
        self.customer_a2 = make_customer(self.org_a, name="Arjun Mehta", email="arjun@example.test")
        self.customer_b = make_customer(self.org_b, name="Globex Buyer", email="buyer@example.test")

    def detail_url(self, customer):
        return f"{CUSTOMERS_URL}{customer.pk}/"


class CustomerCreateTests(CustomerAPITestCase):
    def setUp(self):
        super().setUp()
        self.authenticate(self.admin_a)

    def test_admin_can_create_customer_with_only_a_name(self):
        response = self.client.post(CUSTOMERS_URL, {"name": "Neha Verma"}, format="json")

        self.assertEqual(response.status_code, 201)
        customer = Customer.objects.get(pk=response.data["id"])
        self.assertEqual(customer.organisation, self.org_a)
        self.assertEqual(customer.name, "Neha Verma")
        self.assertEqual(customer.email, "")
        self.assertEqual(customer.phone, "")
        self.assertEqual(customer.address, "")

    def test_admin_can_create_customer_with_all_fields_and_email_is_normalised(self):
        payload = {
            "name": "  Kabir Nair ",
            "email": "  Kabir@Example.TEST ",
            "phone": "+91 98765 43210",
            "address": "4th Cross, Indiranagar, Bengaluru",
        }

        response = self.client.post(CUSTOMERS_URL, payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Kabir Nair")
        self.assertEqual(response.data["email"], "kabir@example.test")
        self.assertEqual(response.data["phone"], "+91 98765 43210")
        self.assertEqual(response.data["address"], "4th Cross, Indiranagar, Bengaluru")
        self.assertEqual(
            set(response.data),
            {"id", "name", "email", "phone", "address", "created_at", "updated_at"},
        )

    def test_name_is_required(self):
        for payload in ({}, {"name": ""}, {"name": "   "}):
            with self.subTest(payload=payload):
                response = self.client.post(CUSTOMERS_URL, payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn("name", response.data)

    def test_invalid_email_is_rejected(self):
        response = self.client.post(
            CUSTOMERS_URL, {"name": "Neha Verma", "email": "not-an-email"}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)

    def test_client_supplied_organisation_is_ignored(self):
        response = self.client.post(
            CUSTOMERS_URL,
            {"name": "Neha Verma", "organisation": self.org_b.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Customer.objects.get(pk=response.data["id"]).organisation, self.org_a)

    def test_duplicate_email_in_same_organisation_is_rejected_case_insensitively(self):
        response = self.client.post(
            CUSTOMERS_URL, {"name": "Riya Again", "email": "RIYA@EXAMPLE.TEST"}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)
        self.assertEqual(Customer.objects.filter(organisation=self.org_a).count(), 2)

    def test_same_email_is_allowed_in_a_different_organisation(self):
        self.authenticate(self.admin_b)

        response = self.client.post(
            CUSTOMERS_URL, {"name": "Riya at Globex", "email": "riya@example.test"}, format="json"
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Customer.objects.get(pk=response.data["id"]).organisation, self.org_b)

    def test_customers_without_email_are_not_treated_as_duplicates(self):
        first = self.client.post(CUSTOMERS_URL, {"name": "No Email One"}, format="json")
        second = self.client.post(
            CUSTOMERS_URL, {"name": "No Email Two", "email": ""}, format="json"
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(Customer.objects.filter(organisation=self.org_a, email="").count(), 2)


class CustomerUpdateDeleteTests(CustomerAPITestCase):
    def setUp(self):
        super().setUp()
        self.authenticate(self.admin_a)

    def test_admin_can_partially_update_customer(self):
        response = self.client.patch(
            self.detail_url(self.customer_a1), {"phone": "+91 91111 11111"}, format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["phone"], "+91 91111 11111")
        self.assertEqual(response.data["email"], "riya@example.test")
        self.customer_a1.refresh_from_db()
        self.assertEqual(self.customer_a1.phone, "+91 91111 11111")

    def test_admin_can_replace_customer_with_put(self):
        response = self.client.put(
            self.detail_url(self.customer_a1),
            {"name": "Riya S.", "email": "riya.s@example.test"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.customer_a1.refresh_from_db()
        self.assertEqual(self.customer_a1.name, "Riya S.")
        self.assertEqual(self.customer_a1.email, "riya.s@example.test")
        self.assertEqual(self.customer_a1.phone, "")

    def test_update_rejects_email_taken_by_another_customer_in_same_org(self):
        response = self.client.patch(
            self.detail_url(self.customer_a1), {"email": "arjun@example.test"}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)
        self.customer_a1.refresh_from_db()
        self.assertEqual(self.customer_a1.email, "riya@example.test")

    def test_update_accepts_customer_keeping_its_own_email(self):
        response = self.client.patch(
            self.detail_url(self.customer_a1),
            {"name": "Riya Sharma", "email": "riya@example.test"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

    def test_admin_can_delete_customer_without_orders(self):
        response = self.client.delete(self.detail_url(self.customer_a2))

        self.assertEqual(response.status_code, 204)
        self.assertFalse(Customer.objects.filter(pk=self.customer_a2.pk).exists())


class CustomerPermissionTests(CustomerAPITestCase):
    def test_viewer_can_list_and_retrieve_customers_of_own_organisation(self):
        self.authenticate(self.viewer_a)

        list_response = self.client.get(CUSTOMERS_URL)
        detail_response = self.client.get(self.detail_url(self.customer_a1))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.data["count"], 2)
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.data["id"], self.customer_a1.pk)

    def test_viewer_cannot_create_update_or_delete_customers(self):
        self.authenticate(self.viewer_a)
        detail_url = self.detail_url(self.customer_a1)

        responses = {
            "create": self.client.post(CUSTOMERS_URL, {"name": "Blocked"}, format="json"),
            "patch": self.client.patch(detail_url, {"name": "Blocked"}, format="json"),
            "put": self.client.put(detail_url, {"name": "Blocked"}, format="json"),
            "delete": self.client.delete(detail_url),
        }

        for action, response in responses.items():
            with self.subTest(action=action):
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.data["detail"], "Admin role is required for this action.")
        self.assertEqual(Customer.objects.filter(organisation=self.org_a).count(), 2)
        self.customer_a1.refresh_from_db()
        self.assertEqual(self.customer_a1.name, "Riya Sharma")

    def test_unauthenticated_requests_are_rejected(self):
        list_response = self.client.get(CUSTOMERS_URL)
        create_response = self.client.post(CUSTOMERS_URL, {"name": "Blocked"}, format="json")

        self.assertEqual(list_response.status_code, 401)
        self.assertEqual(create_response.status_code, 401)


class CustomerIsolationTests(CustomerAPITestCase):
    def test_list_only_contains_own_organisation_customers(self):
        self.authenticate(self.admin_a)
        org_a_response = self.client.get(CUSTOMERS_URL)

        self.authenticate(self.admin_b)
        org_b_response = self.client.get(CUSTOMERS_URL)

        self.assertEqual(org_a_response.data["count"], 2)
        self.assertEqual(
            {row["id"] for row in org_a_response.data["results"]},
            {self.customer_a1.pk, self.customer_a2.pk},
        )
        self.assertEqual(org_b_response.data["count"], 1)
        self.assertEqual(
            [row["id"] for row in org_b_response.data["results"]], [self.customer_b.pk]
        )

    def test_retrieving_another_organisations_customer_looks_like_a_missing_customer(self):
        self.authenticate(self.admin_a)

        foreign_response = self.client.get(self.detail_url(self.customer_b))
        missing_response = self.client.get(f"{CUSTOMERS_URL}999999/")

        self.assertEqual(foreign_response.status_code, 404)
        self.assertEqual(missing_response.status_code, 404)
        self.assertEqual(foreign_response.data, missing_response.data)
        self.assertNotIn("Globex Buyer", str(foreign_response.data))

    def test_viewer_of_another_organisation_also_gets_404(self):
        self.authenticate(self.viewer_a)

        response = self.client.get(self.detail_url(self.customer_b))

        self.assertEqual(response.status_code, 404)

    def test_cannot_update_another_organisations_customer(self):
        self.authenticate(self.admin_a)

        patch_response = self.client.patch(
            self.detail_url(self.customer_b), {"name": "Hijacked"}, format="json"
        )
        put_response = self.client.put(
            self.detail_url(self.customer_b), {"name": "Hijacked"}, format="json"
        )

        self.assertEqual(patch_response.status_code, 404)
        self.assertEqual(put_response.status_code, 404)
        self.customer_b.refresh_from_db()
        self.assertEqual(self.customer_b.name, "Globex Buyer")

    def test_cannot_delete_another_organisations_customer(self):
        self.authenticate(self.admin_a)

        response = self.client.delete(self.detail_url(self.customer_b))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Customer.objects.filter(pk=self.customer_b.pk).exists())


class CustomerListingTests(CustomerAPITestCase):
    def test_customer_list_is_paginated(self):
        self.authenticate(self.admin_a)
        make_customer(self.org_a, name="Neha Verma", email="neha@example.test")

        first_page = self.client.get(f"{CUSTOMERS_URL}?page_size=2")
        second_page = self.client.get(f"{CUSTOMERS_URL}?page_size=2&page=2")

        self.assertEqual(first_page.data["count"], 3)
        self.assertEqual(len(first_page.data["results"]), 2)
        self.assertIsNotNone(first_page.data["next"])
        self.assertEqual(len(second_page.data["results"]), 1)
        self.assertIsNone(second_page.data["next"])


class CustomerDeletionWithOrdersTests(OrderAPITestCase):
    def test_deleting_a_customer_with_orders_is_rejected(self):
        self.authenticate(self.admin_a)
        order = make_order(self.org_a, self.customer_a)

        response = self.client.delete(f"{CUSTOMERS_URL}{self.customer_a.pk}/")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.data,
            {
                "detail": "This customer has orders and cannot be deleted.",
                "code": "customer_has_orders",
            },
        )
        self.assertTrue(Customer.objects.filter(pk=self.customer_a.pk).exists())
        self.assertTrue(Order.objects.filter(pk=order.pk).exists())

    def test_customer_without_orders_can_still_be_deleted(self):
        self.authenticate(self.admin_a)
        make_order(self.org_a, self.customer_a)

        response = self.client.delete(f"{CUSTOMERS_URL}{self.customer_a2.pk}/")

        self.assertEqual(response.status_code, 204)
        self.assertFalse(Customer.objects.filter(pk=self.customer_a2.pk).exists())
