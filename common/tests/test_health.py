from unittest import mock

from django.db.utils import OperationalError
from rest_framework.test import APITestCase


class HealthCheckTests(APITestCase):
    url = "/api/health/"

    def test_health_is_public_and_reports_database_status(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"status": "ok", "database": "ok"})

    def test_health_returns_503_when_database_is_unavailable(self):
        with mock.patch("common.views.connection") as connection:
            connection.cursor.side_effect = OperationalError("database is down")
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data, {"status": "error", "database": "unavailable"})
