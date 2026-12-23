from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any


PERMISSIONS = frozenset({"read_files", "write_files", "network", "process"})
RISKS = frozenset({"low", "medium", "high"})
PARAMETER_TYPES = frozenset({"string", "integer", "number", "boolean"})
LIMIT_CEILINGS = {"maxBytes": 1048576, "maxEntries": 1000, "maxRedirects": 5, "timeoutSeconds": 15}
_SLUG = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
_COMMAND_ID = re.compile(r"^[a-z][a-z0-9_]{1,49}$")


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class SkillCommand:
    id: str
    name: str
    description: str
    parameters: dict[str, dict[str, Any]]
    permissions: tuple[str, ...]
    risk: str
    requires_approval: bool
    limits: dict[str, int]

    def public_record(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "permissions": list(self.permissions),
            "risk": self.risk,
            "requiresApproval": self.requires_approval,
            "limits": self.limits,
        }


@dataclass(frozen=True)
class SkillManifest:
    id: str
    name: str
    description: str
    commands: tuple[SkillCommand, ...]
    digest: str

    def command(self, command_id: str) -> SkillCommand | None:
        return next((command for command in self.commands if command.id == command_id), None)

    def public_record(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "commands": [command.public_record() for command in self.commands],
        }


def _required_text(value: Any, label: str, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise ManifestError(f"{label} deve ser texto com 1 a {maximum} caracteres.")
    return value.strip()


def _validate_limits(value: Any, label: str) -> dict[str, int]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ManifestError(f"{label}.limits deve ser um objeto.")
    limits: dict[str, int] = {}
    for key, raw_value in value.items():
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,39}", key):
            raise ManifestError(f"{label}.limits contém um nome inválido.")
        if isinstance(raw_value, bool) or not isinstance(raw_value, int) or raw_value < 1:
            raise ManifestError(f"{label}.limits.{key} precisa ser um inteiro positivo.")
        if key not in LIMIT_CEILINGS or raw_value > LIMIT_CEILINGS[key]:
            raise ManifestError(f"{label}.limits.{key} excede o máximo suportado.")
        limits[key] = raw_value
    return limits


