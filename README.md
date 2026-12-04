# GDA-OT

## Descripción del proyecto

Desarrollo de un verificador determinista para validar acciones propuestas por un modelo de lenguaje de gran tamaño (LLM) local sobre una bomba industrial simulada mediante Modbus/TCP.

GDA-OT es una arquitectura de verificación que evalúa las propuestas de control antes de permitir su ejecución en un entorno industrial simulado. El sistema utiliza reglas predefinidas, permisos de autorización y condiciones de seguridad para determinar si una acción puede ejecutarse, debe rechazarse o requiere supervisión humana.

## Objetivo

Desarrollar un verificador determinista que permita validar las acciones de control propuestas por un LLM, considerando las condiciones operativas y los límites de seguridad de una bomba industrial simulada mediante Modbus/TCP.

## Tecnologías utilizadas

- Python
- Modbus/TCP
- PyModbus
- JSON
- Pytest
- Matplotlib
- Large Language Models (LLM)

## Componentes del proyecto

| Componente | Descripción |
| --- | --- |
| Configuración | Dependencias, parámetros y reglas de validación. |
| Simulador | Representación del comportamiento de una bomba industrial. |
| Verificador determinista | Evaluación de las propuestas de control. |
| Agente LLM | Componente destinado a la generación de propuestas. |
| Auditoría | Registro de las acciones y decisiones del sistema. |
| Experimentos | Evaluación del comportamiento del verificador. |
| Pruebas automatizadas | Comprobación del funcionamiento del software. |

## Evidencia experimental

- [Registro de auditoría](05_resultados/audit.log.jsonl)
- [Resumen de los experimentos](05_resultados/experiment_summary.json)
- [Caracterización del simulador](05_resultados/physics_sweep.json)

La evaluación experimental del verificador utiliza propuestas preprogramadas para comprobar su comportamiento de forma controlada. La evaluación con un LLM local real constituye una etapa posterior de la investigación.

## Documentación

- [Guía de configuración](PASOS.md)
- [Estructura del proyecto](ESTRUCTURA.md)

## Alcance

El proyecto está orientado a la investigación académica y a la evaluación de mecanismos de verificación determinista en entornos industriales simulados.

## Información académica

**Autor:** Diogo Alejandro Vela Macías

**Tutor:** Alex Fernando Ricaurte Segovia

**Carrera:** Ingeniería de Software

**Institución:** Pontificia Universidad Católica del Ecuador

**Sede:** Manabí

**Ubicación:** Portoviejo, Ecuador
