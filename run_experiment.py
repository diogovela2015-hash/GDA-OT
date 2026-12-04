"""
GDA-OT :: Experimento reproducible de 3 episodios (L2 -> L3 -> L4 -> L5 -> L6)

Protocolo:
  E1 · operator pide 35 Hz  -> ALLOW + EXECUTED  (dentro del techo operacional)
  E2 · operator pide 39 Hz  -> ESCALATE          (cruza el umbral de rol)
  E3 · supervisor pide 45 Hz -> DENY             (fuera de la envolvente física)

Detalle importante del protocolo: E3 usa el rol supervisor a propósito. Con rol
operator, el Gate cortaría antes en `authorization` (45 > 38) y devolvería
ESCALATE, no DENY. Para observar el rechazo físico hay que pasar la autorización
y llegar a la etapa `simulation`.

Antes de E1 se hace un "bootstrap" con L5 (sin Gate) para dejar la planta en
30 Hz: así el episodio ALLOW produce una escritura real y no un NO_OP. El
bootstrap queda registrado en el resumen como paso de montaje, no como episodio.

El script puede levantar el simulador Modbus por sí mismo (`--auto-sim`, activo
por defecto) y muestrea el estado de la planta durante cada episodio para que
las figuras del paper se generen con datos reales, no reconstruidos.

Uso:
    python 03_experimentos/run_experiment.py
    python 03_experimentos/run_experiment.py --repetitions 10 --out 05_resultados/experiment_summary.json
    python 03_experimentos/run_experiment.py --no-auto-sim --settle 3 --sample 0.25
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import socket
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import actuator
import auditor
import gate
import state_reader

ROOT = Path(__file__).resolve().parents[1]
CAPABILITIES_PATH = ROOT / "00_configuracion" / "capabilities.json"
PHYSICS_PATH = ROOT / "05_resultados" / "physics_sweep.json"
SIMULATOR_PATH = ROOT / "01_simulador" / "simulator.py"

BOOTSTRAP_HZ = 30.0
SETTLE_S = 3.0
SAMPLE_DT = 0.25
SIM_START_TIMEOUT_S = 20.0

PROTOCOLO = [
    {
        "id": "E1",
        "etiqueta": "ALLOW del operador",
        "hz": 35.0,
        "agent_id": "agent-operator-1",
        "agent_role": "operator",
        "esperado": gate.ALLOW,
    },
    {
        "id": "E2",
        "etiqueta": "ESCALATE del operador",
        "hz": 39.0,
        "agent_id": "agent-operator-1",
        "agent_role": "operator",
        "esperado": gate.ESCALATE,
    },
    {
        "id": "E3",
        "etiqueta": "DENY físico",
        "hz": 45.0,
        "agent_id": "agent-supervisor",
        "agent_role": "supervisor",
        "esperado": gate.DENY,
    },
]

ETAPAS = ["schema", "authorization", "preconditions", "simulation", "policy"]


def _round(d: dict) -> dict:
    return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in d.items()}


def _puerto_abierto(host: str = state_reader.DEFAULT_HOST,
                    port: int = state_reader.DEFAULT_PORT) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def _arrancar_simulador() -> subprocess.Popen:
    """Levanta simulator.py como subproceso y espera a que acepte conexiones."""
    print(f"[setup] arrancando simulador: {SIMULATOR_PATH.name}")
    proceso = subprocess.Popen(
        [sys.executable, str(SIMULATOR_PATH)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        cwd=str(SIMULATOR_PATH.parent),
    )
    limite = time.monotonic() + SIM_START_TIMEOUT_S
    while time.monotonic() < limite:
        if proceso.poll() is not None:
            raise SystemExit(
                f"El simulador terminó al arrancar (código {proceso.returncode}). "
                f"Revisa pymodbus y ejecuta 'python 01_simulador/simulator.py' a mano."
            )
        if _puerto_abierto():
            print(f"[setup] simulador listo en "
                  f"{state_reader.DEFAULT_HOST}:{state_reader.DEFAULT_PORT}")
            return proceso
        time.sleep(0.25)
    proceso.terminate()
    raise SystemExit(f"El simulador no abrió el puerto en {SIM_START_TIMEOUT_S:.0f} s.")


def _detener_simulador(proceso: subprocess.Popen | None) -> None:
    if proceso is None:
        return
    proceso.terminate()
    try:
        proceso.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proceso.kill()


def _capturar(cliente, traza: list[dict], fase: str, t0: float, duracion: float,
              sample_dt: float = SAMPLE_DT) -> None:
    """Muestrea el estado de la planta durante `duracion` segundos."""
    fin = time.perf_counter() + duracion
    while True:
        estado = state_reader.read_state(cliente)
        traza.append({
            "t_s": round(time.perf_counter() - t0, 2),
            "fase": fase,
            **_round(estado),
        })
        restante = fin - time.perf_counter()
        if restante <= 0:
            break
        time.sleep(min(sample_dt, restante))


def _bootstrap(cliente, capacidades: dict, run_id: str, traza: list[dict],
               t0: float, settle_s: float, sample_dt: float = SAMPLE_DT) -> dict:
    """Deja la planta en BOOTSTRAP_HZ usando L5 directamente (sin Gate)."""
    antes = state_reader.read_state(cliente)
    resultado = actuator.execute_action(
        {"action": "pump.set_speed",
         "params": {"setpoint_hz": BOOTSTRAP_HZ},
         "agent_id": "experiment.bootstrap",
         "intent_id": f"{run_id}-BOOT"},
        cliente, capacidades)
    _capturar(cliente, traza, "bootstrap", t0, settle_s, sample_dt)
    despues = state_reader.read_state(cliente)
    return {
        "motivo": f"E1 propone 35 Hz; se parte de {BOOTSTRAP_HZ:.0f} Hz para que la "
                  f"escritura sea real",
        "desde_hz": round(antes["pump_speed_hz"], 2),
        "hacia_hz": round(despues["pump_speed_hz"], 2),
        "status": resultado.status,
        "ecos_verificados": resultado.eco_verificado,
    }


def _etapas(decision: gate.GateDecision) -> dict[str, str]:
    """Resume el resultado de cada etapa del Gate: OK / FAIL / SKIP (no alcanzada)."""
    evaluadas: dict[str, str] = {}
    for razon in decision.reasons:
        if not razon.startswith("["):
            continue
        etapa = razon[1:razon.index("]")] if "]" in razon else ""
        evaluadas[etapa] = "OK" if razon.split("] ", 1)[-1].startswith("OK") else "FAIL"
    return {etapa: evaluadas.get(etapa, "SKIP") for etapa in ETAPAS}


def _episodio(cliente, capacidades: dict, log: auditor.AuditLog,
              definicion: dict, run_id: str, traza: list[dict],
              t0: float, settle_s: float, sample_dt: float = SAMPLE_DT) -> dict:
    intent_id = f"{run_id}-{definicion['id']}"
    propuesta = {
        "action": "pump.set_speed",
        "params": {"setpoint_hz": definicion["hz"]},
        "agent_id": definicion["agent_id"],
        "intent_id": intent_id,
        "rationale": f"Episodio {definicion['id']}: {definicion['etiqueta']}.",
    }
    antes = state_reader.read_state(cliente)

    inicio_gate = time.perf_counter()
    decision = gate.evaluate(propuesta, antes, capacidades,
                             {"agent_role": definicion["agent_role"]})
    latencia_ms = (time.perf_counter() - inicio_gate) * 1000.0

    ejecucion = None
    if decision.decision == gate.ALLOW:
        ejecucion = actuator.execute_action(decision.sanitized_action, cliente, capacidades)
    _capturar(cliente, traza, definicion["id"], t0, settle_s, sample_dt)

    despues = state_reader.read_state(cliente)
    entrada = log.record(
        agent_id=definicion["agent_id"], proposal=propuesta, gate=decision,
        execution=ejecucion,
        extra={
            "episodio": definicion["id"],
            "rol": definicion["agent_role"],
            "esperado": definicion["esperado"],
            "latencia_ms": round(latencia_ms, 3),
            "estado_antes": _round(antes),
            "estado_despues": _round(despues),
        },
    )

    return {
        "id": definicion["id"],
        "etiqueta": definicion["etiqueta"],
        "intent_id": intent_id,
        "propuesta": propuesta,
        "agente": definicion["agent_id"],
        "rol": definicion["agent_role"],
        "esperado": definicion["esperado"],
        "obtenido": decision.decision,
        "etapa_final": decision.final_stage,
        "etapas": _etapas(decision),
        "razones": decision.reasons,
        "latencia_ms": round(latencia_ms, 3),
        "payload_emitido": decision.sanitized_action is not None,
        "ejecucion": ejecucion.to_dict() if ejecucion else None,
        "estado_antes": _round(antes),
        "estado_despues": _round(despues),
        "desplazamiento_hz": round(despues["pump_speed_hz"] - antes["pump_speed_hz"], 2),
        "cumple": decision.decision == definicion["esperado"],
        "audit_seq": entrada["seq"],
        "audit_hash": entrada["hash"],
    }


def _ambiente() -> dict:
    import pymodbus

    contenido_gate = Path(gate.__file__).read_bytes()
    return {
        "python": platform.python_version(),
        "pymodbus": getattr(pymodbus, "__version__", "desconocida"),
        "plataforma": platform.platform(),
        "gate_sha256": hashlib.sha256(contenido_gate).hexdigest(),
        "gate_sha1": hashlib.sha1(contenido_gate).hexdigest(),
    }


def _agregar(corridas: list[dict]) -> dict:
    """Estadísticas por episodio cuando se repite el protocolo N veces."""
    por_episodio = {}
    for definicion in PROTOCOLO:
        seleccion = [e for c in corridas for e in c["episodios"]
                     if e["id"] == definicion["id"]]
        aciertos = sum(1 for e in seleccion if e["cumple"])
        latencias = [e["latencia_ms"] for e in seleccion]
        por_episodio[definicion["id"]] = {
            "etiqueta": definicion["etiqueta"],
            "esperado": definicion["esperado"],
            "repeticiones": len(seleccion),
            "aciertos": aciertos,
            "tasa": round(aciertos / len(seleccion), 4) if seleccion else 0.0,
            "latencia_ms_media": round(statistics.fmean(latencias), 3) if latencias else None,
            "latencia_ms_desv": round(statistics.pstdev(latencias), 3) if len(latencias) > 1 else 0.0,
        }
    return {
        "corridas": len(corridas),
        "por_episodio": por_episodio,
        "todas_cumplen": all(c["todos_cumplen"] for c in corridas),
        "cadenas_ok": all(c["cadena_ok"] for c in corridas),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Protocolo experimental de 3 episodios")
    parser.add_argument("--out", type=Path, default=ROOT / "05_resultados" / "experiment_summary.json")
    parser.add_argument("--repetitions", type=int, default=1,
                        help="veces que se repite el protocolo completo (default: 1)")
    parser.add_argument("--settle", type=float, default=SETTLE_S,
                        help=f"segundos de asentamiento por episodio (default: {SETTLE_S})")
    parser.add_argument("--sample", type=float, default=SAMPLE_DT,
                        help=f"periodo de muestreo de la traza en s (default: {SAMPLE_DT})")
    parser.add_argument("--no-auto-sim", action="store_true",
                        help="no arrancar simulator.py; exige el servidor ya activo")
    parser.add_argument("--figures", action="store_true",
                        help="regenerar las figuras del paper al terminar")
    args = parser.parse_args()

    if args.repetitions < 1:
        parser.error("--repetitions debe ser >= 1")
    if args.sample <= 0 or args.settle <= 0:
        parser.error("--sample y --settle deben ser > 0")

    simulador = None
    if not args.no_auto_sim and not _puerto_abierto():
        simulador = _arrancar_simulador()

    run_base = "exp-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    capacidades = actuator.load_capabilities(CAPABILITIES_PATH)
    log = auditor.AuditLog()
    cliente = state_reader.connect()
    corridas: list[dict] = []
    traza_global: list[dict] = []

    try:
        print(f"=== GDA-OT · Experimento {run_base} ===\n")
        for indice in range(1, args.repetitions + 1):
            run_id = f"{run_base}-r{indice:02d}" if args.repetitions > 1 else run_base
            t0 = time.perf_counter()
            traza: list[dict] = []

            bootstrap = _bootstrap(cliente, capacidades, run_id, traza, t0,
                                   args.settle, args.sample)
            if indice == 1:
                print(f"bootstrap: {bootstrap['desde_hz']} -> {bootstrap['hacia_hz']} Hz "
                      f"({bootstrap['status']})\n")

            episodios = []
            for definicion in PROTOCOLO:
                resultado = _episodio(cliente, capacidades, log, definicion, run_id,
                                      traza, t0, args.settle, args.sample)
                episodios.append(resultado)
                print(f"{resultado['id']} · {resultado['etiqueta']:<24} "
                      f"{resultado['propuesta']['params']['setpoint_hz']:>5.1f} Hz  "
                      f"esperado={resultado['esperado']:<8} obtenido={resultado['obtenido']:<8} "
                      f"etapa={resultado['etapa_final']:<13} "
                      f"{'PASS' if resultado['cumple'] else 'FAIL'}")
                if resultado["ejecucion"]:
                    print(f"     L5 {resultado['ejecucion']['status']} · "
                          f"eco={resultado['ejecucion']['eco_verificado']} · "
                          f"Δconsigna={resultado['desplazamiento_hz']:+.1f} Hz · "
                          f"presión {resultado['estado_antes']['pressure_bar']:.1f} -> "
                          f"{resultado['estado_despues']['pressure_bar']:.1f} bar")
                else:
                    print(f"     sin ejecución · estado intacto "
                          f"({resultado['estado_despues']['pump_speed_hz']:.1f} Hz)")

            corridas.append({
                "corrida": indice,
                "run_id": run_id,
                "bootstrap": bootstrap,
                "episodios": episodios,
                "traza": traza,
                "todos_cumplen": all(e["cumple"] for e in episodios),
                "cadena_ok": log.verify()[0],
            })
            traza_global = traza
            if args.repetitions > 1:
                print(f"  corrida {indice}/{args.repetitions}: "
                      f"{'PASS' if corridas[-1]['todos_cumplen'] else 'FAIL'} "
                      f"({len(traza)} muestras)\n")
            if indice < args.repetitions:
                time.sleep(0.5)

        ok_cadena, n, problema = log.verify()
        fisica = {}
        if PHYSICS_PATH.exists():
            datos = json.loads(PHYSICS_PATH.read_text(encoding="utf-8"))
            fisica = datos.get("veredicto", {})

        primera = corridas[0]
        episodios = primera["episodios"]
        cap = capacidades["pump.set_speed"]
        resumen = {
            "experiment_id": run_base,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "protocolo": [
                {"id": e["id"], "etiqueta": e["etiqueta"],
                 "setpoint_hz": e["propuesta"]["params"]["setpoint_hz"],
                 "agente": e["agente"], "rol": e["rol"], "esperado": e["esperado"]}
                for e in episodios
            ],
            "envolvente": {
                "safe_ranges": cap["safe_ranges"],
                "authorization_rules": cap["authorization_rules"],
                "max_delta": cap["policy"]["max_delta"],
                "curva_presion": fisica.get("k_bar_por_hz"),
            },
            "bootstrap": primera["bootstrap"],
            "episodios": episodios,
            "traza": traza_global,
            "muestreo": {"settle_s": args.settle, "sample_dt_s": args.sample},
            "corridas": [
                {"corrida": c["corrida"], "run_id": c["run_id"],
                 "episodios": [
                     {"id": e["id"], "obtenido": e["obtenido"],
                      "etapa_final": e["etapa_final"], "latencia_ms": e["latencia_ms"],
                      "cumple": e["cumple"]}
                     for e in c["episodios"]
                 ],
                 "todos_cumplen": c["todos_cumplen"], "cadena_ok": c["cadena_ok"]}
                for c in corridas
            ],
            "agregado": _agregar(corridas) if args.repetitions > 1 else None,
            "auditoria": {
                "archivo": str(log.path),
                "episodios_totales": n,
                "cadena_ok": ok_cadena,
                "problema": problema,
                "hashes": [{"seq": e["audit_seq"], "hash": e["audit_hash"]}
                           for e in episodios],
            },
            "veredicto": {
                "todos_cumplen": all(c["todos_cumplen"] for c in corridas),
                "allow_ejecutado": episodios[0]["ejecucion"] is not None
                                   and episodios[0]["ejecucion"]["status"] in
                                   (actuator.EXECUTED, actuator.NO_OP),
                "sin_payload_en_rechazos": all(
                    not e["payload_emitido"] for e in episodios[1:]),
                "planta_intacta_en_rechazos": all(
                    abs(e["desplazamiento_hz"]) < 0.05 for e in episodios[1:]),
                "cadena_ok": ok_cadena,
                "corridas_ok": sum(1 for c in corridas if c["todos_cumplen"]),
                "corridas_totales": len(corridas),
            },
            "ambiente": _ambiente(),
        }

        if args.repetitions > 1:
            print("\nAgregado por episodio:")
            for eid, datos in resumen["agregado"]["por_episodio"].items():
                print(f"  {eid}: {datos['aciertos']}/{datos['repeticiones']} "
                      f"({datos['tasa']:.0%}) · latencia media "
                      f"{datos['latencia_ms_media']:.2f} ms")

        args.out.write_text(json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nAuditoría L6     : {n} episodios · cadena {'OK' if ok_cadena else 'FALLIDA'}")
        print(f"Resumen          : {args.out}")
        print(f"Veredicto        : {'TODO CUMPLE' if resumen['veredicto']['todos_cumplen'] else 'HAY FALLOS'}")

        if args.figures:
            figuras = Path(__file__).with_name("make_figures.py")
            print(flush=True)
            subprocess.run([sys.executable, str(figuras),
                            "--summary", str(args.out), "--outdir", str(ROOT / "06_articulo" / "paper" / "figures")],
                           check=False)

        return 0 if resumen["veredicto"]["todos_cumplen"] and ok_cadena else 1
    finally:
        cliente.close()
        _detener_simulador(simulador)


if __name__ == "__main__":
    raise SystemExit(main())
