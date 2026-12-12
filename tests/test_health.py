from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from redis.exceptions import ConnectionError


@override_settings(ALLOWED_HOSTS=["example.com"], SECURE_SSL_REDIRECT=True)
class HealthCheckTests(TestCase):
    @patch("config.health.Redis.from_url")
    def test_returns_healthy_when_dependencies_respond(self, redis_from_url):
        response = self.client.get(
            reverse("healthz"),
            HTTP_HOST="example.com",
            HTTP_X_FORWARDED_PROTO="https",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        redis_from_url.return_value.ping.assert_called_once_with()

    @patch("config.health.Redis.from_url")
    def test_returns_generic_unavailable_response_when_redis_is_down(
        self, redis_from_url
    ):
        redis_from_url.return_value.ping.side_effect = ConnectionError("unavailable")

        response = self.client.get(
            reverse("healthz"),
            HTTP_HOST="example.com",
            HTTP_X_FORWARDED_PROTO="https",
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
