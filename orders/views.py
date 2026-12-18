from django.db.models import Count
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import IsAdminOrReadOnly
from common.mixins import OrganisationScopedQuerysetMixin
from orders.models import Order
from orders.serializers import (
    OrderListSerializer,
    OrderSerializer,
    OrderWriteSerializer,
    TransitionSerializer,
)
from orders.services import create_order, transition_order, update_pending_order


class OrderViewSet(
    OrganisationScopedQuerysetMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Orders can be listed, retrieved, created and edited while pending.

    Status changes happen only through the dedicated ``transition`` action.
    PUT and DELETE are intentionally not exposed.
    """

    queryset = Order.objects.all()
    permission_classes = [IsAuthenticated, IsAdminOrReadOnly]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        queryset = super().get_queryset().select_related("customer")
        if self.action == "list":
            queryset = queryset.annotate(item_count=Count("items"))
            status_filter = self.request.query_params.get("status")
            if status_filter is not None:
                if status_filter not in Order.Status.values:
                    valid_values = ", ".join(Order.Status.values)
                    raise ValidationError(
                        {
                            "status": [
                                f"Invalid status '{status_filter}'. "
                                f"Valid values: {valid_values}."
                            ]
                        }
                    )
                queryset = queryset.filter(status=status_filter)
            # Meta.ordering is not applied to aggregate (GROUP BY) queries, so the
            # deterministic newest-first order must be requested explicitly here.
            queryset = queryset.order_by("-created_at", "-id")
        else:
            queryset = queryset.prefetch_related("items")
        return queryset

    def get_serializer_class(self):
        if self.action == "list":
            return OrderListSerializer
        return OrderSerializer

    def _detail_response(self, order, status_code=status.HTTP_200_OK):
        # Re-read through the organisation-scoped queryset so the response
        # always reflects persisted state and prefetched relations.
        order = self.get_queryset().get(pk=order.pk)
        return Response(OrderSerializer(order).data, status=status_code)

    def create(self, request, *args, **kwargs):
        input_serializer = OrderWriteSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        input_serializer.is_valid(raise_exception=True)
        validated = input_serializer.validated_data
        order = create_order(
            organisation=request.user.organisation,
            customer=validated["customer"],
            items=validated["items"],
        )
        return self._detail_response(order, status_code=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        order = self.get_object()
        input_serializer = OrderWriteSerializer(
            data=request.data, partial=True, context=self.get_serializer_context()
        )
        input_serializer.is_valid(raise_exception=True)
        validated = input_serializer.validated_data
        order = update_pending_order(
            order_id=order.pk,
            organisation=request.user.organisation,
            customer=validated.get("customer"),
            items=validated.get("items"),
        )
        return self._detail_response(order)

    @action(detail=True, methods=["post"], url_path="transition")
    def transition(self, request, pk=None):
        order = get_object_or_404(self.get_queryset(), pk=pk)
        input_serializer = TransitionSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        order = transition_order(
            order_id=order.pk,
            user=request.user,
            new_status=input_serializer.validated_data["status"],
        )
        return self._detail_response(order)
