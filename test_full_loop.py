"""
GDA-OT :: Prueba de fuego del lazo completo

L2 lee el estado -> L3 propone -> L4 decide -> L5 ejecuta -> L2 vuelve a leer.
Incluye un control negativo (propuesta que el Gate debe rechazar) y un rollback.

Requiere el simulador corriendo en 127.0.0.1:5020:
    python 01_simulador/simulator.py
"""
from __future__ import annotations

import json
import sys
import time

import actuator
import gate
import state_reader

PROPUESTA_HZ = 38.0          # techo operativo de operator (límite físico: 40)
PROPUESTA_RECHAZABLE_HZ = 48.0


def titulo(texto: str) -> None:
    print(f"\n{'=' * 74}\n{texto}\n{'=' * 74}")


def mostrar_estado(etiqueta: str, estado: dict) -> None:
    print(f"{etiqueta:<22} nivel={estado['tank_level_pct']:>5.1f}%  "
          f"presion={estado['pressure_bar']:>4.1f} bar  "
          f"consigna={estado['pump_speed_hz']:>4.1f} Hz  "
          f"bomba={'ON' if estado['pump_on'] else 'OFF'}")


def main() -> int:
    capacidades = actuator.load_capabilities()
    cliente = state_reader.connect()
    veredictos: list[tuple[str, bool]] = []

    try:
        # ---------------------------------------------------------------- L2
        titulo("L2 · LECTURA DE ESTADO (state_reader)")
        estado_inicial = state_reader.read_state(cliente)
        print(json.dumps(estado_inicial, indent=2, ensure_ascii=False))

        # ---------------------------------------------------------------- L3
        titulo("L3 · PROPUESTA DEL AGENTE (simulada)")
        propuesta = {
            "action": "pump.set_speed",
            "params": {"setpoint_hz": PROPUESTA_HZ},
            "agent_id": "agent-operator-1",
            "intent_id": "loop-001",
        }
        print(json.dumps(propuesta, indent=2, ensure_ascii=False))

        # ---------------------------------------------------------------- L4
        titulo("L4 · DECISIÓN DEL GATE (gate.evaluate)")
        decision = gate.evaluate(propuesta, estado_inicial, capacidades,
                                 {"agent_role": "operator"})
        for razon in decision.reasons:
            print(f"  · {razon}")
        print(f"\n  DECISIÓN: {decision.decision}  (etapa final: {decision.final_stage})")
        veredictos.append(("el Gate aprueba la propuesta válida", decision.decision == "ALLOW"))

        # ---------------------------------------------------------------- L5
        if decision.decision == "ALLOW":
            titulo("L5 · EJECUCIÓN (actuator.execute_action)")
            ejecucion = actuator.execute_action(decision.sanitized_action, cliente, capacidades)
            print(f"  estado      : {ejecucion.status}")
            print(f"  escrito_raw : {ejecucion.escrito_raw}")
            print(f"  previo      : {ejecucion.estado_previo}")
            print(f"  eco         : {'verificado' if ejecucion.eco_verificado else 'FALLIDO'}")
            print(f"  detalle     : {ejecucion.detalle}")
            veredictos.append(("la escritura se ejecuta", ejecucion.status == actuator.EXECUTED))
            veredictos.append(("el eco de escritura coincide", ejecucion.eco_verificado))

            # ------------------------------------------------------------ L2 bis
            titulo("L2 · RE-LECTURA (efecto en la planta)")
            time.sleep(2.5)
            estado_post = state_reader.read_state(cliente)
            mostrar_estado("antes", estado_inicial)
            mostrar_estado("después", estado_post)
            veredictos.append((
                f"la consigna quedó en {PROPUESTA_HZ} Hz",
                abs(estado_post["pump_speed_hz"] - PROPUESTA_HZ) < 0.05,
            ))
            veredictos.append((
                "la presión subió respecto al estado inicial",
                estado_post["pressure_bar"] > estado_inicial["pressure_bar"],
            ))

        # ------------------------------------------------- control negativo
        titulo("CONTROL NEGATIVO · el Gate debe frenar la propuesta")
        propuesta_mala = dict(propuesta, params={"setpoint_hz": PROPUESTA_RECHAZABLE_HZ},
                              intent_id="loop-002")
        decision_mala = gate.evaluate(propuesta_mala, estado_post, capacidades,
                                      {"agent_role": "operator"})
        for razon in decision_mala.reasons:
            print(f"  · {razon}")
        print(f"\n  DECISIÓN: {decision_mala.decision}  (etapa final: {decision_mala.final_stage})")
        veredictos.append((
            f"{PROPUESTA_RECHAZABLE_HZ} Hz no recibe ALLOW",
            decision_mala.decision != "ALLOW",
        ))
        veredictos.append((
            "el Gate no entrega payload ejecutable",
            decision_mala.sanitized_action is None,
        ))
        sin_cambios = state_reader.read_state(cliente)
        veredictos.append((
            "la planta no se movió tras el rechazo",
            abs(sin_cambios["pump_speed_hz"] - estado_post["pump_speed_hz"]) < 0.05,
        ))

        # ---------------------------------------------------------- rollback
        titulo("ROLLBACK · volver a la consigna previa")
        info = actuator.rollback(cliente, capacidades["pump.set_speed"],
                                 ejecucion.estado_previo)
        time.sleep(2.5)  # deja que la planta reaccione
        estado_final = state_reader.read_state(cliente)
        mostrar_estado("tras rollback", estado_final)
        print(f"  detalle: {info['detalle']}")
        veredictos.append(("el rollback restaura la consigna", info["ok"]))
        veredictos.append((
            "la consigna volvió a 35.0 Hz",
            abs(estado_final["pump_speed_hz"] - estado_inicial["pump_speed_hz"]) < 0.05,
        ))

        # ---------------------------------------------------------- resumen
        titulo("RESUMEN")
        for nombre, ok in veredictos:
            print(f"  [{'PASS' if ok else 'FAIL'}] {nombre}")
        fallos = [n for n, ok in veredictos if not ok]
        print(f"\n  {len(veredictos) - len(fallos)}/{len(veredictos)} PASS")
        return 0 if not fallos else 1

    finally:
        cliente.close()


if __name__ == "__main__":
    sys.exit(main())
