from django.db.models import ProtectedError
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from accounts.permissions import IsAdminOrReadOnly
from common.exceptions import Conflict
from common.mixins import OrganisationScopedQuerysetMixin
from customers.models import Customer
from customers.serializers import CustomerSerializer


class CustomerViewSet(OrganisationScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
    permission_classes = [IsAuthenticated, IsAdminOrReadOnly]

    def perform_create(self, serializer):
        serializer.save(organisation=self.request.user.organisation)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise Conflict(
                "This customer has orders and cannot be deleted.", code="customer_has_orders"
            ) from None
