from __future__ import annotations

from typing import Any

from .contracts import ContractError
from .storage import LocalStore, StoreConflict
from .tool_broker import ToolBroker


class PlanExecutor:
    """Runs persisted plan tasks sequentially through the governed tool broker."""

    def __init__(
        self,
        store: LocalStore,
        broker: ToolBroker,
        max_executable_tasks_per_plan: int = 4,
        max_tool_calls_per_objective: int = 8,
    ) -> None:
        self.store = store
        self.broker = broker
        self.max_executable_tasks_per_plan = max_executable_tasks_per_plan
        self.max_tool_calls_per_objective = max_tool_calls_per_objective

    def validate_plan(self, plan: dict[str, Any]) -> dict[str, Any]:
        tasks = plan.get("tasks")
        if not isinstance(tasks, list):
            raise ContractError("O plano não contém uma lista válida de tarefas.")
        validated_tasks: list[dict[str, Any]] = []
        for task in tasks:
            if not isinstance(task, dict):
                raise ContractError("Uma tarefa do plano não é um objeto válido.")
            parsed = dict(task)
            tool = task.get("tool")
            if tool is not None:
                if not isinstance(tool, dict):
                    raise ContractError("A chamada de skill da tarefa é inválida.")
                parsed["tool"] = self.broker.validate_plan_call(tool)
            validated_tasks.append(parsed)
        return {**plan, "tasks": validated_tasks}

    def get(self, objective_id: str) -> dict[str, Any] | None:
        return self.store.get_plan_execution(objective_id)

    def execute(self, objective_id: str, actor: str = "Giovani") -> dict[str, Any]:
        try:
            self.store.ensure_plan_execution(objective_id, actor)
        except StoreConflict:
            raise

        current = self.store.get_plan_execution(objective_id)
        if current is None or current["status"] in {"completed", "stopped", "limit_reached", "awaiting_approval"}:
            return current or {"objectiveId": objective_id, "status": "not_started", "tasks": []}

        while True:
            task = self.store.claim_next_plan_task(objective_id, actor)
            if task is None:
                return self.store.get_plan_execution(objective_id) or current
            task_id = task["id"]
            tool = task.get("tool")
            if not isinstance(tool, dict):
                self.store.mark_plan_task_manual(objective_id, task_id, actor)
                continue

            earlier_tool_tasks = sum(
                1
                for item in current.get("tasks", [])
                if item.get("position", 0) < task["position"] and isinstance(item.get("tool"), dict)
            )
            if earlier_tool_tasks >= self.max_executable_tasks_per_plan:
                reason = (
                    f"Limite de {self.max_executable_tasks_per_plan} tarefas com skill por plano atingido. "
                    f"A tarefa {task_id} e as seguintes permanecem pendentes."
                )
                self.store.stop_plan_at_limit(objective_id, task_id, actor, reason)
                return self.store.get_plan_execution(objective_id) or current

            if not self.store.begin_plan_task_call(objective_id, task_id, self.max_tool_calls_per_objective):
                reason = (
                    f"Limite de {self.max_tool_calls_per_objective} chamadas de ferramenta por objetivo atingido. "
                    f"A tarefa {task_id} permanece pendente."
                )
                self.store.stop_plan_at_limit(objective_id, task_id, actor, reason)
                return self.store.get_plan_execution(objective_id) or current

            task_actor = task.get("assignee") if isinstance(task.get("assignee"), str) else actor
            task_actor = task_actor[:80] or actor
            try:
                result = self.broker.execute(
                    {**tool, "actor": task_actor},
                    task_actor,
                    {"objectiveId": objective_id, "taskId": task_id},
                )
            except ContractError as exc:
                self.store.finish_plan_task(objective_id, task_id, "failed", actor, f"Chamada recusada pela validação do manifesto: {str(exc)[:300]}")
                return self.store.get_plan_execution(objective_id) or current
            except Exception:
                self.store.finish_plan_task(
                    objective_id,
                    task_id,
                    "failed",
                    actor,
                    "Falha interna do broker. O resultado pode ser incerto e não haverá retry automático.",
                )
                return self.store.get_plan_execution(objective_id) or current

            if result["status"] == "approval_required":
                approval = result["approval"]
                self.store.await_plan_task_approval(
                    objective_id,
                    task_id,
                    approval["id"],
                    actor,
                )
                return self.store.get_plan_execution(objective_id) or current
            if result["status"] == "completed":
                self.store.finish_plan_task(
                    objective_id,
                    task_id,
                    "completed",
                    task_actor,
                    result.get("evidence", "Ferramenta concluída; evidência resumida indisponível."),
                    result.get("timelineEventId"),
                )
                current = self.store.get_plan_execution(objective_id) or current
                continue

            self.store.finish_plan_task(
                objective_id,
                task_id,
                "failed",
                task_actor,
                result.get("message", "A ferramenta falhou sem retorno de evidência."),
                result.get("timelineEventId"),
            )
            return self.store.get_plan_execution(objective_id) or current

    def resume_approved_task(self, objective_id: str, task_id: str, result: dict[str, Any], actor: str) -> dict[str, Any]:
        if result.get("status") == "completed":
            self.store.finish_plan_task(
                objective_id,
                task_id,
                "completed",
                actor,
                result.get("evidence", "Ferramenta concluída; evidência resumida indisponível."),
                result.get("timelineEventId"),
            )
            return self.execute(objective_id, actor)
        self.store.finish_plan_task(
            objective_id,
            task_id,
            "failed",
            actor,
            result.get("message", "A aprovação foi consumida, mas a ferramenta não foi executada."),
            result.get("timelineEventId"),
        )
        return self.store.get_plan_execution(objective_id) or {"objectiveId": objective_id, "status": "stopped", "tasks": []}

    def reject_approved_task(self, objective_id: str, task_id: str, approval_id: str, actor: str) -> dict[str, Any]:
        self.store.stop_plan_for_rejected_approval(objective_id, task_id, actor, approval_id)
        return self.store.get_plan_execution(objective_id) or {"objectiveId": objective_id, "status": "stopped", "tasks": []}
