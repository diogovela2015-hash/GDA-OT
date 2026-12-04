# GDA-OT

## Descripción

Proyecto académico de Ingeniería de Software de la Pontificia Universidad Católica del Ecuador, Sede Manabí, sobre un verificador determinista de propuestas de control para una bomba industrial simulada mediante Modbus/TCP.

Título del trabajo: Desarrollo de un verificador determinista para validar acciones propuestas por un modelo de lenguaje de gran tamaño (LLM) local sobre una bomba industrial simulada mediante Modbus/TCP.

## Contenido

| Carpeta | Contenido |
| --- | --- |
| `00_configuracion` | Dependencias y configuración declarativa. |
| `01_simulador` | Simulador de la bomba. |
| `02_lazo_gdaot` | Componentes del sistema de verificación. |
| `03_experimentos` | Código de experimentos y generación de figuras. |
| `04_pruebas` | Pruebas automatizadas. |
| `05_resultados` | Registros experimentales originales. |

## Evidencia experimental

- [Registro de auditoría](05_resultados/audit.log.jsonl)
- [Resumen de los experimentos](05_resultados/experiment_summary.json)
- [Caracterización del simulador](05_resultados/physics_sweep.json)

Los registros se conservan tal como se recibieron en el archivo original. No han sido reproducidos ni verificados independientemente durante la preparación de este repositorio. Los experimentos reportados en el manuscrito emplean propuestas preprogramadas; la evaluación con un LLM local real queda pendiente.

## Alcance y documentación

Uso académico en un entorno de simulación aislado. No conectar a equipos industriales reales ni exponer el simulador a redes externas. El código y los documentos originales se conservan sin modificaciones; su ejecución no ha sido comprobada en esta preparación. `PASOS.md` y `ESTRUCTURA.md` describen el proyecto original y pueden referirse a carpetas del artículo o documentación académica que no forman parte de este paquete. No incluir credenciales ni archivos de autenticación en el repositorio.

## Información académica

- Autor del trabajo: Diogo Alejandro Vela Macías.
- Tutor académico: Alex Fernando Ricaurte Segovia.
- Estado: investigación en revisión académica. Confirmar autorización de difusión antes de publicar.
