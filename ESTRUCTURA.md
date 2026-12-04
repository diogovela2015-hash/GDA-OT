# Estructura del proyecto GDA-OT

El repositorio contiene el software, las pruebas, la documentación técnica y los registros experimentales de la investigación.

## `00_configuracion/`

Dependencias y contrato declarativo.

- [capabilities.json](00_configuracion/capabilities.json)
- [requirements.txt](00_configuracion/requirements.txt)

## `01_simulador/`

Representación de la estación de bombeo simulada.

- [simulator.py](01_simulador/simulator.py)

## `02_lazo_gdaot/`

Componentes del verificador determinista.

- [actuator.py](02_lazo_gdaot/actuator.py)
- [agent_llm.py](02_lazo_gdaot/agent_llm.py)
- [auditor.py](02_lazo_gdaot/auditor.py)
- [gate.py](02_lazo_gdaot/gate.py)
- [state_reader.py](02_lazo_gdaot/state_reader.py)

## `03_experimentos/`

Evaluación, caracterización y visualización.

- [make_figures.py](03_experimentos/make_figures.py)
- [run_experiment.py](03_experimentos/run_experiment.py)
- [validate_physics.py](03_experimentos/validate_physics.py)

## `04_pruebas/`

Pruebas unitarias y de integración.

- [test_full_loop.py](04_pruebas/test_full_loop.py)
- [test_gda_ot.py](04_pruebas/test_gda_ot.py)

## `05_resultados/`

Registros y datos experimentales.

- [audit.log.jsonl](05_resultados/audit.log.jsonl)
- [experiment_summary.json](05_resultados/experiment_summary.json)
- [physics_sweep.json](05_resultados/physics_sweep.json)

## Documentación

- [README.md](README.md): descripción, objetivo y alcance.
- [PASOS.md](PASOS.md): configuración, pruebas unitarias y consulta de registros.
