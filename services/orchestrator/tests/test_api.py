import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.main import Orchestrator, server_settings
from app.providers import ProviderError, ProviderGateway


def settings(**overrides: Any) -> Settings:
    values = {
        "system_one_provider": "typesafe",
        "system_one_api_key": "",
        "system_one_model": "jev-latest",
        "system_two_provider": "openrouter",
        "system_two_api_key": "",
        "system_two_model": "",
    }
    values.update(overrides)
    return Settings(**values)


def response_for_triage(**overrides: Any) -> dict[str, Any]:
    result = {
        "simulated": True,
        "provider": "simulated",
        "model": None,
        "costUsd": None,
        "providerCost": None,
        "costUnit": None,
        "usage": {},
        "category": "general",
        "difficulty": "low",
        "risk": "low",
        "confidence": None,
        "probabilities": {},
        "formation": "solo",
        "rationale": "Heurística de teste.",
        "recommendations": [{"role": "Planejamento", "model": "simulado", "reason": "Teste local."}],
    }
    result.update(overrides)
    return result


class OrchestratorTests(unittest.TestCase):
    def test_health_reports_simulated_or_partial_without_returning_keys(self) -> None:
        orchestrator = Orchestrator(settings(system_one_api_key="private-token"))
        status, response = orchestrator.handle("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(response["mode"], "partial")
        self.assertTrue(response["providers"]["system_one"]["configured"])
        self.assertFalse(response["providers"]["system_two"]["configured"])
        self.assertNotIn("private-token", json.dumps(response))

    def test_server_disables_environment_keys_when_project_env_file_is_absent(self) -> None:
        temporary_root = Path(__file__).resolve().parents[3] / ".tmp"
        temporary_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temporary_root) as temporary:
            with patch.dict(os.environ, {
                "SYSTEM_ONE_API_KEY": "ambient-one",
                "SYSTEM_TWO_API_KEY": "ambient-two",
                "SYSTEM_TWO_MODEL": "example/model",
            }):
                configured = server_settings(Path(temporary))
        self.assertEqual(configured.system_one_api_key, "")
        self.assertEqual(configured.system_two_api_key, "")
        self.assertEqual(configured.mode, "simulated")

    def test_triage_and_plan_fall_back_honestly_without_keys(self) -> None:
        calls: list[str] = []
        gateway = ProviderGateway(settings(), post_json=lambda *args: calls.append(args[0]))
        orchestrator = Orchestrator(settings(), gateway)
        status, triage = orchestrator.handle("POST", "/triage", {"objective": "Pesquise opções para organizar este projeto"})
        self.assertEqual(status, 200)
        self.assertTrue(triage["simulated"])
        self.assertEqual(triage["provider"], "simulated")
        self.assertIsNone(triage["model"])
        self.assertIsNone(triage["confidence"])
        status, plan = orchestrator.handle("POST", "/plan", {"objective": "Pesquise opções para organizar este projeto", "triage": triage})
        self.assertEqual(status, 200)
        self.assertTrue(plan["simulated"])
        self.assertTrue(plan["tasks"])
        self.assertIsNone(plan["costUsd"])
        self.assertEqual(calls, [])

    def test_typesafe_triage_is_parsed_from_mocked_provider(self) -> None:
        calls: list[tuple[str, dict[str, Any]]] = []

        def post(url: str, headers: dict[str, str], payload: dict[str, Any], _timeout: float):
            calls.append((url, payload))
            self.assertEqual(headers["Authorization"], "Bearer test-only")
            return 200, {
                "model": "jev-test",
                "answers": {
                    "creation": {"type": "noul", "noul": 0.84},
                    "research": {"type": "noul", "noul": 0.12},
                    "analysis": {"type": "noul", "noul": 0.25},
                    "operations": {"type": "noul", "noul": 0.03},
                    "difficulty_high": {"type": "noul", "noul": 0.72},
                    "difficulty_medium": {"type": "noul", "noul": 0.6},
                    "risk_high": {"type": "noul", "noul": 0.08},
                    "risk_medium": {"type": "noul", "noul": 0.2},
                },
                "usage": {"input_tokens": 80, "output_tokens": 24},
            }, {"x-system-one-credits": "0.12"}

        config = settings(system_one_api_key="test-only")
        gateway = ProviderGateway(config, post_json=post)
        status, payload = Orchestrator(config, gateway).handle("POST", "/triage", {"objective": "Crie um roteiro"})
        self.assertEqual(status, 200)
        self.assertFalse(payload["simulated"])
        self.assertEqual(payload["provider"], "typesafe")
        self.assertEqual(payload["model"], "jev-test")
        self.assertEqual(payload["category"], "creation")
        self.assertEqual(payload["difficulty"], "high")
        self.assertAlmostEqual(payload["confidence"], 0.84)
        self.assertAlmostEqual(payload["probabilities"]["creation"], 0.84)
        self.assertEqual(payload["usage"]["input_tokens"], 80)
        self.assertEqual(payload["providerCost"], 0.12)
        self.assertEqual(payload["costUnit"], "TypeSafe credits")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "https://api.typesafe.ai/v1/systemone")

    def test_openrouter_plan_is_validated_and_usage_is_returned(self) -> None:
        calls = 0

        def post(url: str, _headers: dict[str, str], payload: dict[str, Any], _timeout: float):
            nonlocal calls
            calls += 1
            self.assertEqual(url, "https://openrouter.ai/api/v1/chat/completions")
            self.assertEqual(payload["model"], "test/model")
            self.assertLessEqual(payload["max_tokens"], 500)
            return 200, {
                "model": "test/model-revision",
                "choices": [{"message": {"content": json.dumps({
                    "summary": "Plano para revisão.",
                    "tasks": [{"id": "review", "title": "Revisar o escopo", "assignee": "Revisão", "nextStep": "Listar os riscos."}],
                    "nextSteps": ["Conferir riscos", "Aguardar aprovação"],
                    "provider": "injected-value-is-ignored",
                    "simulated": True,
                })}}],
                "usage": {"prompt_tokens": 40, "completion_tokens": 28, "cost": 0.0004},
            }, {}

        config = settings(system_two_api_key="test-only", system_two_model="test/model")
        gateway = ProviderGateway(config, post_json=post)
        triage = response_for_triage()
        status, payload = Orchestrator(config, gateway).handle("POST", "/plan", {"objective": "Organize o plano", "triage": triage})
        self.assertEqual(status, 200)
        self.assertFalse(payload["simulated"])
        self.assertEqual(payload["provider"], "openrouter")
        self.assertEqual(payload["model"], "test/model-revision")
        self.assertAlmostEqual(payload["providerCost"], 0.0004)
        self.assertEqual(payload["costUnit"], "OpenRouter credits")
        self.assertEqual(payload["usage"]["prompt_tokens"], 40)
        self.assertEqual(calls, 1)

    def test_provider_error_is_sanitized_and_does_not_echo_body(self) -> None:
        def post(*_args: Any):
            return 503, {"message": "private-token must never reach the user"}, {}

        config = settings(system_one_api_key="private-token")
        status, response = Orchestrator(config, ProviderGateway(config, post_json=post)).handle(
            "POST", "/triage", {"objective": "Classifique este pedido"}
        )
        self.assertEqual(status, 502)
        self.assertIn("HTTP 503", response["detail"])
        self.assertNotIn("private-token", json.dumps(response))

    def test_invalid_and_blank_requests_are_rejected_before_provider_call(self) -> None:
        config = settings()
        orchestrator = Orchestrator(config)
        self.assertEqual(orchestrator.handle("POST", "/triage", {"objective": "   "})[0], 422)
        self.assertEqual(orchestrator.handle("POST", "/plan", {"objective": "Plan", "triage": {}})[0], 422)


if __name__ == "__main__":
    unittest.main()

