from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator
from uuid import uuid4


EVENT_LABELS = {
    "objective_received": "Objetivo recebido",
    "triage_completed": "Triagem concluída",
    "plan_generated": "Plano gerado",
    "provider_error": "Erro de provedor",
    "memory_created": "Memória criada",
    "memory_updated": "Memória editada",
    "memory_deleted": "Memória apagada",
    "plan_estimated": "Custo estimado",
    "plan_authorized": "Plano autorizado pelo orçamento",
    "approval_requested": "Aprovação solicitada",
    "approval_approved": "Aprovação aceita",
    "approval_rejected": "Aprovação recusada",
    "approval_expired": "Aprovação expirada",
    "approval_superseded": "Aprovação substituída",
    "budget_updated": "Orçamento atualizado",
    "tool_approval_requested": "Aprovação de ferramenta solicitada",
    "tool_approval_approved": "Uso de ferramenta aprovado",
    "tool_approval_rejected": "Uso de ferramenta recusado",
    "tool_approval_expired": "Aprovação de ferramenta expirada",
    "tool_executed": "Ferramenta executada",
    "tool_error": "Erro de ferramenta",
    "inbox_item_received": "Item recebido na caixa de entrada",
    "inbox_item_triaged": "Item triado na caixa de entrada",
    "inbox_review_required": "Item aguarda decisão na caixa de entrada",
    "inbox_item_archived": "Item arquivado na caixa de entrada",
    "inbox_item_marked_important": "Item marcado como importante",
    "inbox_item_promoted": "Item transformado em objetivo",
    "inbox_error": "Erro na caixa de entrada",
}

INBOX_REVIEW_CONFIDENCE = 0.72


class StoreError(Exception):
    pass


class StoreNotFound(StoreError):
    pass


class StoreConflict(StoreError):
    pass


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def decode(value: str | None) -> Any:
    return json.loads(value) if value is not None else None


