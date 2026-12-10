# GDA-OT

Deterministic verifier for validating actions intended to originate from a local large language model (LLM) in a simulated industrial pump using Modbus/TCP.

## Overview

GDA-OT evaluates proposed control actions against a declarative contract before execution in a simulated environment. The verifier checks the action schema, authorization, preconditions, projected state and policy constraints. It returns ALLOW, DENY or ESCALATE, with decisions recorded for subsequent inspection.

## Research scope

The reported experiments use scripted proposals rather than a live local LLM, isolating the deterministic verifier from model variability. Evaluation with a local LLM and validation on physical equipment remain future work. This academic prototype is intended for isolated simulation and is not a certified industrial safety system.

## Repository structure

| Directory | Contents |
| --- | --- |
| [00_configuracion](00_configuracion/) | Dependencies and declarative contract |
| [01_simulador](01_simulador/) | Simulated pump station |
| [02_lazo_gdaot](02_lazo_gdaot/) | Verifier and supporting components |
| [03_experimentos](03_experimentos/) | Experimental and visualization scripts |
| [04_pruebas](04_pruebas/) | Automated test definitions |
| [05_resultados](05_resultados/) | Experimental records and derived documentation |

## Experimental evidence

The manuscript reports the campaign of 3 November 2026 (run identifier `exp-20261103T174104Z`): five repetitions, 15 episodes and 15/15 verdicts matching the recorded expectations. These observations describe the tested configuration only.

- [Campaign evidence and statistics](05_resultados/README.md)
- [Derived campaign table](05_resultados/campaign_20261103.csv)
- [Original audit log](05_resultados/audit.log.jsonl)
- [Original simulator characterization](05_resultados/physics_sweep.json)
- [Separate later experiment summary (24 November 2026)](05_resultados/experiment_summary.json)

Original experimental files are preserved unchanged.

## Reproducibility

- [Setup and test guide](PASOS.md)
- [Detailed repository structure](ESTRUCTURA.md)
- [Fixed source and evidence revision cited in the manuscript](https://github.com/diogovela2015-hash/GDA-OT/tree/81c68db678912e21d3a5e5301c22f7b8365dcddd)

The derived campaign table transcribes original audit records and does not represent new measurements.

## Academic information

**Author:** Diogo Alejandro Vela Macías  
**Academic supervisor:** Alex Fernando Ricaurte Segovia  
**Degree program:** Software Engineering  
**Institution:** Pontificia Universidad Católica del Ecuador, Manabí Campus  
**Location:** Portoviejo, Ecuador
