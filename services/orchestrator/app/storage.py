from contextlib import contextmanager
from datetime import datetime, timezone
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
}


class StoreError(Exception):
    pass


class StoreNotFound(StoreError):
    pass


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def decode(value: str | None) -> Any:
    return json.loads(value) if value is not None else None


class LocalStore:
    """Versioned local SQLite storage. Timeline rows are append-only."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = Path(database_path)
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

    def _insert_event(
        self,
        connection: sqlite3.Connection,
        event_type: str,
        actor: str,
        summary: str,
        objective_id: str | None = None,
        objective_text: str | None = None,
    ) -> None:
        connection.execute(
            "INSERT INTO timeline_events(id,event_type,actor,summary,objective_id,objective_text,occurred_at) VALUES(?,?,?,?,?,?,?)",
            (uuid4().hex, event_type, actor[:120], summary[:1000], objective_id, objective_text, timestamp()),
        )

    def create_objective(self, objective: str) -> str:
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
                objective,
            )
        return objective_id

    def save_triage(self, objective_id: str, triage: dict[str, Any]) -> None:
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
                row["objective"],
            )

    def save_plan(self, objective_id: str, plan: dict[str, Any], triage: dict[str, Any]) -> None:
        with self._connection() as connection:
            row = connection.execute("SELECT objective FROM objectives WHERE id = ?", (objective_id,)).fetchone()
            if row is None:
                raise StoreNotFound("Objetivo persistido não encontrado.")
            connection.execute(
                "UPDATE objectives SET status='planned', triage_json=?, plan_json=?, updated_at=? WHERE id=?",
                (encode(triage), encode(plan), timestamp(), objective_id),
            )
            model = plan.get("model") or "sem modelo informado"
            provider_cost = plan.get("providerCost")
            cost_unit = plan.get("costUnit") or "unidades do provedor"
            if provider_cost is None and plan.get("costUsd") is not None:
                provider_cost = plan.get("costUsd")
                cost_unit = "USD informado"
            cost = ""
            if provider_cost is not None:
                cost = f" · custo {provider_cost} {cost_unit}"
            self._insert_event(
                connection,
                "plan_generated",
                f"System Two · {plan.get('provider', 'unknown')} · {model}",
                f"Plano persistido com {len(plan.get('tasks', []))} tarefas{cost}.",
                objective_id,
                row["objective"],
            )

    def record_provider_error(self, objective_id: str, provider: str, error: str) -> None:
        with self._connection() as connection:
            row = connection.execute("SELECT objective FROM objectives WHERE id = ?", (objective_id,)).fetchone()
            if row is None:
                return
            connection.execute(
                "UPDATE objectives SET status='error', updated_at=? WHERE id=?",
                (timestamp(), objective_id),
            )
            self._insert_event(
                connection,
                "provider_error",
                provider,
                error,
                objective_id,
                row["objective"],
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
            "triage": decode(row["triage_json"]),
            "plan": decode(row["plan_json"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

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

