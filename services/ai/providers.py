from abc import ABC, abstractmethod
import json


ANALYSIS_SCHEMA_FIELDS = {
    "problem_summary",
    "evidence",
    "possible_root_causes",
    "confidence",
    "uncertainty",
    "recommended_solution",
    "required_tools",
    "testing_plan",
    "expected_deliverables",
    "limitations",
}


class AIProvider(ABC):
    @abstractmethod
    def analyze(self, payload):
        raise NotImplementedError


class DisabledAIProvider(AIProvider):
    def analyze(self, payload):
        return {
            "problem_summary": payload["description"],
            "evidence": [],
            "possible_root_causes": [],
            "confidence": 0,
            "uncertainty": "No AI provider is configured. Manual review is required.",
            "recommended_solution": "Perform manual evidence validation and prepare a controlled solution plan.",
            "required_tools": [],
            "testing_plan": [],
            "expected_deliverables": [],
            "limitations": ["AI analysis unavailable without an authorized provider configuration."],
        }


class AIResponseValidator:
    @staticmethod
    def validate(response):
        if isinstance(response, str):
            try:
                response = json.loads(response)
            except json.JSONDecodeError as exc:
                raise ValueError("AI response is not valid JSON") from exc
        if not isinstance(response, dict):
            raise ValueError("AI response must be a JSON object")
        missing = ANALYSIS_SCHEMA_FIELDS - response.keys()
        if missing:
            raise ValueError(
                f"AI response missing required fields: {', '.join(sorted(missing))}"
            )
        if not isinstance(response["evidence"], list):
            raise ValueError("evidence must be a JSON array")
        confidence = response["confidence"]
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise ValueError("confidence must be numeric")
        if confidence < 0 or confidence > 1:
            raise ValueError("confidence must be between 0 and 1")
        return response


class AIRequestService:
    def __init__(self, provider=None):
        self.provider = provider or DisabledAIProvider()

    def analyze(self, problem):
        payload = {
            "title": problem.title,
            "description": problem.description,
            "category": problem.category.name,
            "symptoms": problem.symptoms,
            "expected_result": problem.expected_result,
        }
        response = self.provider.analyze(payload)
        return AIResponseValidator.validate(response)
