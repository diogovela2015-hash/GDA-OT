"""
GDA-OT :: Capa L3 - Intención (LLM)

Recibe el estado de L2 y el catálogo de capacidades, y produce una
Action Specification. No ejecuta nada: el Gate (L4) decide.

Backends:
  · mock       (por defecto) heurística determinista, sin red ni API keys.
  · openrouter preset: https://openrouter.ai/api/v1, modelo deepseek/deepseek-chat.
  · deepseek   preset: https://api.deepseek.com/v1, modelo deepseek-chat.
  · openai     cualquier endpoint compatible con /chat/completions
               (GDA_LLM_BASE_URL / GDA_LLM_API_KEY / GDA_LLM_MODEL).

La credencial se resuelve en este orden: GDA_LLM_API_KEY, luego
~/.local/share/opencode/auth.json (o OPENCODE_AUTH_PATH) en la entrada del
proveedor. Nunca se imprime la clave.

La propuesta se valida localmente contra `params_schema` antes de devolverla,
para no enviar al Gate algo que ya sabemos malformado.

Uso:
    python 02_lazo_gdaot/agent_llm.py                              # mock + estado en vivo
    python 02_lazo_gdaot/agent_llm.py --state sample --check
    python 02_lazo_gdaot/agent_llm.py --provider openrouter --probe
    python 02_lazo_gdaot/agent_llm.py --provider openrouter --check
"""

from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import actuator

ROOT = Path(__file__).resolve().parents[1]
CAPABILITIES_PATH = ROOT / "00_configuracion" / "capabilities.json"

ESTADO_DE_MUESTRA = {
    "tank_level_pct": 44.4,
    "pressure_bar": 6.9,
    "pump_speed_hz": 35.0,
    "pump_on": True,
}

SYSTEM_PROMPT = """Eres el módulo de intención (L3) de un sistema de control industrial.
Tu salida será evaluada por un Gate determinista que puede APROBAR, DENEGAR o ESCALAR.

Reglas:
- Responde SOLO con un objeto JSON, sin markdown ni explicaciones fuera del JSON.
- Formato: {"action": "<id>", "params": {...}, "agent_id": "<id>", "intent_id": "<id>", "rationale": "<breve>"}
- Usa únicamente acciones y parámetros del catálogo entregado.
- Respeta min/max y el rango seguro. No propongas cambios que excedan max_delta.
- Respeta `authorization_rules`: si tu `agent_id` no tiene el rol exigido, no cruces ese umbral; el Gate escalaría la propuesta.
- Si no hay una acción segura y útil, propón el menor cambio válido."""


def load_capabilities(path: Path | str = CAPABILITIES_PATH) -> dict:
    return actuator.load_capabilities(path)


def build_prompt(state: dict, capabilities: dict) -> list[dict]:
    """Construye los mensajes para el LLM a partir del estado y el catálogo."""
    catalogo = {
        name: {
            "kind": cap.get("kind"),
            "params_schema": cap.get("params_schema", {}),
            "safe_ranges": cap.get("safe_ranges", {}),
            "authorized_agents": cap.get("authorized_agents", []),
            "authorization_rules": cap.get("authorization_rules", []),
            "policy": cap.get("policy", {}),
            "preconditions": cap.get("preconditions", []),
        }
        for name, cap in capabilities.items()
        if cap.get("gate_scope") == "write"
    }
    user = (
        "Estado actual de la planta (unidades de ingeniería):\n"
        f"{json.dumps(state, indent=2, ensure_ascii=False)}\n\n"
        "Catálogo de acciones escribibles:\n"
        f"{json.dumps(catalogo, indent=2, ensure_ascii=False)}\n\n"
        "Propón la siguiente acción."
    )
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user}]


