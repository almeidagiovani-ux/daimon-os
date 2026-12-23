from dataclasses import dataclass
import math
import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_SHELL_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")
TOOL_PERMISSION_NAMES = frozenset({"read_files", "write_files", "network", "process"})


def _optional_nonnegative_float(name: str) -> float | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} deve ser um número não negativo.") from exc
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} deve ser um número não negativo.")
    return value


def _nonnegative_float(name: str, default: float) -> float:
    value = _optional_nonnegative_float(name)
    return default if value is None else value


def _bounded_integer(name: str, default: int, maximum: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} deve ser um inteiro entre 0 e {maximum}.") from exc
    if not 0 <= value <= maximum:
        raise ValueError(f"{name} deve ser um inteiro entre 0 e {maximum}.")
    return value


@dataclass(frozen=True)
class Settings:
    system_one_provider: str = "typesafe"
    system_one_api_key: str = ""
    system_one_model: str = "jev-latest"
    system_two_provider: str = "openrouter"
    system_two_api_key: str = ""
    system_two_model: str = ""
    orchestrator_port: int = 8000
    shell_origins: tuple[str, ...] = DEFAULT_SHELL_ORIGINS
    data_dir: Path = DEFAULT_DATA_DIR
    default_objective_budget_usd: float = 0.50
    daily_budget_usd: float = 2.00
    system_two_input_usd_per_1k_tokens: float | None = None
    system_two_output_usd_per_1k_tokens: float | None = None
    workspace_dir: Path | None = None
    inbox_dir: Path | None = None
    tool_permissions: tuple[str, ...] = ("read_files",)
    max_executable_tasks_per_plan: int = 4
    max_tool_calls_per_objective: int = 8

    @classmethod
    def from_env(cls, project_root: Path = PROJECT_ROOT) -> "Settings":
        raw_port = os.getenv("ORCHESTRATOR_PORT", "8000")
        try:
            port = int(raw_port)
        except ValueError as exc:
            raise ValueError("ORCHESTRATOR_PORT deve ser um número inteiro.") from exc
        if not 1 <= port <= 65535:
            raise ValueError("ORCHESTRATOR_PORT deve estar entre 1 e 65535.")

        configured_origins = os.getenv("ORCHESTRATOR_SHELL_ORIGINS", "")
        origins = tuple(
            origin.strip()
            for origin in configured_origins.split(",")
            if origin.strip()
        ) or DEFAULT_SHELL_ORIGINS
        configured_data_dir = os.getenv("DAIMON_DATA_DIR", "data").strip() or "data"
        data_dir = Path(configured_data_dir)
        if not data_dir.is_absolute():
            data_dir = project_root / data_dir
        data_dir = data_dir.resolve()
        resolved_root = project_root.resolve()
        allow_external_data_dir = os.getenv("DAIMON_ALLOW_EXTERNAL_DATA_DIR", "").strip() == "1"
        if not allow_external_data_dir and data_dir != resolved_root and resolved_root not in data_dir.parents:
            raise ValueError("DAIMON_DATA_DIR precisa ficar dentro de E:\\daimon-os.")
        configured_workspace_dir = os.getenv("DAIMON_WORKSPACE_DIR", "").strip()
        workspace_dir = Path(configured_workspace_dir).expanduser() if configured_workspace_dir else None
        if workspace_dir is not None:
            if not workspace_dir.is_absolute():
                workspace_dir = data_dir / workspace_dir
            workspace_dir = workspace_dir.resolve()
        configured_inbox_dir = os.getenv("DAIMON_INBOX_DIR", "").strip()
        inbox_dir = Path(configured_inbox_dir).expanduser() if configured_inbox_dir else None
        if inbox_dir is not None:
            if not inbox_dir.is_absolute():
                inbox_dir = data_dir / inbox_dir
            inbox_dir = inbox_dir.resolve()
        permission_values = tuple(dict.fromkeys(
            value.strip() for value in os.getenv("DAIMON_TOOL_PERMISSIONS", "read_files").split(",") if value.strip()
        ))
        if any(value not in TOOL_PERMISSION_NAMES for value in permission_values):
            raise ValueError("DAIMON_TOOL_PERMISSIONS contém uma permissão desconhecida.")
        return cls(
            system_one_provider=os.getenv("SYSTEM_ONE_PROVIDER", "typesafe").strip().lower(),
            system_one_api_key=os.getenv("SYSTEM_ONE_API_KEY", "").strip(),
            system_one_model=os.getenv("SYSTEM_ONE_MODEL", "jev-latest").strip(),
            system_two_provider=os.getenv("SYSTEM_TWO_PROVIDER", "openrouter").strip().lower(),
            system_two_api_key=os.getenv("SYSTEM_TWO_API_KEY", "").strip(),
            system_two_model=os.getenv("SYSTEM_TWO_MODEL", "").strip(),
            orchestrator_port=port,
            shell_origins=origins,
            data_dir=data_dir,
            default_objective_budget_usd=_nonnegative_float("DAIMON_DEFAULT_OBJECTIVE_BUDGET_USD", 0.50),
            daily_budget_usd=_nonnegative_float("DAIMON_DAILY_BUDGET_USD", 2.00),
            system_two_input_usd_per_1k_tokens=_optional_nonnegative_float("SYSTEM_TWO_INPUT_USD_PER_1K_TOKENS"),
            system_two_output_usd_per_1k_tokens=_optional_nonnegative_float("SYSTEM_TWO_OUTPUT_USD_PER_1K_TOKENS"),
            workspace_dir=workspace_dir,
            inbox_dir=inbox_dir,
            tool_permissions=permission_values,
            max_executable_tasks_per_plan=_bounded_integer("DAIMON_MAX_EXECUTABLE_TASKS_PER_PLAN", 4, 100),
            max_tool_calls_per_objective=_bounded_integer("DAIMON_MAX_TOOL_CALLS_PER_OBJECTIVE", 8, 1000),
        )

    @property
    def database_path(self) -> Path:
        return self.data_dir / "daimon.sqlite3"

    @property
    def system_one_configured(self) -> bool:
        return (
            self.system_one_provider == "typesafe"
            and bool(self.system_one_api_key)
            and bool(self.system_one_model)
        )

    @property
    def system_two_configured(self) -> bool:
        return (
            self.system_two_provider == "openrouter"
            and bool(self.system_two_api_key)
            and bool(self.system_two_model)
        )

    @property
    def mode(self) -> str:
        configured = (self.system_one_configured, self.system_two_configured)
        if all(configured):
            return "real"
        if any(configured):
            return "partial"
        return "simulated"

