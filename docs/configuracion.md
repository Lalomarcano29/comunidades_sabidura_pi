# Guía de configuración

## 1. Variables de entorno

El proyecto utiliza variables de entorno para configurar la conexión con los servicios externos y definir los parámetros necesarios para ejecutar el backend y el frontend.

Las variables deben configurarse localmente. No se deben publicar credenciales, contraseñas, claves privadas ni archivos de servicio en el repositorio.

### 1.1. Configuración del backend

El backend utiliza un archivo `.env`, ubicado en la carpeta raíz del proyecto.

Como referencia para crear este archivo, se encuentra disponible `.env.example`. Se debe utilizar como plantilla y completar los valores correspondientes al entorno local.

Las variables utilizadas por el backend son:

| Variable | Descripción |
|---|---|
| `DJANGO_SECRET_KEY` | Clave secreta utilizada por Django. |
| `DJANGO_DEBUG` | Activa o desactiva el modo de depuración. |
| `DJANGO_ALLOWED_HOSTS` | Define los hosts permitidos por Django. |
| `MONGODB_URI` | Cadena de conexión a MongoDB Atlas. |
| `MONGODB_NAME` | Nombre de la base de datos MongoDB. |
| `CORS_ALLOWED_ORIGINS` | Orígenes autorizados para las solicitudes del frontend. |
| `CLOUDINARY_CLOUD_NAME` | Nombre de la cuenta de Cloudinary. |
| `CLOUDINARY_API_KEY` | Clave API de Cloudinary. |
| `CLOUDINARY_API_SECRET` | Secreto API de Cloudinary. |
| `FIREBASE_PROJECT_ID` | Identificador del proyecto Firebase. |
| `FIREBASE_WEB_API_KEY` | Clave web utilizada para la integración con Firebase. |
| `FIREBASE_CREDENTIALS_FILE` | Ruta del archivo de credenciales de Firebase Admin SDK. |
| `FIREBASE_AUTH_CHECK_REVOKED` | Define si se comprueba la revocación de tokens de autenticación. |
| `FIREBASE_AUTH_CLOCK_SKEW_SECONDS` | Margen de diferencia de reloj considerado en la validación de autenticación. |


### 1.2. Configuración del frontend

El frontend utiliza variables de entorno con el prefijo `VITE_`. Su configuración se encuentra en archivos ubicados dentro de la carpeta `frontend/`.

Las variables identificadas en la configuración del frontend son:

| Variable | Descripción |
|---|---|
| `VITE_FIREBASE_API_KEY` | Clave web de Firebase. |
| `VITE_FIREBASE_AUTH_DOMAIN` | Dominio de autenticación de Firebase. |
| `VITE_FIREBASE_PROJECT_ID` | Identificador del proyecto Firebase. |
| `VITE_FIREBASE_STORAGE_BUCKET` | Identificador del almacenamiento de Firebase. |
| `VITE_FIREBASE_MESSAGING_SENDER_ID` | Identificador del emisor de mensajes de Firebase. |
| `VITE_FIREBASE_APP_ID` | Identificador de la aplicación Firebase. |
| `VITE_API_URL` | Dirección base de la API del backend. |

El archivo `.env.local` contiene la configuración local del frontend. Cuando existen variables repetidas entre `.env` y `.env.local`, Vite da prioridad a `.env.local`.

La variable `VITE_API_URL` es necesaria para establecer la dirección base de comunicación con el backend. Si no está configurada, la aplicación muestra un error indicando que falta esta variable.

### 1.3. Protección de archivos y credenciales

Los archivos con credenciales y configuraciones privadas deben mantenerse fuera del control de versiones.

Antes de realizar un commit, comprobar que no se estén incluyendo archivos como:

- `.env`
- `.env.local`
- Archivos JSON de credenciales de Firebase Admin SDK.
- Archivos locales que contengan contraseñas o información sensible.

El repositorio incluye reglas en `.gitignore` para excluir este tipo de archivos y proteger la información sensible.

**Importante:** las claves utilizadas por Vite en el frontend se incorporan al código entregado al navegador. Por ello, no deben considerarse secretos privados. Nunca se deben colocar claves privadas de servicios ni credenciales administrativas en variables `VITE_`.

## 2. Configuración de MongoDB Atlas

