from pathlib import Path

from django.test import SimpleTestCase


class EnvironmentExampleTests(SimpleTestCase):
    def test_documents_expected_variables_without_committing_credentials(self):
        example_path = Path(__file__).resolve().parents[1] / ".env.example"
        variables = {}
        for line in example_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                name, value = line.split("=", 1)
                variables[name] = value

        required = {
            "DJANGO_SECRET_KEY",
            "DJANGO_DEBUG",
            "DJANGO_ALLOWED_HOSTS",
            "DATABASE_URL",
            "REDIS_URL",
            "AI_PROVIDER",
            "AI_MODEL",
            "AI_API_KEY",
            "STORAGE_BACKEND",
            "EMAIL_HOST",
            "EMAIL_PORT",
            "EMAIL_HOST_USER",
            "EMAIL_HOST_PASSWORD",
            "EXECUTION_BACKEND",
            "EXECUTION_WORKER_URL",
            "EXECUTION_WORKER_TOKEN",
        }
        self.assertTrue(required.issubset(variables))

        secret_variables = {
            "DJANGO_SECRET_KEY",
            "POSTGRES_PASSWORD",
            "EMAIL_HOST_PASSWORD",
            "AI_API_KEY",
            "EXECUTION_WORKER_TOKEN",
            "WORKER_HMAC_SECRET",
        }
        self.assertTrue(secret_variables.issubset(variables))
        self.assertTrue(all(variables[name] == "" for name in secret_variables))
