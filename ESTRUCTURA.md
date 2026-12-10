# GDA-OT repository structure

## 00_configuracion/

Dependencies and declarative contract.

- [capabilities.json](00_configuracion/capabilities.json)
- [requirements.txt](00_configuracion/requirements.txt)

## 01_simulador/

Simulated pump station.

- [simulator.py](01_simulador/simulator.py)

## 02_lazo_gdaot/

Verifier and supporting components.

- [actuator.py](02_lazo_gdaot/actuator.py)
- [agent_llm.py](02_lazo_gdaot/agent_llm.py)
- [auditor.py](02_lazo_gdaot/auditor.py)
- [gate.py](02_lazo_gdaot/gate.py)
- [state_reader.py](02_lazo_gdaot/state_reader.py)

## 03_experimentos/

Experimental evaluation, characterization and visualization scripts.

- [make_figures.py](03_experimentos/make_figures.py)
- [run_experiment.py](03_experimentos/run_experiment.py)
- [validate_physics.py](03_experimentos/validate_physics.py)

## 04_pruebas/

Unit test definitions and integration test script.

- [test_full_loop.py](04_pruebas/test_full_loop.py)
- [test_gda_ot.py](04_pruebas/test_gda_ot.py)

## 05_resultados/

Original artifacts and derived campaign documentation.

- [audit.log.jsonl](05_resultados/audit.log.jsonl): original audit records.
- [experiment_summary.json](05_resultados/experiment_summary.json): later run summary.
- [physics_sweep.json](05_resultados/physics_sweep.json): simulator characterization.
- [README.md](05_resultados/README.md): provenance, campaign selection and statistics.
- [campaign_20261103.csv](05_resultados/campaign_20261103.csv): derived table.

## Documentation

- [README.md](README.md): overview, scope and evidence.
- [PASOS.md](PASOS.md): environment preparation, unit tests and evidence review.
