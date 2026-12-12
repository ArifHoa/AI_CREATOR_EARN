from types import SimpleNamespace
from unittest.mock import Mock

from django.test import TestCase

from services.ai.providers import (
    AIRequestService,
    AIResponseValidator,
    DisabledAIProvider,
)


class AIAdapterTests(TestCase):
    def test_validator_accepts_required_schema(self):
        payload = DisabledAIProvider().analyze({
            "description": "A test problem",
        })
        validated = AIResponseValidator.validate(payload)
        self.assertIn("problem_summary", validated)

    def test_validator_rejects_missing_fields(self):
        with self.assertRaises(ValueError):
            AIResponseValidator.validate({"problem_summary": "Incomplete"})

    def test_validator_rejects_invalid_confidence(self):
        payload = DisabledAIProvider().analyze({"description": "Test"})
        payload["confidence"] = 2
        with self.assertRaises(ValueError):
            AIResponseValidator.validate(payload)

    def test_disabled_provider_does_not_invent_evidence(self):
        response = DisabledAIProvider().analyze({"description": "Observed issue"})

        self.assertEqual(response["evidence"], [])
        self.assertEqual(response["confidence"], 0)
        self.assertIn("Manual review", response["uncertainty"])

    def test_provider_failure_propagates_without_fabricated_result(self):
        provider = Mock()
        provider.analyze.side_effect = RuntimeError("provider unavailable")
        problem = SimpleNamespace(
            title="Example",
            description="Observed issue",
            category=SimpleNamespace(name="Software"),
            symptoms="Failure",
            expected_result="Success",
        )

        with self.assertRaisesRegex(RuntimeError, "provider unavailable"):
            AIRequestService(provider).analyze(problem)
