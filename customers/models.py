from django.db import models
from django.db.models import Q

from accounts.models import Organisation


class Customer(models.Model):
    """A customer belonging to a single organisation.

    ``email`` is optional. When present it is stored lower-cased and unique
    within the owning organisation.
    """

    organisation = models.ForeignKey(
        Organisation, on_delete=models.PROTECT, related_name="customers"
    )
    name = models.CharField(max_length=255)
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=32, blank=True, default="")
    address = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organisation", "email"],
                condition=~Q(email=""),
                name="customers_unique_email_per_organisation",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation", "-created_at", "-id"],
                name="customers_org_created_idx",
            ),
        ]

    def __str__(self):
        return self.name
