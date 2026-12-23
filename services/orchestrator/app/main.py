import json
import os
import re
import sqlite3
import sys
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .budget import estimate_plan_cost
from .config import PROJECT_ROOT, Settings
from .contracts import (
    ContractError,
    MEMORY_TYPES,
    object_value,
    text_value,
    validate_approval_decision,
    validate_budget_settings,
    validate_inbox_input,
    validate_inbox_triage,
    validate_memory_input,
    validate_objective_budget,
    validate_plan_content,
    validate_tool_execution,
    validate_triage,
)
from .providers import ProviderError, ProviderGateway
from .inbox import LocalInboxFolderWatcher
from .execution import PlanExecutor
from .storage import LocalStore, StoreConflict, StoreNotFound
from .tool_broker import ToolBroker

MAX_REQUEST_BYTES = 160_000


def load_local_env(path: Path) -> None:
    """Read basic KEY=value lines without replacing process-level settings."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    for line in lines:
        clean = line.strip()
        if not clean or clean.startswith("#") or "=" not in clean:
            continue
        key, value = clean.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        if key and key not in os.environ:
            os.environ[key] = value


def server_settings(project_root: Path = PROJECT_ROOT) -> Settings:
    configured_env_path = os.getenv("DAIMON_ENV_FILE", "").strip()
    env_path = Path(configured_env_path).expanduser() if configured_env_path else project_root / ".env"
    load_local_env(env_path)
    configured = Settings.from_env(project_root=project_root)
    if not env_path.is_file():
        # The real-provider test gate requires a project-local .env file.
        return replace(configured, system_one_api_key="", system_two_api_key="")
    return configured


class Orchestrator:
    def __init__(
        self,
        settings: Settings,
        gateway: ProviderGateway | None = None,
        store: LocalStore | None = None,
        tool_broker: ToolBroker | None = None,
    ) -> None:
        self.settings = settings
        self.gateway = gateway or ProviderGateway(settings)
        self.store = store or LocalStore(
            settings.database_path,
            settings.default_objective_budget_usd,
            settings.daily_budget_usd,
        )
        workspace_directory = settings.workspace_dir or (self.store.database_path.parent / "workspace")
        self.inbox_directory = settings.inbox_dir or (self.store.database_path.parent / "inbox")
        self.tool_broker = tool_broker or ToolBroker(
            self.store,
            workspace_directory,
            allowed_permissions=settings.tool_permissions,
        )
        self.plan_executor = PlanExecutor(
            self.store,
            self.tool_broker,
            settings.max_executable_tasks_per_plan,
            settings.max_tool_calls_per_objective,
        )
        self.store.recover_inflight_plan_tasks()
        self.local_inbox_watcher = LocalInboxFolderWatcher(
            self.inbox_directory,
            self._ingest_local_inbox_file,
            lambda message: self.store.record_inbox_error(None, "Pasta de entrada local", message),
        )

    def _triage_inbox_item(self, item: dict[str, Any]) -> dict[str, Any]:
        try:
            triage = validate_inbox_triage(
                self.gateway.triage_inbox_item(item["subject"], item["sender"], item["body"])
            )
        except (ProviderError, ContractError) as exc:
            self.store.record_inbox_error(item["id"], "System One", str(exc))
            return self.store.get_inbox_item(item["id"]) or item
        return self.store.record_inbox_triage(item["id"], triage)

    def _ingest_local_inbox_file(self, file_name: str, body: str, source_hash: str) -> bool:
        item, created = self.store.create_inbox_item(
            {
                "source": "local_folder",
                "channel": "file",
                "sender": "",
                "subject": Path(file_name).stem[:240],
                "body": body,
                "reference": file_name[:240],
            },
            source_hash=source_hash,
        )
        if created:
            self._triage_inbox_item(item)
        return created

    def receive_manual_inbox_item(self, item_input: dict[str, str]) -> dict[str, Any]:
        item, _created = self.store.create_inbox_item(
            {
                "source": "manual",
                "channel": "manual",
                "sender": item_input["sender"],
                "subject": item_input["subject"],
                "body": item_input["body"],
            }
        )
        return self._triage_inbox_item(item)

    def scan_local_inbox_folder(self) -> dict[str, int]:
        return self.local_inbox_watcher.scan_once()

    @staticmethod
    def _page(query: dict[str, list[str]]) -> tuple[int, int]:
        try:
            limit = int(query.get("limit", ["50"])[0])
            offset = int(query.get("offset", ["0"])[0])
        except ValueError as exc:
            raise ContractError("limit e offset precisam ser números inteiros.") from exc
        if not 1 <= limit <= 100 or offset < 0:
            raise ContractError("limit precisa estar entre 1 e 100 e offset não pode ser negativo.")
        return limit, offset

    def _available_skills(self) -> list[dict[str, Any]]:
        return self.tool_broker.list_skills()["items"]

    def _validate_generated_plan(self, plan: dict[str, Any]) -> dict[str, Any]:
        try:
            parsed = validate_plan_content(plan)
            return self.plan_executor.validate_plan({**plan, **parsed})
        except ContractError as exc:
            raise ProviderError("System Two devolveu uma chamada de skill inválida para o manifesto instalado.") from exc

    def _execution_view(self, execution: dict[str, Any]) -> dict[str, Any]:
        tasks = execution.get("tasks", [])
        tool_calls = sum(task.get("callCount", 0) for task in tasks if isinstance(task.get("callCount", 0), int))
        skill_tasks_started = sum(
            task.get("callCount", 0) > 0
            for task in tasks
            if isinstance(task.get("tool"), dict)
        )
        return {
            **execution,
            "toolCalls": tool_calls,
            "skillTasksStarted": skill_tasks_started,
            "limits": {
                "maxExecutableTasksPerPlan": self.settings.max_executable_tasks_per_plan,
                "maxToolCallsPerObjective": self.settings.max_tool_calls_per_objective,
            },
        }

    def handle(self, method: str, raw_path: str, body: Any = None) -> tuple[int, dict[str, Any] | None]:
        try:
            parsed = urlsplit(raw_path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            if method == "GET" and path == "/health":
                return 200, {
                    "status": "ok",
                    "mode": self.settings.mode,
                    "providers": {
                        "system_one": {
                            "provider": self.settings.system_one_provider,
                            "model": self.settings.system_one_model or None,
                            "configured": self.settings.system_one_configured,
                        },
                        "system_two": {
                            "provider": self.settings.system_two_provider,
                            "model": self.settings.system_two_model or None,
                            "configured": self.settings.system_two_configured,
                        },
                    },
                }
            if method == "GET" and path == "/skills":
                return 200, {
                    **self.tool_broker.list_skills(),
                    "executionLimits": {
                        "maxExecutableTasksPerPlan": self.settings.max_executable_tasks_per_plan,
                        "maxToolCallsPerObjective": self.settings.max_tool_calls_per_objective,
                    },
                }
            if method == "POST" and path == "/tools/execute":
                request = validate_tool_execution(body)
                result = self.tool_broker.execute(request, request["actor"])
                return (202 if result["status"] == "approval_required" else 200), result
            if method == "GET" and path == "/inbox":
                limit, offset = self._page(query)
                state = query.get("state", [None])[0]
                classification = query.get("classification", [None])[0]
                if state == "all":
                    state = None
                if classification == "all":
                    classification = None
                if state is not None and state not in {"new", "triaged", "awaiting_decision", "archived", "active"}:
                    raise ContractError("state de entrada inválido.")
                if classification is not None and classification not in {"urgent", "important", "noise"}:
                    raise ContractError("classification de entrada inválida.")
                return 200, {
                    **self.store.list_inbox_items(limit, offset, state, classification),
                    "localFolder": str(self.inbox_directory),
                    "acceptedExtensions": [".txt", ".md", ".eml"],
                }
            if method == "POST" and path == "/inbox":
                item_input = validate_inbox_input(body)
                return 201, self.receive_manual_inbox_item(item_input)
            if method == "POST" and path == "/inbox/scan":
                return 200, self.scan_local_inbox_folder()
            inbox_item_match = re.fullmatch(r"/inbox/([a-f0-9]{32})", path)
            if method == "GET" and inbox_item_match:
                item = self.store.get_inbox_item(inbox_item_match.group(1))
                return (200, item) if item else (404, {"detail": "Item da caixa de entrada não encontrado."})
            inbox_action_match = re.fullmatch(r"/inbox/([a-f0-9]{32})/(seen|archive|important)", path)
            if method == "POST" and inbox_action_match:
                item_id, action = inbox_action_match.groups()
                if action == "seen":
                    item = self.store.mark_inbox_seen(item_id)
                    return (200, item) if item else (404, {"detail": "Item da caixa de entrada não encontrado."})
                if action == "archive":
                    return 200, self.store.archive_inbox_item(item_id, "Giovani")
                return 200, self.store.mark_inbox_important(item_id, "Giovani")
            if method == "GET" and path == "/timeline":
                limit, offset = self._page(query)
                return 200, self.store.list_events(limit, offset)
            if method == "GET" and path == "/objectives":
                limit, offset = self._page(query)
                page = self.store.list_objectives(limit, offset)
                for objective in page["items"]:
                    objective["planExecution"] = self.plan_executor.get(objective["id"])
                return 200, page
            if method == "GET" and path == "/budget":
                return 200, self.store.get_budget_overview()
            if method == "PUT" and path == "/budget":
                data = validate_budget_settings(body)
                return 200, self.store.update_budget_settings(data["defaultObjectiveLimitUsd"], data["dailyLimitUsd"], "Giovani")
            if method == "GET" and re.fullmatch(r"/objectives/[a-f0-9]{32}", path):
                objective = self.store.get_objective(path.rsplit("/", 1)[1])
                if objective is not None:
                    objective["planExecution"] = self.plan_executor.get(objective["id"])
                return (200, objective) if objective else (404, {"detail": "Objetivo não encontrado."})
            execution_match = re.fullmatch(r"/objectives/([a-f0-9]{32})/execution", path)
            if method == "GET" and execution_match:
                execution = self.plan_executor.get(execution_match.group(1))
                return (200, self._execution_view(execution)) if execution else (404, {"detail": "Plano persistido não encontrado."})
            if method == "POST" and execution_match:
                data = object_value(body, "plan execution")
                if set(data) - {"actor"}:
                    raise ContractError("plan execution aceita somente actor.")
                actor = text_value(data.get("actor", "Giovani"), "actor", 80, 2)
                return 200, self._execution_view(self.plan_executor.execute(execution_match.group(1), actor))
            if method == "GET" and re.fullmatch(r"/objectives/[a-f0-9]{32}/budget", path):
                budget = self.store.get_objective_budget(path.split("/")[2])
                return (200, budget) if budget else (404, {"detail": "Objetivo não encontrado."})
            if method == "PUT" and re.fullmatch(r"/objectives/[a-f0-9]{32}/budget", path):
                limit = validate_objective_budget(body)
                budget = self.store.update_objective_budget(path.split("/")[2], limit, "Giovani")
                return (200, budget) if budget else (404, {"detail": "Objetivo não encontrado."})
            if method == "GET" and path == "/approvals":
                limit, offset = self._page(query)
                status_filter = query.get("status", ["pending"])[0]
                if status_filter not in {"pending", "approved", "rejected", "expired", "all"}:
                    raise ContractError("status de aprovação inválido.")
                return 200, self.store.list_approvals(status_filter, limit, offset)
            if method == "GET" and re.fullmatch(r"/approvals/[a-f0-9]{32}", path):
                approval = self.store.get_approval(path.rsplit("/", 1)[1])
                return (200, approval) if approval else (404, {"detail": "Pedido de aprovação não encontrado."})
            decision_match = re.fullmatch(r"/approvals/([a-f0-9]{32})/(approve|reject)", path)
            if method == "POST" and decision_match:
                decision_data = validate_approval_decision(body)
                decision = "approve" if decision_match.group(2) == "approve" else "reject"
                approval_action = self.store.get_approval_action(decision_match.group(1))
                result = self.store.decide_approval(
                    decision_match.group(1), decision, decision_data["decidedBy"], decision_data["reason"]
                )
                plan: dict[str, Any] | None = None
                tool_result: dict[str, Any] | None = None
                execution: dict[str, Any] | None = None
                action = result["action"]
                if decision == "approve" and isinstance(action, dict) and action.get("objectiveId"):
                    objective_id = action["objectiveId"]
                    try:
                        plan = self.gateway.plan(action["objective"], action["triage"], self._available_skills())
                    except ProviderError as exc:
                        self.store.record_provider_error(objective_id, "System Two", str(exc))
                        raise
                    plan = self._validate_generated_plan(plan)
                    objective_record = self.store.get_objective(objective_id)
                    plan["objectiveId"] = objective_id
                    plan["estimatedCostUsd"] = objective_record["estimatedCostUsd"] if objective_record else None
                    plan["estimateBasis"] = objective_record["estimateBasis"] if objective_record else "Estimativa não disponível."
                    self.store.save_plan(objective_id, plan, action["triage"])
                    result["approval"] = self.store.get_approval(decision_match.group(1)) or result["approval"]
                elif decision == "approve" and isinstance(action, dict) and action.get("kind") == "tool_execution":
                    tool_result = self.tool_broker.execute_approved(action, decision_data["decidedBy"], decision_match.group(1))
                    context = action.get("executionContext")
                    if isinstance(context, dict) and isinstance(context.get("objectiveId"), str) and isinstance(context.get("taskId"), str):
                        execution = self.plan_executor.resume_approved_task(context["objectiveId"], context["taskId"], tool_result, decision_data["decidedBy"])
                elif decision == "reject" and isinstance(approval_action, dict) and approval_action.get("kind") == "tool_execution":
                    context = approval_action.get("executionContext")
                    if isinstance(context, dict) and isinstance(context.get("objectiveId"), str) and isinstance(context.get("taskId"), str):
                        execution = self.plan_executor.reject_approved_task(context["objectiveId"], context["taskId"], decision_match.group(1), decision_data["decidedBy"])
                return 200, {"approval": result["approval"], "plan": plan, "toolResult": tool_result, "execution": self._execution_view(execution) if execution else None}
            if method == "GET" and path == "/memories":
                limit, offset = self._page(query)
                memory_type = query.get("type", [None])[0]
                if memory_type is not None:
                    memory_type = text_value(memory_type, "type", 40)
                    if memory_type not in MEMORY_TYPES:
                        raise ContractError("type de memória inválido.")
                return 200, self.store.list_memories(limit, offset, memory_type)
            if method == "GET" and re.fullmatch(r"/memories/[a-f0-9]{32}", path):
                memory = self.store.get_memory(path.rsplit("/", 1)[1])
                return (200, memory) if memory else (404, {"detail": "Memória não encontrada."})
            if method == "POST" and path == "/memories":
                memory = validate_memory_input(body)
                return 201, self.store.create_memory(memory)
            if method == "PUT" and re.fullmatch(r"/memories/[a-f0-9]{32}", path):
                memory = validate_memory_input(body)
                updated = self.store.update_memory(path.rsplit("/", 1)[1], memory)
                return (200, updated) if updated else (404, {"detail": "Memória não encontrada."})
            if method == "DELETE" and re.fullmatch(r"/memories/[a-f0-9]{32}", path):
                deleted = self.store.delete_memory(path.rsplit("/", 1)[1])
                return (204, None) if deleted else (404, {"detail": "Memória não encontrada."})
            if method == "POST" and path == "/triage":
                data = object_value(body, "request")
                objective = text_value(data.get("objective"), "objective", 600)
                inbox_item_id = data.get("inboxItemId")
                if inbox_item_id is not None:
                    inbox_item_id = text_value(inbox_item_id, "inboxItemId", 32)
                    inbox_item = self.store.get_inbox_item(inbox_item_id)
                    if inbox_item is None:
                        raise StoreNotFound("Item da caixa de entrada não encontrado.")
                    if inbox_item["state"] == "archived" or inbox_item["objectiveId"] is not None:
                        raise StoreConflict("O item já foi arquivado ou transformado em objetivo.")
                objective_id = self.store.create_objective(objective, include_objective_text=inbox_item_id is None)
                try:
                    triage = validate_triage(self.gateway.triage(objective))
                except ProviderError as exc:
                    self.store.record_provider_error(objective_id, "System One", str(exc), include_objective_text=inbox_item_id is None)
                    if inbox_item_id is not None:
                        self.store.record_inbox_error(inbox_item_id, "System One", str(exc))
                    raise
                triage["objectiveId"] = objective_id
                self.store.save_triage(objective_id, triage, include_objective_text=inbox_item_id is None)
                if inbox_item_id is not None:
                    self.store.promote_inbox_item(inbox_item_id, objective_id)
                return 200, triage
            if method == "POST" and path == "/plan/prepare":
                data = object_value(body, "request")
                objective = text_value(data.get("objective"), "objective", 600)
                triage = validate_triage(data.get("triage"))
                objective_id = triage.get("objectiveId")
                if not objective_id:
                    raise ContractError("triage.objectiveId é obrigatório para preparar o plano.")
                persisted = self.store.get_objective(objective_id)
                if persisted is None:
                    raise StoreNotFound("Objetivo persistido da triagem não encontrado.")
                if persisted["objective"] != objective:
                    raise StoreConflict("O objetivo não corresponde à triagem persistida.")
                if persisted["triage"] != triage:
                    raise StoreConflict("A triagem enviada foi alterada após a classificação.")
                estimate = estimate_plan_cost(self.settings, objective, triage, self._available_skills())
                result = self.store.prepare_plan(objective_id, objective, triage, estimate)
                return (202 if result["status"] == "approval_required" else 200), result
            if method == "POST" and path == "/plan":
                data = object_value(body, "request")
                objective_id = text_value(data.get("objectiveId"), "objectiveId", 32)
                estimate_id = text_value(data.get("estimateId"), "estimateId", 32)
                started = self.store.start_plan(objective_id, estimate_id)
                if started["status"] == "approval_required":
                    return 202, started
                try:
                    plan = self.gateway.plan(started["objective"], started["triage"], self._available_skills())
                except ProviderError as exc:
                    self.store.record_provider_error(objective_id, "System Two", str(exc))
                    raise
                plan = self._validate_generated_plan(plan)
                plan["objectiveId"] = objective_id
                plan["estimatedCostUsd"] = started["estimate"]["amountUsd"]
                plan["estimateBasis"] = started["estimate"]["basis"]
                self.store.save_plan(objective_id, plan, started["triage"])
                return 200, plan
            return 404, {"detail": "Rota não encontrada."}
        except StoreNotFound as exc:
            if path.startswith("/inbox"):
                self.store.record_inbox_error(None, "Shell local", str(exc))
            return 404, {"detail": str(exc)}
        except StoreConflict as exc:
            if path.startswith("/inbox"):
                self.store.record_inbox_error(None, "Shell local", str(exc))
            return 409, {"detail": str(exc)}
        except ContractError as exc:
            if path.startswith("/inbox"):
                self.store.record_inbox_error(None, "Shell local", str(exc))
            return 422, {"detail": str(exc)}
        except ProviderError as exc:
            return 502, {"detail": str(exc)}
        except sqlite3.Error:
            if path.startswith("/inbox"):
                self.store.record_inbox_error(None, "Shell local", "Falha no armazenamento SQLite local.")
            return 500, {"detail": "Falha no armazenamento SQLite local."}


def handler_for(orchestrator: Orchestrator):
    class RequestHandler(BaseHTTPRequestHandler):
        server_version = "DaimonOrchestrator/0.1"
        sys_version = ""

        def _cors_headers(self) -> dict[str, str]:
            origin = self.headers.get("Origin")
            if origin and origin in orchestrator.settings.shell_origins:
                return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
            return {}

        def _send(self, status: int, payload: dict[str, Any] | None = None) -> None:
            content = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            for key, value in self._cors_headers().items():
                self.send_header(key, value)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            if content:
                self.wfile.write(content)

        def do_OPTIONS(self) -> None:
            if self.headers.get("Origin") not in orchestrator.settings.shell_origins:
                self._send(403, {"detail": "Origem local não permitida."})
                return
            self.send_response(204)
            for key, value in self._cors_headers().items():
                self.send_header(key, value)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "300")
            self.end_headers()

        def do_GET(self) -> None:
            status, payload = orchestrator.handle("GET", self.path)
            self._send(status, payload)

        def _read_json_body(self) -> tuple[bool, Any]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, {"detail": "Comprimento de conteúdo inválido."})
                return False, None
            if length <= 0 or length > MAX_REQUEST_BYTES:
                self._send(413 if length > MAX_REQUEST_BYTES else 400, {"detail": "Tamanho de solicitação inválido."})
                return False, None
            try:
                return True, json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send(400, {"detail": "Corpo deve ser JSON UTF-8 válido."})
                return False, None

        def do_POST(self) -> None:
            valid, body = self._read_json_body()
            if not valid:
                return
            status, payload = orchestrator.handle("POST", self.path, body)
            self._send(status, payload)

        def do_PUT(self) -> None:
            valid, body = self._read_json_body()
            if not valid:
                return
            status, payload = orchestrator.handle("PUT", self.path, body)
            self._send(status, payload)

        def do_DELETE(self) -> None:
            status, payload = orchestrator.handle("DELETE", self.path)
            self._send(status, payload)

        def log_message(self, _format: str, *args: Any) -> None:
            # A request path can include user content. Keep logs free of it.
            return

    return RequestHandler


def serve() -> None:
    settings = server_settings()
    app = Orchestrator(settings)
    server = ThreadingHTTPServer(("127.0.0.1", settings.orchestrator_port), handler_for(app))
    app.local_inbox_watcher.start()
    if sys.stdout is not None:
        print(f"Daimon orchestrator listening at http://127.0.0.1:{settings.orchestrator_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.local_inbox_watcher.stop()
        server.server_close()


if __name__ == "__main__":
    serve()

