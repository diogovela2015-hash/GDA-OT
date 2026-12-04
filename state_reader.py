"""
GDA-OT :: Capa L2 - Adquisición de Estado

Traduce registros Modbus a un diccionario de estado en unidades de ingeniería.
No decide nada: solo observa. El mapeo no está hardcodeado, se lee de
`state_bindings` en capabilities.json, que es la fuente declarativa de L1/L2.

Convención de direcciones: los bindings usan direcciones Modbus 1-based
(HR 3001, coil 17), mientras pymodbus usa 0-based. La conversión se hace aquí,
en un solo lugar, para que nadie más tenga que restar 1.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from pymodbus.client import ModbusTcpClient

ROOT = Path(__file__).resolve().parents[1]
CAPABILITIES_PATH = ROOT / "00_configuracion" / "capabilities.json"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5020
ADDRESS_BASE = 1  # bindings 1-based -> pymodbus 0-based


class StateReadError(RuntimeError):
    """El simulador respondió con error o no está disponible."""


def load_state_bindings(path: Path | str = CAPABILITIES_PATH) -> dict:
    """Devuelve el bloque state_bindings del catálogo de capacidades."""
    return json.loads(Path(path).read_text(encoding="utf-8"))["state_bindings"]


def wire_address(binding: dict) -> int:
    """Dirección 1-based del catálogo -> dirección 0-based de pymodbus."""
    return int(binding["address"]) - ADDRESS_BASE


def connect(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
            retries: int = 20, delay_s: float = 0.5) -> ModbusTcpClient:
    """Abre un cliente Modbus TCP con reintentos (el simulador tarda en levantar)."""
    client = ModbusTcpClient(host, port=port)
    for _ in range(retries):
        if client.connect():
            return client
        time.sleep(delay_s)
    raise StateReadError(f"No se pudo conectar a {host}:{port} tras {retries} intentos.")


def read_state(client: ModbusTcpClient, bindings: dict | None = None) -> dict:
    """Lee todos los bindings y devuelve el estado en unidades de ingeniería."""
    bindings = bindings if bindings is not None else load_state_bindings()
    state: dict = {}

    for key, binding in bindings.items():
        address = wire_address(binding)
        function_code = int(binding.get("function_code", 3))

        if function_code == 1:
            response = client.read_coils(address, count=1)
            if response.isError():
                raise StateReadError(f"Error leyendo coil {binding['address']} ({key}): {response}")
            raw = 1 if response.bits[0] else 0
        elif function_code == 3:
            response = client.read_holding_registers(address, count=1)
            if response.isError():
                raise StateReadError(f"Error leyendo HR {binding['address']} ({key}): {response}")
            raw = response.registers[0]
        else:
            raise StateReadError(f"function_code no soportado: {function_code} ({key})")

        if binding.get("unit") == "bool":
            state[key] = bool(raw)
        else:
            scale = float(binding.get("scale", 1))
            state[key] = round(raw * scale, 6)

    return state


if __name__ == "__main__":
    cliente = connect()
    try:
        print(json.dumps(read_state(cliente), indent=2, ensure_ascii=False))
    finally:
        cliente.close()