El backend utiliza MongoDB Atlas como servicio de base de datos. La conexión se configura mediante variables de entorno definidas en el archivo `.env`, ubicado en la raíz del proyecto.

### 2.1. Requisitos de conexión

Para conectar el proyecto con MongoDB Atlas se requiere:

- Contar con un proyecto en MongoDB Atlas.
- Disponer de un clúster de base de datos.
- Tener un usuario de base de datos con los permisos necesarios.
- Configurar el acceso de red para permitir la conexión desde el entorno de ejecución.

### 2.2. Obtener la cadena de conexión

Desde MongoDB Atlas se debe acceder a la opción de conexión del clúster y obtener la cadena de conexión correspondiente a la aplicación.

La cadena debe contener los datos de conexión del usuario, la contraseña y el clúster. Se deben reemplazar los valores de ejemplo por los correspondientes al entorno local.

No se debe publicar ni compartir la cadena de conexión real, ya que contiene información de acceso a la base de datos.

### 2.3. Configurar las variables de entorno

En el archivo `.env` se deben configurar las siguientes variables:

| Variable | Descripción |
|---|---|
| `MONGODB_URI` | Cadena de conexión proporcionada por MongoDB Atlas. |
| `MONGODB_NAME` | Nombre de la base de datos que utilizará la aplicación. |

La variable `MONGODB_NAME` permite establecer explícitamente el nombre de la base de datos utilizada por el proyecto.

Si esta variable no se encuentra configurada, el backend utiliza `comunidades_db` como nombre predeterminado, según la configuración definida en `core/settings.py`.

Se recomienda configurar esta variable explícitamente para mantener claridad sobre la base de datos utilizada en cada entorno.

### 2.4. Conexión desde Django

El archivo `core/settings.py` obtiene las variables de conexión desde el entorno y configura MongoDB mediante el motor `django_mongodb_backend`.

Una vez configuradas las variables, Django utilizará estos parámetros para establecer la conexión con la base de datos.

## 3. Configuración de Firebase

El proyecto utiliza Firebase para los servicios de autenticación y almacenamiento de información mediante Cloud Firestore.

### 3.1. Configuración del backend

El backend utiliza Firebase Admin SDK para realizar operaciones relacionadas con la autenticación y los servicios de Firebase.

Las principales variables de entorno relacionadas son:

| Variable | Descripción |
|---|---|
| `FIREBASE_PROJECT_ID` | Identificador del proyecto Firebase. |
| `FIREBASE_CREDENTIALS_FILE` | Ruta del archivo de credenciales utilizado por Firebase Admin SDK. |
| `FIREBASE_WEB_API_KEY` | Clave web utilizada en la integración de autenticación. |
| `FIREBASE_AUTH_CHECK_REVOKED` | Controla la comprobación de revocación de tokens. |
| `FIREBASE_AUTH_CLOCK_SKEW_SECONDS` | Define el margen de diferencia de reloj considerado en la validación de autenticación. |

El backend admite distintas fuentes para obtener las credenciales necesarias para inicializar Firebase Admin SDK:

- `FIREBASE_CREDENTIALS_FILE`: permite indicar la ruta de un archivo de credenciales.
- `FIREBASE_CREDENTIALS_JSON`: permite proporcionar las credenciales mediante contenido JSON.
- `FIREBASE_CREDENTIALS_DICT`: permite proporcionar las credenciales mediante una estructura de datos.
- `FIREBASE_CREDENTIALS_PATH`: permite indicar una ruta alternativa para el archivo de credenciales.
- **Application Default Credentials:** permite utilizar las credenciales predeterminadas del entorno cuando no se proporciona una de las fuentes anteriores.

La aplicación utiliza estas fuentes para inicializar Firebase Admin SDK según la configuración disponible en el entorno de ejecución.

Los archivos de credenciales deben mantenerse localmente y nunca deben publicarse en el repositorio. Tampoco se deben compartir claves privadas ni incluir credenciales administrativas en el frontend.

### 3.2. Configuración del frontend

El frontend utiliza Firebase Authentication para gestionar la autenticación de los usuarios y mantener la integración con los servicios del proyecto.

Las variables identificadas en su configuración son:

