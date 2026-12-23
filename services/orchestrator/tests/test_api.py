import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.main import Orchestrator, server_settings
from app.providers import ProviderError, ProviderGateway
from app.skill_manifest import SkillRegistry
from app.storage import LocalStore
from app.tool_broker import ToolBroker, default_manifest_directory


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


class StubGateway:
    def __init__(self, risk: str = "low", actual_cost_usd: float | None = 0.12) -> None:
        self.risk = risk
        self.actual_cost_usd = actual_cost_usd
        self.plan_calls = 0

    def triage(self, _objective: str) -> dict[str, Any]:
        return response_for_triage(risk=self.risk, confidence=0.82, provider="mock-system-one", model="mock-triage")

    def plan(self, _objective: str, _triage: dict[str, Any]) -> dict[str, Any]:
        self.plan_calls += 1
        return {
            "simulated": True,
            "provider": "mock-system-two",
            "model": "mock-plan",
            "costUsd": self.actual_cost_usd,
            "providerCost": None,
            "costUnit": None,
            "usage": {"prompt_tokens": 100, "completion_tokens": 80},
            "summary": "Plano mockado para teste.",
            "tasks": [{"id": "review", "title": "Revisar proposta", "assignee": "Planejamento", "nextStep": "Conferir o escopo."}],
            "nextSteps": ["Revisar o plano"],
        }


class OrchestratorTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary_root = Path(__file__).resolve().parents[3] / ".tmp"
        temporary_root.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=temporary_root)
        self.database_path = Path(self.temporary.name) / "test.sqlite3"
        self.store = LocalStore(self.database_path)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def make_orchestrator(self, config: Settings | None = None, gateway: ProviderGateway | None = None) -> Orchestrator:
        return Orchestrator(config or settings(), gateway, store=self.store)

    def test_external_data_dir_requires_explicit_desktop_opt_in(self) -> None:
        external_dir = Path(self.temporary.name) / "user-data"
        with patch.dict(os.environ, {"DAIMON_DATA_DIR": str(external_dir)}, clear=False):
            os.environ.pop("DAIMON_ALLOW_EXTERNAL_DATA_DIR", None)
            with self.assertRaisesRegex(ValueError, "dentro de E:\\\\daimon-os"):
                Settings.from_env(project_root=Path(self.temporary.name) / "project")
        with patch.dict(
            os.environ,
            {"DAIMON_DATA_DIR": str(external_dir), "DAIMON_ALLOW_EXTERNAL_DATA_DIR": "1"},
            clear=False,
        ):
            config = Settings.from_env(project_root=Path(self.temporary.name) / "project")
        self.assertEqual(config.data_dir, external_dir.resolve())

    def test_server_settings_reads_explicit_desktop_env_file(self) -> None:
        data_dir = Path(self.temporary.name) / "app-data"
        env_file = Path(self.temporary.name) / ".env"
        env_file.write_text(
            "SYSTEM_ONE_API_KEY=mock-system-one-key\n"
            "SYSTEM_TWO_API_KEY=mock-system-two-key\n"
            "SYSTEM_TWO_MODEL=mock-model\n",
            encoding="utf-8",
        )
        env = {
            "DAIMON_ENV_FILE": str(env_file),
            "DAIMON_DATA_DIR": str(data_dir),
            "DAIMON_ALLOW_EXTERNAL_DATA_DIR": "1",
        }
        with patch.dict(os.environ, env, clear=True):
            config = server_settings(project_root=Path(self.temporary.name) / "project")
        self.assertEqual(config.mode, "real")
        self.assertEqual(config.data_dir, data_dir.resolve())
        self.assertEqual(config.database_path, data_dir.resolve() / "daimon.sqlite3")

    def test_health_reports_simulated_or_partial_without_returning_keys(self) -> None:
        orchestrator = self.make_orchestrator(settings(system_one_api_key="private-token"))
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

    def test_data_directory_can_be_configured_within_the_project_root(self) -> None:
        project_root = Path(self.temporary.name)
        with patch.dict(os.environ, {"DAIMON_DATA_DIR": "local-store"}):
            configured = Settings.from_env(project_root)
        self.assertEqual(configured.database_path, (project_root / "local-store" / "daimon.sqlite3").resolve())

    def test_triage_and_plan_fall_back_honestly_without_keys(self) -> None:
        calls: list[str] = []
        gateway = ProviderGateway(settings(), post_json=lambda *args: calls.append(args[0]))
        orchestrator = self.make_orchestrator(settings(), gateway)
        status, triage = orchestrator.handle("POST", "/triage", {"objective": "Pesquise opções para organizar este projeto"})
        self.assertEqual(status, 200)
        self.assertTrue(triage["simulated"])
        self.assertEqual(triage["provider"], "simulated")
        self.assertIsNone(triage["model"])
        self.assertIsNone(triage["confidence"])
        status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": "Pesquise opções para organizar este projeto", "triage": triage})
        self.assertEqual(status, 200)
        self.assertEqual(preparation["status"], "ready")
        self.assertEqual(preparation["estimate"]["amountUsd"], 0)
        status, plan = orchestrator.handle("POST", "/plan", {"objectiveId": preparation["objectiveId"], "estimateId": preparation["estimateId"]})
        self.assertEqual(status, 200)
        self.assertTrue(plan["simulated"])
        self.assertTrue(plan["tasks"])
        self.assertIsNone(plan["costUsd"])
        self.assertEqual(calls, [])

    def test_plan_preparation_rejects_tampered_triage_risk(self) -> None:
        orchestrator = self.make_orchestrator(gateway=StubGateway())
        status, triage = orchestrator.handle("POST", "/triage", {"objective": "Revise uma proposta"})
        self.assertEqual(status, 200)
        altered = {**triage, "risk": "low"}
        # Ensure this assertion remains meaningful if the test gateway's risk changes.
        altered["risk"] = "high" if triage["risk"] == "low" else "low"
        status, payload = orchestrator.handle(
            "POST", "/plan/prepare", {"objective": "Revise uma proposta", "triage": altered}
        )
        self.assertEqual(status, 409)
        self.assertIn("alterada", payload["detail"])
        self.assertEqual(orchestrator.gateway.plan_calls, 0)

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
        status, payload = self.make_orchestrator(config, gateway).handle("POST", "/triage", {"objective": "Crie um roteiro"})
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

        config = settings(
            system_two_api_key="test-only",
            system_two_model="test/model",
            system_two_input_usd_per_1k_tokens=0.0001,
            system_two_output_usd_per_1k_tokens=0.0002,
        )
        gateway = ProviderGateway(config, post_json=post)
        orchestrator = self.make_orchestrator(config, gateway)
        status, triage = orchestrator.handle("POST", "/triage", {"objective": "Organize o plano"})
        self.assertEqual(status, 200)
        status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": "Organize o plano", "triage": triage})
        self.assertEqual(status, 200)
        self.assertEqual(preparation["status"], "ready")
        status, payload = orchestrator.handle("POST", "/plan", {"objectiveId": preparation["objectiveId"], "estimateId": preparation["estimateId"]})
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
        status, response = self.make_orchestrator(config, ProviderGateway(config, post_json=post)).handle(
            "POST", "/triage", {"objective": "Classifique este pedido"}
        )
        self.assertEqual(status, 502)
        self.assertIn("HTTP 503", response["detail"])
        self.assertNotIn("private-token", json.dumps(response))
        events = self.store.list_events(10, 0)["items"]
        self.assertEqual(events[0]["eventType"], "provider_error")
        self.assertEqual(self.store.list_objectives(10, 0)["items"][0]["status"], "error")

    def test_invalid_and_blank_requests_are_rejected_before_provider_call(self) -> None:
        config = settings()
        orchestrator = self.make_orchestrator(config)
        self.assertEqual(orchestrator.handle("POST", "/triage", {"objective": "   "})[0], 422)
        self.assertEqual(orchestrator.handle("POST", "/plan", {"objective": "Plan", "triage": {}})[0], 422)
        invalid_category = response_for_triage(category=[])
        self.assertEqual(orchestrator.handle("POST", "/plan", {"objective": "Plan", "triage": invalid_category})[0], 422)
        invalid_confidence = response_for_triage(confidence=float("nan"))
        self.assertEqual(orchestrator.handle("POST", "/plan", {"objective": "Plan", "triage": invalid_confidence})[0], 422)

    def test_memory_crud_is_visible_and_each_change_appends_an_audit_event(self) -> None:
        orchestrator = self.make_orchestrator()
        payload = {"type": "preference", "title": "Planos curtos", "content": "Prefere etapas objetivas.", "evidence": "Instrução de Giovani"}
        status, created = orchestrator.handle("POST", "/memories", payload)
        self.assertEqual(status, 201)
        self.assertEqual(created["title"], "Planos curtos")
        self.assertEqual(orchestrator.handle("GET", "/memories")[1]["items"][0]["id"], created["id"])
        updated_payload = {**payload, "title": "Planos revisáveis", "content": "Prefere planos com etapas revisáveis."}
        status, updated = orchestrator.handle("PUT", f"/memories/{created['id']}", updated_payload)
        self.assertEqual(status, 200)
        self.assertEqual(updated["title"], "Planos revisáveis")
        self.assertGreaterEqual(updated["updatedAt"], created["updatedAt"])
        self.assertEqual(orchestrator.handle("DELETE", f"/memories/{created['id']}"), (204, None))
        self.assertEqual(orchestrator.handle("GET", f"/memories/{created['id']}")[0], 404)
        page = orchestrator.handle("GET", "/timeline?limit=10&offset=0")[1]
        self.assertEqual([item["eventType"] for item in reversed(page["items"])], ["memory_created", "memory_updated", "memory_deleted"])

    def test_invalid_memory_payload_is_rejected_without_mutating_storage(self) -> None:
        orchestrator = self.make_orchestrator()
        status, response = orchestrator.handle("POST", "/memories", {
            "type": "secret", "title": "Invalid", "content": "x", "evidence": "test", "extra": "ignored?",
        })
        self.assertEqual(status, 422)
        self.assertIn("memory precisa conter", response["detail"])
        status, response = orchestrator.handle("POST", "/memories", {
            "type": [], "title": "Invalid", "content": "x", "evidence": "test",
        })
        self.assertEqual(status, 422)
        self.assertIn("memory.type", response["detail"])
        self.assertEqual(orchestrator.handle("GET", "/memories")[1]["total"], 0)
        self.assertEqual(orchestrator.handle("GET", "/timeline")[1]["total"], 0)

    def test_objective_triage_plan_and_events_survive_store_restart(self) -> None:
        orchestrator = self.make_orchestrator()
        objective = "Organize um plano de revisão local"
        status, triage = orchestrator.handle("POST", "/triage", {"objective": objective})
        self.assertEqual(status, 200)
        self.assertTrue(triage["objectiveId"])
        status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": objective, "triage": triage})
        self.assertEqual(status, 200)
        status, plan = orchestrator.handle("POST", "/plan", {"objectiveId": preparation["objectiveId"], "estimateId": preparation["estimateId"]})
        self.assertEqual(status, 200)
        restarted = Orchestrator(settings(), store=LocalStore(self.database_path))
        status, record = restarted.handle("GET", f"/objectives/{triage['objectiveId']}")
        self.assertEqual(status, 200)
        self.assertEqual(record["status"], "planned")
        self.assertEqual(record["triage"]["category"], triage["category"])
        self.assertEqual(record["plan"]["summary"], plan["summary"])
        page = restarted.handle("GET", "/timeline?limit=10")[1]
        self.assertEqual(page["total"], 5)
        self.assertEqual({item["eventType"] for item in page["items"]}, {"objective_received", "triage_completed", "plan_estimated", "plan_authorized", "plan_generated"})
        self.assertTrue(all(item["objectiveId"] == triage["objectiveId"] for item in page["items"]))

    def test_timeline_events_are_immutable_at_sqlite_level(self) -> None:
        self.store.create_objective("Evento para conferir imutabilidade")
        event_id = self.store.list_events(1, 0)["items"][0]["id"]
        connection = sqlite3.connect(self.database_path)
        try:
            with connection:
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("UPDATE timeline_events SET summary='alterado' WHERE id=?", (event_id,))
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("DELETE FROM timeline_events WHERE id=?", (event_id,))
        finally:
            connection.close()

    def test_plan_provider_prompt_never_receives_local_memory(self) -> None:
        self.store.create_memory({"type": "fact", "title": "Local only", "content": "sensível somente no SQLite", "evidence": "teste"})
        objective_id = self.store.create_objective("Prepare um plano sem incluir memória")
        triage = response_for_triage(objectiveId=objective_id)
        self.store.save_triage(objective_id, triage)
        calls: list[dict[str, Any]] = []

        def post(_url: str, _headers: dict[str, str], payload: dict[str, Any], _timeout: float):
            calls.append(payload)
            return 200, {"model": "test/model", "choices": [{"message": {"content": json.dumps({
                "summary": "Plano isolado.", "tasks": [{"id": "one", "title": "Revisar", "assignee": "Planejamento", "nextStep": "Conferir o escopo."}], "nextSteps": ["Revisar"],
            })}}]}, {}

        config = settings(
            system_two_api_key="test-only", system_two_model="test/model",
            system_two_input_usd_per_1k_tokens=0.0001, system_two_output_usd_per_1k_tokens=0.0001,
        )
        orchestrator = self.make_orchestrator(config, ProviderGateway(config, post_json=post))
        _status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": "Prepare um plano sem incluir memória", "triage": triage})
        status, _plan = orchestrator.handle("POST", "/plan", {"objectiveId": preparation["objectiveId"], "estimateId": preparation["estimateId"]})
        self.assertEqual(status, 200)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("sensível somente no SQLite", json.dumps(calls, ensure_ascii=False))
        self.assertNotIn("Local only", json.dumps(calls, ensure_ascii=False))

    def test_cost_over_budget_creates_persistent_approval_without_calling_system_two(self) -> None:
        config = settings(
            system_two_api_key="test-only", system_two_model="test/model",
            system_two_input_usd_per_1k_tokens=100, system_two_output_usd_per_1k_tokens=100,
        )
        gateway = StubGateway()
        orchestrator = self.make_orchestrator(config, gateway)
        _status, triage = orchestrator.handle("POST", "/triage", {"objective": "Prepare uma revisão mockada"})
        status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": "Prepare uma revisão mockada", "triage": triage})
        self.assertEqual(status, 202)
        self.assertEqual(preparation["status"], "approval_required")
        self.assertEqual(preparation["approval"]["type"], "spend_above_limit")
        self.assertGreater(preparation["approval"]["estimatedCostUsd"], 0.50)
        self.assertEqual(gateway.plan_calls, 0)
        restarted = Orchestrator(config, gateway, store=LocalStore(self.database_path))
        pending = restarted.handle("GET", "/approvals?status=pending")[1]
        self.assertEqual(pending["total"], 1)
        self.assertEqual(pending["items"][0]["id"], preparation["approval"]["id"])

    def test_approval_releases_one_plan_call_and_records_real_cost(self) -> None:
        config = settings(
            system_two_api_key="test-only", system_two_model="test/model",
            system_two_input_usd_per_1k_tokens=100, system_two_output_usd_per_1k_tokens=100,
        )
        gateway = StubGateway(actual_cost_usd=0.12)
        orchestrator = self.make_orchestrator(config, gateway)
        _status, triage = orchestrator.handle("POST", "/triage", {"objective": "Planejar uma revisão mockada"})
        _status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": "Planejar uma revisão mockada", "triage": triage})
        approval_id = preparation["approval"]["id"]
        status, result = orchestrator.handle("POST", f"/approvals/{approval_id}/approve", {"decidedBy": "Giovani", "reason": "Liberado em teste mockado"})
        self.assertEqual(status, 200)
        self.assertEqual(result["approval"]["status"], "approved")
        self.assertEqual(result["approval"]["decidedBy"], "Giovani")
        self.assertEqual(result["plan"]["costUsd"], 0.12)
        self.assertEqual(gateway.plan_calls, 1)
        self.assertEqual(orchestrator.handle("POST", f"/approvals/{approval_id}/approve", {"decidedBy": "Giovani"})[0], 409)
        self.assertEqual(gateway.plan_calls, 1)
        budget = orchestrator.handle("GET", "/budget")[1]
        self.assertEqual(budget["dailySpentUsd"], 0.12)
        objective_budget = orchestrator.handle("GET", f"/objectives/{triage['objectiveId']}/budget")[1]
        self.assertEqual(objective_budget["spentUsd"], 0.12)
        self.assertEqual(objective_budget["planState"], "completed")
        event_types = {event["eventType"] for event in orchestrator.handle("GET", "/timeline?limit=100")[1]["items"]}
        self.assertIn("approval_approved", event_types)
        self.assertIn("plan_generated", event_types)

    def test_high_risk_requires_approval_and_rejection_prevents_plan_call(self) -> None:
        config = settings(
            system_two_api_key="test-only", system_two_model="test/model",
            system_two_input_usd_per_1k_tokens=0.00001, system_two_output_usd_per_1k_tokens=0.00001,
        )
        gateway = StubGateway(risk="high")
        orchestrator = self.make_orchestrator(config, gateway)
        _status, triage = orchestrator.handle("POST", "/triage", {"objective": "Ação de risco mockada"})
        status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": "Ação de risco mockada", "triage": triage})
        self.assertEqual(status, 202)
        self.assertEqual(preparation["approval"]["type"], "execute_plan")
        self.assertEqual(preparation["approval"]["category"], "general")
        self.assertEqual(preparation["approval"]["difficulty"], "low")
        self.assertAlmostEqual(preparation["approval"]["confidence"], 0.82)
        self.assertEqual(gateway.plan_calls, 0)
        approval_id = preparation["approval"]["id"]
        status, result = orchestrator.handle("POST", f"/approvals/{approval_id}/reject", {"decidedBy": "Giovani"})
        self.assertEqual(status, 200)
        self.assertEqual(result["approval"]["status"], "rejected")
        self.assertEqual(gateway.plan_calls, 0)
        self.assertEqual(orchestrator.handle("GET", f"/objectives/{triage['objectiveId']}")[1]["planState"], "rejected")
        event_types = [event["eventType"] for event in orchestrator.handle("GET", "/timeline?limit=100")[1]["items"]]
        self.assertIn("approval_rejected", event_types)

    def test_high_risk_approval_rechecks_budget_before_releasing_plan(self) -> None:
        config = settings(
            system_two_api_key="test-only", system_two_model="test/model",
            system_two_input_usd_per_1k_tokens=0.00001, system_two_output_usd_per_1k_tokens=0.00001,
        )
        gateway = StubGateway(risk="high")
        orchestrator = self.make_orchestrator(config, gateway)
        objective = "High-risk objective waits for a human budget review"
        _status, triage = orchestrator.handle("POST", "/triage", {"objective": objective})
        _status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": objective, "triage": triage})
        risk_approval = preparation["approval"]
        self.assertEqual(risk_approval["type"], "execute_plan")

        _status, budget = orchestrator.handle("PUT", "/budget", {"defaultObjectiveLimitUsd": 0, "dailyLimitUsd": 0})
        self.assertEqual(budget["dailyRemainingUsd"], 0)
        _status, decision = orchestrator.handle(
            "POST", f"/approvals/{risk_approval['id']}/approve", {"decidedBy": "Giovani"}
        )
        self.assertEqual(decision["approval"]["type"], "spend_above_limit")
        self.assertEqual(decision["approval"]["status"], "pending")
        self.assertIsNone(decision["plan"])
        self.assertEqual(gateway.plan_calls, 0)
        self.assertEqual(orchestrator.handle("GET", f"/approvals/{risk_approval['id']}")[1]["status"], "expired")

        _status, released = orchestrator.handle(
            "POST", f"/approvals/{decision['approval']['id']}/approve", {"decidedBy": "Giovani"}
        )
        self.assertEqual(released["approval"]["status"], "approved")
        self.assertIsNotNone(released["plan"])
        self.assertEqual(gateway.plan_calls, 1)

    def test_expired_approval_is_persisted_and_cannot_be_approved(self) -> None:
        orchestrator = self.make_orchestrator(settings(), StubGateway(risk="high"))
        _status, triage = orchestrator.handle("POST", "/triage", {"objective": "Expiração mockada"})
        _status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": "Expiração mockada", "triage": triage})
        approval_id = preparation["approval"]["id"]
        connection = sqlite3.connect(self.database_path)
        try:
            with connection:
                connection.execute("UPDATE approvals SET expires_at='2000-01-01T00:00:00.000Z' WHERE id=?", (approval_id,))
        finally:
            connection.close()
        self.assertEqual(orchestrator.handle("GET", "/approvals?status=pending")[1]["total"], 0)
        expired = orchestrator.handle("GET", f"/approvals/{approval_id}")[1]
        self.assertEqual(expired["status"], "expired")
        self.assertEqual(orchestrator.handle("POST", f"/approvals/{approval_id}/approve", {"decidedBy": "Giovani"})[0], 409)
        self.assertEqual(orchestrator.handle("GET", f"/objectives/{triage['objectiveId']}")[1]["planState"], "expired")
        self.assertIn("approval_expired", {event["eventType"] for event in orchestrator.handle("GET", "/timeline")[1]["items"]})

    def test_daily_actual_cost_accumulates_and_gates_following_objective(self) -> None:
        config = settings(
            system_two_api_key="test-only", system_two_model="test/model",
            system_two_input_usd_per_1k_tokens=0.12, system_two_output_usd_per_1k_tokens=0.12,
        )
        gateway = StubGateway(actual_cost_usd=0.12)
        orchestrator = self.make_orchestrator(config, gateway)
        _status, _budget = orchestrator.handle("PUT", "/budget", {"defaultObjectiveLimitUsd": 0.50, "dailyLimitUsd": 0.20})
        first_objective = "Primeiro objetivo para acumular custo"
        _status, first_triage = orchestrator.handle("POST", "/triage", {"objective": first_objective})
        status, first_preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": first_objective, "triage": first_triage})
        self.assertEqual(status, 200)
        orchestrator.handle("POST", "/plan", {"objectiveId": first_preparation["objectiveId"], "estimateId": first_preparation["estimateId"]})
        self.assertAlmostEqual(orchestrator.handle("GET", "/budget")[1]["dailySpentUsd"], 0.12)
        second_objective = "Segundo objetivo para conferir teto diário"
        _status, second_triage = orchestrator.handle("POST", "/triage", {"objective": second_objective})
        status, second_preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": second_objective, "triage": second_triage})
        self.assertEqual(status, 202)
        self.assertEqual(second_preparation["approval"]["type"], "spend_above_limit")
        self.assertGreater(second_preparation["estimate"]["amountUsd"], 0.08)
        self.assertEqual(gateway.plan_calls, 1)
        self.assertAlmostEqual(orchestrator.handle("GET", "/budget")[1]["dailyRemainingUsd"], 0.08)

    def test_budget_limits_are_editable_and_invalid_decisions_are_rejected(self) -> None:
        orchestrator = self.make_orchestrator()
        status, budget = orchestrator.handle("PUT", "/budget", {"defaultObjectiveLimitUsd": 0.25, "dailyLimitUsd": 1.25})
        self.assertEqual(status, 200)
        self.assertEqual(budget["defaultObjectiveLimitUsd"], 0.25)
        self.assertEqual(budget["dailyLimitUsd"], 1.25)
        self.assertEqual(orchestrator.handle("PUT", "/budget", {"defaultObjectiveLimitUsd": -1, "dailyLimitUsd": 1})[0], 422)
        _status, triage = orchestrator.handle("POST", "/triage", {"objective": "Limite específico"})
        status, objective_budget = orchestrator.handle("PUT", f"/objectives/{triage['objectiveId']}/budget", {"limitUsd": 0.10})
        self.assertEqual(status, 200)
        self.assertEqual(objective_budget["limitUsd"], 0.10)
        self.assertEqual(orchestrator.handle("POST", "/approvals/00000000000000000000000000000000/approve", {"decidedBy": ""})[0], 422)

    def test_missing_real_model_prices_are_shown_as_unknown_and_gate_system_two(self) -> None:
        config = settings(system_two_api_key="test-only", system_two_model="test/model")
        gateway = StubGateway()
        orchestrator = self.make_orchestrator(config, gateway)
        _status, triage = orchestrator.handle("POST", "/triage", {"objective": "Preço desconhecido"})
        status, preparation = orchestrator.handle("POST", "/plan/prepare", {"objective": "Preço desconhecido", "triage": triage})
        self.assertEqual(status, 202)
        self.assertIsNone(preparation["estimate"]["amountUsd"])
        self.assertIn("não configurado", preparation["estimate"]["basis"])
        self.assertEqual(preparation["approval"]["estimatedCostUsd"], None)
        self.assertEqual(gateway.plan_calls, 0)

    def test_skill_catalog_loads_valid_manifests_and_reports_invalid_ones(self) -> None:
        skills_root = Path(self.temporary.name) / "skills"
        valid_directory = skills_root / "local-files"
        invalid_directory = skills_root / "broken"
        valid_directory.mkdir(parents=True)
        invalid_directory.mkdir(parents=True)
        valid_manifest = default_manifest_directory() / "local-files" / "skill.json"
        (valid_directory / "skill.json").write_bytes(valid_manifest.read_bytes())
        (invalid_directory / "skill.json").write_text('{"schemaVersion":2}', encoding="utf-8")

        registry = SkillRegistry(skills_root)

        self.assertEqual(list(registry.skills), ["local-files"])
        self.assertEqual(registry.errors[0]["manifest"], "broken/skill.json")
        self.assertIn("schemaVersion", registry.errors[0]["message"])

    def test_tools_api_lists_permissions_and_typed_commands(self) -> None:
        workspace = Path(self.temporary.name) / "workspace"
        orchestrator = self.make_orchestrator(settings(workspace_dir=workspace))

        status, catalog = orchestrator.handle("GET", "/skills")

        self.assertEqual(status, 200)
        self.assertEqual(catalog["total"], 2)
        self.assertEqual(catalog["allowedPermissions"], ["read_files"])
        local_files = next(skill for skill in catalog["items"] if skill["id"] == "local-files")
        write_command = next(command for command in local_files["commands"] if command["id"] == "write_text")
        self.assertEqual(write_command["parameters"]["content"]["type"], "string")
        self.assertTrue(write_command["requiresApproval"])
        self.assertEqual(write_command["limits"]["maxBytes"], 32768)

    def test_workspace_file_read_is_scoped_and_read_limit_is_enforced(self) -> None:
        workspace = Path(self.temporary.name) / "workspace"
        workspace.mkdir()
        (workspace / "note.txt").write_text("texto de teste", encoding="utf-8")
        (workspace / "large.txt").write_bytes(b"x" * 65537)
        outside = Path(self.temporary.name) / "outside.txt"
        outside.write_text("fora da pasta", encoding="utf-8")
        orchestrator = self.make_orchestrator(settings(workspace_dir=workspace))

        status, read_result = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "local-files", "commandId": "read_text", "actor": "Giovani",
            "parameters": {"relativePath": "note.txt"},
        })
        self.assertEqual(status, 200)
        self.assertEqual(read_result["result"]["content"], "texto de teste")

        _status, escaped = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "local-files", "commandId": "read_text", "actor": "Giovani",
            "parameters": {"relativePath": "../outside.txt"},
        })
        self.assertEqual(escaped["status"], "error")
        self.assertNotEqual(escaped.get("result", {}).get("content"), outside.read_text(encoding="utf-8"))

        _status, oversized = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "local-files", "commandId": "read_text", "actor": "Giovani",
            "parameters": {"relativePath": "large.txt"},
        })
        self.assertEqual(oversized["status"], "error")
        events = orchestrator.handle("GET", "/timeline?limit=100")[1]["items"]
        self.assertGreaterEqual(sum(event["eventType"] == "tool_error" for event in events), 2)

    def test_workspace_symlink_escape_is_blocked(self) -> None:
        workspace = Path(self.temporary.name) / "workspace"
        workspace.mkdir()
        outside = Path(self.temporary.name) / "outside-link.txt"
        outside.write_text("fora da pasta", encoding="utf-8")
        link = workspace / "shortcut.txt"
        try:
            link.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"O Windows deste ambiente não permite criar symlink de teste: {exc}")
        orchestrator = self.make_orchestrator(settings(workspace_dir=workspace))

        _status, result = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "local-files", "commandId": "read_text", "actor": "Giovani",
            "parameters": {"relativePath": "shortcut.txt"},
        })

        self.assertEqual(result["status"], "error")
        self.assertNotIn("fora da pasta", json.dumps(result, ensure_ascii=False))

    def test_write_permission_requires_one_use_approval_and_audits_without_content(self) -> None:
        workspace = Path(self.temporary.name) / "workspace"
        orchestrator = self.make_orchestrator(settings(workspace_dir=workspace))
        secret_text = "conteudo privado de teste"
        status, requested = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "local-files", "commandId": "write_text", "actor": "Giovani",
            "parameters": {"relativePath": "new-note.txt", "content": secret_text},
        })
        approval = requested["approval"]
        output = workspace / "new-note.txt"

        self.assertEqual(status, 202)
        self.assertEqual(approval["type"], "external_action")
        self.assertTrue(approval["tool"]["singleUse"])
        self.assertFalse(output.exists())
        self.assertNotIn(secret_text, json.dumps(approval, ensure_ascii=False))

        decision_status, decision = orchestrator.handle("POST", f"/approvals/{approval['id']}/approve", {
            "decidedBy": "Giovani", "reason": "Teste local mockado",
        })
        self.assertEqual(decision_status, 200)
        self.assertEqual(decision["toolResult"]["status"], "completed")
        self.assertEqual(output.read_text(encoding="utf-8"), secret_text)
        self.assertEqual(orchestrator.handle("POST", f"/approvals/{approval['id']}/approve", {"decidedBy": "Giovani"})[0], 409)

        events = orchestrator.handle("GET", "/timeline?limit=100")[1]["items"]
        tool_events = [event for event in events if event["eventType"].startswith("tool_")]
        self.assertIn("tool_approval_requested", {event["eventType"] for event in tool_events})
        self.assertIn("tool_approval_approved", {event["eventType"] for event in tool_events})
        self.assertIn("tool_executed", {event["eventType"] for event in tool_events})
        self.assertTrue(all(event["actor"] == "Giovani" for event in tool_events))
        self.assertTrue(all("local-files" in event["summary"] and "write_text" in event["summary"] for event in tool_events))
        self.assertNotIn(secret_text, json.dumps(tool_events, ensure_ascii=False))

    def test_rejected_tool_approval_never_runs_or_logs_parameters(self) -> None:
        workspace = Path(self.temporary.name) / "workspace"
        orchestrator = self.make_orchestrator(settings(workspace_dir=workspace))
        private_text = "nao registrar este corpo"
        _status, requested = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "local-files", "commandId": "write_text", "actor": "Giovani",
            "parameters": {"relativePath": "rejected.txt", "content": private_text},
        })
        approval_id = requested["approval"]["id"]

        status, result = orchestrator.handle("POST", f"/approvals/{approval_id}/reject", {"decidedBy": "Giovani"})

        self.assertEqual(status, 200)
        self.assertIsNone(result["toolResult"])
        self.assertFalse((workspace / "rejected.txt").exists())
        events = orchestrator.handle("GET", "/timeline?limit=100")[1]["items"]
        rejected = next(event for event in events if event["eventType"] == "tool_approval_rejected")
        self.assertIn("local-files", rejected["summary"])
        self.assertIn("write_text", rejected["summary"])
        self.assertNotIn(private_text, rejected["summary"])

    def test_browser_uses_mocked_public_reader_and_refuses_non_http_scheme(self) -> None:
        workspace = Path(self.temporary.name) / "workspace"
        calls: list[str] = []

        def mock_fetch(url: str, _max_bytes: int, _max_redirects: int, _timeout: int) -> dict[str, Any]:
            calls.append(url)
            return {"url": "https://example.org/article", "title": "Fixture pública", "text": "Texto de fixture.", "bytesRead": 18}

        broker = ToolBroker(self.store, workspace, manifest_directory=default_manifest_directory(), page_fetcher=mock_fetch)
        orchestrator = Orchestrator(settings(workspace_dir=workspace), StubGateway(), store=self.store, tool_broker=broker)

        _status, public_request = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "public-web", "commandId": "fetch_public_page", "actor": "Giovani",
            "parameters": {"url": "https://example.org/article?api_key=mock-secret"},
        })
        self.assertEqual(public_request["status"], "approval_required")
        self.assertNotIn("mock-secret", json.dumps(public_request["approval"], ensure_ascii=False))
        approved_status, approved = orchestrator.handle("POST", f"/approvals/{public_request['approval']['id']}/approve", {"decidedBy": "Giovani"})
        self.assertEqual(approved_status, 200)
        self.assertEqual(approved["toolResult"]["result"]["text"], "Texto de fixture.")
        self.assertEqual(calls, ["https://example.org/article?api_key=mock-secret"])

        _status, unsafe_request = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "public-web", "commandId": "fetch_public_page", "actor": "Giovani",
            "parameters": {"url": "file:///outside/secret.txt"},
        })
        unsafe_status, unsafe_result = orchestrator.handle(
            "POST", f"/approvals/{unsafe_request['approval']['id']}/approve", {"decidedBy": "Giovani"}
        )
        self.assertEqual(unsafe_status, 200)
        self.assertEqual(unsafe_result["toolResult"]["status"], "error")
        self.assertEqual(calls, ["https://example.org/article?api_key=mock-secret"])

    def test_file_write_utf8_byte_limit_is_checked_after_approval(self) -> None:
        workspace = Path(self.temporary.name) / "workspace"
        orchestrator = self.make_orchestrator(settings(workspace_dir=workspace))
        content = "ç" * 17000
        _status, requested = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "local-files", "commandId": "write_text", "actor": "Giovani",
            "parameters": {"relativePath": "large.txt", "content": content},
        })
        status, result = orchestrator.handle("POST", f"/approvals/{requested['approval']['id']}/approve", {"decidedBy": "Giovani"})
        self.assertEqual(status, 200)
        self.assertEqual(result["toolResult"]["status"], "error")
        self.assertFalse((workspace / "large.txt").exists())
        events = orchestrator.handle("GET", "/timeline?limit=100")[1]["items"]
        self.assertIn("tool_error", {event["eventType"] for event in events})
        self.assertNotIn(content, json.dumps(events, ensure_ascii=False))

    def test_changed_manifest_invalidates_a_pending_tool_approval(self) -> None:
        workspace = Path(self.temporary.name) / "workspace"
        skills_root = Path(self.temporary.name) / "skills"
        local_skill = skills_root / "local-files"
        local_skill.mkdir(parents=True)
        manifest_path = local_skill / "skill.json"
        manifest_path.write_bytes((default_manifest_directory() / "local-files" / "skill.json").read_bytes())
        broker = ToolBroker(self.store, workspace, manifest_directory=skills_root)
        orchestrator = Orchestrator(settings(workspace_dir=workspace), StubGateway(), store=self.store, tool_broker=broker)
        _status, requested = orchestrator.handle("POST", "/tools/execute", {
            "skillId": "local-files", "commandId": "write_text", "actor": "Giovani",
            "parameters": {"relativePath": "changed.txt", "content": "texto de teste"},
        })
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["description"] = "Manifesto alterado depois de pedir autorização."
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

        status, result = orchestrator.handle(
            "POST", f"/approvals/{requested['approval']['id']}/approve", {"decidedBy": "Giovani"}
        )

        self.assertEqual(status, 200)
        self.assertEqual(result["toolResult"]["status"], "error")
        self.assertIn("manifesto mudou", result["toolResult"]["message"])
        self.assertFalse((workspace / "changed.txt").exists())


if __name__ == "__main__":
    unittest.main()

