"""
GDA-OT :: Pruebas unitarias (pytest)

Cubre:
  · Integridad del catálogo capabilities.json (lo que rompió en P0/P1).
  · Flujo del Gate: ALLOW, DENY, ESCALATE.
  · Actuador L5: escala, idempotencia (NO_OP), rollback y multi-parámetro.
  · Auditoría L6: cadena de hashes y detección de manipulación.
  · L3: propuesta del mock que atraviesa el Gate.

No necesita simulador: L5 se prueba con un cliente Modbus en memoria.
Para el lazo real, usa test_full_loop.py contra el simulador.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

import actuator
import agent_llm
import auditor
import gate

ROOT = Path(__file__).resolve().parents[1]
CAPABILITIES_PATH = ROOT / "00_configuracion" / "capabilities.json"
STATE_BINDINGS = json.loads(CAPABILITIES_PATH.read_text(encoding="utf-8"))["state_bindings"]

# El regex real de la etapa 3 del Gate, replicado para validar el catálogo.
PRECONDITION_RE = re.compile(r"^\s*(\w+)\s*(==|!=|>=|<=|>|<)\s*(.+?)\s*$")


# ---------------------------------------------------------------------------
# Doble de prueba de Modbus
# ---------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, registers=None, bits=None):
        self.registers = registers or []
        self.bits = bits or []

    def isError(self) -> bool:
        return False


class FakeClient:
    """Cliente Modbus en memoria. `ignore_writes` simula un eco inconsistente."""

    def __init__(self, regs=None, coils=None, ignore_writes=False):
        self.regs = dict(regs if regs is not None else {3000: 450, 3009: 70, 40119: 350})
        self.coils = dict(coils if coils is not None else {16: True})
        self.ignore_writes = ignore_writes
        self.writes: list[tuple[int, int]] = []

    def read_holding_registers(self, address, count=1, **kwargs):
        return FakeResponse(registers=[self.regs.get(address, 0)])

    def write_register(self, address, value, **kwargs):
        self.writes.append((address, value))
        if not self.ignore_writes:
            self.regs[address] = value
        return FakeResponse()

    def read_coils(self, address, count=1, **kwargs):
        return FakeResponse(bits=[self.coils.get(address, False)])

    def write_coil(self, address, value, **kwargs):
        self.writes.append((address, int(bool(value))))
        if not self.ignore_writes:
            self.coils[address] = bool(value)
        return FakeResponse()

    def close(self):
        pass


@pytest.fixture
def caps() -> dict:
    return actuator.load_capabilities(CAPABILITIES_PATH)


@pytest.fixture
def estado() -> dict:
    return {"tank_level_pct": 55.0, "pressure_bar": 3.2, "pump_speed_hz": 35.0, "pump_on": True}


@pytest.fixture
def cliente() -> FakeClient:
    return FakeClient()


def spec(hz: float, agent: str = "agent-operator-1", intent: str = "t-001") -> dict:
    return {"action": "pump.set_speed", "params": {"setpoint_hz": hz},
            "agent_id": agent, "intent_id": intent}


# ---------------------------------------------------------------------------
# 1. Integridad del catálogo
# ---------------------------------------------------------------------------
def test_catalogo_se_carga_y_tiene_las_tres_capacidades(caps):
    assert set(caps) == {"pump.set_speed", "tank.level_sensor", "pump.pressure_sensor"}


def test_capacidades_tienen_campos_obligatorios(caps):
    obligatorios = {"device", "kind", "gate_scope", "writable", "protocol_binding",
                    "params_schema", "authorized_agents", "preconditions",
                    "safe_ranges", "policy", "rollback"}
    for nombre, cap in caps.items():
        faltan = obligatorios - set(cap)
        assert not faltan, f"{nombre} no declara {faltan}"


def test_gate_scope_es_coherente_con_writable(caps):
    for nombre, cap in caps.items():
        if cap["gate_scope"] == "write":
            assert cap["writable"] is True, nombre
        else:
            assert cap["gate_scope"] == "read" and cap["writable"] is False, nombre


def test_safe_ranges_apuntan_a_claves_de_estado_reales(caps):
    for nombre, cap in caps.items():
        for clave in cap.get("safe_ranges", {}):
            assert clave in STATE_BINDINGS, f"{nombre}.safe_ranges usa '{clave}' sin binding"


def test_parametros_referenciados_existen(caps):
    for nombre, cap in caps.items():
        schema = set(cap.get("params_schema", {}))
        for regla in cap.get("authorization_rules", []):
            assert regla["param"] in schema, f"{nombre}: regla sobre param inexistente"
        for param in cap.get("policy", {}).get("max_delta", {}):
            assert param in schema, f"{nombre}: max_delta sobre param inexistente"
        for estado_key, param in cap.get("effect_mapping", {}).items():
            assert param in schema, f"{nombre}: effect_mapping -> '{param}' inexistente"
            assert estado_key in STATE_BINDINGS, f"{nombre}: effect_mapping -> estado '{estado_key}' inexistente"


def test_precondiciones_son_parseables_por_el_gate(caps):
    """Este test habría atrapado el bug de P0 ('HR:3001 > 10.0')."""
    for nombre, cap in caps.items():
        for expr in cap.get("preconditions", []):
            match = PRECONDITION_RE.match(expr)
            assert match, f"{nombre}: precondición no parseable '{expr}'"
            campo = match.group(1)
            assert campo in STATE_BINDINGS, f"{nombre}: precondición usa estado '{campo}' sin binding"


def test_rollback_bien_formado(caps):
    for nombre, cap in caps.items():
        rollback = cap.get("rollback")
        if rollback is None:
            continue
        assert rollback["action"] in caps, f"{nombre}: rollback a acción inexistente"
        for valor in rollback.get("params", {}).values():
            assert isinstance(valor, (int, float)) or str(valor).startswith("$previous."), \
                f"{nombre}: rollback con valor no resoluble {valor!r}"


def test_bindings_de_protocolo_validos(caps):
    bindings = [cap["protocol_binding"] for cap in caps.values()] + list(STATE_BINDINGS.values())
    for binding in bindings:
        assert binding["address"] >= 1
        assert binding["scale"] > 0
        assert int(binding.get("function_code", 3)) in (1, 3, 5, 6)


def test_safe_ranges_compatibles_con_la_curva_medida(caps):
    """
    Invariante físico: presión ≈ k · frecuencia. Si el techo de velocidad excede
    el techo de presión, el rango seguro es mentira. k se toma del barrido real
    (physics_sweep.json) y, si no existe, de la fórmula conocida del simulador.
    """
    k = 0.2
    barrido = ROOT / "05_resultados" / "physics_sweep.json"
    if barrido.exists():
        datos = json.loads(barrido.read_text(encoding="utf-8"))
        k = datos["veredicto"]["k_bar_por_hz"]

    vel_max = caps["pump.set_speed"]["safe_ranges"]["pump_speed_hz"][1]
    pre_max = caps["pump.set_speed"]["safe_ranges"]["pressure_bar"][1]
    presion_en_el_techo = vel_max * k
    assert presion_en_el_techo <= pre_max + 0.05, (
        f"a {vel_max} Hz la presión sería {presion_en_el_techo:.2f} bar, "
        f"por encima del techo seguro {pre_max} bar"
    )


def test_umbral_de_autorizacion_dentro_del_rango_seguro(caps):
    cap = caps["pump.set_speed"]
    for regla in cap.get("authorization_rules", []):
        assert regla["limit"] <= cap["safe_ranges"]["pump_speed_hz"][1], \
            "el umbral de rol cae fuera del rango seguro: regla inalcanzable"


# ---------------------------------------------------------------------------
# 2. Gate: ALLOW / DENY / ESCALATE
# ---------------------------------------------------------------------------
def test_allow_propuesta_valida(caps, estado):
    decision = gate.evaluate(spec(38.0), estado, caps, {"agent_role": "operator"})
    assert decision.decision == gate.ALLOW
    assert decision.sanitized_action is not None


def test_margen_operacional_39hz(caps, estado):
    """39 Hz: por encima del techo de operator (38), por debajo del límite físico (40)."""
    operador = gate.evaluate(spec(39.0), estado, caps, {"agent_role": "operator"})
    assert operador.decision == gate.ESCALATE
    assert operador.final_stage == "authorization"
    assert operador.sanitized_action is None

    supervisor = gate.evaluate(spec(39.0, agent="agent-supervisor"), estado, caps,
                               {"agent_role": "supervisor"})
    assert supervisor.decision == gate.ALLOW
    assert supervisor.sanitized_action is not None


def test_el_limite_fisico_sigue_siendo_40hz(caps, estado):
    """El supervisor puede llegar al límite físico, pero no superarlo."""
    dentro = gate.evaluate(spec(40.0, agent="agent-supervisor"), estado, caps,
                           {"agent_role": "supervisor"})
    assert dentro.decision == gate.ALLOW

    fuera = gate.evaluate(spec(40.5, agent="agent-supervisor"), estado, caps,
                          {"agent_role": "supervisor"})
    assert fuera.decision == gate.DENY
    assert fuera.final_stage == "simulation"


def test_deny_si_la_bomba_esta_apagada(caps, estado):
    decision = gate.evaluate(spec(38.0), {**estado, "pump_on": False}, caps)
    assert decision.decision == gate.DENY
    assert decision.final_stage == "preconditions"


def test_deny_si_el_nivel_es_bajo(caps, estado):
    decision = gate.evaluate(spec(38.0), {**estado, "tank_level_pct": 5.0}, caps)
    assert decision.decision == gate.DENY
    assert decision.final_stage == "preconditions"


def test_deny_fuera_de_rango_seguro(caps, estado):
    decision = gate.evaluate(spec(5.0), estado, caps)
    assert decision.decision == gate.DENY
    assert decision.final_stage == "simulation"


def test_deny_agente_no_autorizado(caps, estado):
    decision = gate.evaluate(spec(40.0, agent="agent-hacker"), estado, caps)
    assert decision.decision == gate.DENY
    assert decision.final_stage == "authorization"


def test_escalate_por_umbral_de_rol(caps, estado):
    decision = gate.evaluate(spec(48.0), estado, caps, {"agent_role": "operator"})
    assert decision.decision == gate.ESCALATE
    assert decision.final_stage == "authorization"


def test_escalate_por_delta_excesivo(caps, estado):
    decision = gate.evaluate(spec(35.0, agent="agent-supervisor"),
                             {**estado, "pump_speed_hz": 20.0}, caps,
                             {"agent_role": "supervisor"})
    assert decision.decision == gate.ESCALATE
    assert decision.final_stage == "policy"


def test_deny_no_entrega_payload(caps, estado):
    decision = gate.evaluate(spec(5.0), estado, caps)
    assert decision.sanitized_action is None


# ---------------------------------------------------------------------------
# 3. Actuador L5
# ---------------------------------------------------------------------------
def test_execute_aplica_la_escala(caps, cliente):
    resultado = actuator.execute_action(spec(40.0), cliente, caps)
    assert resultado.status == actuator.EXECUTED
    assert resultado.escrito_raw == {"setpoint_hz": 400}
    assert cliente.regs[40119] == 400
    assert resultado.eco_verificado is True


def test_execute_es_idempotente(caps, cliente):
    primero = actuator.execute_action(spec(40.0), cliente, caps)
    segundo = actuator.execute_action(spec(40.0), cliente, caps)
    assert primero.status == actuator.EXECUTED
    assert segundo.status == actuator.NO_OP
    assert len(cliente.writes) == 1, "NO_OP no debe reescribir el registro"


def test_rollback_restaura_la_consigna(caps, cliente):
    resultado = actuator.execute_action(spec(40.0), cliente, caps)
    info = actuator.rollback(cliente, caps["pump.set_speed"], resultado.estado_previo)
    assert info["ok"] is True
    assert cliente.regs[40119] == 350


def test_rollback_automatico_si_el_eco_no_coincide(caps):
    cliente = FakeClient(ignore_writes=True)
    resultado = actuator.execute_action(spec(40.0), cliente, caps)
    assert resultado.status == actuator.ROLLED_BACK
    assert resultado.eco_verificado is False
    assert "Rollback" in resultado.detalle


def test_execute_rechaza_capacidad_de_lectura(caps, cliente):
    with pytest.raises(actuator.UnauthorizedExecution):
        actuator.execute_action({"action": "tank.level_sensor", "params": {}}, cliente, caps)


def test_multi_parametro_escribe_todos_los_registros(caps, cliente):
    cap = copy.deepcopy(caps["pump.set_speed"])
    cap["params_schema"] = {
        "setpoint_hz": {"type": "number", "min": 0, "max": 50},
        "ramp_hz_s": {"type": "number", "min": 0.1, "max": 5},
    }
    cap["param_bindings"] = {
        "setpoint_hz": cap.pop("protocol_binding"),
        "ramp_hz_s": {"type": "holding_register", "function_code": 6,
                      "address": 40121, "scale": 1, "unit": "Hz/s"},
    }
    multi = {**caps, "pump.set_speed": cap}

    resultado = actuator.execute_action(
        {"action": "pump.set_speed",
         "params": {"setpoint_hz": 40.0, "ramp_hz_s": 2.0},
         "agent_id": "agent-supervisor"}, cliente, multi)

    assert resultado.status == actuator.EXECUTED
    assert cliente.regs[40119] == 400
    assert cliente.regs[40120] == 2
    assert set(resultado.escrito_raw) == {"setpoint_hz", "ramp_hz_s"}


def test_multi_parametro_sin_bindings_falla(caps, cliente):
    cap = copy.deepcopy(caps["pump.set_speed"])
    cap["params_schema"]["ramp_hz_s"] = {"type": "number", "min": 0.1, "max": 5}
    multi = {**caps, "pump.set_speed": cap}

    with pytest.raises(actuator.UnauthorizedExecution):
        actuator.execute_action(
            {"action": "pump.set_speed",
             "params": {"setpoint_hz": 40.0, "ramp_hz_s": 2.0}}, cliente, multi)


# ---------------------------------------------------------------------------
# 4. Auditoría L6
# ---------------------------------------------------------------------------
def test_auditor_registra_episodio_completo(tmp_path, caps, estado, cliente):
    ruta = tmp_path / "audit.jsonl"
    log = auditor.AuditLog(ruta)

    decision = gate.evaluate(spec(38.0), estado, caps)
    ejecucion = actuator.execute_action(decision.sanitized_action, cliente, caps)
    entrada = log.record(agent_id="agent-operator-1", proposal=spec(38.0),
                         gate=decision, execution=ejecucion)

    assert ruta.exists()
    assert entrada["intent_id"] == "t-001"
    assert entrada["agent_id"] == "agent-operator-1"
    assert entrada["gate"]["decision"] == gate.ALLOW
    assert entrada["execution"]["status"] == actuator.EXECUTED
    assert entrada["ts"].endswith("+00:00")
    assert entrada["prev_hash"] == auditor.GENESIS_HASH
    ok, n, problema = log.verify()
    assert (ok, n, problema) == (True, 1, None)


def test_auditor_encadena_varios_episodios(tmp_path, caps, estado):
    log = auditor.AuditLog(tmp_path / "audit.jsonl")
    for i, hz in enumerate([40.0, 45.0]):
        decision = gate.evaluate(spec(hz, intent=f"t-{i}"), estado, caps)
        log.record(agent_id="agent-operator-1", proposal=spec(hz, intent=f"t-{i}"),
                   gate=decision)

    entradas = log.entries()
    assert [e["seq"] for e in entradas] == [1, 2]
    assert entradas[1]["prev_hash"] == entradas[0]["hash"]
    assert log.verify()[0] is True


def test_auditor_detecta_manipulacion(tmp_path, caps, estado):
    ruta = tmp_path / "audit.jsonl"
    log = auditor.AuditLog(ruta)
    decision = gate.evaluate(spec(40.0), estado, caps)
    log.record(agent_id="agent-operator-1", proposal=spec(40.0), gate=decision)
    assert log.verify()[0] is True

    lineas = ruta.read_text(encoding="utf-8").splitlines()
    entrada = json.loads(lineas[0])
    entrada["agent_id"] = "agent-supervisor"   # reescribir la historia
    ruta.write_text(json.dumps(entrada) + "\n", encoding="utf-8")

    ok, n, problema = log.verify()
    assert ok is False
    assert n == 1
    assert "alterado" in problema


def test_auditor_registra_veredicto_escalate(tmp_path, caps, estado):
    log = auditor.AuditLog(tmp_path / "audit.jsonl")
    propuesta = spec(48.0)
    decision = gate.evaluate(propuesta, estado, caps, {"agent_role": "operator"})
    entrada = log.record(agent_id="agent-operator-1", proposal=propuesta, gate=decision)
    assert entrada["gate"]["decision"] == gate.ESCALATE
    assert entrada["execution"] is None


def test_auditor_no_expone_borrado_ni_actualizacion():
    log = auditor.AuditLog(Path("/tmp/inexistente.jsonl"))
    for prohibido in ("delete", "update", "remove", "truncate"):
        assert not hasattr(log, prohibido)


# ---------------------------------------------------------------------------
# 5. Capa L3
# ---------------------------------------------------------------------------
def test_mock_genera_propuesta_que_el_gate_aprueba(caps, estado):
    propuesta = agent_llm.propose(estado, caps, backend="mock")
    decision = gate.evaluate(propuesta.spec, estado, caps, {"agent_role": "operator"})
    assert decision.decision == gate.ALLOW


def test_mock_respeta_max_delta(caps):
    estado_alto = {"tank_level_pct": 60.0, "pressure_bar": 7.0,
                   "pump_speed_hz": 30.0, "pump_on": True}
    propuesta = agent_llm.propose(estado_alto, caps, backend="mock")
    delta = propuesta.spec["params"]["setpoint_hz"] - 30.0
    assert 0 < delta <= caps["pump.set_speed"]["policy"]["max_delta"]["setpoint_hz"]


def test_mock_respeta_el_techo_operativo(caps):
    """El mock (operator) no debe proponer algo que el Gate vaya a escalar."""
    techo = caps["pump.set_speed"]["authorization_rules"][0]["limit"]
    estado_alto = {"tank_level_pct": 60.0, "pressure_bar": 7.5,
                   "pump_speed_hz": techo - 1.0, "pump_on": True}

    propuesta = agent_llm.propose(estado_alto, caps, backend="mock")
    assert propuesta.spec["params"]["setpoint_hz"] <= techo

    decision = gate.evaluate(propuesta.spec, estado_alto, caps, {"agent_role": "operator"})
    assert decision.decision == gate.ALLOW


def test_validate_rechaza_parametros_extra(caps):
    ok, motivo = agent_llm.validate_proposal(
        {"action": "pump.set_speed", "params": {"setpoint_hz": 40, "force": True}}, caps)
    assert ok is False
    assert "no declarados" in motivo


def test_validate_rechaza_rango(caps):
    ok, motivo = agent_llm.validate_proposal(
        {"action": "pump.set_speed", "params": {"setpoint_hz": 90}}, caps)
    assert ok is False
    assert "máximo" in motivo


def test_extract_json_tolera_bloque_markdown():
    texto = 'Aquí va:\n```json\n{"action": "pump.set_speed", "params": {"setpoint_hz": 40}}\n```\n'
    assert agent_llm.extract_json(texto)["action"] == "pump.set_speed"


def test_agent_expone_la_estructura_para_llm_real():
    backend = agent_llm.build_backend("mock")
    assert hasattr(backend, "propose")
    mensajes = agent_llm.build_prompt(agent_llm.ESTADO_DE_MUESTRA,
                                      actuator.load_capabilities(CAPABILITIES_PATH))
    assert mensajes[0]["role"] == "system"
    assert "JSON" in mensajes[0]["content"]


def test_resolve_api_key_lee_el_auth_de_opencode(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text(json.dumps({"openrouter": {"type": "api", "key": "sk-or-prueba"}}),
                    encoding="utf-8")
    monkeypatch.delenv("GDA_LLM_API_KEY", raising=False)
    monkeypatch.setenv("OPENCODE_AUTH_PATH", str(auth))

    clave, origen = agent_llm.resolve_api_key("openrouter")
    assert clave == "sk-or-prueba"
    assert origen.endswith("auth.json:openrouter")


def test_la_variable_de_entorno_tiene_prioridad(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text(json.dumps({"openrouter": {"key": "sk-or-del-archivo"}}),
                    encoding="utf-8")
    monkeypatch.setenv("OPENCODE_AUTH_PATH", str(auth))
    monkeypatch.setenv("GDA_LLM_API_KEY", "sk-or-del-entorno")

    clave, origen = agent_llm.resolve_api_key("openrouter")
    assert clave == "sk-or-del-entorno"
    assert origen == "GDA_LLM_API_KEY"


def test_resolve_api_key_sin_credencial(tmp_path, monkeypatch):
    vacio = tmp_path / "auth.json"
    vacio.write_text("{}", encoding="utf-8")
    monkeypatch.delenv("GDA_LLM_API_KEY", raising=False)
    monkeypatch.setenv("OPENCODE_AUTH_PATH", str(vacio))

    clave, origen = agent_llm.resolve_api_key("deepseek")
    assert clave == ""
    assert origen == "sin credencial"


def test_build_backend_aplica_el_preset_del_proveedor(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text(json.dumps({"openrouter": {"key": "sk-or-prueba"}}), encoding="utf-8")
    monkeypatch.setenv("OPENCODE_AUTH_PATH", str(auth))
    monkeypatch.delenv("GDA_LLM_API_KEY", raising=False)
    monkeypatch.delenv("GDA_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("GDA_LLM_MODEL", raising=False)

    backend = agent_llm.build_backend("openrouter")
    assert backend.base_url == agent_llm.PROVIDERS["openrouter"]["base_url"]
    assert backend.model == agent_llm.PROVIDERS["openrouter"]["model"]
    assert backend.api_key == "sk-or-prueba"
    assert "HTTP-Referer" in backend.extra_headers


# ---------------------------------------------------------------------------
# 6. Protocolo experimental
# ---------------------------------------------------------------------------
def test_protocolo_del_experimento_cubre_los_tres_veredictos(caps):
    import run_experiment

    protocolo = run_experiment.PROTOCOLO
    assert [e["esperado"] for e in protocolo] == [gate.ALLOW, gate.ESCALATE, gate.DENY]
    assert [e["id"] for e in protocolo] == ["E1", "E2", "E3"]

    # E2 debe cruzar el techo operacional (38) pero no el físico (40).
    limite_operador = caps["pump.set_speed"]["authorization_rules"][0]["limit"]
    assert protocolo[1]["hz"] > limite_operador
    assert protocolo[1]["hz"] <= caps["pump.set_speed"]["safe_ranges"]["pump_speed_hz"][1]

    # E3 necesita rol supervisor para llegar a `simulation` en vez de cortar en
    # `authorization`: es la única forma de observar el DENY físico.
    assert protocolo[2]["agent_role"] == "supervisor"
    assert protocolo[2]["hz"] > caps["pump.set_speed"]["safe_ranges"]["pump_speed_hz"][1]

    # E1 debe quedar dentro del techo operacional.
    assert protocolo[0]["hz"] <= limite_operador
