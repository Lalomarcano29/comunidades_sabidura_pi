# Registro de hallazgos QA

| ID | Fecha | Versión | Descripción | Evidencia | Estado | Seguimiento |
|---|---|---|---|---|---|---|
| H-01 | 2026-12-03 | 164ecfb | Al ejecutar `migrate` en una base nueva, Django informa que hay cambios en los modelos de `usuarios` sin migración. Una base nueva o el despliegue quedan sin parte del esquema. | evidencias/H-01_migracion_faltante.png | Cerrado | Corregido en PR #11 (migraciones 0005 y 0006). Re-prueba aprobada el 2026-12-05 en 5e16cfd: migraciones aplicadas sin advertencias (evidencias/H-01_reprueba.png). |
| H-02 | 2026-12-05 | 5e16cfd | El archivo `.env.example` usa los nombres `SECRET_KEY`, `DEBUG` y `ALLOWED_HOSTS`, pero `core/settings.py` lee `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` y `DJANGO_ALLOWED_HOSTS`. Quien configure el proyecto copiando el ejemplo no podrá levantar el backend. | Comparación de `.env.example` (líneas 2 a 4) con `core/settings.py` (líneas 34 a 36) | Abierto | Informar a Vicente para alinear los nombres. |