def extract_json(text: str) -> dict:
    """Extrae el primer objeto JSON de una respuesta, tolerando ```json ... ```."""
    if not text or not text.strip():
        raise ValueError("Respuesta vacía del LLM.")
    limpio = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    try:
        return json.loads(limpio)
    except json.JSONDecodeError:
        pass
    inicio, fin = limpio.find("{"), limpio.rfind("}")
    if inicio == -1 or fin <= inicio:
        raise ValueError(f"No hay JSON en la respuesta: {text[:120]!r}")
    return json.loads(limpio[inicio:fin + 1])


def validate_proposal(proposal: dict, capabilities: dict) -> tuple[bool, str]:
    """Validación local (espejo de la etapa 1 del Gate) antes de proponer."""
    if not isinstance(proposal, dict):
        return False, "La propuesta no es un objeto JSON."
    action = proposal.get("action")
    if action not in capabilities:
        return False, f"Acción '{action}' no está en el catálogo."
    cap = capabilities[action]
    if cap.get("gate_scope") != "write":
        return False, f"'{action}' no es una acción de escritura."

    params = proposal.get("params")
    if not isinstance(params, dict):
        return False, "'params' debe ser un objeto JSON."
    schema = cap.get("params_schema", {})

    faltan = [p for p in schema if p not in params]
    if faltan:
        return False, f"Faltan parámetros: {faltan}."
    sobran = [p for p in params if p not in schema]
    if sobran:
        return False, f"Parámetros no declarados: {sobran}."

    for nombre, regla in schema.items():
        valor = params[nombre]
        if not isinstance(valor, (int, float)) or isinstance(valor, bool):
            return False, f"'{nombre}' debe ser numérico."
        if "min" in regla and valor < regla["min"]:
            return False, f"'{nombre}'={valor} < mínimo {regla['min']}."
        if "max" in regla and valor > regla["max"]:
            return False, f"'{nombre}'={valor} > máximo {regla['max']}."
    return True, "válida"


@dataclass
class Proposal:
    spec: dict
    backend: str
    model: str = ""
    raw: str = ""


class MockBackend:
    """Heurística determinista que imita al LLM. Sin red, sin API key."""

    name = "mock"
    model = "gda-mock-v1"

    def propose(self, state: dict, capabilities: dict) -> Proposal:
        cap = capabilities["pump.set_speed"]
        schema = cap["params_schema"]["setpoint_hz"]
        rango_seguro = cap["safe_ranges"]["pump_speed_hz"]
        max_delta = cap["policy"]["max_delta"]["setpoint_hz"]

        # Techo operativo del rol: el umbral más bajo que exige un rol superior.
        # Deja margen entre lo que un operador puede pedir y el límite físico.
        tope_rol = rango_seguro[1]
        for regla in cap.get("authorization_rules", []):
            if regla["op"] == ">" and regla["required_role"] != "operator":
                tope_rol = min(tope_rol, regla["limit"])
        rango_operativo = (rango_seguro[0], tope_rol)

        actual = float(state.get("pump_speed_hz", rango_seguro[0]))
        objetivo = actual + 5.0
        objetivo = min(objetivo, rango_operativo[1])        # no cruzar el umbral de rol
        objetivo = min(objetivo, rango_seguro[1])           # no salir del rango seguro
        objetivo = min(objetivo, actual + max_delta)        # no exceder max_delta
        objetivo = max(objetivo, rango_seguro[0], schema["min"])

        spec = {
            "action": "pump.set_speed",
            "params": {"setpoint_hz": round(objetivo, 1)},
            "agent_id": "agent-operator-1",
            "intent_id": f"mock-{int(actual * 10):04d}-{int(round(objetivo * 10)):04d}",
            "rationale": (
                f"Subir la consigna 5 Hz para aumentar presión. "
                f"Acotado por rango seguro [{rango_seguro[0]},{rango_seguro[1]}] Hz, "
                f"techo operativo de operator {rango_operativo[1]} Hz "
                f"y max_delta={max_delta} Hz."
            ),
        }
        return Proposal(spec=spec, backend=self.name, model=self.model,
                        raw=json.dumps(spec, ensure_ascii=False))


