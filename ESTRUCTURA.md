# Estructura del proyecto GDA-OT

Las carpetas numeradas siguen el orden de ejecucion descrito en `PASOS.md`. Se omiten `.venv`, `__pycache__`, `.pytest_cache` y `.DS_Store`, que son artefactos generados.

```text
GDA-OT/
├── PASOS.md                 guia de configuracion y ejecucion
├── ESTRUCTURA.md            este inventario
├── 00_configuracion/        dependencias y contrato declarativo
├── 01_simulador/            planta Modbus/TCP simulada
├── 02_lazo_gdaot/           capas L2 a L6 del lazo de control
├── 03_experimentos/         protocolo, barrido fisico y figuras
├── 04_pruebas/              pruebas unitarias y de fuego
├── 05_resultados/           datos generados por las ejecuciones
├── 06_articulo/             paper IEEE y figuras
├── 07_documentacion/        notas, propuesta y plan de titulacion
├── .specify/                plantillas y flujos de Spec Kit
├── .opencode/               comandos y configuracion de OpenCode
├── .venv/                   entorno virtual de Python
└── .gitignore
```

## `00_configuracion/`

| Archivo | Contenido |
| --- | --- |
| `requirements.txt` | Dependencias fijadas, con notas sobre compatibilidad de pymodbus. |
| `capabilities.json` | Contrato de capacidades: esquema, unidades, `capabilities` (autoridad, rangos seguros, rollback) y `state_bindings` (mapeo de registros). Fuente declarativa de L1/L2. |

## `01_simulador/`

| Archivo | Contenido |
| --- | --- |
| `simulator.py` | Servidor Modbus/TCP en `127.0.0.1:5020`. Simula nivel, presion y consigna de velocidad de la estacion de bombeo. |

## `02_lazo_gdaot/`

| Archivo | Contenido |
| --- | --- |
| `state_reader.py` | Capa L2. Traduce registros Modbus a unidades de ingenieria segun `state_bindings`; convierte direcciones 1-based a 0-based. |
| `agent_llm.py` | Capa L3. Convierte el estado y el catalogo en una Action Specification. Backend `mock` determinista por defecto; tambien OpenRouter, DeepSeek y endpoints compatibles. |
| `gate.py` | Capa L4. Funcion pura: esquema, autoridad, precondiciones, proyeccion de un paso y politica. Devuelve ALLOW, DENY o ESCALATE con traza. |
| `actuator.py` | Capa L5. Ejecuta solo propuestas aprobadas: escala, escribe por Modbus, verifica el eco y captura estado previo para rollback. |
| `auditor.py` | Capa L6. Registro JSON Lines append-only con `prev_hash` y `hash` SHA-256 encadenados; `verify()` detecta manipulacion. |

## `03_experimentos/`

| Archivo | Contenido |
| --- | --- |
| `run_experiment.py` | Protocolo de tres episodios: E1 ALLOW a 35 Hz, E2 ESCALATE a 39 Hz con rol operator, E3 DENY a 45 Hz con rol supervisor. Levanta el simulador si hace falta. |
| `validate_physics.py` | Barrido de 0 a 50 Hz en pasos de 5 Hz contra la planta simulada. Omite el Gate a proposito: es caracterizacion, no operacion. |
| `make_figures.py` | Genera las figuras en PNG y PDF a partir de los datos medidos en `05_resultados/`. |

## `04_pruebas/`

| Archivo | Contenido |
| --- | --- |
| `test_gda_ot.py` | Pruebas unitarias pytest: integridad del catalogo, veredictos del Gate, actuador, auditoria y propuesta Mock. No requiere simulador. |
| `test_full_loop.py` | Prueba de fuego L2 a L6 contra el simulador, con control negativo y rollback. Requiere `python 01_simulador/simulator.py` activo. |

## `05_resultados/`