class LocalStore:
    """Versioned local SQLite storage. Timeline rows are append-only."""

    def __init__(self, database_path: Path, default_objective_budget_usd: float = 0.50, daily_budget_usd: float = 2.00) -> None:
        self.database_path = Path(database_path)
        self.default_objective_budget_usd = default_objective_budget_usd
        self.daily_budget_usd = daily_budget_usd
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.migrate()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def migrate(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            current = connection.execute("PRAGMA user_version").fetchone()[0]
            if current < 1:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS memories (
                        id TEXT PRIMARY KEY,
                        type TEXT NOT NULL CHECK (type IN ('person','project','preference','decision','fact')),
                        title TEXT NOT NULL,
                        content TEXT NOT NULL,
                        evidence TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS memories_updated_idx ON memories(updated_at DESC, id DESC);

                    CREATE TABLE IF NOT EXISTS objectives (
                        id TEXT PRIMARY KEY,
                        objective TEXT NOT NULL,
                        status TEXT NOT NULL CHECK (status IN ('received','triaged','planned','error')),
                        triage_json TEXT,
                        plan_json TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS objectives_updated_idx ON objectives(updated_at DESC, id DESC);

                    CREATE TABLE IF NOT EXISTS timeline_events (
                        id TEXT PRIMARY KEY,
                        event_type TEXT NOT NULL,
                        actor TEXT NOT NULL,
                        summary TEXT NOT NULL,
                        objective_id TEXT,
                        objective_text TEXT,
                        occurred_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS timeline_occurred_idx ON timeline_events(occurred_at DESC, id DESC);
                    CREATE INDEX IF NOT EXISTS timeline_objective_idx ON timeline_events(objective_id, occurred_at DESC);

                    CREATE TRIGGER IF NOT EXISTS timeline_events_immutable_update
                    BEFORE UPDATE ON timeline_events
                    BEGIN
                        SELECT RAISE(ABORT, 'timeline events are immutable');
                    END;
                    CREATE TRIGGER IF NOT EXISTS timeline_events_immutable_delete
                    BEFORE DELETE ON timeline_events
                    BEGIN
                        SELECT RAISE(ABORT, 'timeline events are immutable');
                    END;
                    """
                )
                connection.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES(1, ?)",
                    (timestamp(),),
                )
                connection.execute("PRAGMA user_version = 1")
                current = 1
            if current < 2:
                for column in (
                    "plan_state TEXT NOT NULL DEFAULT 'not_started' CHECK(plan_state IN ('not_started','ready','pending_approval','running','completed','failed','rejected','expired'))",
                    "plan_estimate_id TEXT",
                    "budget_limit_usd REAL CHECK(budget_limit_usd IS NULL OR budget_limit_usd >= 0)",
                    "estimated_cost_usd REAL CHECK(estimated_cost_usd IS NULL OR estimated_cost_usd >= 0)",
                    "estimate_basis TEXT",
                    "estimate_model TEXT",
                    "actual_cost_usd REAL CHECK(actual_cost_usd IS NULL OR actual_cost_usd >= 0)",
                    "provider_cost REAL CHECK(provider_cost IS NULL OR provider_cost >= 0)",
                    "cost_unit TEXT",
                    "cost_recorded_at TEXT",
                    "current_approval_id TEXT",
                ):
                    connection.execute(f"ALTER TABLE objectives ADD COLUMN {column}")
                connection.execute(
                    """CREATE TABLE approvals (
                        id TEXT PRIMARY KEY,
                        type TEXT NOT NULL CHECK(type IN ('execute_plan','spend_above_limit','external_action')),
                        objective_id TEXT REFERENCES objectives(id),
                        description TEXT NOT NULL,
                        estimated_cost_usd REAL CHECK(estimated_cost_usd IS NULL OR estimated_cost_usd >= 0),
                        estimate_basis TEXT NOT NULL,
                        risk_level TEXT CHECK(risk_level IS NULL OR risk_level IN ('low','medium','high')),
                        status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','expired')),
                        requested_by TEXT NOT NULL,
                        decided_by TEXT,
                        decided_at TEXT,
                        decision_reason TEXT,
                        created_at TEXT NOT NULL,
                        expires_at TEXT NOT NULL,
                        released_at TEXT,
                        action_payload_json TEXT
                    )"""
                )
                connection.execute("CREATE INDEX approvals_status_idx ON approvals(status, created_at DESC)")
                connection.execute("CREATE INDEX approvals_objective_idx ON approvals(objective_id, created_at DESC)")
                connection.execute(
                    "CREATE TABLE budget_settings (id INTEGER PRIMARY KEY CHECK(id=1), default_objective_limit_usd REAL NOT NULL CHECK(default_objective_limit_usd >= 0), daily_limit_usd REAL NOT NULL CHECK(daily_limit_usd >= 0), updated_at TEXT NOT NULL)"
                )
                connection.execute(
                    "INSERT INTO budget_settings(id,default_objective_limit_usd,daily_limit_usd,updated_at) VALUES(1,?,?,?)",
                    (self.default_objective_budget_usd, self.daily_budget_usd, timestamp()),
                )
                connection.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES(2, ?)",
                    (timestamp(),),
                )
                connection.execute("PRAGMA user_version = 2")
                current = 2
            if current < 3:
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS inbox_items (
                        id TEXT PRIMARY KEY,
                        source TEXT NOT NULL CHECK(source IN ('manual','local_folder')),
                        channel TEXT NOT NULL,
                        sender TEXT NOT NULL DEFAULT '',
                        subject TEXT NOT NULL DEFAULT '',
                        body TEXT NOT NULL,
                        reference TEXT,
                        source_hash TEXT,
                        received_at TEXT NOT NULL,
                        state TEXT NOT NULL CHECK(state IN ('new','triaged','awaiting_decision','archived')),
                        classification TEXT CHECK(classification IS NULL OR classification IN ('urgent','important','noise')),
                        item_type TEXT CHECK(item_type IS NULL OR item_type IN ('request_reply','deadline','payment','lead','notice','other')),
                        confidence REAL CHECK(confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
                        probabilities_json TEXT NOT NULL DEFAULT '{}',
                        evidence TEXT,
                        next_step TEXT,
                        simulated INTEGER NOT NULL DEFAULT 0 CHECK(simulated IN (0,1)),
                        is_new INTEGER NOT NULL DEFAULT 1 CHECK(is_new IN (0,1)),
                        error_message TEXT,
                        objective_id TEXT REFERENCES objectives(id),
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )"""
                )
                connection.execute("CREATE INDEX IF NOT EXISTS inbox_state_idx ON inbox_items(state, received_at DESC)")
                connection.execute("CREATE INDEX IF NOT EXISTS inbox_classification_idx ON inbox_items(classification, received_at DESC)")
                connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS inbox_source_hash_idx ON inbox_items(source_hash) WHERE source_hash IS NOT NULL")
                connection.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES(3, ?)",
                    (timestamp(),),
                )
                connection.execute("PRAGMA user_version = 3")

    def _insert_event(
        self,
        connection: sqlite3.Connection,
        event_type: str,
        actor: str,
        summary: str,
        objective_id: str | None = None,
        objective_text: str | None = None,
    ) -> None:
        if objective_id is not None and objective_text is not None:
            linked_inbox_item = connection.execute(
                "SELECT 1 FROM inbox_items WHERE objective_id=? LIMIT 1", (objective_id,)
            ).fetchone()
            if linked_inbox_item is not None:
                objective_text = None
        connection.execute(
            "INSERT INTO timeline_events(id,event_type,actor,summary,objective_id,objective_text,occurred_at) VALUES(?,?,?,?,?,?,?)",
            (uuid4().hex, event_type, actor[:120], summary[:1000], objective_id, objective_text, timestamp()),
        )

    @staticmethod
    def _day_bounds() -> tuple[str, str, str]:
        now = datetime.now(timezone.utc)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        return start.isoformat(timespec="milliseconds").replace("+00:00", "Z"), end.isoformat(timespec="milliseconds").replace("+00:00", "Z"), start.date().isoformat()

    def _budget_snapshot(self, connection: sqlite3.Connection, objective: sqlite3.Row | None = None) -> dict[str, Any]:
        settings = connection.execute("SELECT * FROM budget_settings WHERE id=1").fetchone()
        day_start, day_end, today = self._day_bounds()
        daily_spent = connection.execute(
            "SELECT COALESCE(SUM(actual_cost_usd),0) FROM objectives WHERE cost_recorded_at >= ? AND cost_recorded_at < ?",
            (day_start, day_end),
        ).fetchone()[0]
        daily_reserved = connection.execute(
            "SELECT COALESCE(SUM(estimated_cost_usd),0) FROM objectives WHERE plan_state='running' AND actual_cost_usd IS NULL AND estimated_cost_usd IS NOT NULL",
        ).fetchone()[0]
        provider_rows = connection.execute(
            "SELECT cost_unit, SUM(provider_cost) AS amount FROM objectives WHERE cost_recorded_at >= ? AND cost_recorded_at < ? AND provider_cost IS NOT NULL AND cost_unit IS NOT NULL GROUP BY cost_unit",
            (day_start, day_end),
        ).fetchall()
        result = {
            "defaultObjectiveLimitUsd": settings["default_objective_limit_usd"],
            "dailyLimitUsd": settings["daily_limit_usd"],
            "dailySpentUsd": daily_spent,
            "dailyReservedUsd": daily_reserved,
            "dailyRemainingUsd": max(0.0, settings["daily_limit_usd"] - daily_spent - daily_reserved),
            "dateUtc": today,
            "providerCostsToday": [{"unit": row["cost_unit"], "amount": row["amount"]} for row in provider_rows],
        }
        if objective is not None:
            objective_spent = objective["actual_cost_usd"] or 0.0
            objective_reserved = objective["estimated_cost_usd"] or 0.0 if objective["plan_state"] == "running" and objective["actual_cost_usd"] is None else 0.0
            limit = objective["budget_limit_usd"] if objective["budget_limit_usd"] is not None else settings["default_objective_limit_usd"]
            result["objective"] = {
                "objectiveId": objective["id"],
                "limitUsd": limit,
                "spentUsd": objective_spent,
                "reservedUsd": objective_reserved,
                "remainingUsd": max(0.0, limit - objective_spent - objective_reserved),
                "estimatedCostUsd": objective["estimated_cost_usd"],
                "estimateBasis": objective["estimate_basis"],
                "estimateModel": objective["estimate_model"],
                "actualCostUsd": objective["actual_cost_usd"],
                "providerCost": objective["provider_cost"],
                "costUnit": objective["cost_unit"],
                "planState": objective["plan_state"],
            }
        return result

    def get_budget_overview(self) -> dict[str, Any]:
        with self._connection() as connection:
            return self._budget_snapshot(connection)

    def get_objective_budget(self, objective_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            objective = connection.execute("SELECT * FROM objectives WHERE id=?", (objective_id,)).fetchone()
            if objective is None:
                return None
            overview = self._budget_snapshot(connection, objective)["objective"]
        return overview

    def update_budget_settings(self, default_objective_limit_usd: float, daily_limit_usd: float, actor: str) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute(
                "UPDATE budget_settings SET default_objective_limit_usd=?,daily_limit_usd=?,updated_at=? WHERE id=1",
                (default_objective_limit_usd, daily_limit_usd, timestamp()),
            )
            self._insert_event(
                connection,
                "budget_updated",
                actor,
                f"Limite por objetivo: US${default_objective_limit_usd:.4f}; teto diário: US${daily_limit_usd:.4f}.",
            )
            return self._budget_snapshot(connection)

    def update_objective_budget(self, objective_id: str, limit_usd: float, actor: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT objective FROM objectives WHERE id=?", (objective_id,)).fetchone()
            if row is None:
                return None
            connection.execute("UPDATE objectives SET budget_limit_usd=?,updated_at=? WHERE id=?", (limit_usd, timestamp(), objective_id))
            self._insert_event(connection, "budget_updated", actor, f"Limite específico do objetivo definido em US${limit_usd:.4f}.", objective_id, row["objective"])
            objective = connection.execute("SELECT * FROM objectives WHERE id=?", (objective_id,)).fetchone()
            return self._budget_snapshot(connection, objective)["objective"]

    @staticmethod
    def _approval_record(row: sqlite3.Row) -> dict[str, Any]:
        action = decode(row["action_payload_json"])
        triage = action.get("triage") if isinstance(action, dict) else None
        triage = triage if isinstance(triage, dict) else {}
        tool_audit = action.get("toolAudit") if isinstance(action, dict) else None
        tool = None
        if isinstance(tool_audit, dict) and action.get("kind") == "tool_execution":
            tool = {
                "skillId": tool_audit.get("skillId"),
                "skillName": tool_audit.get("skillName"),
                "commandId": tool_audit.get("commandId"),
                "commandName": tool_audit.get("commandName"),
                "parameterSummary": tool_audit.get("parameterSummary"),
                "permissions": tool_audit.get("permissions", []),
                "risk": tool_audit.get("risk"),
                "singleUse": True,
            }
        return {
            "id": row["id"],
            "type": row["type"],
            "objectiveId": row["objective_id"],
            "objective": row["objective"],
            "category": triage.get("category"),
            "difficulty": triage.get("difficulty"),
            "confidence": triage.get("confidence"),
            "description": row["description"],
            "estimatedCostUsd": row["estimated_cost_usd"],
            "estimateBasis": row["estimate_basis"],
            "risk": row["risk_level"],
            "status": row["status"],
            "requestedBy": row["requested_by"],
            "decidedBy": row["decided_by"],
            "decidedAt": row["decided_at"],
            "decisionReason": row["decision_reason"],
            "createdAt": row["created_at"],
            "expiresAt": row["expires_at"],
            "tool": tool,
        }

    def _approval_row(self, connection: sqlite3.Connection, approval_id: str) -> sqlite3.Row | None:
        return connection.execute(
            "SELECT approvals.*, objectives.objective FROM approvals LEFT JOIN objectives ON objectives.id=approvals.objective_id WHERE approvals.id=?",
            (approval_id,),
        ).fetchone()

    def _expire_stale(self, connection: sqlite3.Connection, current_time: str) -> int:
        rows = connection.execute(
            "SELECT id,objective_id,type,action_payload_json FROM approvals WHERE status='pending' AND expires_at<=?",
            (current_time,),
        ).fetchall()
        for row in rows:
            connection.execute(
                "UPDATE approvals SET status='expired',decided_by='Daimon OS',decided_at=?,decision_reason='Prazo de 24 horas encerrado.' WHERE id=? AND status='pending'",
                (current_time, row["id"]),
            )
            objective_text = None
            if row["objective_id"]:
                objective = connection.execute("SELECT objective FROM objectives WHERE id=?", (row["objective_id"],)).fetchone()
                objective_text = objective["objective"] if objective else None
                connection.execute(
                    "UPDATE objectives SET plan_state='expired',updated_at=? WHERE id=? AND current_approval_id=? AND plan_state='pending_approval'",
                    (current_time, row["objective_id"], row["id"]),
                )
            action_payload = decode(row["action_payload_json"])
            tool_audit = action_payload.get("toolAudit") if isinstance(action_payload, dict) else None
            if row["type"] == "external_action" and isinstance(tool_audit, dict):
                summary = self._tool_audit_summary(tool_audit, "aprovação expirada sem execução")
                self._insert_event(connection, "tool_approval_expired", "Daimon OS", summary, row["objective_id"], objective_text)
            else:
                self._insert_event(connection, "approval_expired", "Daimon OS", "Pedido expirou sem decisão humana.", row["objective_id"], objective_text)
        return len(rows)

    def expire_stale_approvals(self) -> int:
        with self._connection() as connection:
            return self._expire_stale(connection, timestamp())

    def list_approvals(self, status: str, limit: int, offset: int) -> dict[str, Any]:
        self.expire_stale_approvals()
        where = " WHERE approvals.status=?" if status != "all" else ""
        parameters: tuple[Any, ...] = (status, limit, offset) if status != "all" else (limit, offset)
        count_parameters: tuple[Any, ...] = (status,) if status != "all" else ()
        with self._connection() as connection:
            total = connection.execute(f"SELECT COUNT(*) FROM approvals{where}", count_parameters).fetchone()[0]
            rows = connection.execute(
                f"SELECT approvals.*,objectives.objective FROM approvals LEFT JOIN objectives ON objectives.id=approvals.objective_id{where} ORDER BY approvals.created_at DESC,approvals.rowid DESC LIMIT ? OFFSET ?",
                parameters,
            ).fetchall()
        return {"items": [self._approval_record(row) for row in rows], "total": total, "limit": limit, "offset": offset}

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        self.expire_stale_approvals()
        with self._connection() as connection:
            row = self._approval_row(connection, approval_id)
        return self._approval_record(row) if row else None

    def _insert_approval(
        self,
        connection: sqlite3.Connection,
        objective_row: sqlite3.Row,
        approval_type: str,
        description: str,
        estimate: dict[str, Any],
        risk: str,
        action_payload: dict[str, Any],
    ) -> dict[str, Any]:
        approval_id = uuid4().hex
        created = datetime.now(timezone.utc)
        created_at = created.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        expires_at = (created + timedelta(hours=24)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        connection.execute(
            "INSERT INTO approvals(id,type,objective_id,description,estimated_cost_usd,estimate_basis,risk_level,status,requested_by,created_at,expires_at,action_payload_json) VALUES(?,?,?,?,?,?,?,'pending','Daimon OS',?,?,?)",
            (approval_id, approval_type, objective_row["id"], description, estimate["amountUsd"], estimate["basis"], risk, created_at, expires_at, encode(action_payload)),
        )
        connection.execute(
            "UPDATE objectives SET plan_state='pending_approval',current_approval_id=?,updated_at=? WHERE id=?",
            (approval_id, created_at, objective_row["id"]),
        )
        estimate_amount = estimate["amountUsd"]
        amount_label = "não informada" if estimate_amount is None else f"US${estimate_amount:.6f}"
        self._insert_event(
            connection,
            "approval_requested",
            "Daimon OS",
            f"{approval_type}: {description} Estimativa: {amount_label}.",
            objective_row["id"],
            objective_row["objective"],
        )
        row = self._approval_row(connection, approval_id)
        return self._approval_record(row)

    @staticmethod
    def _tool_audit_summary(audit: dict[str, Any], result: str) -> str:
        skill_name = str(audit.get("skillName", audit.get("skillId", "skill")))[:100]
        command_name = str(audit.get("commandName", audit.get("commandId", "comando")))[:100]
        skill_id = str(audit.get("skillId", "skill"))[:80]
        command_id = str(audit.get("commandId", "comando"))[:80]
        parameter_summary = str(audit.get("parameterSummary", "parâmetros omitidos"))[:300]
        return f"{skill_name} ({skill_id}) / {command_name} ({command_id}); parâmetros: {parameter_summary}; resultado: {result[:300]}"

    def create_tool_approval(
        self,
        description: str,
        risk: str,
        requested_by: str,
        action_payload: dict[str, Any],
        tool_audit: dict[str, Any],
    ) -> dict[str, Any]:
        approval_id = uuid4().hex
        created = datetime.now(timezone.utc)
        created_at = created.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        expires_at = (created + timedelta(hours=24)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO approvals(id,type,objective_id,description,estimated_cost_usd,estimate_basis,risk_level,status,requested_by,created_at,expires_at,action_payload_json) VALUES(?,'external_action',NULL,?,NULL,'Sem custo de provedor estimado para esta ferramenta.',?,'pending',?,?,?,?)",
                (approval_id, description[:1000], risk, requested_by[:80], created_at, expires_at, encode(action_payload)),
            )
            self._insert_event(
                connection,
                "tool_approval_requested",
                requested_by,
                self._tool_audit_summary(tool_audit, "aguardando uma aprovação de uso único"),
            )
            row = self._approval_row(connection, approval_id)
        return self._approval_record(row)  # type: ignore[arg-type]

    def record_tool_event(
        self,
        event_type: str,
        actor: str,
        skill_id: str,
        command_id: str,
        parameter_summary: str,
        result_summary: str,
    ) -> None:
        if event_type not in {"tool_executed", "tool_error"}:
            raise ValueError("Tipo de evento de ferramenta inválido.")
        skill_id = skill_id[:80]
        command_id = command_id[:80]
        summary = f"skill={skill_id}; comando={command_id}; parâmetros: {parameter_summary[:300]}; resultado: {result_summary[:400]}"
        with self._connection() as connection:
            self._insert_event(connection, event_type, actor, summary)

    def prepare_plan(
        self,
        objective_id: str,
        objective_text: str,
        triage: dict[str, Any],
        estimate: dict[str, Any],
        decided_by: str = "Daimon OS",
    ) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            objective = connection.execute("SELECT * FROM objectives WHERE id=?", (objective_id,)).fetchone()
            if objective is None:
                raise StoreNotFound("Objetivo persistido não encontrado.")
            if objective["objective"] != objective_text:
                raise StoreConflict("O objetivo não corresponde à triagem persistida.")
            if decode(objective["triage_json"]) != triage:
                raise StoreConflict("A triagem enviada foi alterada após a classificação.")
            if objective["plan_state"] == "pending_approval" and objective["current_approval_id"]:
                approval_row = self._approval_row(connection, objective["current_approval_id"])
                return {"status": "approval_required", "approval": self._approval_record(approval_row), "estimate": estimate, "budget": self._budget_snapshot(connection, objective)}
            if objective["plan_state"] != "not_started":
                raise StoreConflict("Este objetivo já passou pelo portão de planejamento.")

            budget = self._budget_snapshot(connection, objective)
            objective_budget = budget["objective"]
            amount = estimate["amountUsd"]
            objective_exceeded = amount is None or amount > objective_budget["remainingUsd"]
            daily_exceeded = amount is None or amount > budget["dailyRemainingUsd"]
            risk_high = triage["risk"] == "high"
            plan_estimate_id = uuid4().hex
            connection.execute(
                "UPDATE objectives SET plan_estimate_id=?,estimated_cost_usd=?,estimate_basis=?,estimate_model=?,updated_at=? WHERE id=?",
                (plan_estimate_id, amount, estimate["basis"], estimate["model"], timestamp(), objective_id),
            )
            amount_label = "não informada" if amount is None else f"US${amount:.6f}"
            gate_reasons = []
            if risk_high:
                gate_reasons.append("risco alto")
            if objective_exceeded:
                gate_reasons.append("estimativa acima do limite do objetivo ou indisponível")
            if daily_exceeded:
                gate_reasons.append("estimativa acima do teto diário ou indisponível")
            self._insert_event(
                connection,
                "plan_estimated",
                "Daimon OS",
                f"Estimativa System Two: {amount_label}. Limite deste objetivo US${objective_budget['limitUsd']:.4f}; gasto diário US${budget['dailySpentUsd']:.4f} de US${budget['dailyLimitUsd']:.4f}. {'Aprovação necessária: ' + ', '.join(gate_reasons) + '.' if gate_reasons else 'Dentro dos limites.'}",
                objective_id,
                objective_text,
            )
            if risk_high or objective_exceeded or daily_exceeded:
                approval_type = "execute_plan" if risk_high and not (objective_exceeded or daily_exceeded) else "spend_above_limit"
                description = (
                    f"Autorizar a próxima etapa de planejamento para este objetivo. Risco da triagem: {triage['risk']}. "
                    f"Custo estimado: {amount_label}. {estimate['basis']} Nenhuma ferramenta será executada nesta etapa."
                )
                approval = self._insert_approval(
                    connection,
                    objective,
                    approval_type,
                    description,
                    estimate,
                    triage["risk"],
                    {"objectiveId": objective_id, "objective": objective_text, "triage": triage, "estimateId": plan_estimate_id},
                )
                current = connection.execute("SELECT * FROM objectives WHERE id=?", (objective_id,)).fetchone()
                return {"status": "approval_required", "approval": approval, "estimate": estimate, "budget": self._budget_snapshot(connection, current)}

            connection.execute("UPDATE objectives SET plan_state='ready' WHERE id=?", (objective_id,))
            current = connection.execute("SELECT * FROM objectives WHERE id=?", (objective_id,)).fetchone()
            return {"status": "ready", "objectiveId": objective_id, "estimateId": plan_estimate_id, "estimate": estimate, "budget": self._budget_snapshot(connection, current)}

    def start_plan(self, objective_id: str, estimate_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            objective = connection.execute("SELECT * FROM objectives WHERE id=?", (objective_id,)).fetchone()
            if objective is None:
                raise StoreNotFound("Objetivo persistido não encontrado.")
            if objective["plan_state"] != "ready" or objective["plan_estimate_id"] != estimate_id:
                raise StoreConflict("Esta estimativa já foi consumida ou não corresponde ao objetivo.")
            budget = self._budget_snapshot(connection, objective)
            amount = objective["estimated_cost_usd"]
            exceeded = amount is None or amount > budget["objective"]["remainingUsd"] or amount > budget["dailyRemainingUsd"]
            if exceeded:
                estimate = {"amountUsd": amount, "basis": objective["estimate_basis"], "model": objective["estimate_model"]}
                amount_label = "não informado" if amount is None else f"US${amount:.6f}"
                description = f"O orçamento mudou desde a estimativa. Autorizar o gasto estimado de {amount_label}? {objective['estimate_basis']}"
                approval = self._insert_approval(
                    connection,
                    objective,
                    "spend_above_limit",
                    description,
                    estimate,
                    self._objective_triage_risk(objective),
                    {"objectiveId": objective_id, "objective": objective["objective"], "triage": decode(objective["triage_json"]), "estimateId": estimate_id},
                )
                current = connection.execute("SELECT * FROM objectives WHERE id=?", (objective_id,)).fetchone()
                return {"status": "approval_required", "approval": approval, "estimate": estimate, "budget": self._budget_snapshot(connection, current)}
            connection.execute("UPDATE objectives SET plan_state='running',updated_at=? WHERE id=? AND plan_state='ready'", (timestamp(), objective_id))
            self._insert_event(connection, "plan_authorized", "Orçamento local", f"Estimativa de US${amount:.6f} autorizada dentro dos limites.", objective_id, objective["objective"])
            return {"status": "started", "objective": objective["objective"], "triage": decode(objective["triage_json"]), "estimate": {"amountUsd": amount, "basis": objective["estimate_basis"], "model": objective["estimate_model"]}}

    @staticmethod
    def _objective_triage_risk(objective: sqlite3.Row) -> str:
        triage = decode(objective["triage_json"])
        return triage.get("risk", "low") if isinstance(triage, dict) else "low"

    def decide_approval(self, approval_id: str, decision: str, decided_by: str, reason: str | None) -> dict[str, Any]:
        self.expire_stale_approvals()
        current_time = timestamp()
        expired = False
        result: dict[str, Any] | None = None
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = self._approval_row(connection, approval_id)
            if row is None:
                raise StoreNotFound("Pedido de aprovação não encontrado.")
            if row["status"] != "pending":
                raise StoreConflict("Este pedido já foi decidido ou expirou.")
            if row["expires_at"] <= current_time:
                connection.execute(
                    "UPDATE approvals SET status='expired',decided_by='Daimon OS',decided_at=?,decision_reason='Prazo de 24 horas encerrado.' WHERE id=? AND status='pending'",
                    (current_time, approval_id),
                )
                if row["objective_id"]:
                    connection.execute(
                        "UPDATE objectives SET plan_state='expired',updated_at=? WHERE id=? AND current_approval_id=? AND plan_state='pending_approval'",
                        (current_time, row["objective_id"], approval_id),
                    )
                self._insert_event(connection, "approval_expired", "Daimon OS", "Pedido expirou sem decisão humana.", row["objective_id"], row["objective"])
                expired = True
            elif decision == "approve" and row["type"] == "execute_plan" and row["objective_id"]:
                action = decode(row["action_payload_json"])
                objective = connection.execute("SELECT * FROM objectives WHERE id=?", (row["objective_id"],)).fetchone()
                budget = self._budget_snapshot(connection, objective) if objective is not None else None
                amount = row["estimated_cost_usd"]
                budget_changed = (
                    objective is None
                    or budget is None
                    or amount is None
                    or amount > budget["objective"]["remainingUsd"]
                    or amount > budget["dailyRemainingUsd"]
                )
                if budget_changed and objective is not None and isinstance(action, dict):
                    reason_text = "Limites alterados enquanto a aprovação de risco aguardava decisão."
                    connection.execute(
                        "UPDATE approvals SET status='expired',decided_by='Daimon OS',decided_at=?,decision_reason=? WHERE id=? AND status='pending'",
                        (current_time, reason_text, approval_id),
                    )
                    self._insert_event(
                        connection,
                        "approval_superseded",
                        "Daimon OS",
                        "A aprovação de risco foi substituída porque os limites mudaram. Foi aberto um pedido explícito de gasto acima do limite.",
                        row["objective_id"],
                        row["objective"],
                    )
                    amount_label = "não informado" if amount is None else f"US${amount:.6f}"
                    follow_up = self._insert_approval(
                        connection,
                        objective,
                        "spend_above_limit",
                        f"O orçamento mudou enquanto este plano aguardava aprovação. Autorizar a geração única do plano, com estimativa {amount_label}? {row['estimate_basis']}",
                        {"amountUsd": amount, "basis": row["estimate_basis"], "model": objective["estimate_model"]},
                        row["risk_level"] or self._objective_triage_risk(objective),
                        action,
                    )
                    result = {"approval": follow_up, "action": None}
                else:
                    new_status = "approved"
                    connection.execute(
                        "UPDATE approvals SET status=?,decided_by=?,decided_at=?,decision_reason=?,released_at=? WHERE id=? AND status='pending'",
                        (new_status, decided_by, current_time, reason, current_time, approval_id),
                    )
                    connection.execute(
                        "UPDATE objectives SET plan_state='running',updated_at=? WHERE id=? AND current_approval_id=? AND plan_state='pending_approval'",
                        (current_time, row["objective_id"], approval_id),
                    )
                    summary = f"{decided_by} aprovou o pedido."
                    if reason:
                        summary += f" Motivo: {reason}"
                    self._insert_event(connection, "approval_approved", decided_by, summary, row["objective_id"], row["objective"])
                    updated = self._approval_row(connection, approval_id)
                    result = {"approval": self._approval_record(updated), "action": action}
            else:
                new_status = "approved" if decision == "approve" else "rejected"
                action = decode(row["action_payload_json"])
                tool_audit = action.get("toolAudit") if isinstance(action, dict) else None
                is_tool_approval = row["type"] == "external_action" and isinstance(tool_audit, dict) and action.get("kind") == "tool_execution"
                event_type = (
                    ("tool_approval_approved" if decision == "approve" else "tool_approval_rejected")
                    if is_tool_approval
                    else ("approval_approved" if decision == "approve" else "approval_rejected")
                )
                connection.execute(
                    "UPDATE approvals SET status=?,decided_by=?,decided_at=?,decision_reason=?,released_at=? WHERE id=? AND status='pending'",
                    (new_status, decided_by, current_time, reason, current_time if decision == "approve" else None, approval_id),
                )
                if row["objective_id"]:
                    next_plan_state = "running" if decision == "approve" else "rejected"
                    connection.execute(
                        "UPDATE objectives SET plan_state=?,updated_at=? WHERE id=? AND current_approval_id=? AND plan_state='pending_approval'",
                        (next_plan_state, current_time, row["objective_id"], approval_id),
                    )
                if is_tool_approval and isinstance(tool_audit, dict):
                    outcome = "autorização de uso único concedida" if decision == "approve" else "execução recusada sem uso da ferramenta"
                    summary = self._tool_audit_summary(tool_audit, outcome)
                else:
                    summary = f"{decided_by} {'aprovou' if decision == 'approve' else 'recusou'} o pedido."
                    if reason:
                        summary += f" Motivo: {reason}"
                self._insert_event(connection, event_type, decided_by, summary, row["objective_id"], row["objective"])
                updated = self._approval_row(connection, approval_id)
                result = {"approval": self._approval_record(updated), "action": action if decision == "approve" else None}
        if expired:
            raise StoreConflict("Este pedido expirou sem decisão.")
        if result is None:
            raise StoreConflict("Não foi possível registrar a decisão.")
        return result

    def create_objective(self, objective: str, include_objective_text: bool = True) -> str:
        objective_id = uuid4().hex
        now = timestamp()
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO objectives(id,objective,status,created_at,updated_at) VALUES(?,?,'received',?,?)",
                (objective_id, objective, now, now),
            )
            self._insert_event(
                connection,
                "objective_received",
                "Shell local",
                "Objetivo recebido e salvo localmente.",
                objective_id,
                objective if include_objective_text else None,
            )
        return objective_id

    def save_triage(self, objective_id: str, triage: dict[str, Any], include_objective_text: bool = True) -> None:
        with self._connection() as connection:
            row = connection.execute("SELECT objective FROM objectives WHERE id = ?", (objective_id,)).fetchone()
            if row is None:
                raise StoreNotFound("Objetivo persistido não encontrado.")
            connection.execute(
                "UPDATE objectives SET status='triaged', triage_json=?, updated_at=? WHERE id=?",
                (encode(triage), timestamp(), objective_id),
            )
            confidence = triage.get("confidence")
            confidence_text = "" if confidence is None else f" · confiança {round(float(confidence) * 100)}%"
            model = triage.get("model") or "sem modelo informado"
            summary = f"{triage.get('category', 'general')} · dificuldade {triage.get('difficulty', 'low')} · risco {triage.get('risk', 'low')}{confidence_text}."
            self._insert_event(
                connection,
                "triage_completed",
                f"System One · {triage.get('provider', 'unknown')} · {model}",
                summary,
                objective_id,
                row["objective"] if include_objective_text else None,
            )

    def save_plan(self, objective_id: str, plan: dict[str, Any], triage: dict[str, Any]) -> None:
        actual_cost_usd = plan.get("costUsd")
        provider_cost = plan.get("providerCost")
        cost_unit = plan.get("costUnit")
        recorded_at = timestamp() if actual_cost_usd is not None or provider_cost is not None else None
        with self._connection() as connection:
            row = connection.execute("SELECT objective FROM objectives WHERE id = ?", (objective_id,)).fetchone()
            if row is None:
                raise StoreNotFound("Objetivo persistido não encontrado.")
            connection.execute(
                "UPDATE objectives SET status='planned',plan_state='completed',triage_json=?,plan_json=?,actual_cost_usd=?,provider_cost=?,cost_unit=?,cost_recorded_at=?,updated_at=? WHERE id=?",
                (encode(triage), encode(plan), actual_cost_usd, provider_cost, cost_unit, recorded_at, timestamp(), objective_id),
            )
            model = plan.get("model") or "sem modelo informado"
            cost = f" · custo real US${actual_cost_usd:.6f}" if actual_cost_usd is not None else " · custo real em USD não informado"
            if provider_cost is not None:
                cost += f" · custo informado pelo provedor {provider_cost} {cost_unit or 'unidades'}"
            self._insert_event(
                connection,
                "plan_generated",
                f"System Two · {plan.get('provider', 'unknown')} · {model}",
                f"Plano persistido com {len(plan.get('tasks', []))} tarefas{cost}.",
                objective_id,
                row["objective"],
            )

    def record_provider_error(self, objective_id: str, provider: str, error: str, include_objective_text: bool = True) -> None:
        with self._connection() as connection:
            row = connection.execute("SELECT objective FROM objectives WHERE id = ?", (objective_id,)).fetchone()
            if row is None:
                return
            connection.execute(
                "UPDATE objectives SET status='error',plan_state=CASE WHEN plan_state='running' THEN 'failed' ELSE plan_state END,updated_at=? WHERE id=?",
                (timestamp(), objective_id),
            )
            self._insert_event(
                connection,
                "provider_error",
                provider,
                error,
                objective_id,
                row["objective"] if include_objective_text else None,
            )

    def get_objective(self, objective_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM objectives WHERE id=?", (objective_id,)).fetchone()
        return self._objective_record(row) if row else None

    def list_objectives(self, limit: int, offset: int) -> dict[str, Any]:
        with self._connection() as connection:
            total = connection.execute("SELECT COUNT(*) FROM objectives").fetchone()[0]
            rows = connection.execute(
                "SELECT * FROM objectives ORDER BY updated_at DESC, rowid DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return {"items": [self._objective_record(row) for row in rows], "total": total, "limit": limit, "offset": offset}

    def _objective_record(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "objective": row["objective"],
            "status": row["status"],
            "planState": row["plan_state"],
            "triage": decode(row["triage_json"]),
            "plan": decode(row["plan_json"]),
            "budgetLimitUsd": row["budget_limit_usd"],
            "estimatedCostUsd": row["estimated_cost_usd"],
            "estimateBasis": row["estimate_basis"],
            "estimateModel": row["estimate_model"],
            "actualCostUsd": row["actual_cost_usd"],
            "providerCost": row["provider_cost"],
            "costUnit": row["cost_unit"],
            "costRecordedAt": row["cost_recorded_at"],
            "currentApprovalId": row["current_approval_id"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def create_inbox_item(self, item: dict[str, Any], source_hash: str | None = None) -> tuple[dict[str, Any], bool]:
        item_id = uuid4().hex
        now = timestamp()
        with self._connection() as connection:
            if source_hash is not None:
                existing = connection.execute("SELECT * FROM inbox_items WHERE source_hash=?", (source_hash,)).fetchone()
                if existing is not None:
                    return self._inbox_record(existing, include_body=True), False
            connection.execute(
                """INSERT INTO inbox_items(
                    id,source,channel,sender,subject,body,reference,source_hash,received_at,state,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,'new',?,?)""",
                (
                    item_id,
                    item["source"],
                    item["channel"],
                    item.get("sender", ""),
                    item.get("subject", ""),
                    item["body"],
                    item.get("reference"),
                    source_hash,
                    item.get("receivedAt") or now,
                    now,
                    now,
                ),
            )
            row = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
            self._insert_event(
                connection,
                "inbox_item_received",
                "Giovani" if item["source"] == "manual" else "Pasta de entrada local",
                f"Item recebido pela fonte {item['source']} · {len(item['body'].encode('utf-8'))} bytes; conteúdo omitido do evento.",
            )
        return self._inbox_record(row, include_body=True), True

    def record_inbox_triage(self, item_id: str, triage: dict[str, Any]) -> dict[str, Any]:
        confidence = triage.get("confidence")
        state = "triaged" if confidence is not None and confidence >= INBOX_REVIEW_CONFIDENCE else "awaiting_decision"
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
            if row is None:
                raise StoreNotFound("Item da caixa de entrada não encontrado.")
            connection.execute(
                """UPDATE inbox_items SET state=?,classification=?,item_type=?,confidence=?,probabilities_json=?,
                    evidence=?,next_step=?,simulated=?,error_message=NULL,updated_at=? WHERE id=?""",
                (
                    state,
                    triage["classification"],
                    triage["itemType"],
                    confidence,
                    encode(triage.get("probabilities", {})),
                    triage["evidence"],
                    triage["nextStep"],
                    1 if triage.get("simulated") else 0,
                    timestamp(),
                    item_id,
                ),
            )
            event_type = "inbox_item_triaged" if state == "triaged" else "inbox_review_required"
            confidence_label = "sem confiança calibrada" if confidence is None else f"confiança {round(float(confidence) * 100)}%"
            self._insert_event(
                connection,
                event_type,
                f"System One · {triage.get('provider', 'simulated')} · {triage.get('model') or 'fallback local'}",
                f"Classificação {triage['classification']} · {confidence_label} · evidência e próximo passo salvos no item; conteúdo omitido.",
            )
            updated = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
        return self._inbox_record(updated, include_body=True)

    def record_inbox_error(self, item_id: str | None, actor: str, safe_message: str) -> None:
        with self._connection() as connection:
            if item_id is not None:
                connection.execute(
                    "UPDATE inbox_items SET state='awaiting_decision',error_message=?,evidence=?,next_step=?,updated_at=? WHERE id=?",
                    (safe_message[:300], "A triagem automática falhou. Nenhuma ação foi tomada.", "Revise o item manualmente; ele não será arquivado automaticamente.", timestamp(), item_id),
                )
            self._insert_event(connection, "inbox_error", actor, f"Falha na operação local · {safe_message[:300]} · conteúdo omitido.")

    def list_inbox_items(
        self,
        limit: int,
        offset: int,
        state: str | None = None,
        classification: str | None = None,
    ) -> dict[str, Any]:
        clauses: list[str] = []
        parameters: list[Any] = []
        if state == "active":
            clauses.append("state!='archived'")
        elif state == "new":
            clauses.append("is_new=1 AND state!='archived'")
        elif state is not None:
            clauses.append("state=?")
            parameters.append(state)
        if classification is not None:
            clauses.append("classification=?")
            parameters.append(classification)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self._connection() as connection:
            total = connection.execute(f"SELECT COUNT(*) FROM inbox_items{where}", parameters).fetchone()[0]
            rows = connection.execute(
                f"""SELECT * FROM inbox_items{where}
                    ORDER BY CASE classification WHEN 'urgent' THEN 0 WHEN 'important' THEN 1 WHEN 'noise' THEN 2 ELSE 3 END,
                        received_at DESC,rowid DESC LIMIT ? OFFSET ?""",
                (*parameters, limit, offset),
            ).fetchall()
            new_count = connection.execute("SELECT COUNT(*) FROM inbox_items WHERE is_new=1 AND state!='archived'").fetchone()[0]
        return {
            "items": [self._inbox_record(row, include_body=False) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
            "newCount": new_count,
        }

    def get_inbox_item(self, item_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
        return self._inbox_record(row, include_body=True) if row else None

    def mark_inbox_seen(self, item_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            connection.execute("UPDATE inbox_items SET is_new=0,updated_at=? WHERE id=?", (timestamp(), item_id))
            row = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
        return self._inbox_record(row, include_body=True) if row else None

    def archive_inbox_item(self, item_id: str, actor: str) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
            if row is None:
                raise StoreNotFound("Item da caixa de entrada não encontrado.")
            if row["state"] == "archived":
                raise StoreConflict("O item já está arquivado ou foi transformado em objetivo.")
            connection.execute("UPDATE inbox_items SET state='archived',is_new=0,updated_at=? WHERE id=?", (timestamp(), item_id))
            self._insert_event(connection, "inbox_item_archived", actor, f"Item {item_id[:8]} arquivado manualmente; conteúdo omitido.")
            updated = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
        return self._inbox_record(updated, include_body=True)

    def mark_inbox_important(self, item_id: str, actor: str) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
            if row is None:
                raise StoreNotFound("Item da caixa de entrada não encontrado.")
            if row["state"] == "archived":
                raise StoreConflict("Um item arquivado não pode ser alterado.")
            connection.execute(
                "UPDATE inbox_items SET state='triaged',classification='important',is_new=0,evidence=?,next_step=?,error_message=NULL,updated_at=? WHERE id=?",
                (f"Classificação confirmada por {actor}.", "Revisar o item e transformá-lo em objetivo se houver trabalho a fazer.", timestamp(), item_id),
            )
            self._insert_event(connection, "inbox_item_marked_important", actor, f"Item {item_id[:8]} marcado como importante por decisão humana; conteúdo omitido.")
            updated = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
        return self._inbox_record(updated, include_body=True)

    def promote_inbox_item(self, item_id: str, objective_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
            if row is None:
                raise StoreNotFound("Item da caixa de entrada não encontrado.")
            if row["state"] == "archived" or row["objective_id"] is not None:
                raise StoreConflict("O item já foi arquivado ou transformado em objetivo.")
            connection.execute(
                "UPDATE inbox_items SET state='archived',is_new=0,objective_id=?,updated_at=? WHERE id=?",
                (objective_id, timestamp(), item_id),
            )
            self._insert_event(connection, "inbox_item_promoted", "Giovani", f"Item {item_id[:8]} transformado no objetivo {objective_id[:8]}; conteúdo omitido.")
            updated = connection.execute("SELECT * FROM inbox_items WHERE id=?", (item_id,)).fetchone()
        return self._inbox_record(updated, include_body=True)

    @staticmethod
    def _inbox_record(row: sqlite3.Row, include_body: bool) -> dict[str, Any]:
        result = {
            "id": row["id"],
            "source": row["source"],
            "channel": row["channel"],
            "sender": row["sender"],
            "subject": row["subject"],
            "reference": row["reference"],
            "receivedAt": row["received_at"],
            "state": row["state"],
            "classification": row["classification"],
            "itemType": row["item_type"],
            "confidence": row["confidence"],
            "probabilities": decode(row["probabilities_json"]),
            "evidence": row["evidence"],
            "nextStep": row["next_step"],
            "simulated": bool(row["simulated"]),
            "isNew": bool(row["is_new"]),
            "errorMessage": row["error_message"],
            "objectiveId": row["objective_id"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }
        if include_body:
            result["body"] = row["body"]
        return result

    def list_events(self, limit: int, offset: int) -> dict[str, Any]:
        with self._connection() as connection:
            total = connection.execute("SELECT COUNT(*) FROM timeline_events").fetchone()[0]
            rows = connection.execute(
                "SELECT * FROM timeline_events ORDER BY occurred_at DESC, rowid DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        items = []
        for row in rows:
            label = EVENT_LABELS.get(row["event_type"], row["event_type"])
            items.append({
                "id": row["id"],
                "occurredAt": row["occurred_at"],
                "eventType": row["event_type"],
                "actor": row["actor"],
                "summary": row["summary"],
                "objectiveId": row["objective_id"],
                "objective": row["objective_text"],
                "action": label,
                "result": row["summary"],
            })
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    def list_memories(self, limit: int, offset: int, memory_type: str | None = None) -> dict[str, Any]:
        where = " WHERE type = ?" if memory_type else ""
        parameters: tuple[Any, ...] = (memory_type, limit, offset) if memory_type else (limit, offset)
        count_parameters: tuple[Any, ...] = (memory_type,) if memory_type else ()
        with self._connection() as connection:
            total = connection.execute(f"SELECT COUNT(*) FROM memories{where}", count_parameters).fetchone()[0]
            rows = connection.execute(
                f"SELECT * FROM memories{where} ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
                parameters,
            ).fetchall()
        return {"items": [self._memory_record(row) for row in rows], "total": total, "limit": limit, "offset": offset}

    def create_memory(self, memory: dict[str, str]) -> dict[str, Any]:
        memory_id = uuid4().hex
        now = timestamp()
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO memories(id,type,title,content,evidence,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (memory_id, memory["type"], memory["title"], memory["content"], memory["evidence"], now, now),
            )
            self._insert_event(connection, "memory_created", "Memória local", f"Registro criado: {memory['title']}.")
        return self.get_memory(memory_id)  # type: ignore[return-value]

    def update_memory(self, memory_id: str, memory: dict[str, str]) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT created_at FROM memories WHERE id=?", (memory_id,)).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE memories SET type=?,title=?,content=?,evidence=?,updated_at=? WHERE id=?",
                (memory["type"], memory["title"], memory["content"], memory["evidence"], timestamp(), memory_id),
            )
            self._insert_event(connection, "memory_updated", "Memória local", f"Registro atualizado: {memory['title']}.")
        return self.get_memory(memory_id)

    def delete_memory(self, memory_id: str) -> bool:
        with self._connection() as connection:
            row = connection.execute("SELECT title FROM memories WHERE id=?", (memory_id,)).fetchone()
            if row is None:
                return False
            connection.execute("DELETE FROM memories WHERE id=?", (memory_id,))
            self._insert_event(connection, "memory_deleted", "Memória local", f"Registro apagado: {row['title']}.")
        return True

    def get_memory(self, memory_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        return self._memory_record(row) if row else None

    @staticmethod
    def _memory_record(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "type": row["type"],
            "title": row["title"],
            "content": row["content"],
            "evidence": row["evidence"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

