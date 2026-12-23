from __future__ import annotations

from email.message import Message
from html.parser import HTMLParser
import http.client
import ipaddress
import json
import socket
import ssl
import sys
from pathlib import Path, PureWindowsPath
import re
from itertools import islice
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit, urlunsplit

from .contracts import ContractError, text_value, validate_tool_execution
from .skill_manifest import ManifestError, SkillCommand, SkillManifest, SkillRegistry, validate_parameters
from .storage import LocalStore


class ToolExecutionError(ValueError):
    pass


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.in_title = False
        self.skip_depth = 0

    def handle_starttag(self, tag: str, _attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg", "template"}:
            self.skip_depth += 1
        elif tag == "title":
            self.in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg", "template"} and self.skip_depth:
            self.skip_depth -= 1
        elif tag == "title":
            self.in_title = False
        elif tag in {"p", "div", "li", "h1", "h2", "h3", "br", "section", "article"}:
            self.text_parts.append(" ")

    def handle_data(self, data: str) -> None:
        clean = " ".join(data.split())
        if not clean or self.skip_depth:
            return
        if self.in_title:
            self.title_parts.append(clean)
        else:
            self.text_parts.append(clean)


def _safe_url_label(url: str) -> str:
    try:
        parts = urlsplit(url)
        host = parts.hostname or "URL inválida"
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = f":{parts.port}" if parts.port else ""
        return f"{parts.scheme.lower()}://{host}{port}"[:250]
    except ValueError:
        return "URL inválida"


def _parameter_summary(parameters: dict[str, Any]) -> str:
    summaries: list[str] = []
    for name, value in parameters.items():
        normalized_name = name.lower()
        if any(marker in normalized_name for marker in ("password", "secret", "token", "cookie", "credential", "api_key", "apikey")):
            summary = f"{name}=redigido"
        elif normalized_name in {"content", "text", "body"} and isinstance(value, str):
            summary = f"{name}={len(value.encode('utf-8'))} bytes de texto"
        elif normalized_name == "url" and isinstance(value, str):
            summary = f"url={_safe_url_label(value)}"
        elif normalized_name.lower().endswith("path") and isinstance(value, str):
            summary = f"{name}={'pasta de trabalho' if not value else 'caminho relativo informado'}"
        elif isinstance(value, str):
            summary = f"{name}={len(value)} caracteres"
        elif isinstance(value, (bool, int, float)):
            summary = f"{name}={value}"
        else:
            summary = f"{name}=valor omitido"
        summaries.append(summary)
    return ", ".join(summaries) if summaries else "sem parâmetros"


def _is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction and is_junction())


def _validate_url_shape(url: str) -> tuple[str, str, int, str]:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ToolExecutionError("A URL pública é inválida.") from exc
    scheme = parts.scheme.lower()
    host = parts.hostname
    if scheme not in {"http", "https"} or not host or parts.username is not None or parts.password is not None:
        raise ToolExecutionError("A navegação aceita somente URL pública HTTP ou HTTPS sem credenciais.")
    host = host.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal")):
        raise ToolExecutionError("A URL precisa apontar para um host público.")
    try:
        literal_address = ipaddress.ip_address(host)
    except ValueError:
        literal_address = None
    if literal_address is not None and not literal_address.is_global:
        raise ToolExecutionError("A URL precisa apontar para um endereço IP público.")
    default_port = 443 if scheme == "https" else 80
    if port is not None and not 1 <= port <= 65535:
        raise ToolExecutionError("A URL pública contém uma porta inválida.")
    target = urlunsplit(("", "", parts.path or "/", parts.query, ""))
    return scheme, host, port or default_port, target


def _resolve_public_address(host: str, port: int) -> str:
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ToolExecutionError("Não foi possível resolver o host público informado.") from exc
    public_addresses: list[str] = []
    for entry in addresses:
        address = entry[4][0]
        try:
            parsed_address = ipaddress.ip_address(address)
        except ValueError:
            continue
        if not parsed_address.is_global:
            raise ToolExecutionError("A URL precisa apontar somente para endereços IP públicos.")
        if address not in public_addresses:
            public_addresses.append(address)
    if not public_addresses:
        raise ToolExecutionError("O host da URL não resolveu para um endereço público.")
    return public_addresses[0]


