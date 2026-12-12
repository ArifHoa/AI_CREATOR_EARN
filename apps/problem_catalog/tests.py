from django.test import TestCase

from .models import ProblemCategory, ProblemTemplate


class ProblemCatalogTests(TestCase):
    def test_seed_is_idempotent_and_creates_100_templates(self):
        from django.core.management import call_command

        call_command("seed_problem_catalog")
        call_command("seed_problem_catalog")
        self.assertEqual(ProblemCategory.objects.count(), 10)
        self.assertEqual(ProblemTemplate.objects.count(), 100)
        self.assertEqual(ProblemTemplate.objects.values_list("problem_id", flat=True).distinct().count(), 100)

# Create your tests here.
