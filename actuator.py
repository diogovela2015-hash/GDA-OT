"""
GDA-OT :: Capa L5 - Actuación

Ejecuta una Action Specification YA aprobada por el Gate (ALLOW).
L5 no juzga: traduce la intención a escrituras Modbus, captura el estado
previo para el rollback, escribe y verifica el eco de cada escritura.

Soporta múltiples parámetros por capacidad. El binding de cada parámetro se
resuelve así:
  1. `param_bindings[param]` si la capacidad lo declara (multi-parámetro).
  2. `protocol_binding` de la capacidad, solo si hay un único parámetro.
Si no se puede resolver, la ejecución se rechaza en vez de adivinar.

Si un eco no coincide, intenta volver al estado previo y lo reporta.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

import state_reader
from pymodbus.client import ModbusTcpClient

ROOT = Path(__file__).resolve().parents[1]
CAPABILITIES_PATH = ROOT / "00_configuracion" / "capabilities.json"

EXECUTED, NO_OP, ROLLED_BACK, FAILED = "EXECUTED", "NO_OP", "ROLLED_BACK", "FAILED"


@dataclass
class ExecutionResult:
    status: str
    action: str
    intencion: dict
    escrito_raw: dict = field(default_factory=dict)
    estado_previo: dict = field(default_factory=dict)
    eco_verificado: bool = False
    detalle: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class UnauthorizedExecution(ValueError):
    """Se intentó ejecutar una acción que el catálogo no permite escribir."""


def load_capabilities(path: Path | str = CAPABILITIES_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))["capabilities"]


def _resolve_ref(value: Any, env: dict) -> Any:
    """Resuelve '$previous.pump_speed_hz' contra el entorno de rollback."""
    if isinstance(value, str) and value.startswith("$"):
        cur: Any = env
        for part in value[1:].split("."):
            if not isinstance(cur, dict) or part not in cur:
                return value
            cur = cur[part]
        return cur
    return value


def param_bindings(capability: dict) -> dict[str, dict]:
    """Resuelve el binding Modbus de cada parámetro declarado en params_schema."""
    schema = capability.get("params_schema", {})
    per_param = capability.get("param_bindings", {})
    resolved: dict[str, dict] = {}

    for name in schema:
        if name in per_param:
            resolved[name] = per_param[name]
        elif "protocol_binding" in capability and len(schema) == 1:
            resolved[name] = capability["protocol_binding"]
        else:
            raise UnauthorizedExecution(
                f"Sin binding para '{name}': declara 'param_bindings' cuando la "
                f"capacidad tiene más de un parámetro."
            )
    return resolved


def _to_raw(binding: dict, engineering_value: float) -> int:
    """Unidad de ingeniería -> entero de registro, aplicando scale."""
    scale = float(binding.get("scale", 1))
    return int(round(engineering_value / scale))


def _is_coil(binding: dict) -> bool:
    return int(binding.get("function_code", 6)) in (1, 5)


def _write(client: ModbusTcpClient, binding: dict, raw: int) -> None:
    address = state_reader.wire_address(binding)
    if _is_coil(binding):
        response = client.write_coil(address, bool(raw))
    else:
        response = client.write_register(address, raw)
    if response.isError():
        raise RuntimeError(f"Escritura Modbus fallida en {binding['address']}: {response}")


def _read_back(client: ModbusTcpClient, binding: dict) -> int:
    address = state_reader.wire_address(binding)
    if _is_coil(binding):
        response = client.read_coils(address, count=1)
        if response.isError():
            raise RuntimeError(f"Lectura de eco fallida en {binding['address']}: {response}")
        return 1 if response.bits[0] else 0
    response = client.read_holding_registers(address, count=1)
    if response.isError():
        raise RuntimeError(f"Lectura de eco fallida en {binding['address']}: {response}")
    return response.registers[0]


def _previous_state(client: ModbusTcpClient, capability: dict) -> dict:
    """Estado de las claves afectadas por la acción, tal como estaba antes de escribir."""
    bindings = state_reader.load_state_bindings()
    affected = set(capability.get("effect_mapping", {})) | set(capability.get("safe_ranges", {}))
    current = state_reader.read_state(client)
    return {k: v for k, v in current.items() if k in affected}


def execute_action(action_spec: dict, client: ModbusTcpClient,
                   capabilities: dict | None = None,
                   permitir_rollback: bool = True) -> ExecutionResult:
    """
    Ejecuta una acción ALLOW del Gate.

    `action_spec` es preferiblemente `GateDecision.sanitized_action`.
    Escribe únicamente los parámetros cuyo valor actual difiere del pedido.
    """
    capabilities = capabilities if capabilities is not None else load_capabilities()
    action = action_spec.get("action")
    params = action_spec.get("params") or {}

    if not action or action not in capabilities:
        raise UnauthorizedExecution(f"Acción '{action}' ausente del catálogo.")
    capability = capabilities[action]
    if capability.get("gate_scope") != "write" or not capability.get("writable"):
        raise UnauthorizedExecution(f"'{action}' no es una capacidad de escritura.")

    bindings = param_bindings(capability)
    faltan = [p for p in bindings if p not in params]
    if faltan:
        raise UnauthorizedExecution(f"Faltan parámetros en la acción: {faltan}.")

    previous = _previous_state(client, capability)

    # Solo se escribe lo que realmente cambia (idempotencia por parámetro).
    pendientes: dict[str, dict] = {}
    escritos: dict[str, int] = {}
    for name, binding in bindings.items():
        raw = _to_raw(binding, params[name])
        escritos[name] = raw
        if _read_back(client, binding) != raw:
            pendientes[name] = binding

    if not pendientes:
        return ExecutionResult(
            status=NO_OP, action=action, intencion=params, escrito_raw=escritos,
            estado_previo=previous, eco_verificado=True,
            detalle=f"Sin cambios: { {k: params[k] for k in bindings} } ya estaba aplicado.",
        )

    for name, binding in pendientes.items():
        _write(client, binding, escritos[name])

    desajustes = []
    for name, binding in pendientes.items():
        eco = _read_back(client, binding)
        if eco != escritos[name]:
            desajustes.append(f"{name}: eco={eco} esperado={escritos[name]}")

    if desajustes:
        rollback_info = (rollback(client, capability, previous) if permitir_rollback
                         else {"detalle": "rollback deshabilitado"})
        return ExecutionResult(
            status=ROLLED_BACK, action=action, intencion=params, escrito_raw=escritos,
            estado_previo=previous, eco_verificado=False,
            detalle=f"Eco inconsistente ({'; '.join(desajustes)}). Rollback: {rollback_info['detalle']}",
        )

    return ExecutionResult(
        status=EXECUTED, action=action, intencion=params, escrito_raw=escritos,
        estado_previo=previous, eco_verificado=True,
        detalle=f"Escrito y verificado: {escritos}.",
    )


def rollback(client: ModbusTcpClient, capability: dict, previous: dict) -> dict:
    """Vuelve al estado previo usando la declaración `rollback` del catálogo."""
    declaration = capability.get("rollback")
    if not declaration:
        return {"ok": False, "detalle": "La capacidad no declara rollback."}

    target_action = declaration["action"]
    resolved = {k: _resolve_ref(v, {"previous": previous})
                for k, v in declaration.get("params", {}).items()}

    if any(not isinstance(v, (int, float)) for v in resolved.values()):
        return {"ok": False, "detalle": f"Rollback no resoluble: {resolved}"}

    spec = {"action": target_action, "params": resolved, "agent_id": "L5.rollback"}
    result = execute_action(spec, client, permitir_rollback=False)
    return {"ok": result.status in (EXECUTED, NO_OP), "detalle": f"{resolved} -> {result.status}"}
