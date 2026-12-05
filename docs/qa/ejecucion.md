# Registro de ejecución de pruebas

Entorno: local (backend Django en 127.0.0.1:8000, base comunidades_qa) · Herramienta: Postman · Ejecutora: Carolina Morales

| ID | Fecha | Versión | HU | Pasos | Resultado esperado | Resultado obtenido | Estado | Evidencia |
|---|---|---|---|---|---|---|---|---|
| CP-01 | 2026-12-05 | 5e16cfd | HU-001 | POST /api/auth/registro/ con el token de una persona que ya tiene perfil. Complemento: alta en Firebase con el mismo correo | Se rechaza (409) sin revelar datos de la otra cuenta | 409 Conflict: "Ya existe un perfil registrado para este usuario." Firebase rechaza el alta con EMAIL_EXISTS | Aprobado | evidencias/CP-01_2026-12-05.png, evidencias/CP-01b_2026-12-05.png |
| CP-02 | 2026-12-05 | 5e16cfd | HU-001 | POST /api/auth/registro/ con fecha de nacimiento 2012-06-01 | Se rechaza (400) con mensaje claro | 400 Bad Request: "Debes ser mayor de 18 años para registrarte." | Aprobado. Ver hallazgo H-03 | evidencias/CP-02_2026-12-05.png |
| CP-04 | 2026-12-05 | 5e16cfd | HU-035 | GET /api/perfil/ sin encabezado Authorization (Auth type: No Auth) | Acceso bloqueado (401) | 401 Unauthorized: "Las credenciales de autenticación no se proveyeron." (22 ms) | Aprobado | evidencias/CP-04_2026-12-05.png |

## Datos de prueba (2026-12-05, versión 5e16cfd)

| Usuario | Tipo | Uso |
|---|---|---|
| qa.persona1@ejemplo.cl | Persona, 1955 (adulta) | Casos de persona e inscripción |
| qa.persona2@ejemplo.cl | Persona, adulta | Segunda persona: concurrencia y casos de propiedad |
| qa.org1@ejemplo.cl | Institución no aprobada | Casos de publicación y de inscripción de organizaciones |
| qa.menor@ejemplo.cl | Cuenta de Firebase sin perfil (registro rechazado por edad) | CP-02 y evidencia de H-03 |

Taxonomías cargadas: 8 (2 categorías, 2 niveles de esfuerzo, 1 accesibilidad, 3 habilidades). Las contraseñas no se registran.