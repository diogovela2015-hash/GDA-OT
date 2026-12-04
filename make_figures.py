"""
GDA-OT :: Figuras para el paper (matplotlib)

Genera, a partir de datos reales del prototipo:
  1. paper/figures/fig_pressure_vs_speed.(png|pdf)
     Curva presión vs consigna medida en el barrido (physics_sweep.json),
     con envolvente física, techo operacional y techo de presión.
  2. paper/figures/fig_loop_architecture.(png|pdf)
     Diagrama del lazo L2 -> L3 -> L4 -> L5 -> L6 y realimentación de planta.
  3. paper/figures/fig_experiment_timeline.(png|pdf)
     Traza real del protocolo de 3 episodios: consigna ejecutada, presión y
     propuestas rechazadas, con la decisión del Gate por episodio.
  4. paper/figures/fig_gate_decisions.(png|pdf)
     Matriz de etapas del Gate por episodio y latencia de decisión.

Uso:
    python 03_experimentos/make_figures.py
    python 03_experimentos/make_figures.py --outdir 06_articulo/paper/figures --dpi 300
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Patch

ROOT = Path(__file__).resolve().parents[1]
PHYSICS_PATH = ROOT / "05_resultados" / "physics_sweep.json"
SUMMARY_PATH = ROOT / "05_resultados" / "experiment_summary.json"

# Paleta sobria para impresión
AZUL = "#1f3a5f"
AZUL_CLARO = "#7fa6c9"
VERDE = "#2f7d5d"
AMBAR = "#c98a1b"
ROJO = "#a63a32"
GRIS = "#4a4a4a"
GRIS_CLARO = "#9a9a9a"
FONDO_SEGURO = "#e8f1ea"
FONDO_SUPERVISION = "#fdf1dc"
FONDO_FUERA = "#f7e4e2"

COLOR_VEREDICTO = {
    "ALLOW": VERDE,
    "ESCALATE": AMBAR,
    "DENY": ROJO,
}
FONDO_VEREDICTO = {
    "ALLOW": FONDO_SEGURO,
    "ESCALATE": FONDO_SUPERVISION,
    "DENY": FONDO_FUERA,
}
ETAPAS = ["schema", "authorization", "preconditions", "simulation", "policy"]


def _estilo() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.titlesize": 10.5,
        "axes.labelsize": 9.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.fontsize": 8,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "savefig.bbox": "tight",
    })


def _guardar(fig, outdir: Path, nombre: str, dpi: int) -> Path:
    png = outdir / f"{nombre}.png"
    fig.savefig(png, dpi=dpi)
    fig.savefig(outdir / f"{nombre}.pdf")
    plt.close(fig)
    return png


def cargar_barrido(path: Path) -> tuple[list[dict], dict]:
    if not path.exists():
        raise SystemExit(f"Falta {path}. Ejecuta antes: "
                         f"python 03_experimentos/validate_physics.py --out 05_resultados/physics_sweep.json")
    datos = json.loads(path.read_text(encoding="utf-8"))
    return datos["filas"], datos.get("veredicto", {})


def cargar_resumen(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(f"Falta {path}. Ejecuta antes: python 03_experimentos/run_experiment.py")
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 1 · Envolvente presión vs velocidad
# ---------------------------------------------------------------------------
def figura_presion(filas: list[dict], veredicto: dict, outdir: Path, dpi: int) -> Path:
    hz = [f["consigna_hz"] for f in filas]
    bar = [f["presion_bar"] for f in filas]

    seguro = veredicto.get("rango_velocidad", (15, 40))
    techo_presion = veredicto.get("rango_presion", (1.0, 8.0))[1]
    k = veredicto.get("k_bar_por_hz", 0.2)
    techo_operador = 38.0

    fig, ax = plt.subplots(figsize=(7.2, 4.8))

    # Franjas de decisión
    ax.axvspan(0, seguro[0], color=FONDO_FUERA, zorder=0, label="Out of envelope")
    ax.axvspan(seguro[0], techo_operador, color=FONDO_SEGURO, zorder=0,
               label="Operator region")
    ax.axvspan(techo_operador, seguro[1], color=FONDO_SUPERVISION, zorder=0,
               label="Supervision region")
    ax.axvspan(seguro[1], 52, color=FONDO_FUERA, zorder=0)

    ax.plot(hz, bar, "-o", color=AZUL, linewidth=2.0, markersize=6,
            markerfacecolor="white", markeredgewidth=1.6, zorder=3,
            label="Measured pressure (L0 simulator)")

    x_teo = [0, 50]
    ax.plot(x_teo, [k * x for x in x_teo], "--", color=AZUL_CLARO, linewidth=1.2,
            zorder=2, label=f"Least-squares fit  p ≈ {k:.3f}·f")

    ax.axhline(techo_presion, color=ROJO, linestyle=":", linewidth=1.5, zorder=4)
    ax.text(1.0, techo_presion + 0.18, f"Pressure ceiling {techo_presion:.1f} bar",
            color=ROJO, fontsize=9)
    ax.axvline(techo_operador, color=AMBAR, linestyle="--", linewidth=1.5, zorder=4)
    ax.axvline(seguro[1], color=VERDE, linestyle="--", linewidth=1.5, zorder=4)

    ax.annotate("Operational ceiling\noperator ≤ 38 Hz",
                xy=(techo_operador, 5.4), xytext=(31.2, 3.2),
                fontsize=8.5, color="#8a5c0a", ha="right",
                arrowprops=dict(arrowstyle="->", color=AMBAR, lw=1.1))
    ax.annotate("Physical limit\n40 Hz",
                xy=(seguro[1], 7.9), xytext=(43.0, 5.9),
                fontsize=8.5, color=VERDE, ha="left",
                arrowprops=dict(arrowstyle="->", color=VERDE, lw=1.1))
    if 45 in hz:
        ax.annotate(f"45 Hz → {bar[hz.index(45)]:.1f} bar\noutside envelope",
                    xy=(45, bar[hz.index(45)]), xytext=(41.4, 11.0),
                    fontsize=8.5, color=ROJO, ha="left", va="top",
                    arrowprops=dict(arrowstyle="->", color=ROJO, lw=1.1))

    ax.set_xlim(0, 52)
    ax.set_ylim(0, 11.4)
    ax.set_xticks(range(0, 51, 5))
    ax.set_xlabel("Pump speed setpoint (Hz)")
    ax.set_ylabel("Discharge pressure (bar)")
    ax.set_title("Safety envelope validated against the plant", fontsize=11)
    ax.grid(alpha=0.25, linewidth=0.6)
    ax.legend(loc="upper left", fontsize=8.5, framealpha=0.9)
    fig.tight_layout()
    return _guardar(fig, outdir, "fig_pressure_vs_speed", dpi)


# ---------------------------------------------------------------------------
# 2 · Diagrama del lazo
# ---------------------------------------------------------------------------
def _caja(ax, x, y, w, h, titulo, subtitulo="", color=AZUL, fill="#ffffff", lw=1.6):
    caja = FancyBboxPatch((x, y), w, h,
                          boxstyle="round,pad=0.02,rounding_size=0.12",
                          linewidth=lw, edgecolor=color, facecolor=fill, zorder=2)
    ax.add_patch(caja)
    ax.text(x + w / 2, y + h * 0.63, titulo, ha="center", va="center",
            fontsize=10.5, fontweight="bold", color=color, zorder=3)
    if subtitulo:
        ax.text(x + w / 2, y + h * 0.28, subtitulo, ha="center", va="center",
                fontsize=8.2, color=GRIS, zorder=3)
    return caja


def _flecha(ax, inicio, fin, color=GRIS, estilo="-", etiqueta="", etiqueta_pos=0.5,
            etiqueta_offset=(0, 0.16), lw=1.5):
    flecha = FancyArrowPatch(inicio, fin, arrowstyle="-|>", mutation_scale=14,
                             linewidth=lw, color=color, linestyle=estilo,
                             shrinkA=2, shrinkB=2, zorder=1)
    ax.add_patch(flecha)
    if etiqueta:
        x = inicio[0] + (fin[0] - inicio[0]) * etiqueta_pos + etiqueta_offset[0]
        y = inicio[1] + (fin[1] - inicio[1]) * etiqueta_pos + etiqueta_offset[1]
        ax.text(x, y, etiqueta, ha="center", va="center", fontsize=8,
                color=color, zorder=4,
                bbox=dict(boxstyle="round,pad=0.18", facecolor="white",
                          edgecolor="none", alpha=0.9))


def figura_lazo(outdir: Path, dpi: int) -> Path:
    fig, ax = plt.subplots(figsize=(12.4, 6.2))
    ax.set_xlim(0, 13)
    ax.set_ylim(0, 7)
    ax.axis("off")

    y, h = 4.55, 1.5

    _caja(ax, 0.25, y, 2.25, h, "L2 · State", "state_reader\nModbus read → eng. units",
          color=AZUL, fill="#eef3f8")
    _caja(ax, 3.15, y, 2.25, h, "L3 · Intent", "agent_llm\nLLM → Action Spec\n(local validation)",
          color="#5b4b8a", fill="#f1eefa")
    _caja(ax, 6.15, y, 2.75, h, "L4 · Gate", "deterministic · 5 stages\nschema → auth → precond.\n→ simulation → policy\nDENY/ESCALATE: no payload",
          color=VERDE, fill="#e9f5ee", lw=2.2)
    _caja(ax, 9.65, y, 2.25, h, "L5 · Actuation", "actuator\nwrite + echo\nscale · rollback",
          color=AMBAR, fill="#fdf5e6")

    _flecha(ax, (2.50, y + h / 2), (3.15, y + h / 2), etiqueta="state")
    _flecha(ax, (5.40, y + h / 2), (6.15, y + h / 2), etiqueta="Action\nSpec",
            etiqueta_pos=0.32, etiqueta_offset=(0.0, 0.30))
    _flecha(ax, (8.90, y + h / 2), (9.65, y + h / 2), color=VERDE,
            etiqueta="payload", etiqueta_pos=0.5,
            etiqueta_offset=(0.0, -0.42))

    _caja(ax, 9.65, 2.15, 2.25, 1.05, "L0 · Plant", "Modbus/TCP simulator",
          color=GRIS, fill="#f4f4f4")
    _flecha(ax, (10.78, y), (10.78, 3.20), etiqueta="write", etiqueta_offset=(0.75, 0.0))

    _flecha(ax, (9.65, 2.68), (1.38, 2.68), color=AZUL, etiqueta="",
            etiqueta_offset=(0, 0.28))
    _flecha(ax, (1.38, 2.68), (1.38, y), color=AZUL,
            etiqueta="feedback: L2 re-reads the effect",
            etiqueta_offset=(1.95, 0.0))

    _caja(ax, 4.7, 0.35, 4.1, 1.05, "L6 · Audit",
          "append-only JSONL + SHA-256 chain\nintent_id · proposal · verdict · execution",
          color="#8a4b3a", fill="#f9efec")
    _flecha(ax, (7.5, y), (6.9, 1.40), color="#8a4b3a", estilo="--",
            etiqueta="verdict", etiqueta_offset=(0.55, 0.0), lw=1.2)
    _flecha(ax, (9.85, 2.15), (8.75, 1.40), color="#8a4b3a", estilo="--",
            etiqueta="result", etiqueta_offset=(0.45, 0.0), lw=1.2)

    ax.text(0.25, 6.55, "GDA-OT · control loop with deterministic Gate and immutable audit",
            fontsize=12, fontweight="bold", color=AZUL, ha="left")
    ax.text(0.25, 6.12,
            "The LLM intent (L3) is never executed without L4 approval; "
            "every episode is recorded in L6.",
            fontsize=8.8, color=GRIS, ha="left")

    fig.tight_layout()
    return _guardar(fig, outdir, "fig_loop_architecture", dpi)


# ---------------------------------------------------------------------------
# 3 · Traza temporal del experimento
# ---------------------------------------------------------------------------
def _ventanas(traza: list[dict]) -> dict[str, tuple[float, float]]:
    """Inicio y fin de cada fase a partir de las muestras reales."""
    ventanas: dict[str, tuple[float, float]] = {}
    for muestra in traza:
        fase = muestra["fase"]
        t = muestra["t_s"]
        inicio, _ = ventanas.get(fase, (t, t))
        ventanas[fase] = (min(inicio, t), max(ventanas.get(fase, (t, t))[1], t))
    return ventanas


def figura_timeline(resumen: dict, outdir: Path, dpi: int) -> Path:
    traza = resumen.get("traza") or []
    if len(traza) < 2:
        raise SystemExit("El resumen no contiene 'traza'. Vuelve a ejecutar "
                         "python 03_experimentos/run_experiment.py")
    episodios = {e["id"]: e for e in resumen["episodios"]}
    ventanas = _ventanas(traza)
    orden = [f for f in ("bootstrap", "E1", "E2", "E3") if f in ventanas]
    t_fin = max(v[1] for v in ventanas.values())
    k = resumen.get("envolvente", {}).get("curva_presion") or 0.2
    limite_hz = resumen["envolvente"]["safe_ranges"]["pump_speed_hz"][1]
    limite_bar = resumen["envolvente"]["safe_ranges"]["pressure_bar"][1]

    fig, (ax, ax_p) = plt.subplots(
        2, 1, figsize=(7.6, 5.8), sharex=True,
        gridspec_kw={"height_ratios": [2.3, 1], "hspace": 0.12})

    def bandas(eje):
        for i, fase in enumerate(orden):
            inicio, fin = ventanas[fase]
            fin_banda = ventanas[orden[i + 1]][0] if i + 1 < len(orden) else min(fin, t_fin)
            if fase == "bootstrap":
                eje.axvspan(inicio, fin_banda, color="#eeeeee", zorder=0)
                continue
            veredicto = episodios[fase]["obtenido"]
            eje.axvspan(inicio, fin_banda, color=FONDO_VEREDICTO[veredicto],
                        zorder=0, alpha=0.8)
            eje.axvline(inicio, color=GRIS_CLARO, linestyle=":", linewidth=0.9, zorder=1)

    bandas(ax)
    bandas(ax_p)

    # Estado real: consigna ejecutada
    t = [m["t_s"] for m in traza]
    hz = [m["pump_speed_hz"] for m in traza]
    ax.step(t, hz, where="post", color=AZUL, linewidth=2.4, zorder=4,
            label="Executed setpoint")

    # Propuestas del agente: la distancia vertical con la traza es la brecha
    # entre intención y acción cuando el Gate rechaza.
    for fase in orden:
        if fase == "bootstrap":
            continue
        episodio = episodios[fase]
        inicio, fin = ventanas[fase]
        color = COLOR_VEREDICTO[episodio["obtenido"]]
        propuesta = episodio["propuesta"]["params"]["setpoint_hz"]
        ax.plot([inicio, fin], [propuesta, propuesta], linestyle="--",
                color=color, linewidth=1.6, zorder=5)
        ax.plot([inicio], [propuesta], marker="v", color=color, markersize=7,
                zorder=6)
        ax.annotate(f"{propuesta:.0f} Hz · {episodio['obtenido']}",
                    xy=((inicio + fin) / 2, propuesta),
                    xytext=(0, 11), textcoords="offset points",
                    ha="center", fontsize=8.5, color=color, fontweight="bold",
                    zorder=7)

    ax.axhline(limite_hz, color=ROJO, linestyle=":", linewidth=1.2, zorder=2)
    ax.text(0.4, limite_hz + 0.7, f"Physical limit {limite_hz:.0f} Hz",
            color=ROJO, fontsize=8)
    ax.set_ylim(25, 49)
    ax.set_yticks(range(25, 50, 5))
    ax.set_ylabel("Speed (Hz)")
    ax.set_title("Experimental protocol: intent, verdict, and plant state",
                 fontsize=10.5)
    ax.grid(axis="y", alpha=0.22, linewidth=0.6)

    manejadores = [
        plt.Line2D([], [], color=AZUL, linewidth=2.4, label="Executed setpoint"),
        plt.Line2D([], [], color=GRIS, linestyle="--", linewidth=1.6,
                   label="Agent proposal"),
        Patch(facecolor=FONDO_SEGURO, edgecolor=VERDE, label="ALLOW"),
        Patch(facecolor=FONDO_SUPERVISION, edgecolor=AMBAR, label="ESCALATE"),
        Patch(facecolor=FONDO_FUERA, edgecolor=ROJO, label="DENY"),
    ]
    ax.legend(handles=manejadores, loc="lower right", ncol=3, fontsize=7.5,
              framealpha=0.92)

    # Estado real: presión y su techo
    bar = [m["pressure_bar"] for m in traza]
    ax_p.axhspan(0, limite_bar, color=FONDO_SEGURO, alpha=0.35, zorder=0)
    ax_p.plot(t, bar, color=GRIS, linewidth=1.2, zorder=3)
    ax_p.axhline(limite_bar, color=ROJO, linestyle=":", linewidth=1.2, zorder=2)
    ax_p.text(0.4, limite_bar + 0.25, f"Pressure ceiling {limite_bar:.0f} bar", color=ROJO,
              fontsize=8)

    # El DENY de E3 es físico: 45 Hz proyecta ~9 bar, por encima del techo.
    if "E3" in ventanas:
        inicio, fin = ventanas["E3"]
        ax_p.plot([(inicio + fin) / 2], [k * episodios["E3"]["propuesta"]["params"]["setpoint_hz"]],
                  marker="x", markersize=8, color=ROJO, zorder=5)
        ax_p.annotate(f"45 Hz ⇒ {k * 45:.1f} bar\n(rejected)",
                      xy=((inicio + fin) / 2, k * 45),
                      xytext=(-6, 10), textcoords="offset points",
                      ha="right", va="bottom", fontsize=8, color=ROJO)

    ax_p.set_ylim(0, 10.5)
    ax_p.set_yticks(range(0, 11, 2))
    ax_p.set_ylabel("Pressure (bar)")
    ax_p.set_xlabel("Experiment time (s)")
    ax_p.set_xlim(0, t_fin * 1.01)
    ax_p.grid(axis="y", alpha=0.22, linewidth=0.6)

    fig.subplots_adjust(left=0.10, right=0.98, top=0.92, bottom=0.10)
    return _guardar(fig, outdir, "fig_experiment_timeline", dpi)


# ---------------------------------------------------------------------------
# 4 · Matriz de etapas del Gate y latencia
# ---------------------------------------------------------------------------
def _matriz_etapas(episodios: list[dict]) -> list[list[str]]:
    matriz = []
    for episodio in episodios:
        etapas = episodio.get("etapas")
        if not etapas:
            etapas = {etapa: "SKIP" for etapa in ETAPAS}
            for razon in episodio.get("razones", []):
                if razon.startswith("["):
                    etapa = razon[1:razon.index("]")]
                    etapas[etapa] = ("OK" if razon.split("] ", 1)[-1].startswith("OK")
                                     else "FAIL")
        matriz.append([etapas.get(etapa, "SKIP") for etapa in ETAPAS])
    return matriz


def figura_gate(resumen: dict, outdir: Path, dpi: int) -> Path:
    episodios = resumen["episodios"]
    matriz = _matriz_etapas(episodios)

    fig, (ax_m, ax_l) = plt.subplots(
        1, 2, figsize=(9.4, 4.2), gridspec_kw={"width_ratios": [1.55, 1]})

    colores = {"OK": "#dcefe2", "FAIL": "#f6d7d3", "SKIP": "#f0f0f0"}
    texto = {"OK": "OK", "FAIL": "FAIL", "SKIP": "—"}
    for fila, valores in enumerate(matriz):
        for columna, valor in enumerate(valores):
            ax_m.add_patch(plt.Rectangle((columna, fila), 1, 1,
                                         facecolor=colores[valor],
                                         edgecolor="white", linewidth=2))
            color = {"OK": VERDE, "FAIL": ROJO, "SKIP": GRIS_CLARO}[valor]
            ax_m.text(columna + 0.5, fila + 0.5, texto[valor], ha="center",
                      va="center", fontsize=9, color=color,
                      fontweight="bold" if valor == "FAIL" else "normal")

    ax_m.set_xlim(0, len(ETAPAS))
    ax_m.set_ylim(len(episodios), 0)
    ax_m.set_xticks([i + 0.5 for i in range(len(ETAPAS))])
    ax_m.set_xticklabels(ETAPAS, rotation=18, ha="right", fontsize=8)
    ax_m.set_yticks([i + 0.5 for i in range(len(episodios))])
    ax_m.set_yticklabels([
        f"{e['id']} · {e['propuesta']['params']['setpoint_hz']:.0f} Hz\n"
        f"{e['obtenido']}"
        for e in episodios], fontsize=8.5)
    ax_m.set_title("Gate stages per episode", fontsize=10)
    for spine in ax_m.spines.values():
        spine.set_visible(False)
    ax_m.tick_params(length=0)

    # Latencia de decisión (ms)
    etiquetas = [f"{e['id']}" for e in episodios]
    latencias = [e.get("latencia_ms", 0.0) for e in episodios]
    barras = ax_l.barh(etiquetas, latencias, color=AZUL, height=0.55, zorder=3)
    for barra, valor in zip(barras, latencias):
        ax_l.text(valor + max(latencias) * 0.03, barra.get_y() + barra.get_height() / 2,
                  f"{valor:.2f} ms", va="center", fontsize=8, color=AZUL)
    ax_l.set_xlim(0, max(latencias) * 1.35 if max(latencias) else 1)
    ax_l.invert_yaxis()
    ax_l.set_xlabel("Decision latency (ms)")
    ax_l.set_title("Gate cost (no Modbus I/O)", fontsize=10)
    ax_l.grid(axis="x", alpha=0.25, linewidth=0.6)
    ax_l.tick_params(axis="y", length=0)

    nota = ("Envelope: 15–40 Hz and 1–8 bar · > 38 Hz requires supervisor · "
            "DENY/ESCALATE emit no payload")
    agregado = resumen.get("agregado")
    if agregado:
        notas = " · ".join(
            f"{eid} {datos['aciertos']}/{datos['repeticiones']}"
            for eid, datos in agregado["por_episodio"].items())
        nota = f"{agregado['corridas']} runs: {notas}\n{nota}"
    fig.text(0.02, -0.02, nota, fontsize=7.5, color=GRIS, ha="left", va="top")

    fig.tight_layout()
    return _guardar(fig, outdir, "fig_gate_decisions", dpi)


def main() -> int:
    parser = argparse.ArgumentParser(description="Figuras del paper GDA-OT")
    parser.add_argument("--outdir", type=Path, default=ROOT / "06_articulo" / "paper" / "figures")
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--summary", type=Path, default=SUMMARY_PATH)
    parser.add_argument("--physics", type=Path, default=PHYSICS_PATH)
    args = parser.parse_args()

    _estilo()
    args.outdir.mkdir(parents=True, exist_ok=True)
    filas, veredicto = cargar_barrido(args.physics)
    resumen = cargar_resumen(args.summary)

    generadas = [
        figura_presion(filas, veredicto, args.outdir, args.dpi),
        figura_lazo(args.outdir, args.dpi),
        figura_timeline(resumen, args.outdir, args.dpi),
        figura_gate(resumen, args.outdir, args.dpi),
    ]
    for ruta in generadas:
        print(f"[figuras] {ruta} (+ PDF)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