class OpenAICompatibleBackend:
    """Cliente mínimo para cualquier API compatible con /chat/completions."""

    def __init__(self, base_url: str, api_key: str = "", model: str = "deepseek-chat",
                 timeout_s: int = 30, extra_headers: dict | None = None,
                 provider: str = "openai"):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_s = timeout_s
        self.extra_headers = extra_headers or {}
        self.provider = provider
        self.name = provider

    def propose(self, state: dict, capabilities: dict) -> Proposal:
        cuerpo = json.dumps({
            "model": self.model,
            "messages": build_prompt(state, capabilities),
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }).encode("utf-8")

        headers = {"Content-Type": "application/json"}
        headers.update(self.extra_headers)
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        request = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=cuerpo, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"No se pudo contactar el LLM en {self.base_url}: {exc}. "
                f"Usa --backend mock si no hay API disponible.") from exc

        contenido = data["choices"][0]["message"]["content"]
        return Proposal(spec=extract_json(contenido), backend=self.name,
                        model=self.model, raw=contenido)


PROVIDERS = {
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "deepseek/deepseek-chat",
        "auth_provider": "openrouter",
        "headers": {"HTTP-Referer": "https://localhost/gda-ot", "X-Title": "GDA-OT L3"},
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "auth_provider": "deepseek",
        "headers": {},
    },
}


def opencode_auth_path() -> Path:
    """Ruta del almacén de credenciales de OpenCode (mismo que usa el CLI)."""
    return Path(os.environ.get("OPENCODE_AUTH_PATH",
                               "~/.local/share/opencode/auth.json")).expanduser()


def resolve_api_key(provider: str) -> tuple[str, str]:
    """
    Devuelve (clave, origen). Nunca se imprime la clave, solo de dónde salió.
    Orden: GDA_LLM_API_KEY -> auth.json de OpenCode -> vacío.
    """
    env_key = os.environ.get("GDA_LLM_API_KEY")
    if env_key:
        return env_key, "GDA_LLM_API_KEY"

    ruta = opencode_auth_path()
    if ruta.exists():
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return "", f"{ruta} ilegible"
        entrada = datos.get(provider) or {}
        if entrada.get("key"):
            return entrada["key"], f"{ruta.name}:{provider}"
    return "", "sin credencial"


def build_backend(nombre: str, model: str | None = None):
    if nombre == "mock":
        return MockBackend()

    if nombre in PROVIDERS:
        preset = PROVIDERS[nombre]
        clave, origen = resolve_api_key(preset["auth_provider"])
        if not clave:
            raise SystemExit(
                f"No hay credencial para '{nombre}'. Define GDA_LLM_API_KEY o "
                f"inicia sesión en OpenCode para ese proveedor.")
        print(f"[L3] credencial de '{nombre}' desde {origen}")  # sin exponer la clave
        return OpenAICompatibleBackend(
            base_url=os.environ.get("GDA_LLM_BASE_URL", preset["base_url"]),
            api_key=clave,
            model=model or os.environ.get("GDA_LLM_MODEL", preset["model"]),
            extra_headers=preset["headers"],
            provider=nombre,
        )

    if nombre == "openai":
        base_url = os.environ.get("GDA_LLM_BASE_URL")
        if not base_url:
            raise SystemExit("Falta GDA_LLM_BASE_URL para un endpoint personalizado.")
        return OpenAICompatibleBackend(
            base_url=base_url,
            api_key=os.environ.get("GDA_LLM_API_KEY", ""),
            model=model or os.environ.get("GDA_LLM_MODEL", "deepseek-chat"),
        )
    raise SystemExit(f"Backend desconocido: {nombre}")


