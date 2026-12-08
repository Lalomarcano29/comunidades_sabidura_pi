# Comunidades de Sabiduría

## Descripción del proyecto

Comunidades de Sabiduría es una plataforma web orientada a conectar personas y organizaciones mediante actividades comunitarias, facilitando la participación, la colaboración y el intercambio de conocimientos.

El sistema permite que las personas exploren actividades disponibles, gestionen sus perfiles y participen en iniciativas publicadas por usuarios y organizaciones autorizadas.

## Propósito

El proyecto busca facilitar la creación de espacios de encuentro y participación comunitaria, utilizando herramientas digitales para acercar a personas y organizaciones interesadas en compartir experiencias, conocimientos y actividades.

## Alcance general

La plataforma contempla funcionalidades relacionadas con:

- Registro e inicio de sesión de usuarios.
- Gestión de perfiles personales y de organizaciones.
- Exploración y consulta de actividades.
- Publicación de actividades por usuarios y organizaciones autorizadas.
- Inscripción y cancelación de inscripciones en actividades.

La documentación de este repositorio describe la instalación, configuración y utilización del sistema, considerando las funcionalidades implementadas.

## Tecnologías utilizadas

El proyecto utiliza las siguientes tecnologías:

### Frontend
- **React:** biblioteca utilizada para desarrollar la interfaz de usuario.
- **Vite:** herramienta de desarrollo y construcción del frontend.

### Backend
- **Python:** lenguaje de programación utilizado en el servidor.
- **Django:** framework utilizado para desarrollar la aplicación backend.
- **Django REST Framework:** extensión utilizada para construir la API REST.

### Base de datos
- **MongoDB Atlas:** servicio de base de datos NoSQL utilizado para almacenar la información de la plataforma.

### Servicios externos
- **Firebase Authentication:** servicio utilizado para la autenticación de usuarios.
- **Cloud Firestore:** servicio utilizado como infraestructura de almacenamiento para las salas de actividades y sus mensajes.
- **Cloudinary:** servicio utilizado para almacenar y gestionar imágenes.

## Funcionalidades principales

La plataforma contempla las siguientes funcionalidades:

### Gestión de usuarios
- Registro de cuentas personales y de organizaciones.
- Inicio de sesión y recuperación de contraseña.
- Gestión y actualización de perfiles.
- Visualización de información pública y privada del perfil.

### Gestión de actividades
- Creación y publicación de actividades por usuarios autorizados.
- Consulta del detalle de cada actividad.
- Búsqueda y filtrado por distintos criterios, como categoría y comuna.
- Visualización de información sobre modalidad, ubicación, fechas, cupos y costos.

### Inscripciones
- Inscripción de usuarios en actividades disponibles.
- Cancelación de inscripciones.
- Consulta de actividades inscritas y su historial.
- Control de disponibilidad de cupos.

## Estructura del proyecto

La organización principal del repositorio es la siguiente:

```text
comunidades_sabiduria_pi/
│
├── core/                  # Configuración principal de Django
├── usuarios/              # Aplicación backend y lógica de usuarios
├── frontend/              # Aplicación web desarrollada con React
│   └── src/               # Código fuente del frontend
│
├── docs/                  # Documentación del proyecto
│   ├── instalacion.md     # Instrucciones de instalación
│   ├── configuracion.md   # Configuración del entorno y servicios
│   ├── guia_usuario.md    # Manual de uso de la plataforma
│   └── qa/                # Documentación y evidencias de QA existentes
│
├── mongo_migrations/      # Migraciones relacionadas con MongoDB
├── firestore.rules        # Reglas de seguridad de Firestore
├── manage.py              # Punto de entrada administrativo de Django
├── requirements.txt       # Dependencias del backend
├── .env.example           # Plantilla de variables de entorno
└── README.md              # Documentación principal
```

```markdown
**Nota:** Los archivos de configuración que contienen credenciales y datos sensibles se mantienen fuera del control de versiones.

## Documentación

La documentación del proyecto se organiza en los siguientes apartados:

- [Instalación](docs/instalacion.md): instrucciones para preparar e instalar el entorno de desarrollo.
- [Configuración](docs/configuracion.md): configuración de variables de entorno y servicios externos.
- [Guía de usuario](docs/guia_usuario.md): instrucciones para utilizar las funcionalidades de la plataforma.
- [Documentación de QA](docs/qa/ejecucion.md): registro de ejecución de pruebas y validaciones.
- [Hallazgos de QA](docs/qa/hallazgos.md): incidencias identificadas durante las pruebas.
```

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
