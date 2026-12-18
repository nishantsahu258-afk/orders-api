from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsAdminOrReadOnly(BasePermission):
    """Allow any authenticated user to read; restrict writes to organisation admins.

    Used together with ``IsAuthenticated``, so unauthenticated requests are
    rejected with 401 before this check runs.
    """

    message = "Admin role is required for this action."

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return True
        return request.user.is_org_admin
