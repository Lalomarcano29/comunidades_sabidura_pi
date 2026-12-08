## Pruebas automatizadas

Con el entorno virtual activado (`.venv`), ejecuta la suite completa de pruebas:

```bash
python manage.py test
```

Para ejecutar únicamente las pruebas de la app `usuarios` con detalle por caso:

```bash
python manage.py test usuarios.tests -v 2
```

## Creación de administradores

No existen endpoints HTTP para crear administradores ni cambiar roles. Las cuentas con rol `admin` se crean o promueven únicamente desde consola:

```bash
python manage.py crear_admin --correo admin@ejemplo.cl --nombre "Admin Demo"
```

* La contraseña se solicita de forma oculta por consola (`getpass`).
* Para crear la cuenta sin contraseña y enviar correo de restablecimiento:
  ```bash
  python manage.py crear_admin --correo admin@ejemplo.cl --nombre "Admin Demo" --enviar-correo
  ```
* Si el correo ya existe en Firebase o MongoDB, el comando pedirá confirmación explícita (`s/n`) antes de promover la cuenta a `admin`.