from accounts.models import User
from common.testing import (
    AuthenticatedAPITestCase,
    make_customer,
    make_organisation,
    make_user,
)


class OrderAPITestCase(AuthenticatedAPITestCase):
    """Two organisations, each with an admin and a viewer plus sample customers."""

    def setUp(self):
        self.org_a = make_organisation("Acme Retail")
        self.org_b = make_organisation("Globex Traders")
        self.admin_a = make_user(self.org_a, role=User.Role.ADMIN, email="admin@acme.test")
        self.viewer_a = make_user(self.org_a, role=User.Role.VIEWER, email="viewer@acme.test")
        self.admin_b = make_user(self.org_b, role=User.Role.ADMIN, email="admin@globex.test")
        self.viewer_b = make_user(self.org_b, role=User.Role.VIEWER, email="viewer@globex.test")
        self.customer_a = make_customer(self.org_a, name="Riya Sharma", email="riya@example.test")
        self.customer_a2 = make_customer(self.org_a, name="Arjun Mehta", email="arjun@example.test")
        self.customer_b = make_customer(self.org_b, name="Globex Buyer", email="buyer@example.test")

    def order_url(self, order):
        return f"/api/orders/{order.pk}/"

    def transition_url(self, order):
        return f"/api/orders/{order.pk}/transition/"
