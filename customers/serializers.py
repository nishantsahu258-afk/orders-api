from rest_framework import serializers

from customers.models import Customer


class CustomerSerializer(serializers.ModelSerializer):
    # Defaults give PUT/create their replacement semantics: an omitted optional
    # field becomes empty. PATCH (partial=True) skips defaults and leaves it unchanged.
    email = serializers.EmailField(required=False, allow_blank=True, default="", max_length=254)
    phone = serializers.CharField(required=False, allow_blank=True, default="", max_length=32)
    address = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)

    class Meta:
        model = Customer
        fields = ["id", "name", "email", "phone", "address", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_email(self, value):
        email = value.strip().lower()
        if not email:
            return ""
        organisation = self.instance.organisation if self.instance else self._request_organisation()
        duplicates = Customer.objects.filter(organisation=organisation, email=email)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError(
                "A customer with this email already exists in your organisation."
            )
        return email

    def _request_organisation(self):
        return self.context["request"].user.organisation
