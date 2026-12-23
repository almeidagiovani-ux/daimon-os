import json
import os
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .config import Settings
from .contracts import ContractError, object_value, text_value, validate_triage
from .providers import ProviderError, ProviderGateway


PROJECT_ROOT = Path(__file__).resolve().parents[3]
MAX_REQUEST_BYTES = 64_000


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
    env_path = project_root / ".env"
    load_local_env(env_path)
    configured = Settings.from_env()
    if not env_path.is_file():
        # The real-provider test gate requires a project-local .env file.
        return replace(configured, system_one_api_key="", system_two_api_key="")
    return configured


class Orchestrator:
    def __init__(self, settings: Settings, gateway: ProviderGateway | None = None) -> None:
        self.settings = settings
        self.gateway = gateway or ProviderGateway(settings)

    def handle(self, method: str, path: str, body: Any = None) -> tuple[int, dict[str, Any]]:
        try:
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
            if method == "POST" and path == "/triage":
                data = object_value(body, "request")
                objective = text_value(data.get("objective"), "objective", 600)
                return 200, self.gateway.triage(objective)
            if method == "POST" and path == "/plan":
                data = object_value(body, "request")
                objective = text_value(data.get("objective"), "objective", 600)
                triage = validate_triage(data.get("triage"))
                return 200, self.gateway.plan(objective, triage)
            return 404, {"detail": "Rota não encontrada."}
        except ContractError as exc:
            return 422, {"detail": str(exc)}
        except ProviderError as exc:
            return 502, {"detail": str(exc)}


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
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "300")
            self.end_headers()

        def do_GET(self) -> None:
            status, payload = orchestrator.handle("GET", self.path)
            self._send(status, payload)

        def do_POST(self) -> None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, {"detail": "Comprimento de conteúdo inválido."})
                return
            if length <= 0 or length > MAX_REQUEST_BYTES:
                self._send(413 if length > MAX_REQUEST_BYTES else 400, {"detail": "Tamanho de solicitação inválido."})
                return
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send(400, {"detail": "Corpo deve ser JSON UTF-8 válido."})
                return
            status, payload = orchestrator.handle("POST", self.path, body)
            self._send(status, payload)

        def log_message(self, _format: str, *args: Any) -> None:
            # A request path can include user content. Keep logs free of it.
            return

    return RequestHandler


def serve() -> None:
    settings = server_settings()
    app = Orchestrator(settings)
    server = ThreadingHTTPServer(("127.0.0.1", settings.orchestrator_port), handler_for(app))
    print(f"Daimon orchestrator listening at http://127.0.0.1:{settings.orchestrator_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()