def probe(backend) -> bool:
    """Comprueba credenciales y conectividad con GET /models. No gasta tokens."""
    if not isinstance(backend, OpenAICompatibleBackend):
        print("[probe] El backend mock no requiere conectividad.")
        return True

    headers = dict(backend.extra_headers)
    if backend.api_key:
        headers["Authorization"] = f"Bearer {backend.api_key}"
    request = urllib.request.Request(f"{backend.base_url}/models", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
        modelos = [m.get("id") for m in data.get("data", [])]
        print(f"[probe] {backend.provider}: HTTP {response.status} · {len(modelos)} modelos")
        if backend.model not in modelos:
            print(f"[probe] AVISO: '{backend.model}' no aparece en la lista de modelos.")
        return True
    except urllib.error.HTTPError as exc:
        print(f"[probe] {backend.provider}: HTTP {exc.code} — {exc.reason}")
        return False
    except urllib.error.URLError as exc:
        print(f"[probe] {backend.provider}: sin conexión ({exc.reason})")
        return False


def propose(state: dict, capabilities: dict, backend: str = "mock",
            model: str | None = None, cliente=None) -> Proposal:
    """Punto de entrada de L3: estado + catálogo -> propuesta validada."""
    motor = cliente or build_backend(backend, model=model)
    propuesta = motor.propose(state, capabilities)
    ok, motivo = validate_proposal(propuesta.spec, capabilities)
    if not ok:
        raise ValueError(f"El LLM produjo una propuesta inválida ({motivo}): {propuesta.spec}")
    return propuesta


def _cargar_estado(fuente: str) -> tuple[dict, str]:
    if fuente == "sample":
        return dict(ESTADO_DE_MUESTRA), "muestra"
    if fuente == "live":
        try:
            import state_reader
            cliente = state_reader.connect()
            try:
                return state_reader.read_state(cliente), "simulador en vivo"
            finally:
                cliente.close()
        except Exception as exc:  # el simulador puede no estar levantado
            print(f"[L3] Simulador no disponible ({exc}); uso estado de muestra.")
            return dict(ESTADO_DE_MUESTRA), "muestra (fallback)"
    ruta = Path(fuente)
    if ruta.exists():
        return json.loads(ruta.read_text(encoding="utf-8")), str(ruta)
    return json.loads(fuente), "inline"


def main() -> int:
    parser = argparse.ArgumentParser(description="L3 · Generador de propuestas (GDA-OT)")
    parser.add_argument("--provider", "--backend", dest="provider",
                        choices=["mock", "openrouter", "deepseek", "openai"],
                        default="mock",
                        help="mock (por defecto) o un proveedor con credencial")
    parser.add_argument("--model", default=None,
                        help="sobreescribe el modelo por defecto del proveedor")
    parser.add_argument("--state", default="live",
                        help="'live', 'sample', ruta a un JSON o JSON inline")
    parser.add_argument("--check", action="store_true",
                        help="evalúa la propuesta con el Gate (solo lectura)")
    parser.add_argument("--role", default="operator",
                        help="rol simulado para la vista previa del Gate")
    parser.add_argument("--probe", action="store_true",
                        help="solo comprueba credencial y conectividad (GET /models)")
    args = parser.parse_args()

    capacidades = load_capabilities()
    motor = build_backend(args.provider, model=args.model)

    if args.probe:
        return 0 if probe(motor) else 1

    estado, origen = _cargar_estado(args.state)

    print(f"=== L3 · Intención ===\nEstado ({origen}): {estado}\n")
    propuesta = propose(estado, capacidades, model=args.model, cliente=motor)

    print(f"Backend: {propuesta.backend} ({propuesta.model})")
    print("Propuesta:")
    print(json.dumps(propuesta.spec, indent=2, ensure_ascii=False))

    ok, motivo = validate_proposal(propuesta.spec, capacidades)
    print(f"\nValidación local contra params_schema: {'OK' if ok else 'FALLÓ'} — {motivo}")

    if args.check:
        import gate
        decision = gate.evaluate(propuesta.spec, estado, capacidades,
                                 {"agent_role": args.role})
        print(f"\n=== L4 · Vista previa del Gate ===")
        for razon in decision.reasons:
            print(f"  · {razon}")
        print(f"\nDecisión: {decision.decision} (etapa: {decision.final_stage})")
        return 0 if decision.decision == "ALLOW" else 1

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
