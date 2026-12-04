# GDA-OT: guía de configuración y consulta

El proyecto está destinado a la investigación en un entorno de simulación aislado. La evaluación reportada utiliza propuestas preprogramadas; la evaluación con un LLM local permanece pendiente.

## Requisitos

- Python 3.13, versión indicada en la documentación original.
- Dependencias especificadas en [requirements.txt](00_configuracion/requirements.txt).

## Preparación del entorno

Desde la raíz del repositorio, crea un entorno virtual e instala las dependencias.

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r 00_configuracion/requirements.txt
```

### Linux y macOS

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r 00_configuracion/requirements.txt
```

## Pruebas unitarias

Las pruebas unitarias comprueban el catálogo, las decisiones del verificador, la auditoría y otros componentes mediante datos de prueba. No requieren un equipo industrial real.

Windows (PowerShell):

```powershell
$env:PYTHONPATH = "$PWD/02_lazo_gdaot;$PWD/03_experimentos;$PWD/04_pruebas"
.\.venv\Scripts\python.exe -m pytest -q 04_pruebas/test_gda_ot.py
```

Linux y macOS:

```bash
export PYTHONPATH="$PWD/02_lazo_gdaot:$PWD/03_experimentos:$PWD/04_pruebas"
.venv/bin/python -m pytest -q 04_pruebas/test_gda_ot.py
```

La documentación original reporta 44 pruebas unitarias. Los resultados de una nueva ejecución deben comprobarse de forma independiente.

## Evidencia experimental

- [Registro de auditoría](05_resultados/audit.log.jsonl): propuestas, decisiones y resultados registrados.
- [Resumen de los experimentos](05_resultados/experiment_summary.json): resultados y métricas de las ejecuciones reportadas.
- [Caracterización del simulador](05_resultados/physics_sweep.json): datos del comportamiento de la planta simulada.

Los registros incluidos constituyen la evidencia experimental de referencia. Los scripts de experimentación pueden generar o modificar archivos de resultados; las nuevas ejecuciones deben realizarse en una copia de trabajo separada para preservar la evidencia original.

## Generación de figuras

El script de visualización permite generar figuras a partir de los registros existentes, en un directorio de salida independiente del manuscrito.

Windows:

```powershell
.\.venv\Scripts\python.exe 03_experimentos/make_figures.py --outdir figuras
```

Linux y macOS:

```bash
.venv/bin/python 03_experimentos/make_figures.py --outdir figuras
```

Consulta [ESTRUCTURA.md](ESTRUCTURA.md) para conocer los componentes y archivos del repositorio.
