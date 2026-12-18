from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from common.testing import DEFAULT_PASSWORD, make_organisation, make_user

LOGIN_URL = "/api/auth/login/"
REFRESH_URL = "/api/auth/refresh/"
LOGOUT_URL = "/api/auth/logout/"
ME_URL = "/api/auth/me/"


class LoginTests(APITestCase):
    def setUp(self):
        self.organisation = make_organisation("Acme Retail")
        self.user = make_user(
            self.organisation, role=User.Role.ADMIN, email="admin@acme.test"
        )

    def login(self, email="admin@acme.test", password=DEFAULT_PASSWORD):
        return self.client.post(LOGIN_URL, {"email": email, "password": password}, format="json")

    def test_login_returns_token_pair_and_user_profile(self):
        response = self.login()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"access", "refresh", "user"})
        self.assertEqual(
            response.data["user"],
            {
                "id": self.user.pk,
                "email": "admin@acme.test",
                "role": "admin",
                "organisation": {"id": self.organisation.pk, "name": "Acme Retail"},
            },
        )

        # The returned access token authenticates subsequent requests.
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        me_response = self.client.get(ME_URL)
        self.assertEqual(me_response.status_code, 200)
        self.assertEqual(me_response.data["email"], "admin@acme.test")
        self.assertEqual(me_response.data["organisation"]["id"], self.organisation.pk)

    def test_login_email_is_case_insensitive_and_trimmed(self):
        response = self.login(email="  Admin@ACME.test ")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["email"], "admin@acme.test")

    def test_login_with_wrong_password_is_rejected(self):
        response = self.login(password="wrong-password")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.data["detail"], "No active account found with the given credentials"
        )

    def test_login_with_unknown_email_returns_same_error_as_wrong_password(self):
        wrong_password = self.login(password="wrong-password")
        unknown_email = self.login(email="nobody@acme.test")

        self.assertEqual(unknown_email.status_code, 401)
        self.assertEqual(unknown_email.data, wrong_password.data)

    def test_inactive_user_cannot_log_in(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.login()

        self.assertEqual(response.status_code, 401)

    def test_login_requires_email_and_password(self):
        response = self.client.post(LOGIN_URL, {}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)
        self.assertIn("password", response.data)


class TokenHandlingTests(APITestCase):
    def setUp(self):
        self.organisation = make_organisation()
        self.user = make_user(self.organisation, role=User.Role.VIEWER, email="viewer@acme.test")
        login = self.client.post(
            LOGIN_URL,
            {"email": self.user.email, "password": DEFAULT_PASSWORD},
            format="json",
        )
        self.access = login.data["access"]
        self.refresh = login.data["refresh"]

    def test_me_rejects_missing_token(self):
        response = self.client.get(ME_URL)

        self.assertEqual(response.status_code, 401)

    def test_me_rejects_malformed_token(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")

        response = self.client.get(ME_URL)

        self.assertEqual(response.status_code, 401)

    def test_expired_access_token_is_rejected(self):
        token = AccessToken.for_user(self.user)
        token.set_exp(lifetime=timedelta(seconds=-1))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        response = self.client.get(ME_URL)

        self.assertEqual(response.status_code, 401)

    def test_refresh_returns_new_access_token(self):
        response = self.client.post(REFRESH_URL, {"refresh": self.refresh}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        self.assertEqual(self.client.get(ME_URL).status_code, 200)

    def test_refresh_rejects_invalid_token(self):
        response = self.client.post(REFRESH_URL, {"refresh": "not-a-token"}, format="json")

        self.assertEqual(response.status_code, 401)

    def test_logout_requires_authentication(self):
        response = self.client.post(LOGOUT_URL, {"refresh": self.refresh}, format="json")

        self.assertEqual(response.status_code, 401)

    def test_logout_blacklists_refresh_token(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.access}")

        logout_response = self.client.post(LOGOUT_URL, {"refresh": self.refresh}, format="json")

        self.assertEqual(logout_response.status_code, 205)
        self.client.credentials()
        refresh_response = self.client.post(REFRESH_URL, {"refresh": self.refresh}, format="json")
        self.assertEqual(refresh_response.status_code, 401)

    def test_logout_rejects_invalid_refresh_token(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.access}")

        response = self.client.post(LOGOUT_URL, {"refresh": "not-a-token"}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("refresh", response.data)


class UserModelTests(TestCase):
    def test_create_user_normalises_email_and_hashes_password(self):
        organisation = make_organisation()

        user = User.objects.create_user(
            email="Mixed.Case@Example.COM",
            password="Secret@123",
            organisation=organisation,
            role=User.Role.VIEWER,
        )

        self.assertEqual(user.email, "mixed.case@example.com")
        self.assertTrue(user.check_password("Secret@123"))
        self.assertNotEqual(user.password, "Secret@123")

    def test_create_user_requires_an_organisation(self):
        with self.assertRaisesMessage(ValueError, "organisation"):
            User.objects.create_user(
                email="orphan@example.test", password="Secret@123", organisation=None, role="admin"
            )

    def test_database_rejects_unknown_role(self):
        organisation = make_organisation()

        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                email="bad-role@example.test",
                password="Secret@123",
                organisation=organisation,
                role="superuser",
            )