def validate_manifest(value: Any, digest: str = "") -> SkillManifest:
    if not isinstance(value, dict):
        raise ManifestError("O manifesto precisa ser um objeto JSON.")
    expected = {"schemaVersion", "id", "name", "description", "commands"}
    if set(value) != expected:
        raise ManifestError("O manifesto precisa conter somente schemaVersion, id, name, description e commands.")
    if isinstance(value["schemaVersion"], bool) or not isinstance(value["schemaVersion"], int) or value["schemaVersion"] != 1:
        raise ManifestError("schemaVersion precisa ser 1.")
    skill_id = _required_text(value["id"], "id", 40)
    if not _SLUG.fullmatch(skill_id):
        raise ManifestError("id deve ser um identificador minúsculo com letras, números e hífens.")
    name = _required_text(value["name"], "name", 100)
    description = _required_text(value["description"], "description", 500)
    commands_value = value["commands"]
    if not isinstance(commands_value, list) or not 1 <= len(commands_value) <= 30:
        raise ManifestError("commands precisa conter entre 1 e 30 comandos.")

    commands: list[SkillCommand] = []
    seen_ids: set[str] = set()
    for index, raw_command in enumerate(commands_value):
        label = f"commands[{index}]"
        if not isinstance(raw_command, dict):
            raise ManifestError(f"{label} precisa ser um objeto.")
        command_keys = {"id", "name", "description", "parameters", "permissions", "risk", "requiresApproval", "limits"}
        if set(raw_command) != command_keys:
            raise ManifestError(f"{label} precisa conter id, name, description, parameters, permissions, risk, requiresApproval e limits.")
        command_id = _required_text(raw_command["id"], f"{label}.id", 50)
        if not _COMMAND_ID.fullmatch(command_id):
            raise ManifestError(f"{label}.id deve usar letras minúsculas, números e sublinhado.")
        if command_id in seen_ids:
            raise ManifestError(f"Comando duplicado: {command_id}.")
        seen_ids.add(command_id)
        command_name = _required_text(raw_command["name"], f"{label}.name", 100)
        command_description = _required_text(raw_command["description"], f"{label}.description", 500)
        parameters = raw_command["parameters"]
        if not isinstance(parameters, dict) or len(parameters) > 24:
            raise ManifestError(f"{label}.parameters precisa ser um objeto com até 24 parâmetros.")
        validated_parameters: dict[str, dict[str, Any]] = {}
        for parameter_name, parameter in parameters.items():
            if not isinstance(parameter_name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,49}", parameter_name):
                raise ManifestError(f"{label}.parameters contém um nome inválido.")
            if not isinstance(parameter, dict):
                raise ManifestError(f"{label}.parameters.{parameter_name} precisa ser um objeto.")
            allowed_parameter_keys = {"type", "required", "default", "description", "maxLength", "minLength", "minimum", "maximum", "enum"}
            if set(parameter) - allowed_parameter_keys:
                raise ManifestError(f"{label}.parameters.{parameter_name} contém uma propriedade não reconhecida.")
            if not isinstance(parameter.get("type"), str) or parameter.get("type") not in PARAMETER_TYPES:
                raise ManifestError(f"{label}.parameters.{parameter_name}.type não é suportado.")
            if not isinstance(parameter.get("required"), bool):
                raise ManifestError(f"{label}.parameters.{parameter_name}.required precisa ser booleano.")
            parameter_description = _required_text(parameter.get("description"), f"{label}.parameters.{parameter_name}.description", 300)
            for bound_key in ("maxLength", "minLength"):
                if bound_key in parameter and (isinstance(parameter[bound_key], bool) or not isinstance(parameter[bound_key], int) or parameter[bound_key] < 0):
                    raise ManifestError(f"{label}.parameters.{parameter_name}.{bound_key} precisa ser um inteiro não negativo.")
            for bound_key in ("minimum", "maximum"):
                if bound_key in parameter and (isinstance(parameter[bound_key], bool) or not isinstance(parameter[bound_key], (int, float)) or not math.isfinite(parameter[bound_key])):
                    raise ManifestError(f"{label}.parameters.{parameter_name}.{bound_key} precisa ser numérico.")
            if parameter.get("minimum") is not None and parameter.get("maximum") is not None and parameter["minimum"] > parameter["maximum"]:
                raise ManifestError(f"{label}.parameters.{parameter_name} tem intervalo numérico inválido.")
            if parameter.get("minLength", 0) > parameter.get("maxLength", 65536):
                raise ManifestError(f"{label}.parameters.{parameter_name} tem intervalo de texto inválido.")
            enum_value = parameter.get("enum")
            if enum_value is not None and (not isinstance(enum_value, list) or not enum_value or len(enum_value) > 100):
                raise ManifestError(f"{label}.parameters.{parameter_name}.enum precisa ser uma lista não vazia.")
            if enum_value is not None and any(not _matches_type(item, parameter["type"]) for item in enum_value):
                raise ManifestError(f"{label}.parameters.{parameter_name}.enum contém um valor de tipo inválido.")
            if "default" in parameter:
                default = parameter["default"]
                if not _matches_type(default, parameter["type"]):
                    raise ManifestError(f"{label}.parameters.{parameter_name}.default tem tipo inválido.")
                if isinstance(default, str) and (len(default) < parameter.get("minLength", 0) or len(default) > parameter.get("maxLength", 65536)):
                    raise ManifestError(f"{label}.parameters.{parameter_name}.default excede os limites de texto.")
                if isinstance(default, (int, float)) and not isinstance(default, bool):
                    if not math.isfinite(default) or default < parameter.get("minimum", -math.inf) or default > parameter.get("maximum", math.inf):
                        raise ManifestError(f"{label}.parameters.{parameter_name}.default excede os limites numéricos.")
                if enum_value is not None and default not in enum_value:
                    raise ManifestError(f"{label}.parameters.{parameter_name}.default não corresponde a uma opção declarada.")
            normalized_parameter = dict(parameter)
            normalized_parameter["description"] = parameter_description
            validated_parameters[parameter_name] = normalized_parameter
        permissions_value = raw_command["permissions"]
        if not isinstance(permissions_value, list) or any(not isinstance(item, str) for item in permissions_value):
            raise ManifestError(f"{label}.permissions precisa ser uma lista de permissões de texto.")
        if len(set(permissions_value)) != len(permissions_value):
            raise ManifestError(f"{label}.permissions precisa ser uma lista sem duplicatas.")
        if any(permission not in PERMISSIONS for permission in permissions_value):
            raise ManifestError(f"{label}.permissions contém permissão desconhecida. Valores aceitos: {', '.join(sorted(PERMISSIONS))}.")
        risk = raw_command["risk"]
        if not isinstance(risk, str) or risk not in RISKS:
            raise ManifestError(f"{label}.risk precisa ser low, medium ou high.")
        requires_approval = raw_command["requiresApproval"]
        if not isinstance(requires_approval, bool):
            raise ManifestError(f"{label}.requiresApproval precisa ser booleano.")
        commands.append(
            SkillCommand(
                id=command_id,
                name=command_name,
                description=command_description,
                parameters=validated_parameters,
                permissions=tuple(permissions_value),
                risk=risk,
                requires_approval=requires_approval,
                limits=_validate_limits(raw_command["limits"], label),
            )
        )
    return SkillManifest(skill_id, name, description, tuple(commands), digest)


