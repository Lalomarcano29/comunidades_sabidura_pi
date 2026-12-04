# Registro de hallazgos QA

| ID | Fecha | Versión | Descripción | Evidencia | Estado | Seguimiento |
|---|---|---|---|---|---|---|
| H-01 | 2026-12-03 | 164ecfb | Al ejecutar `migrate` en una base nueva, Django informa que hay cambios en los modelos de `usuarios` sin migración. Una base nueva o el despliegue quedan sin parte del esquema. | evidencias/H-01_migracion_faltante.png | Abierto | Corrección propuesta en PR #11 (migraciones 0005 y 0006). Re-prueba pendiente. |