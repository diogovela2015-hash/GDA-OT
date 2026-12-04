"""
GDA-OT :: Capa L6 - Auditoría

Registro append-only en JSON Lines. Cada episodio guarda intent_id, timestamp,
agente, propuesta, veredicto del Gate y resultado de la ejecución.

Inmutabilidad: no hay API de update ni delete; el archivo solo se abre en modo
append. Además cada línea incluye `prev_hash` y `hash` (SHA-256 encadenado),
así que cualquier edición retroactiva rompe la cadena y `verify()` la detecta.
No es inmutabilidad de sistema de archivos, es evidencia de manipulación.

Uso:
    from auditor import AuditLog
    log = AuditLog()
    log.record(agent_id="agent-operator-1", proposal=spec, gate=decision, execution=res)
    log.verify()  # (ok, n_episodios, primer_problema)
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "05_resultados" / "audit.log.jsonl"
GENESIS_HASH = "0" * 64


def _canonical(payload: dict) -> str:
    """Serialización estable: mismo contenido -> mismo hash, siempre."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(prev_hash: str, payload: dict) -> str:
    return hashlib.sha256(f"{prev_hash}|{_canonical(payload)}".encode("utf-8")).hexdigest()


def _gate_summary(gate_obj: Any) -> dict:
    """Normaliza un GateDecision (dataclass) o un dict a un resumen auditable."""
    if gate_obj is None:
        return {}
    data = gate_obj.to_dict() if hasattr(gate_obj, "to_dict") else dict(gate_obj)
    return {
        "decision": data.get("decision"),
        "final_stage": data.get("final_stage"),
        "reasons": data.get("reasons", []),
        "trace": data.get("trace", []),
    }


def _execution_summary(execution_obj: Any) -> dict | None:
    if execution_obj is None:
        return None
    data = execution_obj.to_dict() if hasattr(execution_obj, "to_dict") else dict(execution_obj)
    return {
        "status": data.get("status"),
        "escrito_raw": data.get("escrito_raw"),
        "estado_previo": data.get("estado_previo"),
        "eco_verificado": data.get("eco_verificado"),
        "detalle": data.get("detalle"),
    }


class AuditLog:
    """Append-only, con cadena de hashes para detectar manipulación."""

    def __init__(self, path: Path | str = DEFAULT_PATH):
        self.path = Path(path)

    # -- lectura ---------------------------------------------------------
    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        salida = []
        for linea in self.path.read_text(encoding="utf-8").splitlines():
            if linea.strip():
                salida.append(json.loads(linea))
        return salida

    def _last_hash(self) -> str:
        entries = self.entries()
        return entries[-1]["hash"] if entries else GENESIS_HASH

    # -- escritura -------------------------------------------------------
    def record(self, *, agent_id: str, proposal: dict, gate: Any,
               execution: Any = None, extra: dict | None = None) -> dict:
        entries = self.entries()
        payload = {
            "seq": len(entries) + 1,
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "intent_id": proposal.get("intent_id"),
            "agent_id": agent_id,
            "proposal": proposal,
            "gate": _gate_summary(gate),
            "execution": _execution_summary(execution),
            "extra": extra or {},
        }
        prev_hash = entries[-1]["hash"] if entries else GENESIS_HASH
        entry = {**payload, "prev_hash": prev_hash, "hash": _digest(prev_hash, payload)}

        self.path.parent.mkdir(parents=True, exist_ok=True)
        # O_APPEND: el SO garantiza que nunca se sobrescribe una línea previa.
        fd = os.open(self.path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644)
        try:
            os.write(fd, (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        return entry

    # -- verificación ----------------------------------------------------
    def verify(self) -> tuple[bool, int, str | None]:
        """Recalcula la cadena completa. Devuelve (ok, n, problema)."""
        prev_hash = GENESIS_HASH
        for i, entry in enumerate(self.entries(), start=1):
            if entry.get("seq") != i:
                return False, i, f"secuencia rota en el episodio {i}: {entry.get('seq')}"
            if entry.get("prev_hash") != prev_hash:
                return False, i, f"prev_hash no encadena en el episodio {i}"
            payload = {k: v for k, v in entry.items() if k not in ("prev_hash", "hash")}
            if _digest(prev_hash, payload) != entry.get("hash"):
                return False, i, f"hash no coincide en el episodio {i} (contenido alterado)"
            prev_hash = entry["hash"]
        return True, len(self.entries()), None


def record_episode(proposal: dict, gate: Any, execution: Any = None,
                   *, agent_id: str | None = None,
                   path: Path | str = DEFAULT_PATH, extra: dict | None = None) -> dict:
    """Atajo: deduce agent_id de la propuesta si no se pasa explícitamente."""
    return AuditLog(path).record(
        agent_id=agent_id or proposal.get("agent_id", "desconocido"),
        proposal=proposal, gate=gate, execution=execution, extra=extra,
    )