| Variable | Descripción |
|---|---|
| `VITE_FIREBASE_API_KEY` | Clave web de Firebase. |
| `VITE_FIREBASE_AUTH_DOMAIN` | Dominio de autenticación de Firebase. |
| `VITE_FIREBASE_PROJECT_ID` | Identificador del proyecto Firebase. |
| `VITE_FIREBASE_STORAGE_BUCKET` | Identificador del almacenamiento de Firebase. |
| `VITE_FIREBASE_MESSAGING_SENDER_ID` | Identificador del emisor de mensajes de Firebase. |
| `VITE_FIREBASE_APP_ID` | Identificador de la aplicación Firebase. |

Estas variables deben configurarse en los archivos de entorno del frontend, ubicados dentro de la carpeta `frontend/`.

La configuración del frontend utiliza las credenciales web del proyecto Firebase. Estas variables no deben confundirse con las credenciales administrativas utilizadas por Firebase Admin SDK en el backend.

### 3.3. Cloud Firestore y reglas de seguridad

El proyecto utiliza Cloud Firestore para gestionar información relacionada con las salas de chat de las actividades.

El repositorio contiene el archivo `firestore.rules`, donde se definen las condiciones de acceso a los documentos y colecciones utilizados por este servicio.

Las reglas de seguridad establecen diferentes restricciones según el tipo de información:

- Los documentos base de las actividades y la información de sus miembros permiten lectura a usuarios autenticados.
- El acceso de lectura a los mensajes está restringido a los participantes autorizados de la sala, como sus miembros u organizadores.

Estas reglas permiten establecer controles de acceso sobre la información almacenada en Firestore y deben mantenerse alineadas con los permisos y las operaciones que requiere la aplicación.

La existencia de esta infraestructura no implica que todas las funcionalidades de conversación estén disponibles en la interfaz de usuario.

### 3.4. Protección de credenciales

Los archivos de credenciales de Firebase Admin SDK contienen información sensible y deben mantenerse fuera del control de versiones.

No se deben compartir archivos JSON de cuentas de servicio ni incluir credenciales administrativas en variables de entorno del frontend con prefijo `VITE_`.

## 4. Configuración de Cloudinary

El proyecto utiliza Cloudinary como servicio externo para almacenar y gestionar archivos multimedia asociados a los perfiles de usuario y las actividades.

### 4.1. Preparar la cuenta de Cloudinary

Para utilizar este servicio se requiere disponer de una cuenta de Cloudinary y acceder a su panel de administración.

Desde el panel se pueden obtener los datos necesarios para conectar el backend con el servicio:

- Cloud name.
- API Key.
- API Secret.

Estos datos permiten establecer la conexión entre Django y Cloudinary.

### 4.2. Configurar las variables de entorno

En el archivo `.env`, ubicado en la raíz del proyecto, se deben configurar las siguientes variables:

| Variable | Descripción |
|---|---|
| `CLOUDINARY_CLOUD_NAME` | Nombre de la cuenta de Cloudinary. |
| `CLOUDINARY_API_KEY` | Clave API proporcionada por Cloudinary. |
| `CLOUDINARY_API_SECRET` | Secreto API utilizado para la autenticación con el servicio. |

Las tres variables deben estar configuradas para que el backend inicialice la integración con Cloudinary.

### 4.3. Integración con el backend

El archivo `core/settings.py` contiene la configuración de Cloudinary y utiliza las variables de entorno para inicializar el servicio.

Cloudinary se utiliza para gestionar las imágenes de portada de las actividades y las fotografías de perfil de los usuarios.

El proyecto también utiliza el servicio para almacenar documentos asociados a los procesos de verificación de organizaciones.

### 4.4. Gestión de archivos

En la integración identificada en el proyecto se utilizan distintos tipos de recursos:

- `image`: utilizado para archivos de imagen.
- `authenticated`: utilizado para documentos que requieren acceso autenticado.

Las URL firmadas utilizadas para acceder a documentos tienen una duración predeterminada de 300 segundos.

### 4.5. Consideraciones sobre los archivos

Las imágenes de portada de actividades y las fotografías de perfil tienen un límite de tamaño de 5 MB establecido en las validaciones del frontend.

El backend realiza validaciones relacionadas con la extensión, el tipo MIME declarado y el tamaño del archivo. Sin embargo, la implementación actual no verifica la firma real del contenido para confirmar que el archivo corresponda al tipo declarado.

Las credenciales de Cloudinary deben mantenerse exclusivamente en la configuración privada del backend. No deben incluirse en el frontend ni publicarse en el repositorio.
