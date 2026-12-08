## Pruebas automatizadas

Con el entorno virtual activado (`.venv`), ejecuta la suite completa de pruebas:

```bash
python manage.py test
```

Para ejecutar únicamente las pruebas de la app `usuarios` con detalle por caso:

```bash
python manage.py test usuarios.tests -v 2
```
