from django.urls import include, path

from common.views import health_check

urlpatterns = [
    path("api/health/", health_check, name="health"),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("customers.urls")),
    path("api/", include("orders.urls")),
]
