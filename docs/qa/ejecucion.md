# Registro de ejecución de pruebas

Entorno: local (backend Django en 127.0.0.1:8000, base comunidades_qa) · Herramienta: Postman · Ejecutora: Carolina Morales

| ID | Fecha | Versión | HU | Pasos | Resultado esperado | Resultado obtenido | Estado | Evidencia |
|---|---|---|---|---|---|---|---|---|
| CP-04 | 2026-12-05 | 5e16cfd | HU-035 | GET /api/perfil/ sin encabezado Authorization (Auth type: No Auth) | Acceso bloqueado (401) | 401 Unauthorized: "Las credenciales de autenticación no se proveyeron." (22 ms) | Aprobado | evidencias/CP-04_2026-12-05.png |