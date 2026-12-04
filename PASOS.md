# GDA-OT: configuracion y ejecucion paso a paso

Ejecuta todos los comandos desde la raiz del proyecto. Las carpetas numeradas indican el orden del flujo.

## Paso 0. Verificar requisitos

Necesitas Python 3.13, `pdflatex` y los paquetes de `00_configuracion/requirements.txt`. El entorno ya existe en `.venv/`.

```bash
python3 --version
which pdflatex
```

## Paso 1. Activar entorno y fijar el PATH de modulos

Los modulos de las capas y los scripts de experimento viven en carpetas distintas. Este `export` permite que se importen entre si. Hazlo una vez por terminal.

```bash
source .venv/bin/activate
export PYTHONPATH="$PWD/02_lazo_gdaot:$PWD/03_experimentos:$PWD/04_pruebas"
```

Si usas otro interpreter, sustituye `.venv/bin/python` por `python` en los comandos siguientes.

## Paso 2. Revisar la configuracion declarativa

`00_configuracion/capabilities.json` contiene las capacidades, los rangos seguros, las reglas de autorizacion y el mapeo de registros Modbus. No hace falta editarlo para una ejecucion normal.

```bash
cat 00_configuracion/capabilities.json
```

## Paso 3. Levantar la planta simulada

El servidor Modbus/TCP escucha en `127.0.0.1:5020`. Puedes omitir este paso: `run_experiment.py` levanta el simulador por si solo. Solo abre esta terminal si quieres observar el lazo en vivo.

```bash
python 01_simulador/simulator.py
```

Si el puerto 5020 esta ocupado, cierra el proceso previo antes de continuar.

## Paso 4. Ejecutar pruebas unitarias

No requieren simulador. Cubren catalogo, Gate, actuador, auditoria y propuesta Mock.

```bash
python -m pytest -q 04_pruebas/test_gda_ot.py
```

Resultado esperado: `44 passed`.

## Paso 5. Caracterizar la planta (opcional)

Genera la curva presion/velocidad de 0 a 50 Hz y la guarda en `05_resultados/physics_sweep.json`. Requiere el simulador del paso 3. Este barrido omite el Gate a proposito: es una herramienta de caracterizacion, no operativa.

```bash
python 03_experimentos/validate_physics.py --out 05_resultados/physics_sweep.json
```

## Paso 6. Correr el experimento de tres episodios

E1 pide 35 Hz con rol operador, E2 pide 39 Hz con rol operador y E3 pide 45 Hz con rol supervisor. El script levanta el simulador si no esta activo, escribe el resumen en `05_resultados/experiment_summary.json` y agrega los episodios a `05_resultados/audit.log.jsonl`.

```bash
python 03_experimentos/run_experiment.py
```

Resultado esperado: ALLOW, ESCALATE y DENY en ese orden, cadena de auditoria `OK` y veredicto `TODO CUMPLE`. El comando termina con codigo 0 solo si se cumplen los tres episodios y la cadena de hashes es valida.

Repeticiones adicionales:

```bash
python 03_experimentos/run_experiment.py --repetitions 5
```

## Paso 7. Generar las figuras del paper

Lee los datos reales de `05_resultados/` y escribe PNG y PDF en `06_articulo/paper/figures/`.

```bash
python 03_experimentos/make_figures.py
```

Se generan cuatro figuras: arquitectura del lazo, presion frente a velocidad, linea de tiempo del experimento y decisiones del Gate.

## Paso 8. Compilar el articulo

El fuente IEEE esta en `06_articulo/paper/paper_gda_ot.tex`. Las figuras se referencian de forma relativa dentro de esa carpeta.

```bash
cd 06_articulo/paper
pdflatex -interaction=nonstopmode paper_gda_ot.tex
pdflatex -interaction=nonstopmode paper_gda_ot.tex
cd ../..
```

Resultado esperado: `Output written on paper_gda_ot.pdf (7 pages, ...)`. La segunda pasada resuelve las referencias cruzadas.

## Paso 9. Prueba de fuego del lazo completo (opcional)

Requiere el simulador del paso 3 en otra terminal. Incluye un control negativo y un rollback.

```bash
python 04_pruebas/test_full_loop.py
```

## Paso 10. Documentacion

- `07_documentacion/notas/`: anotaciones de tesis, metodologia, resultados, cierre y ecosistema de IA.
- `07_documentacion/propuesta/`: propuesta del tema en markdown, docx y pdf.
- `07_documentacion/titulacion/`: plan de titulacion y guion de exposicion al comite.

## Orden resumido

```text
Paso 1  entorno + PYTHONPATH
Paso 2  configuracion
Paso 3  simulador        (opcional, el experimento lo levanta)
Paso 4  pruebas unitarias
Paso 5  barrido fisico   (opcional)
Paso 6  experimento
Paso 7  figuras
Paso 8  PDF del paper
Paso 9  lazo completo    (opcional)
```

Los resultados de las ejecuciones se acumulan en `05_resultados/`. Para empezar de cero, borra los tres archivos de esa carpeta y vuelve al paso 4.
