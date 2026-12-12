from django.apps import apps
from django.test import SimpleTestCase


class ProjectStructureTests(SimpleTestCase):
    def test_application_packages_keep_their_django_labels(self):
        packages = {
            "accounts": "apps.accounts",
            "organizations": "apps.organizations",
            "teams": "apps.teams",
            "projects": "apps.projects",
            "problem_catalog": "apps.problem_catalog",
            "problems": "apps.problems",
            "attachments": "apps.attachments",
            "ai_engine": "apps.ai_engine",
            "audit": "apps.audit",
            "workspace": "apps.workspace",
            "api": "apps.api",
        }

        for label, package in packages.items():
            with self.subTest(label=label):
                app_config = apps.get_app_config(label)
                self.assertEqual(app_config.name, package)
                self.assertEqual(app_config.label, label)
