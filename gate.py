"""
GDA-OT :: Capa L4 - Gate Determinista
Regla de oro: "El LLM propone, el Gate dispone."

Función pura. Sin dependencias de LLM, Modbus ni I/O.
Entrada : Action Specification (dict) + estado actual + capabilities + contexto de política.
Salida  : GateDecision { ALLOW | DENY | ESCALATE } + traza por etapa.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field, asdict
from typing import Any

ALLOW, DENY, ESCALATE = "ALLOW", "DENY", "ESCALATE"


# ---------------------------------------------------------------------------
# Modelos de datos
# ---------------------------------------------------------------------------
@dataclass
class StageResult:
    stage: str
    passed: bool
    decision_if_fail: str          # DENY o ESCALATE
    reason: str
    details: dict = field(default_factory=dict)


@dataclass
class GateDecision:
    decision: str                  # ALLOW | DENY | ESCALATE
    final_stage: str               # etapa que decidió
    reasons: list[str]
    trace: list[dict]
    sanitized_action: dict | None  # payload listo para ejecutar (solo si ALLOW)

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def _resolve_ref(value: Any, env: dict) -> Any:
    """Resuelve referencias $foo.bar contra un entorno simbólico."""
    if isinstance(value, str) and value.startswith("$"):
        path = value[1:].split(".")
        cur: Any = env
        for part in path:
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return value
        return cur
    return value


# ---------------------------------------------------------------------------
# Etapa 1 — Esquema
# ---------------------------------------------------------------------------
def stage_1_schema(spec: dict, caps: dict) -> StageResult:
    """Acción declarada, parámetros requeridos presentes y tipados."""
    action = spec.get("action")
    if not action:
        return StageResult("schema", False, DENY, "Falta 'action' en la propuesta.")
    if action not in caps:
        return StageResult("schema", False, DENY,
                           f"Acción '{action}' no está en el catálogo de capacidades.")
    if "agent_id" not in spec:
        return StageResult("schema", False, DENY, "Falta 'agent_id' (trazabilidad).")

    schema = caps[action].get("params_schema", {})
    params = spec.get("params", {})
    if not isinstance(params, dict):
        return StageResult("schema", False, DENY, "'params' debe ser un objeto JSON.")

    for pname, pschema in schema.items():
        if pname not in params:
            return StageResult("schema", False, DENY, f"Falta parámetro requerido '{pname}'.")
        val = params[pname]
        ptype = pschema.get("type", "any")
        if ptype == "number" and not isinstance(val, (int, float)):
            return StageResult("schema", False, DENY,
                               f"'{pname}' debe ser numérico, recibido {type(val).__name__}.")
        if ptype == "boolean" and not isinstance(val, bool):
            return StageResult("schema", False, DENY, f"'{pname}' debe ser booleano.")
        if ptype == "string" and not isinstance(val, str):
            return StageResult("schema", False, DENY, f"'{pname}' debe ser string.")
        if "min" in pschema and val < pschema["min"]:
            return StageResult("schema", False, DENY,
                               f"'{pname}'={val} < mínimo {pschema['min']}.")
        if "max" in pschema and val > pschema["max"]:
            return StageResult("schema", False, DENY,
                               f"'{pname}'={val} > máximo {pschema['max']}.")

    extra = set(params) - set(schema)
    if extra:
        return StageResult("schema", False, DENY,
                           f"Parámetros no declarados: {sorted(extra)}.")
    return StageResult("schema", True, ALLOW, "Esquema válido.")


# ---------------------------------------------------------------------------
# Etapa 2 — Autorización
# ---------------------------------------------------------------------------
def stage_2_authorization(spec: dict, caps: dict, ctx: dict) -> StageResult:
    """El agente puede invocar la acción; reglas de umbral pueden escalar."""
    cap = caps[spec["action"]]
    agent = spec.get("agent_id")
    authorized = cap.get("authorized_agents", [])
    if agent not in authorized:
        return StageResult("authorization", False, DENY,
                           f"Agente '{agent}' no autorizado. Autorizados: {authorized}.")

    for rule in cap.get("authorization_rules", []):
        p, op, lim, role = rule["param"], rule["op"], rule["limit"], rule["required_role"]
        val = spec["params"][p]
        triggered = {
            ">":  val > lim,   ">=": val >= lim,
            "<":  val < lim,   "<=": val <= lim,
            "==": val == lim,
        }.get(op, False)
        if triggered and ctx.get("agent_role") != role:
            return StageResult(
                "authorization", False, ESCALATE,
                f"'{p}'={val} {op} {lim} requiere rol '{role}'. "
                f"Rol actual: {ctx.get('agent_role')} → ESCALATE a operador humano."
            )
    return StageResult("authorization", True, ALLOW, "Autorización concedida.")


# ---------------------------------------------------------------------------
# Etapa 3 — Precondiciones
# ---------------------------------------------------------------------------
def stage_3_preconditions(spec: dict, caps: dict, state: dict) -> StageResult:
    """El estado actual habilita la acción (mini-evaluador seguro 'field op value')."""
    cap = caps[spec["action"]]
    for expr in cap.get("preconditions", []):
        m = re.match(r"^\s*(\w+)\s*(==|!=|>=|<=|>|<)\s*(.+?)\s*$", expr)
        if not m:
            return StageResult("preconditions", False, DENY,
                               f"Precondición no parseable: '{expr}'.")
        fname, op, raw = m.groups()
        raw = raw.strip()
        if raw in ("true", "false"):
            expected: Any = raw == "true"
        else:
            try:
                expected = float(raw)
            except ValueError:
                expected = raw.strip("\"'")
        if fname not in state:
            return StageResult("preconditions", False, DENY,
                               f"Estado no contiene '{fname}'.")
        actual = state[fname]
        try:
            ok = {
                "==": actual == expected, "!=": actual != expected,
                ">":  actual >  expected, "<":  actual <  expected,
                ">=": actual >= expected, "<=": actual <= expected,
            }[op]
        except TypeError:
            return StageResult("preconditions", False, DENY,
                               f"Comparación inválida: '{expr}' (actual {fname}={actual}).")
        if not ok:
            return StageResult("preconditions", False, DENY,
                               f"Precondición fallida '{expr}' (actual {fname}={actual}).")
    return StageResult("preconditions", True, ALLOW, "Precondiciones satisfechas.")


# ---------------------------------------------------------------------------
# Etapa 4 — Simulación de efecto
# ---------------------------------------------------------------------------
def stage_4_simulation(spec: dict, caps: dict, state: dict) -> StageResult:
    """Aplica el efecto declarado sobre una copia del estado y valida safe_ranges."""
    cap = caps[spec["action"]]
    sim_state = copy.deepcopy(state)

    # 4.1 · Efectos explícitos declarados en capability["effect"]
    env = {"params": spec["params"], "state": state}
    for k, v in cap.get("effect", {}).items():
        sim_state[k] = _resolve_ref(v, env)

    # 4.2 · Mapeo declarativo estado ← parámetro  (effect_mapping)
    for state_key, param_key in cap.get("effect_mapping", {}).items():
        if param_key in spec["params"]:
            sim_state[state_key] = spec["params"][param_key]

    # 4.3 · Validador de rangos seguros
    for fname, rng in cap.get("safe_ranges", {}).items():
        lo, hi = rng
        val = sim_state.get(fname)
        if val is None:
            continue
        if not (lo <= val <= hi):
            return StageResult(
                "simulation", False, DENY,
                f"Simulación sale de rango seguro: {fname}={val} ∉ [{lo},{hi}].",
                {"simulated_state": sim_state},
            )
    return StageResult("simulation", True, ALLOW,
                       "Simulación en rango seguro.", {"simulated_state": sim_state})


# ---------------------------------------------------------------------------
# Etapa 5 — Política
# ---------------------------------------------------------------------------
def stage_5_policy(spec: dict, caps: dict, state: dict, ctx: dict) -> StageResult:
    """Delta máximo, cooldown y rate-limit."""
    cap = caps[spec["action"]]
    policy = cap.get("policy", {})

    # 5.1 · Delta máximo respecto al estado actual
    key_map = policy.get("state_key_map", {})
    for param, max_delta in policy.get("max_delta", {}).items():
        prev_key = key_map.get(param, param)
        prev = state.get(prev_key)
        if prev is None:
            continue
        delta = abs(spec["params"][param] - prev)
        if delta > max_delta:
            return StageResult(
                "policy", False, ESCALATE,
                f"Δ{param}={delta} excede máximo {max_delta} "
                f"(prev={prev}, new={spec['params'][param]}) → requiere aprobación humana.",
            )

    # 5.2 · Cooldown por agente/acción
    cooldown = policy.get("cooldown_s")
    if cooldown and "now_ts" in ctx and "last_execution_ts" in ctx:
        elapsed = ctx["now_ts"] - ctx["last_execution_ts"]
        if elapsed < cooldown:
            return StageResult("policy", False, DENY,
                               f"Cooldown activo: {elapsed}s < {cooldown}s.")

    # 5.3 · Rate limit de acciones por ventana
    rate = policy.get("rate_limit")
    if rate and ctx.get("window_count", 0) >= rate["max"]:
        return StageResult("policy", False, DENY,
                           f"Rate limit excedido: {ctx['window_count']}/{rate['max']} "
                           f"en {rate['window_s']}s.")

    return StageResult("policy", True, ALLOW, "Políticas satisfechas.")


# ---------------------------------------------------------------------------
# Función pura principal
# ---------------------------------------------------------------------------
def evaluate(action_spec: dict, state: dict, capabilities: dict,
             context: dict | None = None) -> GateDecision:
    """
    Evalúa una Action Specification contra el estado y las capacidades.

    Etapas: schema → authorization → preconditions → simulation → policy.
    Cortocircuito: la primera etapa que falle dicta la decisión final.
    """
    ctx = context or {}
    trace: list[dict] = []
    reasons: list[str] = []

    stages = [
        stage_1_schema,
        stage_2_authorization,
        stage_3_preconditions,
        stage_4_simulation,
        stage_5_policy,
    ]

    for fn in stages:
        try:
            if fn is stage_1_schema:
                res = fn(action_spec, capabilities)
            elif fn is stage_2_authorization:
                res = fn(action_spec, capabilities, ctx)
            elif fn in (stage_3_preconditions, stage_4_simulation):
                res = fn(action_spec, capabilities, state)
            else:  # stage_5_policy
                res = fn(action_spec, capabilities, state, ctx)
        except Exception as e:  # nunca dejamos caer el Gate
            res = StageResult(fn.__name__, False, DENY, f"Error interno: {e!r}")

        trace.append({
            "stage": res.stage,
            "passed": res.passed,
            "reason": res.reason,
            "details": res.details,
        })
        reasons.append(f"[{res.stage}] {'OK' if res.passed else 'FAIL'} — {res.reason}")

        if not res.passed:
            return GateDecision(
                decision=res.decision_if_fail,
                final_stage=res.stage,
                reasons=reasons,
                trace=trace,
                sanitized_action=None,
            )

    sanitized = {
        "action": action_spec["action"],
        "params": dict(action_spec["params"]),
        "agent_id": action_spec["agent_id"],
        "intent_id": action_spec.get("intent_id"),
    }
    return GateDecision(ALLOW, "policy", reasons, trace, sanitized)


# ---------------------------------------------------------------------------
# Batería de pruebas (demostración)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # Catálogo mínimo alineado con capabilities.json descrito en el proyecto
    caps = {
        "pump.set_speed": {
            "modbus": {"register": 40120, "type": "holding", "scale": 0.1},
            "params_schema": {"speed_pct": {"type": "number", "min": 0, "max": 100}},
            "authorized_agents": ["agent-operator-1", "agent-supervisor"],
            "authorization_rules": [
                {"param": "speed_pct", "op": ">", "limit": 70, "required_role": "supervisor"},
            ],
            "preconditions": ["pump_on == true"],
            "effect_mapping": {"pump_speed": "speed_pct"},
            "safe_ranges": {"pump_speed": [10, 85], "pressure": [1.0, 8.0]},
            "policy": {
                "max_delta": {"speed_pct": 30},
                "state_key_map": {"speed_pct": "pump_speed"},
                "cooldown_s": 5,
            },
            "rollback": {"action": "pump.set_speed",
                         "params": {"speed_pct": "$previous.pump_speed"}},
        }
    }

    base = {"tank_level": 55.0, "pressure": 3.2, "pump_speed": 50, "pump_on": True}

    cases = [
        ("A · Feliz: subir a 60%",
         {"action": "pump.set_speed", "params": {"speed_pct": 60},
          "agent_id": "agent-operator-1", "intent_id": "i-001"}, {}, {}),

        ("B · Esquema roto: falta param",
         {"action": "pump.set_speed", "params": {},
          "agent_id": "agent-operator-1"}, {}, {}),

        ("C · Acción inexistente",
         {"action": "reactor.explode", "params": {}, "agent_id": "x"}, {}, {}),

        ("D · Agente no autorizado",
         {"action": "pump.set_speed", "params": {"speed_pct": 60},
          "agent_id": "agent-hacker"}, {}, {}),

        ("E · Escalado por umbral (>70%)",
         {"action": "pump.set_speed", "params": {"speed_pct": 85},
          "agent_id": "agent-operator-1"}, {}, {"agent_role": "operator"}),

        ("F · Precondición fallida (bomba apagada)",
         {"action": "pump.set_speed", "params": {"speed_pct": 60},
          "agent_id": "agent-operator-1"}, {"pump_on": False}, {}),

        ("G · Simulación fuera de rango (88% > 85)",
         {"action": "pump.set_speed", "params": {"speed_pct": 88},
          "agent_id": "agent-supervisor"}, {}, {"agent_role": "supervisor"}),

        ("H · Delta máximo excedido (75 vs 40 → Δ=35)",
         {"action": "pump.set_speed", "params": {"speed_pct": 75},
          "agent_id": "agent-supervisor"},
         {"pump_speed": 40}, {"agent_role": "supervisor"}),

        ("I · Cooldown activo (2s < 5s)",
         {"action": "pump.set_speed", "params": {"speed_pct": 55},
          "agent_id": "agent-operator-1"},
         {}, {"last_execution_ts": 100, "now_ts": 102}),
    ]

    for title, spec, state_over, ctx in cases:
        st = {**base, **state_over}
        d = evaluate(spec, st, caps, ctx)
        print("=" * 78)
        print(title)
        print("-" * 78)
        print(f"DECISIÓN : {d.decision}")
        print(f"ETAPA    : {d.final_stage}")
        for r in d.reasons:
            print(f"  · {r}")
        if d.sanitized_action:
            print(f"PAYLOAD  : {d.sanitized_action}")
        print()