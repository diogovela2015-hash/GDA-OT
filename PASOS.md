# GDA-OT: setup and evidence guide

This research prototype is intended for isolated simulation. The reported campaign uses scripted proposals; evaluation with a local LLM remains future work.

## Requirements

- Python 3.13 (the version family recorded in the later experimental summary).
- Dependencies listed in [requirements.txt](00_configuracion/requirements.txt).

## Environment preparation

From the repository root:

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r 00_configuracion/requirements.txt
```

### Linux and macOS

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r 00_configuracion/requirements.txt
```

## Unit tests

The repository contains 44 test definitions in [test_gda_ot.py](04_pruebas/test_gda_ot.py). These use test data to exercise the verifier and related components. Results must be established by a fresh execution in the chosen environment.

Windows (PowerShell):

```powershell
$env:PYTHONPATH = "$PWD/02_lazo_gdaot;$PWD/03_experimentos;$PWD/04_pruebas"
.\.venv\Scripts\python.exe -m pytest -q 04_pruebas/test_gda_ot.py
```

Linux and macOS:

```bash
export PYTHONPATH="$PWD/02_lazo_gdaot:$PWD/03_experimentos:$PWD/04_pruebas"
.venv/bin/python -m pytest -q 04_pruebas/test_gda_ot.py
```

## Reviewing the reported experiment

Use the [campaign evidence guide](05_resultados/README.md) and [derived campaign table](05_resultados/campaign_20261103.csv) to locate the original 15 episodes and reproduce the descriptive statistics.

The existing [experiment summary](05_resultados/experiment_summary.json) corresponds to a later three-episode run. It must not be substituted for the reported five-repetition campaign. Preserve original results; any new runs or figures should be kept in a separate working copy and identified as new evidence. Do not connect the prototype to physical industrial equipment.

See [ESTRUCTURA.md](ESTRUCTURA.md) and the [fixed manuscript revision](https://github.com/diogovela2015-hash/GDA-OT/tree/81c68db678912e21d3a5e5301c22f7b8365dcddd).
