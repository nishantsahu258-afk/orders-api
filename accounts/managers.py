from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    """Create users with a normalised email and an explicit organisation."""

    use_in_migrations = True

    def _create_user(self, email, password, *, organisation, role, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address.")
        if organisation is None:
            raise ValueError("Users must belong to an organisation.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, organisation=organisation, role=role, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, *, organisation, role, **extra_fields):
        return self._create_user(
            email, password, organisation=organisation, role=role, **extra_fields
        )

    def create_superuser(self, email, password, *, organisation, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        return self._create_user(
            email, password, organisation=organisation, role="admin", **extra_fields
        )
