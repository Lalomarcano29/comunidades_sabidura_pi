# Guía de instalación

## Requisitos previos

Para instalar y ejecutar el proyecto Comunidades de Sabiduría, es necesario contar con las siguientes herramientas:

- **Python 3.14.7:** utilizado para ejecutar el backend.
- **Node.js:** entorno necesario para ejecutar el frontend.
- **npm:** administrador de paquetes para instalar las dependencias.
- **Git:** herramienta para clonar y administrar el repositorio.
- **Visual Studio Code:** editor de código recomendado.

### Servicios externos requeridos

El funcionamiento de la plataforma requiere acceso a los siguientes servicios:

- MongoDB Atlas.
- Firebase.
- Cloudinary.

## Configuración previa

Antes de iniciar el backend y el frontend, es necesario configurar las variables de entorno correspondientes a cada componente.

- **Backend:** crear el archivo `.env` en la raíz del proyecto y definir las variables necesarias para Django, MongoDB, Firebase y Cloudinary.
- **Frontend:** crear el archivo `.env.local` dentro de la carpeta `frontend` y configurar las variables públicas de Firebase y la dirección de la API mediante `VITE_API_URL`.

Los nombres de las variables, sus funciones y las indicaciones para configurarlas se encuentran detallados en la [Guía de configuración](configuracion.md).

> Los archivos `.env` y `.env.local` deben mantenerse localmente y no deben subirse al repositorio. Tampoco se deben compartir credenciales ni claves privadas.

## Instalación del backend

### 1. Crear el entorno virtual

Desde la carpeta raíz del proyecto, ejecutar:

```bash
python -m venv .venv
```

### 2. Activar el entorno virtual

```powershell
.venv\Scripts\Activate.ps1
```

### 3. Instalar las dependencias

Con el entorno virtual activado, ejecutar:

```bash
pip install -r requirements.txt
```

Este comando instala las dependencias del backend definidas en requirements.txt.
 
 
## Instalación del frontend

### 1. Acceder a la carpeta del frontend
 
Desde la carpeta raíz del proyecto, ejecutar:
 
```powershell
cd frontend
```
 
### 2. Instalar las dependencias
 
Ejecutar el siguiente comando:
        
```bash
npm ci
```

### 3. Iniciar el servidor de desarrollo
Una vez finalizada la instalación, ejecutar:
 
 ```bash
 npm run dev
 ```
 
 Vite iniciará el servidor de desarrollo y mostrará en la terminal la dirección local para acceder a la aplicación desde el navegador.

 ### 4. Aplicar migraciones

Desde la carpeta raíz del proyecto y con el entorno virtual activado, ejecutar:

```powershell
python manage.py migrate
```

### 5. Aplicar migraciones

Una vez completada la configuración y aplicadas las migraciones, ejecutar:

```powershell
python manage.py runserver
```

Django iniciará el servidor de desarrollo y mostrará en la terminal la dirección local de acceso al backend.

```markdown
Antes de iniciar el servidor de desarrollo, verificar que las variables de entorno del frontend estén configuradas correctamente, especialmente `VITE_API_URL` y las variables de Firebase.

El frontend y el backend deben ejecutarse en terminales independientes para permitir la comunicación entre ambos servicios durante el desarrollo.