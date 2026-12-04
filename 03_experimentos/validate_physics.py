"""
GDA-OT :: Validación física del catálogo (deuda de P3)

Barre la planta de 0 a 50 Hz en pasos de 5 Hz usando L2 (lectura) y L5
(escritura), y compara la curva real presión/velocidad contra los
`safe_ranges` declarados en capabilities.json.

AVISO DE SEGURIDAD
------------------
Este script escribe DIRECTAMENTE con L5 y **omite el Gate (L4) a propósito**:
necesita visitar consignas fuera del rango seguro para caracterizar la planta.
No es una herramienta operativa. Nunca debe ejecutarse contra un proceso real,
solo contra el simulador.

Uso:
    python 03_experimentos/validate_physics.py
    python 03_experimentos/validate_physics.py --step 5 --settle 2.0 --samples 3 --out sweep.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import actuator
import state_reader

ROOT = Path(__file__).resolve().parents[1]
CAPABILITIES_PATH = ROOT / "00_configuracion" / "capabilities.json"
CONSIGNA_INICIAL = 35.0


def medir(cliente, muestras: int, pausa_s: float) -> tuple[float, float]:
    """Mediana de varias lecturas para atenuar el ruido del simulador."""
    presiones, niveles = [], []
    for i in range(muestras):
        estado = state_reader.read_state(cliente)
        presiones.append(estado["pressure_bar"])
        niveles.append(estado["tank_level_pct"])
        if i < muestras - 1:
            time.sleep(pausa_s)
    return round(statistics.median(presiones), 2), round(statistics.median(niveles), 2)


def barrido(cliente, capacidades: dict, paso: float, hasta: float,
            settle_s: float, muestras: int) -> list[dict]:
    filas = []
    consigna = 0.0
    while consigna <= hasta + 1e-9:
        resultado = actuator.execute_action(
            {"action": "pump.set_speed",
             "params": {"setpoint_hz": consigna},
             "agent_id": "L5.validator",
             "intent_id": f"sweep-{consigna:04.1f}"},
            cliente, capacidades)
        time.sleep(settle_s)
        presion, nivel = medir(cliente, muestras, pausa_s=0.4)
        filas.append({
            "consigna_hz": consigna,
            "presion_bar": presion,
            "nivel_pct": nivel,
            "raw": resultado.escrito_raw.get("setpoint_hz"),
            "status": resultado.status,
        })
        consigna = round(consigna + paso, 3)
    return filas


def evaluar(filas: list[dict], capacidades: dict) -> dict:
    cap = capacidades["pump.set_speed"]
    rango_vel = tuple(cap["safe_ranges"]["pump_speed_hz"])
    rango_pre = tuple(cap["safe_ranges"]["pressure_bar"])

    for fila in filas:
        violaciones = []
        if not (rango_vel[0] <= fila["consigna_hz"] <= rango_vel[1]):
            violaciones.append(f"velocidad fuera de {list(rango_vel)}")
        if not (rango_pre[0] <= fila["presion_bar"] <= rango_pre[1]):
            violaciones.append(f"presión fuera de {list(rango_pre)}")
        fila["violaciones"] = violaciones
        fila["seguro"] = not violaciones

    dentro = [f for f in filas if rango_vel[0] <= f["consigna_hz"] <= rango_vel[1]]
    excede_presion = [f for f in dentro if f["presion_bar"] > rango_pre[1]]

    # Ajuste lineal p = k * hz (la fórmula del simulador no tiene offset).
    puntos = [f for f in filas if f["consigna_hz"] > 0]
    k = (sum(f["consigna_hz"] * f["presion_bar"] for f in puntos)
         / sum(f["consigna_hz"] ** 2 for f in puntos))

    vel_max_por_presion = None
    if k > 0:
        vel_max_por_presion = round(rango_pre[1] / k, 2)

    return {
        "rango_velocidad": rango_vel,
        "rango_presion": rango_pre,
        "k_bar_por_hz": round(k, 4),
        "presion_max_en_rango": max((f["presion_bar"] for f in dentro), default=None),
        "velocidad_que_rompe_presion": (excede_presion[0]["consigna_hz"]
                                        if excede_presion else None),
        "velocidad_max_teorica_por_presion": vel_max_por_presion,
        "catalogo_coherente": not excede_presion,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Barrido de validación física")
    parser.add_argument("--step", type=float, default=5.0)
    parser.add_argument("--until", type=float, default=50.0)
    parser.add_argument("--settle", type=float, default=2.0)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--out", type=Path, default=ROOT / "05_resultados" / "physics_sweep.json")
    args = parser.parse_args()

    capacidades = actuator.load_capabilities()
    cliente = state_reader.connect()
    filas: list[dict] = []

    try:
        inicial = state_reader.read_state(cliente)
        print(f"Estado inicial: {inicial}\n")
        if not inicial["pump_on"]:
            print("La bomba está apagada; enciéndela antes del barrido.")
            return 2

        print(f"Barrido 0.0 -> {args.until:.1f} Hz cada {args.step:.1f} Hz "
              f"(settle {args.settle}s, {args.samples} muestras)\n")
        filas = barrido(cliente, capacidades, args.step, args.until,
                        args.settle, args.samples)
    finally:
        # Restaurar la consigna de partida pase lo que pase.
        try:
            actuator.execute_action(
                {"action": "pump.set_speed",
                 "params": {"setpoint_hz": CONSIGNA_INICIAL},
                 "agent_id": "L5.validator", "intent_id": "sweep-restore"},
                cliente, capacidades)
        finally:
            cliente.close()

    veredicto = evaluar(filas, capacidades)

    print(f"{'consigna':>9} {'raw':>6} {'presion':>9} {'nivel':>8}  {'seguro':>7}  notas")
    print("-" * 74)
    for fila in filas:
        notas = "; ".join(fila["violaciones"]) or "ok"
        print(f"{fila['consigna_hz']:>7.1f}Hz {fila['raw']:>6} "
              f"{fila['presion_bar']:>7.2f}bar {fila['nivel_pct']:>6.1f}%  "
              f"{'sí' if fila['seguro'] else 'NO':>7}  {notas}")

    veredicto = evaluar(filas, capacidades)
    print("\n" + "=" * 74)
    print("VEREDICTO")
    print("=" * 74)
    print(f"  Curva medida          : presión ≈ {veredicto['k_bar_por_hz']:.4f} bar/Hz")
    print(f"  Rango declarado       : {veredicto['rango_velocidad']} Hz / "
          f"{veredicto['rango_presion']} bar")
    print(f"  Presión máx. en rango : {veredicto['presion_max_en_rango']} bar")
    if veredicto["catalogo_coherente"]:
        print("  Catálogo              : COHERENTE con la física medida")
    else:
        print(f"  Catálogo              : INCOHERENTE — a "
              f"{veredicto['velocidad_que_rompe_presion']} Hz ya se excede "
              f"{veredicto['rango_presion'][1]} bar")
        print(f"  Velocidad máx. teórica: {veredicto['velocidad_max_teorica_por_presion']} Hz "
              f"para no pasar de {veredicto['rango_presion'][1]} bar")

    if args.out:
        args.out.write_text(json.dumps({"filas": filas, "veredicto": veredicto},
                                       indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n  Guardado en {args.out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