| Archivo | Contenido |
| --- | --- |
| `physics_sweep.json` | Filas del barrido fisico y veredicto sobre la envolvente declarada. |
| `experiment_summary.json` | Resumen del experimento: protocolo, envolvente, episodios, traza, muestreo, corridas, agregado, auditoria y veredicto. |
| `audit.log.jsonl` | Episodios auditados con propuesta, decision del Gate y resultado de ejecucion. Cadena SHA-256 encadenada. |

Los tres archivos se generan o se sobrescriben al ejecutar los pasos 5 y 6 de `PASOS.md`.

## `06_articulo/paper/`

| Archivo | Contenido |
| --- | --- |
| `paper_gda_ot.tex` | Fuente LaTeX del articulo IEEE, 7 paginas. Version vigente. |
| `paper_gda_ot.pdf` | PDF compilado. Autores: Diogo Alejandro Vela Macias y Alex Fernando Ricaurte Segovia. |
| `paper_gda_ot.aux`, `paper_gda_ot.log` | Archivos auxiliares de `pdflatex`. |
| `figures/fig_loop_architecture.*` | Diagrama del lazo L2 a L6 y realimentacion de planta. |
| `figures/fig_pressure_vs_speed.*` | Curva presion frente a consigna, con envolvente y techos. |
| `figures/fig_experiment_timeline.*` | Linea de tiempo del protocolo de tres episodios. |
| `figures/fig_gate_decisions.*` | Decisiones del Gate por episodio. |
| `archive/ieeetran-metodologia.tex` | Borrador temprano de metodologia. |
| `archive/ieeetran-cierre.tex` | Borrador temprano de cierre y conclusiones. |
| `archive/paper_gda_ot_2026-11-10.tex` | Copia historica del articulo al 10 de noviembre de 2026. |
| `archive/paper_gda_ot_8paginas_con_implications.tex` | Variante de 8 paginas con seccion de implicaciones. |

Las figuras existen en PNG y PDF. Para recompilar: `cd 06_articulo/paper && pdflatex -interaction=nonstopmode paper_gda_ot.tex`.

## `07_documentacion/`

| Archivo | Contenido |
| --- | --- |
| `notas/Anotaciones de tesis INDIN.txt` | Anotaciones de trabajo sobre la tesis. |
| `notas/metodologia-indin.md` | Desarrollo de la metodologia para INDIN. |
| `notas/resultados-indin.md` | Resultados y analisis preparados para el articulo. |
| `notas/cierre-indin.md` | Notas de cierre del trabajo. |
| `notas/ecosistema-ia.md` | Panorama del ecosistema de modelos y herramientas de IA. |
| `propuesta/Propuesta_Tema1.md` | Texto de la propuesta del tema. |
| `propuesta/Propuesta_Oficial_Tema1.docx`, `.pdf` | Version oficial de la propuesta en ambos formatos. |
| `propuesta/skills-lock.json` | Versiones fijadas de las habilidades usadas. |
| `titulacion/plan_titulacion_cuerpo.tex` | Fuente LaTeX del plan de titulacion. |
| `titulacion/plan_titulacion_vista_previa.pdf` | PDF de vista previa del plan. |
| `titulacion/plan_original.md`, `.pdf` | Borrador original del plan en ambos formatos. |
| `titulacion/exposicion_comite.md` | Guion de la exposicion ante el comite. |
| `titulacion/verificar_compilacion.tex` | Archivo minimo para comprobar la instalacion de LaTeX. |

## Herramientas en la raiz

`.specify/` contiene la configuracion de Spec Kit: `memory/constitution.md`, plantillas de especificaciones, planes, tareas y checklists, scripts bash y el registro de flujos. `.opencode/` contiene `opencode.json` y los comandos personalizados `speckit.*` y `chatgpt`. Existe una carpeta duplicada `.opencode/command/` con el comando `chatgpt.md`.

## Estado del repositorio

La carpeta no es un repositorio Git. No hay control de versiones activo; las copias historicas estan en `06_articulo/paper/archive/` y la documentacion de respaldo en `07_documentacion/`.
