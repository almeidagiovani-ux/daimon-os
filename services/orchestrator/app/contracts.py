import math
from typing import Any


CATEGORIES = {"creation", "research", "analysis", "operations", "general"}
DIFFICULTIES = {"low", "medium", "high"}
RISKS = {"low", "medium", "high"}
INBOX_CLASSIFICATIONS = {"urgent", "important", "noise"}
INBOX_ITEM_TYPES = {"request_reply", "deadline", "payment", "lead", "notice", "other"}
INBOX_STATES = {"new", "triaged", "awaiting_decision", "archived"}
FORMATIONS = {"solo", "duo", "team", "council"}
MEMORY_TYPES = {"person", "project", "preference", "decision", "fact"}


class ContractError(ValueError):
    pass


def object_value(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContractError(f"{label} deve ser um objeto JSON.")
    return value


def text_value(value: Any, label: str, maximum: int, minimum: int = 1) -> str:
    if not isinstance(value, str):
        raise ContractError(f"{label} deve ser texto.")
    clean = value.strip()
    if not minimum <= len(clean) <= maximum:
        raise ContractError(f"{label} deve ter entre {minimum} e {maximum} caracteres.")
    return clean


def number_value(value: Any, label: str, minimum: float = 0, maximum: float | None = None) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractError(f"{label} deve ser um número.")
    try:
        number = float(value)
    except (OverflowError, ValueError) as exc:
        raise ContractError(f"{label} está fora do intervalo permitido.") from exc
    if not math.isfinite(number) or number < minimum or (maximum is not None and number > maximum):
        raise ContractError(f"{label} está fora do intervalo permitido.")
    return number


def string_list(value: Any, label: str, maximum_items: int) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= maximum_items:
        raise ContractError(f"{label} deve conter entre 1 e {maximum_items} itens.")
    return [text_value(item, label, 240) for item in value]


def validate_triage(value: Any) -> dict[str, Any]:
    data = object_value(value, "triage")
    for field, allowed in (("category", CATEGORIES), ("difficulty", DIFFICULTIES), ("risk", RISKS), ("formation", FORMATIONS)):
        field_value = data.get(field)
        if not isinstance(field_value, str) or field_value not in allowed:
            raise ContractError(f"triage.{field} não pertence ao contrato suportado.")
    if not isinstance(data.get("simulated"), bool):
        raise ContractError("triage.simulated deve ser booleano.")
    provider = text_value(data.get("provider"), "triage.provider", 80)
    model = data.get("model")
    if model is not None:
        model = text_value(model, "triage.model", 120)
    confidence = number_value(data.get("confidence"), "triage.confidence", 0, 1)
    probabilities_value = object_value(data.get("probabilities", {}), "triage.probabilities")
    probabilities: dict[str, float] = {}
    if len(probabilities_value) > 32:
        raise ContractError("triage.probabilities tem muitos itens.")
    for key, probability in probabilities_value.items():
        probabilities[text_value(key, "probability key", 80)] = number_value(probability, "probability", 0, 1) or 0.0
    recommendations_value = data.get("recommendations")
    if not isinstance(recommendations_value, list) or not 1 <= len(recommendations_value) <= 4:
        raise ContractError("triage.recommendations deve conter entre 1 e 4 itens.")
    recommendations = []
    for item in recommendations_value:
        recommendation = object_value(item, "recommendation")
        recommendations.append({
            "role": text_value(recommendation.get("role"), "recommendation.role", 80),
            "model": text_value(recommendation.get("model"), "recommendation.model", 80),
            "reason": text_value(recommendation.get("reason"), "recommendation.reason", 240),
        })
    usage_value = object_value(data.get("usage", {}), "triage.usage")
    usage = {text_value(key, "usage key", 80): number_value(count, "usage", 0) or 0 for key, count in usage_value.items()}
    return {
        "simulated": data["simulated"],
        "provider": provider,
        "model": model,
        "costUsd": number_value(data.get("costUsd"), "triage.costUsd"),
        "providerCost": number_value(data.get("providerCost"), "triage.providerCost"),
        "costUnit": data.get("costUnit") if isinstance(data.get("costUnit"), str) else None,
        "usage": usage,
        "category": data["category"],
        "difficulty": data["difficulty"],
        "risk": data["risk"],
        "confidence": confidence,
        "probabilities": probabilities,
        "formation": data["formation"],
        "rationale": text_value(data.get("rationale"), "triage.rationale", 600),
        "recommendations": recommendations,
        "objectiveId": text_value(data["objectiveId"], "triage.objectiveId", 64) if data.get("objectiveId") is not None else None,
    }


def validate_memory_input(value: Any) -> dict[str, str]:
    data = object_value(value, "memory")
    allowed = {"type", "title", "content", "evidence"}
    if set(data) != allowed:
        raise ContractError("memory precisa conter type, title, content e evidence.")
    if not isinstance(data["type"], str) or data["type"] not in MEMORY_TYPES:
        raise ContractError("memory.type precisa ser person, project, preference, decision ou fact.")
    return {
        "type": data["type"],
        "title": text_value(data["title"], "memory.title", 160),
        "content": text_value(data["content"], "memory.content", 5000),
        "evidence": text_value(data["evidence"], "memory.evidence", 1000),
    }


def validate_budget_settings(value: Any) -> dict[str, float]:
    data = object_value(value, "budget")
    allowed = {"defaultObjectiveLimitUsd", "dailyLimitUsd"}
    if set(data) != allowed:
        raise ContractError("budget precisa conter defaultObjectiveLimitUsd e dailyLimitUsd.")
    return {
        "defaultObjectiveLimitUsd": number_value(data["defaultObjectiveLimitUsd"], "defaultObjectiveLimitUsd", 0),
        "dailyLimitUsd": number_value(data["dailyLimitUsd"], "dailyLimitUsd", 0),
    }


def validate_objective_budget(value: Any) -> float:
    data = object_value(value, "objective budget")
    if set(data) != {"limitUsd"}:
        raise ContractError("objective budget precisa conter somente limitUsd.")
    return number_value(data["limitUsd"], "limitUsd", 0)


def validate_approval_decision(value: Any) -> dict[str, str | None]:
    data = object_value(value, "approval decision")
    if set(data) - {"decidedBy", "reason"} or "decidedBy" not in data:
        raise ContractError("approval decision precisa conter decidedBy e pode conter reason.")
    reason_value = data.get("reason")
    reason = None if reason_value is None else text_value(reason_value, "reason", 300, 0)
    return {"decidedBy": text_value(data["decidedBy"], "decidedBy", 80, 2), "reason": reason}


def validate_tool_execution(value: Any) -> dict[str, Any]:
    data = object_value(value, "tool execution")
    if set(data) - {"skillId", "commandId", "parameters", "actor"} or not {"skillId", "commandId", "parameters"}.issubset(data):
        raise ContractError("tool execution precisa conter skillId, commandId e parameters, e pode conter actor.")
    parameters = object_value(data["parameters"], "parameters")
    return {
        "skillId": text_value(data["skillId"], "skillId", 40),
        "commandId": text_value(data["commandId"], "commandId", 50),
        "parameters": parameters,
        "actor": text_value(data.get("actor", "Giovani"), "actor", 80, 2),
    }


def validate_inbox_input(value: Any) -> dict[str, str]:
    data = object_value(value, "inbox item")
    if set(data) - {"subject", "sender", "body"} or "body" not in data:
        raise ContractError("inbox item precisa conter body e pode conter subject e sender.")
    subject_value = data.get("subject", "")
    sender_value = data.get("sender", "")
    subject = "" if subject_value is None else text_value(subject_value, "subject", 240, 0)
    sender = "" if sender_value is None else text_value(sender_value, "sender", 200, 0)
    body_value = data.get("body")
    if not isinstance(body_value, str) or not body_value.strip() or len(body_value) > 30000:
        raise ContractError("body precisa conter de 1 a 30.000 caracteres.")
    body = body_value
    return {"subject": subject, "sender": sender, "body": body}


def validate_inbox_triage(value: Any) -> dict[str, Any]:
    data = object_value(value, "inbox triage")
    classification = data.get("classification")
    if not isinstance(classification, str) or classification not in INBOX_CLASSIFICATIONS:
        raise ContractError("inbox triage.classification precisa ser urgent, important ou noise.")
    item_type = data.get("itemType")
    if not isinstance(item_type, str) or item_type not in INBOX_ITEM_TYPES:
        raise ContractError("inbox triage.itemType não pertence ao contrato suportado.")
    simulated = data.get("simulated")
    if not isinstance(simulated, bool):
        raise ContractError("inbox triage.simulated precisa ser booleano.")
    confidence = number_value(data.get("confidence"), "inbox triage.confidence", 0, 1)
    probabilities_value = object_value(data.get("probabilities", {}), "inbox triage.probabilities")
    probabilities: dict[str, float] = {}
    if set(probabilities_value) - INBOX_CLASSIFICATIONS:
        raise ContractError("inbox triage.probabilities contém uma classe desconhecida.")
    for key, probability in probabilities_value.items():
        parsed = number_value(probability, "inbox probability", 0, 1)
        probabilities[key] = parsed if parsed is not None else 0.0
    provider = text_value(data.get("provider"), "inbox triage.provider", 80)
    model_value = data.get("model")
    model = None if model_value is None else text_value(model_value, "inbox triage.model", 120)
    evidence = text_value(data.get("evidence"), "inbox triage.evidence", 600)
    next_step = text_value(data.get("nextStep"), "inbox triage.nextStep", 400)
    return {
        "simulated": simulated,
        "provider": provider,
        "model": model,
        "classification": classification,
        "itemType": item_type,
        "confidence": confidence,
        "probabilities": probabilities,
        "evidence": evidence,
        "nextStep": next_step,
    }


def validate_plan_content(value: Any) -> dict[str, Any]:
    data = object_value(value, "plan")
    tasks_value = data.get("tasks")
    if not isinstance(tasks_value, list) or not 1 <= len(tasks_value) <= 6:
        raise ContractError("plan.tasks deve conter entre 1 e 6 itens.")
    tasks = []
    task_ids: set[str] = set()
    for index, item in enumerate(tasks_value):
        task = object_value(item, "plan task")
        if set(task) - {"id", "title", "assignee", "nextStep", "next_step", "tool"}:
            raise ContractError("plan task contém um campo fora do contrato.")
        task_id = text_value(task.get("id", f"task-{index + 1}"), "task.id", 50)
        if task_id in task_ids:
            raise ContractError("plan.tasks precisa usar IDs únicos por tarefa.")
        task_ids.add(task_id)
        parsed_task = {
            "id": task_id,
            "title": text_value(task.get("title"), "task.title", 180),
            "assignee": text_value(task.get("assignee"), "task.assignee", 80),
            "nextStep": text_value(task.get("nextStep", task.get("next_step")), "task.nextStep", 240),
        }
        if "tool" in task:
            tool = object_value(task["tool"], "task.tool")
            if set(tool) != {"skillId", "commandId", "parameters"}:
                raise ContractError("task.tool precisa conter skillId, commandId e parameters.")
            parsed_task["tool"] = {
                "skillId": text_value(tool.get("skillId"), "task.tool.skillId", 40),
                "commandId": text_value(tool.get("commandId"), "task.tool.commandId", 50),
                "parameters": object_value(tool.get("parameters"), "task.tool.parameters"),
            }
        tasks.append(parsed_task)
    next_steps_raw = data.get("nextSteps", data.get("next_steps"))
    return {
        "summary": text_value(data.get("summary"), "plan.summary", 600),
        "tasks": tasks,
        "nextSteps": string_list(next_steps_raw, "plan.nextSteps", 6),
    }

