"""Create development demo data.

The command is safe to run repeatedly: organisations, users and customers are
matched on natural keys and updated in place, and sample orders are only
created for an organisation that has no orders yet. Demo passwords are read
from DEMO_ADMIN_PASSWORD / DEMO_VIEWER_PASSWORD and default to the
development-only values documented in the README.
"""

import os
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Organisation, User
from customers.models import Customer
from orders.models import Order
from orders.services import create_order, transition_order

DEVELOPMENT_ADMIN_PASSWORD = "Admin@12345"
DEVELOPMENT_VIEWER_PASSWORD = "Viewer@12345"

ORGANISATIONS = [
    {
        "name": "Acme Retail",
        "users": [
            ("admin@acme.test", User.Role.ADMIN),
            ("viewer@acme.test", User.Role.VIEWER),
        ],
        "customers": [
            {
                "name": "Riya Sharma",
                "email": "riya.sharma@acme-customers.test",
                "phone": "+91 98450 10001",
                "address": "12 MG Road, Bengaluru 560001",
            },
            {
                "name": "Arjun Mehta",
                "email": "arjun.mehta@acme-customers.test",
                "phone": "+91 98450 10002",
                "address": "44 Linking Road, Mumbai 400050",
            },
            {
                "name": "Kavya Iyer",
                "email": "kavya.iyer@acme-customers.test",
                "phone": "+91 98450 10003",
                "address": "7 Anna Salai, Chennai 600002",
            },
        ],
        "orders": [
            {
                "customer": "riya.sharma@acme-customers.test",
                "items": [("Wireless Mouse", 1, "799.00"), ("Mechanical Keyboard", 2, "2499.50")],
                "transitions": [],
            },
            {
                "customer": "arjun.mehta@acme-customers.test",
                "items": [("USB-C Hub", 1, "1899.00"), ("HDMI Cable", 2, "349.00")],
                "transitions": ["confirmed"],
            },
            {
                "customer": "kavya.iyer@acme-customers.test",
                "items": [("Laptop Stand", 1, "1299.00")],
                "transitions": ["cancelled"],
            },
            {
                "customer": "riya.sharma@acme-customers.test",
                "items": [
                    ("27-inch Monitor", 1, "18499.00"),
                    ("Monitor Arm", 1, "3299.00"),
                    ("Surge Protector", 3, "899.00"),
                ],
                "transitions": ["confirmed", "shipped"],
            },
            {
                "customer": "arjun.mehta@acme-customers.test",
                "items": [("Office Chair", 1, "12499.00"), ("Desk Lamp", 1, "1499.00")],
                "transitions": ["confirmed", "shipped", "delivered"],
            },
        ],
    },
    {
        "name": "Globex Traders",
        "users": [
            ("admin@globex.test", User.Role.ADMIN),
            ("viewer@globex.test", User.Role.VIEWER),
        ],
        "customers": [
            {
                "name": "Suresh Nair",
                "email": "suresh.nair@globex-customers.test",
                "phone": "+91 98200 20001",
                "address": "18 FC Road, Pune 411004",
            },
            {
                "name": "Priya Desai",
                "email": "priya.desai@globex-customers.test",
                "phone": "+91 98200 20002",
                "address": "9 CG Road, Ahmedabad 380009",
            },
            {
                "name": "Rahul Verma",
                "email": "rahul.verma@globex-customers.test",
                "phone": "+91 98200 20003",
                "address": "22 Park Street, Kolkata 700016",
            },
        ],
        "orders": [
            {
                "customer": "suresh.nair@globex-customers.test",
                "items": [("Thermal Printer", 1, "6499.00"), ("Label Roll", 10, "89.00")],
                "transitions": [],
            },
            {
                "customer": "priya.desai@globex-customers.test",
                "items": [("Barcode Scanner", 2, "2199.00")],
                "transitions": ["confirmed"],
            },
            {
                "customer": "rahul.verma@globex-customers.test",
                "items": [("Packing Tape", 12, "59.50")],
                "transitions": ["confirmed", "cancelled"],
            },
            {
                "customer": "suresh.nair@globex-customers.test",
                "items": [("Warehouse Shelf", 2, "4499.00"), ("Pallet Jack", 1, "15999.00")],
                "transitions": ["confirmed", "shipped"],
            },
            {
                "customer": "priya.desai@globex-customers.test",
                "items": [("Shipping Scale", 1, "3299.00"), ("Stretch Wrap", 4, "449.00")],
                "transitions": ["confirmed", "shipped", "delivered"],
            },
        ],
    },
]


class Command(BaseCommand):
    help = "Create demo organisations, users, customers and orders (development only, idempotent)."

    @transaction.atomic
    def handle(self, *args, **options):
        admin_password = os.environ.get("DEMO_ADMIN_PASSWORD") or DEVELOPMENT_ADMIN_PASSWORD
        viewer_password = os.environ.get("DEMO_VIEWER_PASSWORD") or DEVELOPMENT_VIEWER_PASSWORD

        orders_created = 0
        for org_spec in ORGANISATIONS:
            organisation, _ = Organisation.objects.get_or_create(name=org_spec["name"])
            users = self._seed_users(
                organisation, org_spec["users"], admin_password, viewer_password
            )
            customers = self._seed_customers(organisation, org_spec["customers"])

            if not Order.objects.filter(organisation=organisation).exists():
                admin = users[User.Role.ADMIN]
                for order_spec in org_spec["orders"]:
                    self._seed_order(organisation, admin, customers, order_spec)
                    orders_created += 1
            else:
                self.stdout.write(
                    f"{organisation.name} already has orders; leaving them untouched."
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo data ready ({orders_created} orders created). "
                f"Totals: {Organisation.objects.count()} organisations, "
                f"{User.objects.count()} users, {Customer.objects.count()} customers, "
                f"{Order.objects.count()} orders."
            )
        )

    def _seed_users(self, organisation, user_specs, admin_password, viewer_password):
        users = {}
        for email, role in user_specs:
            password = admin_password if role == User.Role.ADMIN else viewer_password
            user, created = User.objects.update_or_create(
                email=email, defaults={"organisation": organisation, "role": role}
            )
            if created or not user.check_password(password):
                user.set_password(password)
                user.save(update_fields=["password"])
            users[role] = user
        return users

    def _seed_customers(self, organisation, customer_specs):
        customers = {}
        for spec in customer_specs:
            customer, _ = Customer.objects.update_or_create(
                organisation=organisation,
                email=spec["email"],
                defaults={
                    "name": spec["name"],
                    "phone": spec["phone"],
                    "address": spec["address"],
                },
            )
            customers[spec["email"]] = customer
        return customers

    def _seed_order(self, organisation, admin, customers, order_spec):
        # Orders are created and transitioned through the same services the API
        # uses, so seeded totals and statuses obey the real business rules.
        items = [
            {"product_name": name, "quantity": quantity, "unit_price": Decimal(price)}
            for name, quantity, price in order_spec["items"]
        ]
        order = create_order(
            organisation=organisation,
            customer=customers[order_spec["customer"]],
            items=items,
        )
        for next_status in order_spec["transitions"]:
            order = transition_order(order_id=order.pk, user=admin, new_status=next_status)