def _request_public_page(url: str, max_bytes: int, max_redirects: int, timeout_seconds: int) -> dict[str, Any]:
    current_url = url
    for redirect_number in range(max_redirects + 1):
        scheme, host, port, target = _validate_url_shape(current_url)
        address = _resolve_public_address(host, port)
        if scheme == "https":
            connection: http.client.HTTPConnection = http.client.HTTPSConnection(
                host,
                port,
                timeout=timeout_seconds,
                context=ssl.create_default_context(),
            )
        else:
            connection = http.client.HTTPConnection(host, port, timeout=timeout_seconds)

        def connect_to_public_address() -> None:
            sock = socket.create_connection((address, port), timeout=timeout_seconds)
            if isinstance(connection, http.client.HTTPSConnection):
                sock = connection._context.wrap_socket(sock, server_hostname=host)  # type: ignore[attr-defined]
            connection.sock = sock

        connection.connect = connect_to_public_address  # type: ignore[method-assign]
        try:
            host_header = f"[{host}]" if ":" in host and not host.startswith("[") else host
            if port != (443 if scheme == "https" else 80):
                host_header = f"{host_header}:{port}"
            connection.request(
                "GET",
                target,
                headers={
                    "Host": host_header,
                    "User-Agent": "DaimonOS-PublicReader/1.0",
                    "Accept": "text/html,text/plain;q=0.9",
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                response.read(1024)
                connection.close()
                if not location or redirect_number >= max_redirects:
                    raise ToolExecutionError("A página excedeu o limite de redirecionamentos.")
                current_url = urljoin(current_url, location)
                continue
            if response.status < 200 or response.status >= 300:
                raise ToolExecutionError("A página pública respondeu com erro HTTP.")
            content_type = response.getheader("Content-Type", "")
            message = Message()
            message["content-type"] = content_type
            media_type = message.get_content_type().lower()
            if media_type not in {"text/html", "text/plain"}:
                raise ToolExecutionError("A navegação devolve somente texto HTML ou texto simples.")
            payload = response.read(max_bytes + 1)
            if len(payload) > max_bytes:
                raise ToolExecutionError("A página excede o limite de leitura declarado.")
            encoding = message.get_content_charset() or "utf-8"
            try:
                body = payload.decode(encoding, errors="replace")
            except LookupError:
                body = payload.decode("utf-8", errors="replace")
            if media_type == "text/html":
                parser = _VisibleText()
                parser.feed(body)
                title = " ".join(parser.title_parts).strip()[:300]
                text = " ".join(" ".join(parser.text_parts).split())[:8000]
            else:
                title = ""
                text = " ".join(body.split())[:8000]
            return {"url": _safe_url_label(current_url), "title": title, "text": text, "bytesRead": len(payload)}
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            raise ToolExecutionError("A busca da página pública falhou. Verifique o host e a conexão.") from exc
        finally:
            connection.close()
    raise ToolExecutionError("A página excedeu o limite de redirecionamentos.")


def default_manifest_directory() -> Path:
    if getattr(sys, "frozen", False):
        extraction_directory = getattr(sys, "_MEIPASS", None)
        if extraction_directory:
            return Path(extraction_directory) / "skills"
    return Path(__file__).resolve().parents[3] / "skills"


class ToolBroker:
    def __init__(
        self,
        store: LocalStore,
        workspace_directory: Path,
        allowed_permissions: tuple[str, ...] = ("read_files",),
        manifest_directory: Path | None = None,
        page_fetcher: Callable[[str, int, int, int], dict[str, Any]] | None = None,
    ) -> None:
        self.store = store
        self.workspace_directory = Path(workspace_directory).expanduser().resolve()
        self.workspace_directory.mkdir(parents=True, exist_ok=True)
        self.allowed_permissions = frozenset(allowed_permissions)
        self.registry = SkillRegistry(manifest_directory or default_manifest_directory())
        self.page_fetcher = page_fetcher or _request_public_page

    def list_skills(self) -> dict[str, Any]:
        self.registry.reload()
        record = self.registry.public_record()
        record["allowedPermissions"] = sorted(self.allowed_permissions)
        record["workspace"] = "Pasta de trabalho local configurada"
        return record

    def validate_plan_call(self, raw_request: dict[str, Any]) -> dict[str, Any]:
        """Validate a planned call without creating an approval or running a tool."""
        self.registry.reload()
        request = validate_tool_execution(raw_request)
        skill = self.registry.get(request["skillId"])
        if skill is None:
            raise ContractError("A skill da tarefa não está instalada ou seu manifesto é inválido.")
        command = skill.command(request["commandId"])
        if command is None:
            raise ContractError("O comando da tarefa não existe no manifesto instalado.")
        try:
            parameters = validate_parameters(command, request["parameters"])
        except ManifestError as exc:
            raise ContractError(str(exc)) from exc
        return {"skillId": skill.id, "commandId": command.id, "parameters": parameters}

    @staticmethod
    def _audit(skill: SkillManifest, command: SkillCommand, parameters: dict[str, Any]) -> dict[str, Any]:
        return {
            "skillId": skill.id,
            "skillName": skill.name,
            "commandId": command.id,
            "commandName": command.name,
            "parameterSummary": _parameter_summary(parameters),
            "permissions": list(command.permissions),
            "risk": command.risk,
            "singleUse": True,
        }

    def execute(self, request: dict[str, Any], actor: str, execution_context: dict[str, str] | None = None) -> dict[str, Any]:
        self.registry.reload()
        skill_id = request["skillId"]
        command_id = request["commandId"]
        raw_parameters = request["parameters"]
        parameter_summary = _parameter_summary(raw_parameters if isinstance(raw_parameters, dict) else {})
        skill = self.registry.get(skill_id)
        if skill is None:
            self.store.record_tool_event("tool_error", actor, skill_id, command_id, parameter_summary, "Skill ausente ou com manifesto inválido; nenhum comando foi executado.", execution_context.get("objectiveId") if execution_context else None)
            raise ContractError("A skill solicitada não está instalada ou seu manifesto é inválido.")
        command = skill.command(command_id)
        if command is None:
            self.store.record_tool_event("tool_error", actor, skill.id, command_id, parameter_summary, "Comando não declarado no manifesto; nenhum comando foi executado.", execution_context.get("objectiveId") if execution_context else None)
            raise ContractError("O comando não existe nesta skill.")
        try:
            parameters = validate_parameters(command, raw_parameters)
        except ManifestError as exc:
            self.store.record_tool_event(
                "tool_error", actor, skill.id, command.id,
                _parameter_summary(raw_parameters if isinstance(raw_parameters, dict) else {}),
                "Solicitação recusada por parâmetros inválidos.",
                execution_context.get("objectiveId") if execution_context else None,
            )
            raise ContractError(str(exc)) from exc
        audit = self._audit(skill, command, parameters)
        missing_permissions = sorted(set(command.permissions) - self.allowed_permissions)
        needs_approval = command.requires_approval or command.risk == "high" or bool(missing_permissions)
        if needs_approval:
            reason_parts = []
            if command.requires_approval:
                reason_parts.append("o manifesto exige aprovação")
            if command.risk == "high":
                reason_parts.append("o comando tem risco alto")
            if missing_permissions:
                reason_parts.append("a política atual não concede " + ", ".join(missing_permissions))
            description = (
                f"Autorizar uma execução de {skill.name} · {command.name}. "
                f"Risco {command.risk}. {', '.join(reason_parts)}. Parâmetros: {audit['parameterSummary']}."
            )
            action_payload = {
                "kind": "tool_execution",
                "toolRequest": {
                    "skillId": skill.id,
                    "commandId": command.id,
                    "manifestDigest": skill.digest,
                    "parameters": parameters,
                    "requestedBy": actor,
                },
                "toolAudit": audit,
            }
            if execution_context is not None:
                action_payload["executionContext"] = execution_context
            approval = self.store.create_tool_approval(
                description, command.risk, actor, action_payload, audit,
                execution_context.get("objectiveId") if execution_context else None,
            )
            return {"status": "approval_required", "approval": approval, "skillId": skill.id, "commandId": command.id}
        return self._run(skill, command, parameters, actor, audit, execution_context.get("objectiveId") if execution_context else None)

    def execute_approved(self, action_payload: Any, actor: str, approval_id: str) -> dict[str, Any]:
        self.registry.reload()
        if not isinstance(action_payload, dict) or action_payload.get("kind") != "tool_execution":
            return {"status": "error", "approvalId": approval_id, "message": "Pedido aprovado não contém uma execução de ferramenta reconhecida."}
        execution_context = action_payload.get("executionContext")
        objective_id = execution_context.get("objectiveId") if isinstance(execution_context, dict) and isinstance(execution_context.get("objectiveId"), str) else None
        request = action_payload.get("toolRequest")
        audit = action_payload.get("toolAudit")
        if not isinstance(request, dict) or not isinstance(audit, dict):
            return {"status": "error", "approvalId": approval_id, "message": "Pedido de ferramenta incompleto. A aprovação foi consumida sem executar o comando."}
        skill_id = request.get("skillId")
        command_id = request.get("commandId")
        parameters = request.get("parameters")
        skill = self.registry.get(skill_id) if isinstance(skill_id, str) else None
        command = skill.command(command_id) if skill and isinstance(command_id, str) else None
        if skill is None or command is None or request.get("manifestDigest") != skill.digest:
            message = "O manifesto mudou desde a solicitação. O comando não foi executado."
            self.store.record_tool_event(
                "tool_error", actor, str(audit.get("skillId", "skill")), str(audit.get("commandId", "command")),
                str(audit.get("parameterSummary", "parâmetros omitidos")), message, objective_id, approval_id,
            )
            return {"status": "error", "approvalId": approval_id, "message": message}
        if list(command.permissions) != audit.get("permissions") or command.risk != audit.get("risk"):
            message = "As permissões ou o risco do manifesto mudaram. O comando não foi executado."
            self.store.record_tool_event("tool_error", actor, skill.id, command.id, str(audit.get("parameterSummary", "parâmetros omitidos")), message, objective_id, approval_id)
            return {"status": "error", "approvalId": approval_id, "message": message}
        try:
            validated = validate_parameters(command, parameters)
        except ManifestError:
            message = "Os parâmetros aprovados deixaram de corresponder ao manifesto. O comando não foi executado."
            self.store.record_tool_event("tool_error", actor, skill.id, command.id, str(audit.get("parameterSummary", "parâmetros omitidos")), message, objective_id, approval_id)
            return {"status": "error", "approvalId": approval_id, "message": message}
        result = self._run(skill, command, validated, actor, audit, objective_id, approval_id)
        result["approvalId"] = approval_id
        return result

    def _run(
        self,
        skill: SkillManifest,
        command: SkillCommand,
        parameters: dict[str, Any],
        actor: str,
        audit: dict[str, Any],
        objective_id: str | None = None,
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            if skill.id == "local-files":
                result = self._run_local_files(command, parameters)
            elif skill.id == "public-web" and command.id == "fetch_public_page":
                url = parameters["url"]
                _validate_url_shape(url)
                result = self.page_fetcher(
                    url,
                    command.limits.get("maxBytes", 1048576),
                    command.limits.get("maxRedirects", 3),
                    min(command.limits.get("timeoutSeconds", 8), 15),
                )
            else:
                raise ToolExecutionError("Este comando não possui uma implementação local registrada.")
        except (ToolExecutionError, OSError, UnicodeError, ValueError) as exc:
            message = str(exc)[:400] if isinstance(exc, ToolExecutionError) else "A ferramenta encontrou um erro local."
            summary = f"Falha · {audit['skillName']} / {audit['commandName']} · parâmetros: {audit['parameterSummary']} · resultado: {message}"
            event_id = self.store.record_tool_event("tool_error", actor, skill.id, command.id, audit["parameterSummary"], summary, objective_id, approval_id)
            return {"status": "error", "skillId": skill.id, "commandId": command.id, "message": message, "timelineEventId": event_id}
        evidence = self._result_summary(command.id, result)
        summary = f"{audit['skillName']} / {audit['commandName']} · parâmetros: {audit['parameterSummary']} · resultado: {evidence}"
        event_id = self.store.record_tool_event("tool_executed", actor, skill.id, command.id, audit["parameterSummary"], summary, objective_id, approval_id)
        return {"status": "completed", "skillId": skill.id, "commandId": command.id, "result": result, "evidence": evidence, "timelineEventId": event_id}

    def _resolve_workspace_path(self, relative_path: str) -> Path:
        if "\x00" in relative_path or Path(relative_path).is_absolute() or PureWindowsPath(relative_path).is_absolute() or PureWindowsPath(relative_path).drive:
            raise ToolExecutionError("Use somente um caminho relativo dentro da pasta de trabalho.")
        parts = relative_path.replace("\\", "/").split("/") if relative_path else []
        if any(part in {"..", "."} for part in parts):
            raise ToolExecutionError("O caminho solicitado precisa permanecer dentro da pasta de trabalho.")
        root = self.workspace_directory.resolve()
        candidate = root.joinpath(*[part for part in parts if part])
        try:
            resolved = candidate.resolve(strict=False)
        except OSError as exc:
            raise ToolExecutionError("Não foi possível resolver o caminho dentro da pasta de trabalho.") from exc
        if resolved != root and root not in resolved.parents:
            raise ToolExecutionError("O caminho solicitado precisa permanecer dentro da pasta de trabalho.")
        current = root
        for part in parts:
            if not part:
                continue
            current = current / part
            if _is_link(current):
                raise ToolExecutionError("Links e junctions não são aceitos na pasta de trabalho.")
        return resolved

    @staticmethod
    def _is_sensitive_name(name: str) -> bool:
        normalized_name = name.lower()
        return (
            normalized_name == ".env"
            or normalized_name.startswith(".env.")
            or normalized_name in {"id_rsa", "id_ed25519", "credentials", "credentials.json"}
            or any(marker in normalized_name for marker in ("password", "secret", "token", "credential", "api_key", "apikey", "privatekey"))
            or Path(normalized_name).suffix in {".pem", ".key", ".p12", ".pfx"}
        )

    def _run_local_files(self, command: SkillCommand, parameters: dict[str, Any]) -> dict[str, Any]:
        relative_path = parameters.get("relativePath", "")
        target = self._resolve_workspace_path(relative_path)
        relative_parts = target.relative_to(self.workspace_directory).parts
        if any(self._is_sensitive_name(part) for part in relative_parts):
            raise ToolExecutionError("Arquivos de credenciais e segredos não podem ser lidos ou escritos por esta skill.")
        if command.id == "list_directory":
            if not target.is_dir():
                raise ToolExecutionError("A pasta solicitada não existe dentro da pasta de trabalho.")
            maximum = command.limits.get("maxEntries", 200)
            found_items = list(islice(target.iterdir(), maximum + 1))
            truncated = len(found_items) > maximum
            entries = []
            for item in sorted(found_items[:maximum], key=lambda entry: entry.name.casefold()):
                linked = _is_link(item)
                kind = "link" if linked else "directory" if item.is_dir() else "file" if item.is_file() else "other"
                size = item.stat().st_size if kind == "file" else None
                entries.append({"name": item.name, "kind": kind, "sizeBytes": size})
            return {"path": relative_path or ".", "entries": entries, "truncated": truncated}
        if command.id == "read_text":
            maximum = command.limits.get("maxBytes", 65536)
            try:
                if not target.is_file() or target.stat().st_size > maximum:
                    raise ToolExecutionError("O arquivo precisa ser texto existente e não pode exceder 64 KiB.")
                content = target.read_bytes()
            except OSError as exc:
                raise ToolExecutionError("Não foi possível ler o arquivo de texto solicitado.") from exc
            if len(content) > maximum:
                raise ToolExecutionError("O arquivo excede o limite de leitura declarado.")
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ToolExecutionError("O arquivo não é texto UTF-8 válido.") from exc
            return {"path": relative_path, "content": text, "bytesRead": len(content)}
        if command.id == "write_text":
            content = parameters["content"]
            encoded = content.encode("utf-8")
            maximum = command.limits.get("maxBytes", 32768)
            if len(encoded) > maximum:
                raise ToolExecutionError("O texto excede o limite de gravação de 32 KiB.")
            if not target.parent.is_dir() or (target.exists() and not target.is_file()):
                raise ToolExecutionError("A pasta de destino precisa existir e o destino precisa ser um arquivo.")
            try:
                target.write_bytes(encoded)
            except OSError as exc:
                raise ToolExecutionError("Não foi possível escrever o arquivo na pasta de trabalho.") from exc
            return {"path": relative_path, "bytesWritten": len(encoded)}
        raise ToolExecutionError("O comando de arquivo não possui uma implementação.")

    @staticmethod
    def _result_summary(command_id: str, result: dict[str, Any]) -> str:
        if command_id == "read_text":
            return f"texto lido ({result.get('bytesRead', 0)} bytes); conteúdo omitido do log"
        if command_id == "write_text":
            return f"arquivo gravado ({result.get('bytesWritten', 0)} bytes)"
        if command_id == "list_directory":
            return f"{len(result.get('entries', []))} itens listados"
        if command_id == "fetch_public_page":
            return f"página obtida ({result.get('bytesRead', 0)} bytes); título e texto omitidos do log"
        return "execução concluída"
