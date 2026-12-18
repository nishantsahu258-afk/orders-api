"""Order status workflow.

    pending ──► confirmed ──► shipped ──► delivered  (terminal)
       │             │
       └─────────────┴──────► cancelled              (terminal)

Only organisation admins may perform transitions. Every rule lives in the
``TRANSITIONS`` table below so the view, the service layer and the tests all
read the same definition.
"""

from rest_framework.exceptions import PermissionDenied

from accounts.models import User
from common.exceptions import Conflict
from orders.models import Order

Status = Order.Status

# current status -> {target status: roles allowed to make the transition}
TRANSITIONS = {
    Status.PENDING: {
        Status.CONFIRMED: {User.Role.ADMIN},
        Status.CANCELLED: {User.Role.ADMIN},
    },
    Status.CONFIRMED: {
        Status.SHIPPED: {User.Role.ADMIN},
        Status.CANCELLED: {User.Role.ADMIN},
    },
    Status.SHIPPED: {
        Status.DELIVERED: {User.Role.ADMIN},
    },
    Status.DELIVERED: {},
    Status.CANCELLED: {},
}


def allowed_next_statuses(current_status):
    return list(TRANSITIONS.get(current_status, {}))


def validate_transition(current_status, target_status, role):
    """Raise 409 for transitions the workflow forbids and 403 for disallowed roles."""
    allowed_targets = TRANSITIONS.get(current_status, {})
    if target_status not in allowed_targets:
        raise Conflict(
            f"Cannot transition order from '{current_status}' to '{target_status}'.",
            code="invalid_transition",
            current_status=str(current_status),
            requested_status=str(target_status),
            allowed_transitions=[str(status) for status in allowed_targets],
        )
    if role not in allowed_targets[target_status]:
        raise PermissionDenied("Your role is not allowed to perform this transition.")