def _matches_type(item: Any, item_type: str) -> bool:
    return (
        (item_type == "string" and isinstance(item, str))
        or (item_type == "integer" and isinstance(item, int) and not isinstance(item, bool))
        or (item_type == "number" and isinstance(item, (int, float)) and not isinstance(item, bool) and math.isfinite(item))
        or (item_type == "boolean" and isinstance(item, bool))
    )


def validate_parameters(command: SkillCommand, value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ManifestError("parameters precisa ser um objeto.")
    unknown = set(value) - set(command.parameters)
    if unknown:
        raise ManifestError(f"Parâmetro não declarado: {sorted(unknown)[0]}.")
    result: dict[str, Any] = {}
    for name, schema in command.parameters.items():
        if name not in value:
            if schema["required"]:
                raise ManifestError(f"Parâmetro obrigatório ausente: {name}.")
            if "default" in schema:
                result[name] = schema["default"]
            continue
        item = value[name]
        item_type = schema["type"]
        if not _matches_type(item, item_type):
            raise ManifestError(f"Parâmetro {name} precisa ser {item_type}.")
        if isinstance(item, str):
            if len(item) < schema.get("minLength", 0):
                raise ManifestError(f"Parâmetro {name} está abaixo do tamanho mínimo.")
            if len(item) > schema.get("maxLength", 65536):
                raise ManifestError(f"Parâmetro {name} excede o tamanho máximo declarado.")
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            if "minimum" in schema and item < schema["minimum"]:
                raise ManifestError(f"Parâmetro {name} está abaixo do valor mínimo.")
            if "maximum" in schema and item > schema["maximum"]:
                raise ManifestError(f"Parâmetro {name} excede o valor máximo.")
        if "enum" in schema and item not in schema["enum"]:
            raise ManifestError(f"Parâmetro {name} não corresponde a uma opção declarada.")
        result[name] = item
    return result


class SkillRegistry:
    def __init__(self, manifest_directory: Path) -> None:
        self.manifest_directory = Path(manifest_directory)
        self.skills: dict[str, SkillManifest] = {}
        self.errors: list[dict[str, str]] = []
        self.reload()

    def reload(self) -> None:
        skills: dict[str, SkillManifest] = {}
        errors: list[dict[str, str]] = []
        root = self.manifest_directory.absolute()
        if not root.is_dir():
            self.skills = {}
            self.errors = [{"manifest": "skills", "message": "A pasta de manifestos não existe."}]
            return
        for path in sorted(root.glob("*/skill.json")):
            relative_name = path.parent.name
            try:
                if path.is_symlink() or path.parent.is_symlink() or path.parent.parent != root:
                    raise ManifestError("O manifesto aponta para fora da pasta de skills.")
                raw_bytes = path.read_bytes()
                if len(raw_bytes) > 262144:
                    raise ManifestError("O manifesto excede 256 KiB.")
                value = json.loads(raw_bytes.decode("utf-8"))
                manifest = validate_manifest(value, hashlib.sha256(raw_bytes).hexdigest())
                if manifest.id != relative_name:
                    raise ManifestError("id precisa corresponder ao nome da pasta.")
                if manifest.id in skills:
                    raise ManifestError(f"Skill duplicada: {manifest.id}.")
                skills[manifest.id] = manifest
            except ManifestError as exc:
                errors.append({"manifest": f"{relative_name}/skill.json", "message": str(exc)[:400]})
            except json.JSONDecodeError as exc:
                errors.append({"manifest": f"{relative_name}/skill.json", "message": f"JSON inválido na linha {exc.lineno}, coluna {exc.colno}."})
            except UnicodeDecodeError:
                errors.append({"manifest": f"{relative_name}/skill.json", "message": "O manifesto precisa ser UTF-8 válido."})
            except OSError:
                errors.append({"manifest": f"{relative_name}/skill.json", "message": "Não foi possível ler o manifesto local."})
        self.skills = skills
        self.errors = errors

    def get(self, skill_id: str) -> SkillManifest | None:
        return self.skills.get(skill_id)

    def public_record(self) -> dict[str, Any]:
        return {
            "items": [manifest.public_record() for manifest in self.skills.values()],
            "total": len(self.skills),
            "errors": list(self.errors),
        }
