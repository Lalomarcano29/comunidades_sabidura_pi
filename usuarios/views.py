import logging
import re
import unicodedata

from bson import ObjectId
from bson.errors import InvalidId
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from firebase_admin import auth as fb_auth
from firebase_admin.exceptions import FirebaseError
from pymongo.errors import DuplicateKeyError
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView, exception_handler as drf_exception_handler
from rest_framework.exceptions import Throttled

from .authentication import FirebaseTokenSinPerfil
from .geo import distancia_aproximada_km
from .models import (
    Actividad,
    Clasificacion,
    Costo,
    Creador,
    Cupos,
    DatosEntidad,
    DatosPersona,
    DocumentosVerificacion,
    Horario,
    PuntoGeoJSON,
    Taxonomia,
    TaxonomiaRef,
    Ubicacion,
    Usuario,
    VerificacionPublicador,
    Inscripcion,
    Reporte,
)
from .permissions import PuedePublicarActividad, EsPersonaFisica, EsAdmin, NoEsOrganizacion
from .serializers import (
    ActividadSerializer,
    ActividadUpdateSerializer,
    HabilidadesUpdateSerializer,
    LoginSerializer,
    PerfilConsultaSerializer,
    PerfilUpdateSerializer,
    CorreoPerfilSerializer,
    ProximidadSerializer,
    RecuperarPasswordSerializer,
    RegistroUsuarioSerializer,
    SolicitudVerificacionPersonaSerializer,
    TaxonomiaCatalogoSerializer,
    TaxonomiaFiltroSerializer,
    MiInscripcionSerializer,
    CrearReporteSerializer,
    AdminReporteSerializer,
    BloquearActividadSerializer,
    ResolverReporteSerializer,
    AdminUsuarioListSerializer,
    DesactivarUsuarioSerializer,
    AdminTaxonomiaSerializer,
    AdminTaxonomiaCreateSerializer,
    AdminTaxonomiaUpdateSerializer,
    AdminOrganizacionListSerializer,
    AprobarOrganizacionSerializer,
    RechazarOrganizacionSerializer,
    RevocarOrganizacionSerializer
)
from .services import (
    ActividadNoDisponible,
    AutoReporte,
    ArchivoInvalido,
    ArchivosInvalidos,
    ChatNoDisponible,
    CredencialesInvalidas,
    DemasiadosIntentos,
    ElementoReportadoNoEncontrado,
    ErrorAlmacenamiento,
    ErrorServicio,
    InscripcionNoEncontrada,
    ReporteDuplicado,
    ServicioAutenticacionNoDisponible,
    SinCupos,
    YaInscrito,
    AccionModeracionInvalida,
    ActividadYaBloqueada,
    ReporteNoEncontrado,
    ReporteYaResuelto,
    OrganizacionInvalida,
    TaxonomiaDuplicada,
    _sincronizar_chat_seguro,
    desactivar_usuario_admin,
    reactivar_usuario_admin,
    crear_taxonomia_admin,
    actualizar_taxonomia_admin,
    aprobar_organizacion,
    rechazar_organizacion,
    editar_motivo_organizacion_rechazada,
    revocar_organizacion,
    generar_url_firmada,
    bloquear_actividad,
    resolver_reporte,
    agregar_miembro_chat,
    procesar_cancelacion_actividad,
    _firebase_app,
    cancelar_inscripcion,
    crear_reporte,
    enviar_correo_recuperacion,
    iniciar_sesion_firebase,
    inscribir,
    sincronizar_sala_chat_actividad,
    eliminar_documentos,
    eliminar_imagen,
    subir_documentos,
    subir_imagen,
    _coleccion_actividades,
    finalizar_actividades_vencidas,
)
from .validators import limpiar_espacios, normalizar_comuna

logger = logging.getLogger(__name__)

RESPUESTAS_HTTP_COMUNES = {
    401: OpenApiResponse(description="401 Unauthorized: Falta el token de autenticación o es inválido/expirado."),
    403: OpenApiResponse(description="403 Forbidden: Autenticado, pero sin permisos o tipo de cuenta/rol no autorizado."),
    405: OpenApiResponse(description="405 Method Not Allowed: Método HTTP no permitido en este endpoint."),
    429: OpenApiResponse(description="429 Too Many Requests: Límite de peticiones excedido."),
    500: OpenApiResponse(description="500 Internal Server Error: Error interno no controlado en el servidor."),
}


RESPUESTA_415_MULTIPART = OpenApiResponse(
    description="415 Unsupported Media Type: La solicitud debe enviarse como multipart/form-data."
)
RESPUESTA_502_ALMACENAMIENTO = OpenApiResponse(
    description="502 Bad Gateway: El servicio de almacenamiento (Cloudinary) no está disponible o falló. "
    "No se ha podido guardado; puede reintentar."
)
_AYUDA_IMAGEN = "Imagen JPG, PNG o WEBP (máx. 5 MB). Se valida el contenido real, no solo la extensión."
_AYUDA_DOCUMENTO = "Archivo JPG, PNG, WEBP o PDF (máx. 10 MB). Se valida el contenido real, no solo la extensión."


def manejador_excepciones(exc, context):
    """EXCEPTION_HANDLER de DRF. Red de seguridad: fallos del almacenamiento externo responden 502, no 500."""
    if isinstance(exc, ErrorAlmacenamiento):
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
    return drf_exception_handler(exc, context)


def respuestas_http(especificas=None):
    """Combina las respuestas HTTP estándar con las específicas de cada operación."""
    if not especificas:
        return dict(RESPUESTAS_HTTP_COMUNES)
    return {**RESPUESTAS_HTTP_COMUNES, **especificas}


def guardar_usuario_o_responder(
    usuario: Usuario, status_code: int = status.HTTP_200_OK, mensaje: str | None = None, es_registro: bool = False
) -> Response:
    try:
        usuario.save()
    except DjangoValidationError as exc:
        # ROLLBACK: Falla por reglas de negocio (ej. menor de edad)
        if es_registro:
            try:
                fb_auth.delete_user(usuario.firebase_uid, app=_firebase_app())
            except Exception:
                pass
        detalle = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
        return Response(detalle, status=status.HTTP_400_BAD_REQUEST)
    except (IntegrityError, DuplicateKeyError):
        # ROLLBACK: Falla por teléfono o RUT duplicado
        if es_registro:
            try:
                fb_auth.delete_user(usuario.firebase_uid, app=_firebase_app())
            except Exception:
                pass
        return Response(
            {"detail": "El correo o el teléfono ya está asociado a otra cuenta."},
            status=status.HTTP_409_CONFLICT,
        )

    datos = PerfilConsultaSerializer(usuario).data
    if mensaje:
        datos = {**datos, "mensaje": mensaje}
    return Response(datos, status=status_code)


def guardar_usuario_o_limpiar_documentos(usuario: Usuario, subidos: dict, mensaje: str) -> Response:
    """Guarda al usuario; si no se pudo, borra de Cloudinary los documentos recién subidos."""
    try:
        respuesta = guardar_usuario_o_responder(usuario, mensaje=mensaje)
    except Exception:
        eliminar_documentos(subidos.values())
        raise
    if respuesta.status_code >= 400:
        eliminar_documentos(subidos.values())
    return respuesta


def construir_submodelos_registro(data: dict) -> tuple[DatosPersona | None, DatosEntidad | None]:
    """Instancia DatosPersona o DatosEntidad según el tipo de cuenta."""
    tipo = data["tipo_cuenta"]

    if tipo == Usuario.TipoCuenta.PERSONA and data.get("datos_persona"):
        dp = data["datos_persona"]
        return (
            DatosPersona(
                nombres=dp["nombres"],
                apellidos=dp["apellidos"],
                fecha_nacimiento=dp["fecha_nacimiento"],
                habilidades=dp.get("habilidades", []),
            ),
            None,
        )

    if tipo in (Usuario.TipoCuenta.EMPRESA, Usuario.TipoCuenta.INSTITUCION) and data.get("datos_entidad"):
        de = data["datos_entidad"]
        return (
            None,
            DatosEntidad(
                rut=de["rut"]["rut_completo"],
                razon_social=de["razon_social"],
                fecha_creacion=de["fecha_creacion"],
            ),
        )

    return None, None


def aplicar_cambios_perfil(usuario: Usuario, data: dict) -> None:
    """Aplica actualizaciones parciales sobre Usuario y sus subdocumentos."""
    for campo in ("nombre_mostrar", "biografia", "telefono", "comuna"):
        if campo in data:
            setattr(usuario, campo, data[campo])

    if usuario.datos_persona:
        for campo in ("nombres", "apellidos", "fecha_nacimiento"):
            if campo in data:
                setattr(usuario.datos_persona, campo, data[campo])

    if usuario.datos_entidad and "razon_social" in data:
        usuario.datos_entidad.razon_social = data["razon_social"]


MENSAJE_LOGIN_FALLIDO = "No fue posible iniciar sesión. Verifica tus datos e inténtalo nuevamente."


class LoginRateThrottle(AnonRateThrottle):
    scope = "login"


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    @extend_schema(
        summary="Iniciar sesión",
        description=(
            "Verifica correo y contraseña con Firebase Auth. Si son correctos y la cuenta está activa, "
            "devuelve el ID token, refresh token, custom token y el perfil. Ante cualquier fallo responde un mensaje genérico."
        ),
        request=LoginSerializer,
        auth=[],
        responses={
            200: OpenApiResponse(description="200 OK: sesión autenticada (id_token, firebase_custom_token, perfil, etc.)."),
            400: OpenApiResponse(description="400 Bad Request: campos vacíos o correo inválido."),
            401: OpenApiResponse(description="401 Unauthorized: fallo genérico (no revela si el correo existe)."),
            403: OpenApiResponse(description="403 Forbidden: credenciales válidas pero registro incompleto."),
            429: OpenApiResponse(description="429 Too Many Requests: demasiados intentos."),
            503: OpenApiResponse(description="503 Service Unavailable: Firebase Auth no responde."),
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        correo = serializer.validated_data["correo"].strip().lower()
        password = serializer.validated_data["password"]

        try:
            datos = iniciar_sesion_firebase(correo, password)
        except CredencialesInvalidas:
            return Response({"detail": MENSAJE_LOGIN_FALLIDO}, status=status.HTTP_401_UNAUTHORIZED)
        except DemasiadosIntentos:
            return Response(
                {"detail": "Demasiados intentos. Espera unos minutos antes de volver a intentarlo."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        except ServicioAutenticacionNoDisponible:
            return Response(
                {"detail": "El servicio de inicio de sesión no está disponible. Inténtalo más tarde."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        usuario = Usuario.objects.filter(firebase_uid=datos["localId"]).first()

        if usuario is None:
            return Response(
                {
                    "detail": "Tu registro está incompleto. Completa el registro para continuar.",
                    "codigo": "perfil_incompleto",
                    "id_token": datos["idToken"],
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        if not usuario.is_active:
            return Response({"detail": MENSAJE_LOGIN_FALLIDO}, status=status.HTTP_401_UNAUTHORIZED)

        if correo != usuario.correo:
            try:
                cuenta = fb_auth.get_user(usuario.firebase_uid, app=_firebase_app())
            except (FirebaseError, ValueError):
                return Response(
                    {"detail": "No pudimos comprobar el correo de acceso. Inténtalo más tarde."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            if not cuenta.email_verified or (cuenta.email or "").strip().lower() != correo:
                return Response(
                    {"detail": "Confirma el nuevo correo antes de iniciar sesión."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            try:
                actualizado = Usuario.objects.filter(pk=usuario.pk, correo=usuario.correo).update(correo=correo)
            except (IntegrityError, DuplicateKeyError):
                return Response(
                    {"detail": "Ese correo ya está asociado a otra cuenta."},
                    status=status.HTTP_409_CONFLICT,
                )
            if not actualizado:
                usuario.refresh_from_db(fields=["correo"])
                if usuario.correo != correo:
                    return Response(
                        {"detail": "El correo cambió durante el inicio de sesión. Vuelve a intentarlo."},
                        status=status.HTTP_409_CONFLICT,
                    )
            usuario.correo = correo

        # Generar Custom Token inyectando rol y nombre (las reglas de Firestore validan el autor del chat)
        try:
            custom_token = fb_auth.create_custom_token(
                usuario.firebase_uid,
                {"rol": usuario.rol, "nombre": usuario.nombre_mostrar},
                app=_firebase_app(),
            )
        except (FirebaseError, ValueError) as exc:
            logger.error("Error generando custom token para UID %s: %s", usuario.firebase_uid, exc)
            return Response(
                {"detail": "El servicio de inicio de sesión no está disponible. Inténtalo más tarde."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {
                "token_type": "Bearer",
                "id_token": datos["idToken"],
                "refresh_token": datos.get("refreshToken", ""),
                "expires_in": int(datos.get("expiresIn", 3600)),
                "firebase_custom_token": custom_token.decode("utf-8"),
                "perfil": PerfilConsultaSerializer(usuario).data,
            },
            status=status.HTTP_200_OK,
        )


class RegistroUsuarioView(APIView):
    authentication_classes = [FirebaseTokenSinPerfil]
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Registrar nuevo perfil",
        description="Crea un perfil asociado al token de Firebase. Realiza rollback si falla la validación en Django.",
        request=RegistroUsuarioSerializer,
        responses=respuestas_http({
            201: PerfilConsultaSerializer,
            400: OpenApiResponse(description="400 Bad Request: JSON mal formado o campos obligatorios faltantes."),
            409: OpenApiResponse(description="409 Conflict: Perfil ya registrado o teléfono duplicado."),
            422: OpenApiResponse(description="422 Unprocessable Content: Falla en validación de datos."),
        }),
    )
    def post(self, request):
        identidad = request.user
        if not getattr(identidad, "firebase_uid", None):
            return Response({"detail": "Identidad de Firebase no disponible."}, status=status.HTTP_401_UNAUTHORIZED)

        if Usuario.objects.filter(firebase_uid=identidad.firebase_uid).exists():
            return Response({"detail": "Ya existe un perfil registrado para este usuario."}, status=status.HTTP_409_CONFLICT)

        serializer = RegistroUsuarioSerializer(data=request.data)
        if not serializer.is_valid():
            errores = dict(serializer.errors)
            try:
                fb_auth.delete_user(identidad.firebase_uid, app=_firebase_app())
            except Exception:
                pass
            else:
                errores["reiniciar_alta"] = True
            telefono_duplicado = any(
                error.code == "telefono_duplicado" for error in errores.get("telefono", [])
            )
            codigo = status.HTTP_409_CONFLICT if telefono_duplicado else status.HTTP_400_BAD_REQUEST
            return Response(errores, status=codigo)

        data = serializer.validated_data

        correo = getattr(identidad, "correo", "").strip().lower()
        if not correo:
            try:
                fb_auth.delete_user(identidad.firebase_uid, app=_firebase_app())
            except Exception:
                pass
            return Response({"correo": ["No se pudo obtener un correo válido desde el token de autenticación."]}, status=status.HTTP_400_BAD_REQUEST)

        datos_persona, datos_entidad = construir_submodelos_registro(data)
        usuario = Usuario(
            firebase_uid=identidad.firebase_uid,
            correo=correo,
            tipo_cuenta=data["tipo_cuenta"],
            nombre_mostrar=data["nombre_mostrar"],
            biografia=data.get("biografia", ""),
            telefono=data.get("telefono", ""),
            datos_persona=datos_persona,
            datos_entidad=datos_entidad,
            privacidad_aceptada_en=timezone.now(),
        )
        
        # Guardamos pasando es_registro=True para activar el rollback interno si Django falla
        return guardar_usuario_o_responder(usuario, status_code=status.HTTP_201_CREATED, es_registro=True)


class CerrarSesionView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Cerrar sesión",
        description="Revoca los refresh tokens de Firebase en el servidor. El frontend también debe ejecutar auth.signOut().",
        request=None,
        responses=respuestas_http({
            200: OpenApiResponse(description="200 OK: Sesión cerrada correctamente y tokens revocados."),
            502: OpenApiResponse(description="502 Bad Gateway: No fue posible revocar los tokens en Firebase."),
        }),
    )
    def post(self, request):
        try:
            fb_auth.revoke_refresh_tokens(request.user.firebase_uid, app=_firebase_app())
        except Exception:
            logger.exception("Fallo al revocar tokens para UID %s", request.user.firebase_uid)
            return Response(
                {"detail": "No fue posible revocar la sesión correctamente en el servidor."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response({"detail": "Sesión cerrada correctamente y tokens revocados."}, status=status.HTTP_200_OK)


class PerfilDetalleView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Consultar perfil personal",
        description="Obtiene los datos del perfil del usuario autenticado.",
        responses=respuestas_http({
            200: PerfilConsultaSerializer,
            404: OpenApiResponse(description="404 Not Found: Perfil asociado no encontrado."),
        }),
    )
    def get(self, request):
        return Response(PerfilConsultaSerializer(request.user).data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Editar datos personales",
        description="Actualiza parcialmente los datos del perfil de Persona o Entidad.",
        request=PerfilUpdateSerializer,
        responses=respuestas_http({
            200: PerfilConsultaSerializer,
            400: OpenApiResponse(description="400 Bad Request: JSON mal formado o datos inválidos."),
            422: OpenApiResponse(description="422 Unprocessable Content: Datos con formato válido pero inválidos para el modelo."),
        }),
    )
    def patch(self, request):
        usuario = request.user
        serializer = PerfilUpdateSerializer(usuario, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        aplicar_cambios_perfil(usuario, serializer.validated_data)
        return guardar_usuario_o_responder(usuario)


class CorreoPerfilDisponibleView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=CorreoPerfilSerializer,
        responses=respuestas_http({204: OpenApiResponse(description="Correo disponible.")}),
    )
    def post(self, request):
        serializer = CorreoPerfilSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PerfilFotoView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        summary="Actualizar fotografía de perfil",
        description=(
            "Sube una imagen en multipart/form-data (campo 'foto' o 'imagen') a Cloudinary y actualiza el perfil. "
            "Formatos: JPG, PNG o WEBP, máx. 5 MB. Se valida el contenido real del archivo, no solo la extensión."
        ),
        request=inline_serializer(
            name="FotoUploadRequest",
            fields={"foto": serializers.ImageField(required=True, help_text=_AYUDA_IMAGEN)},
        ),
        responses=respuestas_http({
            200: PerfilConsultaSerializer,
            400: OpenApiResponse(description="400 Bad Request: Archivo faltante, con extensión o tipo no permitido, de más de 5 MB, dañado o cuyo contenido real no es una imagen JPG, PNG o WEBP."),
            415: RESPUESTA_415_MULTIPART,
            502: RESPUESTA_502_ALMACENAMIENTO,
        }),
    )
    def post(self, request):
        archivo = request.FILES.get("foto") or request.FILES.get("imagen")
        if not archivo:
            return Response({"foto": ["Debes adjuntar un archivo en el campo 'foto'."]}, status=status.HTTP_400_BAD_REQUEST)

        try:
            imagen_embebida = subir_imagen(archivo, carpeta="perfiles")
        except ArchivoInvalido as exc:
            return Response({"foto": [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)

        request.user.foto_perfil = imagen_embebida
        try:
            respuesta = guardar_usuario_o_responder(request.user)
        except Exception:
            eliminar_imagen(imagen_embebida)
            raise
        if respuesta.status_code >= 400:
            eliminar_imagen(imagen_embebida)  # no dejar la imagen huérfana en Cloudinary
        return respuesta


def _normalizar_busqueda(texto: str) -> str:
    """Elimina tildes/diacríticos y normaliza espacios y mayúsculas para búsqueda."""
    limpio = limpiar_espacios(texto)
    descompuesto = unicodedata.normalize("NFD", limpio)
    sin_tildes = "".join(c for c in descompuesto if unicodedata.category(c) != "Mn")
    return sin_tildes.casefold()


class TaxonomiaListView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Consultar catálogos de taxonomías",
        description=(
            "Retorna las taxonomías activas del sistema (categoria, nivel_esfuerzo, accesibilidad, "
            "habilidad, motivo_reporte). Si se indica ?tipo=, devuelve una lista plana; si se omite, "
            "las devuelve agrupadas por tipo. Admite búsqueda por texto con ?q= insensible a tildes."
        ),
        parameters=[
            OpenApiParameter(
                name="tipo",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                enum=[clave for clave, _ in Taxonomia.Tipo.choices],
                description="Filtra por un catálogo específico.",
            ),
            OpenApiParameter(
                name="q",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Texto a buscar en nombre o descripción (insensible a tildes y mayúsculas).",
            ),
        ],
        auth=[],
        responses=respuestas_http({
            200: TaxonomiaCatalogoSerializer(many=True),
            400: OpenApiResponse(description="400 Bad Request: parámetro 'tipo' inválido."),
        }),
    )
    def get(self, request):
        filtro = TaxonomiaFiltroSerializer(data=request.query_params)
        filtro.is_valid(raise_exception=True)

        tipo = filtro.validated_data.get("tipo")
        termino = limpiar_espacios(
            filtro.validated_data.get("q") or filtro.validated_data.get("search") or ""
        )

        consulta = Taxonomia.objects.filter(activa=True)
        if tipo:
            consulta = consulta.filter(tipo=tipo)

        items = list(consulta.order_by("nombre"))

        if termino:
            aguja = _normalizar_busqueda(termino)
            coinciden_nombre = []
            coinciden_descripcion = []
            for item in items:
                if aguja in _normalizar_busqueda(item.nombre):
                    coinciden_nombre.append(item)
                elif aguja in _normalizar_busqueda(item.descripcion):
                    coinciden_descripcion.append(item)
            items = coinciden_nombre + coinciden_descripcion

        serializados = TaxonomiaCatalogoSerializer(items, many=True).data

        if tipo:
            return Response(serializados, status=status.HTTP_200_OK)

        agrupadas = {clave: [] for clave, _ in Taxonomia.Tipo.choices}
        for item in serializados:
            agrupadas[item["tipo"]].append(item)

        return Response(agrupadas, status=status.HTTP_200_OK)


class HabilidadesPerfilView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Consultar habilidades destacadas",
        description="Obtiene las habilidades destacadas del perfil tipo persona autenticado.",
        responses=respuestas_http({
            200: inline_serializer(
                name="HabilidadesDestacadasResponse",
                fields={"habilidades_destacadas": serializers.ListField(child=serializers.DictField())},
            ),
        }),
    )
    def get(self, request):
        serializer = PerfilConsultaSerializer(request.user)
        return Response({"habilidades_destacadas": serializer.data["habilidades_destacadas"]}, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Actualizar habilidades (Reemplazo total)",
        description="Reemplaza la lista completa de habilidades destacadas de un perfil tipo persona.",
        request=HabilidadesUpdateSerializer,
        responses=respuestas_http({
            200: PerfilConsultaSerializer,
            400: OpenApiResponse(description="400 Bad Request: Perfil no es de persona o taxonomía inválida."),
            422: OpenApiResponse(description="422 Unprocessable Content: Regla de negocio no cumplida en habilidades."),
        }),
    )
    def put(self, request):
        return self._actualizar(request)

    @extend_schema(
        summary="Actualizar habilidades (Parcial)",
        description="Actualiza la lista de habilidades destacadas de un perfil tipo persona.",
        request=HabilidadesUpdateSerializer,
        responses=respuestas_http({
            200: PerfilConsultaSerializer,
            400: OpenApiResponse(description="400 Bad Request: Perfil no es de persona o taxonomía inválida."),
            422: OpenApiResponse(description="422 Unprocessable Content: Regla de negocio no cumplida en habilidades."),
        }),
    )
    def patch(self, request):
        return self._actualizar(request)

    def _actualizar(self, request):
        usuario = request.user
        if not usuario.datos_persona:
            return Response({"detail": "El apartado de habilidades aplica a perfiles de persona."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = HabilidadesUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        usuario.datos_persona.habilidades = serializer.validated_data["habilidades"]
        return guardar_usuario_o_responder(usuario)


def crear_actividad_desde_datos(usuario: Usuario, data: dict) -> Actividad:
    """Ensambla y guarda una Actividad a partir de datos validados."""
    clasificacion_data = data["clasificacion"]
    clasificacion = Clasificacion(
        categoria=TaxonomiaRef(**clasificacion_data["categoria"]),
        nivel_esfuerzo=TaxonomiaRef(**clasificacion_data["nivel_esfuerzo"]),
        accesibilidad=[TaxonomiaRef(**a) for a in clasificacion_data.get("accesibilidad", [])],
    )

    horario = Horario(**data["horario"])
    cupos = Cupos(total=data["cupos"]["total"], disponible=data["cupos"]["total"])
    costo_data = data.get("costo") or {"monto": 0}
    costo = Costo(**costo_data)

    ubicacion = None
    if data.get("ubicacion"):
        u_data = data["ubicacion"]
        punto = PuntoGeoJSON(coordinates=u_data["geo_exacta"]["coordinates"])
        ubicacion = Ubicacion(
            comuna=u_data["comuna"],
            direccion_privada=u_data["direccion_privada"],
            geo_exacta=punto,
        )

    creador = Creador(
        usuario_id=usuario.pk,
        nombre_mostrar=usuario.nombre_mostrar,
        tipo_cuenta=usuario.tipo_cuenta,
    )

    actividad = Actividad(
        titulo=data["titulo"],
        descripcion=data["descripcion"],
        modalidad=data["modalidad"],
        clasificacion=clasificacion,
        horario=horario,
        cupos=cupos,
        costo=costo,
        ubicacion=ubicacion,
        creador=creador,
        estado=Actividad.Estado.PUBLICADA,
    )

    actividad.save()
    sincronizar_sala_chat_actividad(actividad)
    _sincronizar_chat_seguro(agregar_miembro_chat, actividad.pk, usuario.firebase_uid)
    return actividad


def _finalizar_vencidas_seguro() -> None:
    """Ejecuta finalizar_actividades_vencidas() a lo sumo una vez por minuto sin romper la vista."""
    if not cache.add("lock_finalizar_actividades_vencidas", True, timeout=60):
        return
    try:
        finalizar_actividades_vencidas()
    except Exception:
        logger.exception("Error al finalizar actividades vencidas bajo demanda.")


class ActividadListCreateView(APIView):
    def get_permissions(self):
        """Todos los autenticados pueden ver (GET), solo publicadores pueden crear (POST)."""
        if self.request.method == "POST":
            return [IsAuthenticated(), PuedePublicarActividad()]
        return [IsAuthenticated()]

    @extend_schema(
        summary="Listar catálogo de actividades",
        description=(
            "Obtiene todas las actividades publicadas. Admite filtro opcional ?comuna=. Disponible para cualquier usuario autenticado. "
            "Cada actividad incluye `ubicacion` con `comuna` y `direccion_privada` (misma forma que en la ficha); "
            "las coordenadas exactas nunca se devuelven (RNF-06). En actividades online `ubicacion` es null."
        ),
        responses=respuestas_http({
            200: ActividadSerializer(many=True),
        }),
    )
    def get(self, request):
        _finalizar_vencidas_seguro()
        
        filtros = {
            "estado": Actividad.Estado.PUBLICADA,
            "horario__inicio__gt": timezone.now()
        }

        comuna = normalizar_comuna(request.query_params.get("comuna", ""))
        if comuna:
            filtros["ubicacion__comuna__iexact"] = comuna

        actividades = Actividad.objects.filter(**filtros).order_by("horario__inicio")

        serializer = ActividadSerializer(actividades, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Publicar nueva actividad",
        description="Publica una actividad. Solo disponible para personas (>=18) u organizaciones verificadas.",
        request=ActividadSerializer,
        responses=respuestas_http({
            201: ActividadSerializer,
            400: OpenApiResponse(description="400 Bad Request: Errores de validación."),
            403: OpenApiResponse(description="403 Forbidden: El usuario no es publicador."),
        }),
    )
    def post(self, request):
        serializer = ActividadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            actividad = crear_actividad_desde_datos(request.user, serializer.validated_data)
        except DjangoValidationError as exc:
            detalle = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response(detalle, status=status.HTTP_400_BAD_REQUEST)

        datos = ActividadSerializer(actividad, context={"request": request}).data
        return Response(
            {
                **datos,
                "mensaje": f"La actividad «{actividad.titulo}» fue publicada correctamente.",
            },
            status=status.HTTP_201_CREATED,
        )


class ActividadFotoView(APIView):
    permission_classes = [IsAuthenticated, PuedePublicarActividad]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        summary="Subir portada de actividad",
        description=(
            "Adjunta una imagen de portada a una actividad. Debes ser el creador de la misma. "
            "Formatos: JPG, PNG o WEBP, máx. 5 MB. Se valida el contenido real del archivo, no solo la extensión."
        ),
        request=inline_serializer(
            name="PortadaUploadRequest",
            fields={"foto": serializers.ImageField(required=True, help_text=_AYUDA_IMAGEN)},
        ),
        responses=respuestas_http({
            200: ActividadSerializer,
            400: OpenApiResponse(description="400 Bad Request: Archivo faltante, con extensión o tipo no permitido, de más de 5 MB, dañado o cuyo contenido real no es una imagen JPG, PNG o WEBP."),
            404: OpenApiResponse(description="404 Not Found: Actividad no encontrada o no te pertenece."),
            415: RESPUESTA_415_MULTIPART,
            502: RESPUESTA_502_ALMACENAMIENTO,
        }),
    )
    def post(self, request, actividad_id):
        try:
            oid = ObjectId(str(actividad_id))
        except (InvalidId, TypeError):
            return Response({"detail": "Actividad no encontrada o no tienes permiso."}, status=status.HTTP_404_NOT_FOUND)

        actividad = Actividad.objects.filter(pk=oid, creador__usuario_id=request.user.pk).first()
        if not actividad:
            return Response({"detail": "Actividad no encontrada o no tienes permiso."}, status=status.HTTP_404_NOT_FOUND)

        archivo = request.FILES.get("foto") or request.FILES.get("imagen_portada")
        if not archivo:
            return Response({"foto": ["Debes adjuntar un archivo."]}, status=status.HTTP_400_BAD_REQUEST)

        try:
            imagen_embebida = subir_imagen(archivo, carpeta="actividades")
        except ArchivoInvalido as exc:
            return Response({"foto": [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)

        actividad.imagen_portada = imagen_embebida
        try:
            actividad.save()
        except Exception:
            eliminar_imagen(imagen_embebida)  # no dejar la imagen huérfana en Cloudinary
            raise
        return Response(ActividadSerializer(actividad, context={"request": request}).data, status=status.HTTP_200_OK)


class DocumentosEntidadView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        summary="Subir documentos de empresa/institución",
        description=(
            "Sube los 4 archivos obligatorios para verificar la organización. El estado pasará a Pendiente. "
            "La solicitud es todo o nada: se validan los 4 documentos antes de subir cualquiera y, si falta o falla "
            "alguno, no se guarda ninguno y el estado no cambia. Formatos: JPG, PNG, WEBP o PDF, máx. 10 MB c/u."
        ),
        request=inline_serializer(
            name="DocumentosUploadRequest",
            fields={
                "erut": serializers.FileField(required=True, help_text=_AYUDA_DOCUMENTO),
                "documento_representacion": serializers.FileField(required=True, help_text=_AYUDA_DOCUMENTO),
                "cedula_anverso": serializers.FileField(required=True, help_text=_AYUDA_DOCUMENTO),
                "cedula_reverso": serializers.FileField(required=True, help_text=_AYUDA_DOCUMENTO),
            },
        ),
        responses=respuestas_http({
            200: PerfilConsultaSerializer,
            400: OpenApiResponse(description="400 Bad Request: Falta alguno de los 4 documentos, algún archivo es inválido (formato, contenido real o tamaño) o la organización ya está verificada. El detalle viene por campo, p. ej. {\"erut\": \"mensaje\"}."),
            415: RESPUESTA_415_MULTIPART,
            502: RESPUESTA_502_ALMACENAMIENTO,
        }),
    )
    def post(self, request):
        usuario = request.user
        if usuario.tipo_cuenta not in (Usuario.TipoCuenta.EMPRESA, Usuario.TipoCuenta.INSTITUCION):
            return Response({"detail": "Este endpoint es exclusivo para empresas o instituciones."}, status=status.HTTP_400_BAD_REQUEST)

        if usuario.verificacion_publicador and usuario.verificacion_publicador.estado == VerificacionPublicador.Estado.APROBADA:
            return Response({"detail": "La organización ya se encuentra verificada."}, status=status.HTTP_400_BAD_REQUEST)

        campos_requeridos = ["erut", "documento_representacion", "cedula_anverso", "cedula_reverso"]
        faltantes = [c for c in campos_requeridos if c not in request.FILES]

        if faltantes:
            return Response(
                {campo: ["Este documento es obligatorio para la revisión."] for campo in faltantes},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not usuario.verificacion_publicador:
            usuario.verificacion_publicador = VerificacionPublicador(
                documentos=DocumentosVerificacion()
            )
        elif not usuario.verificacion_publicador.documentos:
            usuario.verificacion_publicador.documentos = DocumentosVerificacion()

        try:
            subidos = subir_documentos(
                {campo: request.FILES[campo] for campo in campos_requeridos}, carpeta="verificaciones"
            )
        except ArchivosInvalidos as exc:
            return Response(exc.errores, status=status.HTTP_400_BAD_REQUEST)

        for campo, doc in subidos.items():
            setattr(usuario.verificacion_publicador.documentos, campo, doc)

        usuario.verificacion_publicador.estado = VerificacionPublicador.Estado.PENDIENTE
        usuario.verificacion_publicador.fecha_solicitud = timezone.now()

        mensaje_exito = "Sus documentos están siendo revisados le avisaremos apenas el proceso quede ok."
        return guardar_usuario_o_limpiar_documentos(usuario, subidos, mensaje_exito)


class SolicitudVerificacionPersonaView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        summary="Solicitar permiso de publicador (Persona)",
        description=(
            "Envía RUT y fotos de carnet (anverso y reverso) para verificar identidad. Ambas imágenes son "
            "obligatorias: sin ellas, o si alguna es inválida, no se guarda nada. "
            "Formatos: JPG, PNG, WEBP o PDF, máx. 10 MB c/u."
        ),
        request=inline_serializer(
            name="SolicitudVerificacionPersonaRequest",
            fields={
                "rut_numero": serializers.IntegerField(required=True),
                "rut_dv": serializers.CharField(required=True),
                "cedula_anverso": serializers.FileField(required=True, help_text=_AYUDA_DOCUMENTO),
                "cedula_reverso": serializers.FileField(required=True, help_text=_AYUDA_DOCUMENTO),
            },
        ),
        responses=respuestas_http({
            200: PerfilConsultaSerializer,
            400: OpenApiResponse(description="400 Bad Request: RUT inválido, falta el anverso o el reverso del carnet, algún archivo es inválido (formato, contenido real o tamaño) o el perfil ya está verificado. Errores de archivo en {\"cedula\": [mensajes]}."),
            415: RESPUESTA_415_MULTIPART,
            502: RESPUESTA_502_ALMACENAMIENTO,
        }),
    )
    def post(self, request):
        usuario = request.user
        if usuario.tipo_cuenta != Usuario.TipoCuenta.PERSONA:
            return Response({"detail": "Solo personas pueden usar este endpoint."}, status=status.HTTP_400_BAD_REQUEST)

        if usuario.verificacion_publicador and usuario.verificacion_publicador.estado == VerificacionPublicador.Estado.APROBADA:
            return Response({"detail": "Tu perfil ya está verificado."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = SolicitudVerificacionPersonaSerializer(data=request.data)
        errores = {} if serializer.is_valid() else dict(serializer.errors)
        if "cedula_anverso" not in request.FILES or "cedula_reverso" not in request.FILES:
            errores["cedula"] = ["Debes adjuntar el anverso y reverso del carnet."]
        if errores:  # RUT y documentos se reportan juntos
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)
        datos = serializer.validated_data

        etiquetas = {"cedula_anverso": "Anverso", "cedula_reverso": "Reverso"}
        try:
            subidos = subir_documentos(
                {campo: request.FILES[campo] for campo in etiquetas}, carpeta="verificaciones"
            )
        except ArchivosInvalidos as exc:
            return Response(
                {"cedula": [f"{etiquetas[c]}: {msg}" for c, msg in exc.errores.items()]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        anverso, reverso = subidos["cedula_anverso"], subidos["cedula_reverso"]

        if not usuario.verificacion_publicador:
            usuario.verificacion_publicador = VerificacionPublicador(
                documentos=DocumentosVerificacion()
            )
        elif not usuario.verificacion_publicador.documentos:
            usuario.verificacion_publicador.documentos = DocumentosVerificacion()

        usuario.verificacion_publicador.rut = datos["rut_completo"]
        usuario.verificacion_publicador.documentos.cedula_anverso = anverso
        usuario.verificacion_publicador.documentos.cedula_reverso = reverso
        usuario.verificacion_publicador.estado = VerificacionPublicador.Estado.PENDIENTE
        usuario.verificacion_publicador.fecha_solicitud = timezone.now()

        mensaje_exito = "Tus documentos están siendo revisados, te avisaremos apenas el proceso quede ok."
        return guardar_usuario_o_limpiar_documentos(usuario, subidos, mensaje_exito)


class ActividadDetalleView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Obtener detalle de actividad por ID",
        description=(
            "Retorna descripción íntegra, categoría, fecha/horario, "
            "duración en minutos, cupos (total y disponibles), costo y datos del creador. "
            "`ubicacion` incluye `comuna` y `direccion_privada` para cualquier usuario autenticado; "
            "las coordenadas exactas nunca se devuelven, tampoco al creador (RNF-06). "
            "En actividades online `ubicacion` es null."
        ),
        responses=respuestas_http({
            200: ActividadSerializer,
            404: OpenApiResponse(description="404 Not Found: Actividad no encontrada."),
        }),
    )
    def get(self, request, actividad_id):
        _finalizar_vencidas_seguro()
        
        try:
            oid = ObjectId(str(actividad_id))
        except (InvalidId, TypeError):
            # Se quitó el punto para cumplir literalmente la HU-017 CA 3
            return Response({"detail": "Actividad no encontrada"}, status=status.HTTP_404_NOT_FOUND)

        # Se eliminó .select_related("creador") porque creador es un campo embebido en MongoDB
        actividad = (
            Actividad.objects.filter(
                Q(pk=oid)
                & (Q(estado=Actividad.Estado.PUBLICADA) | Q(creador__usuario_id=request.user.pk))
            )
            .first()
        )
        if not actividad:
            return Response({"detail": "Actividad no encontrada"}, status=status.HTTP_404_NOT_FOUND)

        return Response(
            ActividadSerializer(actividad, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        summary="Editar o cancelar actividad",
        description=(
            "Actualiza parcialmente los datos de la actividad (título, descripción, horario) "
            "o cambia su estado a cancelada. Solo el creador puede realizar esta acción."
        ),
        request=ActividadUpdateSerializer,
        responses=respuestas_http({
            200: ActividadSerializer,
            400: OpenApiResponse(
                description="400 Bad Request: Datos inválidos o la actividad ya está cancelada."
            ),
            404: OpenApiResponse(
                description="404 Not Found: Actividad no encontrada o no te pertenece."
            ),
        }),
    )
    def patch(self, request, actividad_id):
        try:
            oid = ObjectId(str(actividad_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de actividad inválido."}, status=status.HTTP_400_BAD_REQUEST)

        actividad = Actividad.objects.filter(pk=oid, creador__usuario_id=request.user.pk).first()
        if not actividad:
            return Response(
                {"detail": "Actividad no encontrada o no tienes permiso para editarla."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if actividad.estado == Actividad.Estado.CANCELADA:
            return Response(
                {"detail": "No se puede modificar una actividad que ya ha sido cancelada."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Se quitó "actividad" como primer parámetro ya que es un serializers.Serializer normal, no un ModelSerializer
        serializer = ActividadUpdateSerializer(
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data

        if not datos:
            return Response(
                ActividadSerializer(actividad, context={"request": request}).data,
                status=status.HTTP_200_OK,
            )

        sincronizar_chat = False
        se_cancela = False

        if "titulo" in datos:
            actividad.titulo = datos["titulo"]
            sincronizar_chat = True

        if "descripcion" in datos:
            actividad.descripcion = datos["descripcion"]

        horario = datos.get("horario")
        if isinstance(horario, dict):
            if "inicio" in horario:
                actividad.horario.inicio = horario["inicio"]
            if "fin" in horario:
                actividad.horario.fin = horario["fin"]
                sincronizar_chat = True

        if datos.get("estado") == Actividad.Estado.CANCELADA:
            actividad.estado = Actividad.Estado.CANCELADA
            sincronizar_chat = True
            se_cancela = True

        try:
            actividad.save()
        except DjangoValidationError as exc:
            detalle = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response(detalle, status=status.HTTP_400_BAD_REQUEST)

        if sincronizar_chat:
            sincronizar_sala_chat_actividad(actividad)
        if se_cancela:
            procesar_cancelacion_actividad(actividad.pk)

        return Response(
            ActividadSerializer(actividad, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )



def _obtener_ip_cliente(request) -> str | None:
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


class ActividadInscripcionView(APIView):
    permission_classes = [IsAuthenticated, NoEsOrganizacion]

    @extend_schema(
        summary="Inscribirse a una actividad",
        description=(
            "Registra o reactiva la inscripción del usuario autenticado en una actividad publicada "
            "descontando atómicamente 1 cupo en MongoDB Atlas. Las organizaciones no pueden inscribirse."
        ),
        request=None,
        responses=respuestas_http({
            201: OpenApiResponse(description="201 Created: Inscripción confirmada y cupo descontado."),
            400: OpenApiResponse(description="400 Bad Request: ID inválido o actividad no disponible."),
            404: OpenApiResponse(description="404 Not Found: Actividad no encontrada."),
            409: OpenApiResponse(description="409 Conflict: Sin cupos disponibles o usuario ya inscrito."),
        }),
    )
    def post(self, request, actividad_id):
        try:
            oid = ObjectId(str(actividad_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de actividad inválido."}, status=status.HTTP_400_BAD_REQUEST)

        dispositivo = request.META.get("HTTP_USER_AGENT", "")
        ip_origen = _obtener_ip_cliente(request)

        try:
            inscripcion = inscribir(
                usuario=request.user,
                actividad_id=oid,
                ip_origen=ip_origen,
                dispositivo=dispositivo,
            )
        except SinCupos as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except YaInscrito as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except ActividadNoDisponible as exc:
            mensaje = str(exc)
            codigo = status.HTTP_404_NOT_FOUND if "no existe" in mensaje.lower() else status.HTTP_400_BAD_REQUEST
            return Response({"detail": mensaje}, status=codigo)

        return Response(
            {
                "id": str(inscripcion.pk),
                "actividad_id": str(inscripcion.actividad_id),
                "estado": inscripcion.estado,
                "fecha_inscripcion": inscripcion.fecha_inscripcion,
                "actividad_resumen": {
                    "titulo": inscripcion.actividad_resumen.titulo,
                    "fecha_inicio": inscripcion.actividad_resumen.fecha_inicio,
                    "comuna": inscripcion.actividad_resumen.comuna,
                },
            },
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        summary="Cancelar inscripción en una actividad",
        description=(
            "Cancela la inscripción confirmada del usuario autenticado y devuelve atómicamente "
            "1 cupo disponible en MongoDB Atlas."
        ),
        responses=respuestas_http({
            200: OpenApiResponse(description="200 OK: Inscripción cancelada y cupo devuelto."),
            400: OpenApiResponse(description="400 Bad Request: ID inválido o actividad ya iniciada."),
            404: OpenApiResponse(description="404 Not Found: Inscripción activa no encontrada."),
        }),
    )
    def delete(self, request, actividad_id):
        try:
            oid = ObjectId(str(actividad_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de actividad inválido."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            inscripcion = cancelar_inscripcion(usuario=request.user, actividad_id=oid)
        except InscripcionNoEncontrada as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except ActividadNoDisponible as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ErrorServicio as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        return Response(
            {
                "id": str(inscripcion.pk),
                "actividad_id": str(inscripcion.actividad_id),
                "estado": inscripcion.estado,
                "fecha_cancelacion": inscripcion.fecha_cancelacion,
            },
            status=status.HTTP_200_OK,
        )


def _misma_comuna(actividad, comuna: str) -> bool:
    return bool(actividad.ubicacion) and (actividad.ubicacion.comuna or "").casefold() == comuna.casefold()


class ActividadesCercanasView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Buscar actividades por proximidad (GPS)",
        description=(
            "Recibe coordenadas del dispositivo sin almacenarlas y devuelve actividades cercanas en km enteros usando $geoNear. "
            "Cada actividad incluye `ubicacion` con `comuna` y `direccion_privada` y `distancia_aprox_km`; "
            "las coordenadas exactas de la actividad nunca se devuelven (RNF-06)."
        ),
        request=ProximidadSerializer,
        responses=respuestas_http({
            200: ActividadSerializer(many=True),
            400: OpenApiResponse(description="400 Bad Request: coordenadas o radio inválidos."),
        }),
    )
    def post(self, request):
        serializer = ProximidadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data
        
        lat, lng, radio = datos["latitud"], datos["longitud"], datos["radio_km"]
        comuna = normalizar_comuna(datos.get("comuna", ""))

        # Filtros nativos para MongoDB
        query_match = {
            "estado": Actividad.Estado.PUBLICADA.value,
            "horario.inicio": {"$gt": timezone.now()}
        }
        if comuna:
            query_match["ubicacion.comuna"] = {
                "$regex": rf"^{re.escape(comuna)}$",
                "$options": "i",
            }

        # Pipeline de agregación: filtro, cálculo de distancia esférica y ordenamiento
        pipeline = [
            {
                "$geoNear": {
                    "near": {"type": "Point", "coordinates": [lng, lat]},
                    "distanceField": "distancia_mts",
                    "maxDistance": radio * 1000,
                    "spherical": True,
                    "query": query_match
                }
            },
            {
                "$project": {
                    "_id": 1,
                    "distancia_mts": 1
                }
            }
        ]

        # 1. Ejecutar consulta nativa
        resultados_raw = list(_coleccion_actividades().aggregate(pipeline))

        # 2. Extraer IDs ordenados y mapear la distancia redondeada
        orden_ids = [res["_id"] for res in resultados_raw]
        mapa_distancias = {
            res["_id"]: int(round(res["distancia_mts"] / 1000)) 
            for res in resultados_raw
        }

        # 3. Hidratar los modelos con Django ORM
        actividades_db = Actividad.objects.filter(pk__in=orden_ids)
        actividades_dict = {act.pk: act for act in actividades_db}

        # 4. Reconstruir la lista respetando el orden de $geoNear
        encontradas = []
        for oid in orden_ids:
            if oid in actividades_dict:
                encontradas.append((mapa_distancias[oid], actividades_dict[oid]))

        # 5. Serializar y adjuntar distancia pre-calculada
        resultado = ActividadSerializer(
            [act for _, act in encontradas], many=True, context={"request": request}
        ).data
        
        for item, (km, _) in zip(resultado, encontradas):
            item["distancia_aprox_km"] = km

        respuesta = Response(resultado, status=status.HTTP_200_OK)
        respuesta["Cache-Control"] = "no-store"
        return respuesta


class RecuperarPasswordView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    def handle_exception(self, exc):
        if isinstance(exc, Throttled):
            return Response(
                {"detail": "Demasiados intentos."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        return super().handle_exception(exc)

    @extend_schema(
        summary="Solicitar recuperación de contraseña",
        description="Envía un correo de restablecimiento vía Firebase si el email existe.",
        request=RecuperarPasswordSerializer,
        auth=[],
        responses=respuestas_http({
            200: OpenApiResponse(description="Siempre devuelve 200 para evitar enumeración de correos (seguridad)."),
        }),
    )
    def post(self, request):
        serializer = RecuperarPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        correo = serializer.validated_data["correo"].strip().lower()

        try:
            enviar_correo_recuperacion(correo)
        except (ServicioAutenticacionNoDisponible, ErrorServicio):
            pass

        return Response(
            {"detail": "Si el correo está registrado, en breve recibirás instrucciones para restablecer tu contraseña."},
            status=status.HTTP_200_OK,
        )


class RenovarSesionView(APIView):
    authentication_classes = []  # No requiere token Bearer en el header
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    @extend_schema(
        summary="Renovar sesión",
        description="Recibe el refresh_token de Firebase, valida que la cuenta siga activa en nuestra base de datos, y devuelve nuevos tokens.",
        request=inline_serializer(
            name="RefreshRequest",
            fields={"refresh_token": serializers.CharField(required=True)}
        ),
        responses=respuestas_http({
            200: OpenApiResponse(description="200 OK: Sesión renovada con nuevos tokens y perfil actualizado."),
            400: OpenApiResponse(description="400 Bad Request: Falta el refresh_token."),
            401: OpenApiResponse(description="401 Unauthorized: El refresh_token es inválido, expirado, o la cuenta fue desactivada."),
            403: OpenApiResponse(description="403 Forbidden: El usuario existe en Firebase pero no tiene perfil en MongoDB."),
        }),
    )
    def post(self, request):
        refresh_token = request.data.get("refresh_token")
        if not refresh_token or not isinstance(refresh_token, str):
            return Response({"detail": "Se requiere un refresh_token válido."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            from .services import renovar_sesion_firebase, TokenFirebaseInvalido, ServicioAutenticacionNoDisponible
            datos = renovar_sesion_firebase(refresh_token)
        except TokenFirebaseInvalido:
            return Response({"detail": "Tu sesión ha expirado o es inválida. Vuelve a iniciar sesión."}, status=status.HTTP_401_UNAUTHORIZED)
        except ServicioAutenticacionNoDisponible:
            return Response({"detail": "El servicio no está disponible temporalmente."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        usuario = Usuario.objects.filter(firebase_uid=datos["user_id"]).first()

        if usuario is None:
            return Response({"detail": "Perfil no registrado en el sistema."}, status=status.HTTP_403_FORBIDDEN)
        
        # Validar si un admin desactivó la cuenta mientras el usuario tenía sesión abierta
        if not usuario.is_active:
            return Response({"detail": "Esta cuenta se encuentra desactivada o suspendida."}, status=status.HTTP_401_UNAUTHORIZED)

        return Response(
            {
                "token_type": "Bearer",
                "id_token": datos["id_token"],
                "refresh_token": datos.get("refresh_token", ""),
                "expires_in": int(datos.get("expires_in", 3600)),
                "perfil": PerfilConsultaSerializer(usuario).data,
            },
            status=status.HTTP_200_OK,
        )


class ModerarMensajeChatView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Ocultar mensaje del chat",
        description="Marca un mensaje como oculto (oculto: true) en Firestore. Solo disponible para el organizador de la actividad o un administrador.",
        request=None,
        responses=respuestas_http({
            200: OpenApiResponse(description="200 OK: Mensaje oculto exitosamente."),
            403: OpenApiResponse(description="403 Forbidden: No tienes permiso para moderar esta sala."),
            404: OpenApiResponse(description="404 Not Found: Actividad no encontrada o el mensaje no existe en Firestore."),
        }),
    )
    def post(self, request, actividad_id, mensaje_id):
        try:
            oid = ObjectId(str(actividad_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de actividad inválido."}, status=status.HTTP_400_BAD_REQUEST)

        actividad = Actividad.objects.filter(pk=oid).first()
        if not actividad:
            return Response({"detail": "Actividad no encontrada."}, status=status.HTTP_404_NOT_FOUND)

        es_organizador = actividad.creador.usuario_id == request.user.pk
        if not (es_organizador or request.user.es_admin):
            return Response({"detail": "No tienes permiso para moderar esta sala de chat."}, status=status.HTTP_403_FORBIDDEN)

        from .services import moderar_chat
        # moderar_chat actualiza el documento agregando {oculto: True, moderado_por: admin_id}
        exito = moderar_chat(actividad.pk, str(mensaje_id), request.user.pk)
        
        if not exito:
            return Response({"detail": "El mensaje no existe en Firestore."}, status=status.HTTP_404_NOT_FOUND)

        return Response({"detail": "Mensaje ocultado exitosamente."}, status=status.HTTP_200_OK)


class MisInscripcionesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Consultar mis inscripciones",
        description=(
            "Devuelve **exclusivamente** las inscripciones del usuario autenticado extraído del token. "
            "Por reglas de seguridad, este endpoint no acepta ni procesa ningún ID de usuario por parámetro, "
            "garantizando que un usuario no pueda ver las inscripciones de otro.\n\n"
            "**Orden de resultados:** Agrupa primero las confirmadas y futuras, y luego el resto. "
            "El parámetro `ascendente` controla la dirección cronológica dentro de estos grupos."
        ),
        parameters=[
            OpenApiParameter(
                name="estado",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                enum=[Inscripcion.Estado.CONFIRMADA, Inscripcion.Estado.CANCELADA],
                description="Filtra por estado de inscripción ('confirmada' o 'cancelada').",
            ),
            OpenApiParameter(
                name="ascendente",
                type=bool,
                location=OpenApiParameter.QUERY,
                required=False,
                default=True,
                description="Si es true (por defecto), las futuras se ordenan ascendente y las pasadas descendente. Si es false, se invierte.",
            ),
        ],
        responses=respuestas_http({
            200: MiInscripcionSerializer(many=True),
            400: OpenApiResponse(description="400 Bad Request: Parámetro 'estado' inválido."),
        }),
    )
    def get(self, request):
        estado_param = (request.query_params.get("estado") or "").strip().lower()
        # Capturamos el parámetro booleano, por defecto True
        ascendente_param = request.query_params.get("ascendente", "true").strip().lower() == "true"
        estados_validos = {Inscripcion.Estado.CONFIRMADA, Inscripcion.Estado.CANCELADA}

        if estado_param and estado_param not in estados_validos:
            return Response(
                {"estado": ["Valor inválido. Use 'confirmada' o 'cancelada'."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        filtros = {"usuario": request.user}
        if estado_param:
            filtros["estado"] = estado_param

        inscripciones = list(Inscripcion.objects.filter(**filtros))
        ahora = timezone.now()

        def _fecha_inicio(insc):
            resumen = getattr(insc, "actividad_resumen", None)
            fecha = getattr(resumen, "fecha_inicio", None)
            return fecha or insc.fecha_inscripcion

        confirmadas_futuras = [
            insc
            for insc in inscripciones
            if insc.estado == Inscripcion.Estado.CONFIRMADA and _fecha_inicio(insc) > ahora
        ]
        resto = [
            insc
            for insc in inscripciones
            if not (insc.estado == Inscripcion.Estado.CONFIRMADA and _fecha_inicio(insc) > ahora)
        ]

        confirmadas_futuras.sort(key=lambda insc: _fecha_inicio(insc), reverse=not ascendente_param)
        resto.sort(key=lambda insc: _fecha_inicio(insc), reverse=ascendente_param)

        ordenadas = confirmadas_futuras + resto
        datos = MiInscripcionSerializer(ordenadas, many=True).data
        return Response(datos, status=status.HTTP_200_OK)


class ReporteCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Reportar contenido",
        description=(
            "Crea un reporte (estado inicial `pendiente`) sobre una actividad, un usuario o un mensaje de chat. "
            "El reportante se toma del token; no se acepta desde el cuerpo. "
            "Para `mensaje_chat` es obligatorio `actividad_id` y el texto del mensaje se copia al reporte "
            "(`snapshot_contenido`) como evidencia. Un mismo usuario solo puede reportar una vez cada elemento."
        ),
        request=CrearReporteSerializer,
        responses=respuestas_http({
            201: inline_serializer(
                name="ReporteCreadoRespuesta",
                fields={"id": serializers.CharField(), "estado": serializers.CharField()},
            ),
            400: OpenApiResponse(
                description="400 Bad Request: Datos inválidos, motivos inexistentes/inactivos o intento de auto-reporte."
            ),
            404: OpenApiResponse(description="404 Not Found: La actividad, usuario o mensaje reportado no existe."),
            409: OpenApiResponse(description="409 Conflict: Ya reportaste este contenido."),
            502: OpenApiResponse(description="502 Bad Gateway: No se pudo leer el mensaje desde Firestore."),
        }),
    )
    def post(self, request):
        serializer = CrearReporteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data

        try:
            reporte = crear_reporte(
                reportante=request.user,
                tipo=datos["tipo"],
                elemento_id=datos["elemento_id"],
                motivos=datos["motivos"],
                detalle=datos.get("detalle", ""),
                actividad_id=datos.get("actividad_id"),
            )
        except ElementoReportadoNoEncontrado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except AutoReporte as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ReporteDuplicado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except ChatNoDisponible as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        except DjangoValidationError as exc:
            detalle = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response(detalle, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {"id": str(reporte.pk), "estado": reporte.estado},
            status=status.HTTP_201_CREATED,
        )


class AdminReporteListView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Listar reportes (Admin)",
        description="Lista paginada de reportes ordenados por fecha (más recientes primero). Filtrable por ?estado=.",
        parameters=[
            OpenApiParameter(
                name="estado",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                enum=[c for c, _ in Reporte.Estado.choices],
            ),
            OpenApiParameter(name="page", type=int, location=OpenApiParameter.QUERY, required=False, default=1),
            OpenApiParameter(name="page_size", type=int, location=OpenApiParameter.QUERY, required=False, default=20),
        ],
        responses=respuestas_http({
            200: inline_serializer(
                name="AdminReportePaginado",
                fields={
                    "count": serializers.IntegerField(),
                    "page": serializers.IntegerField(),
                    "page_size": serializers.IntegerField(),
                    "results": AdminReporteSerializer(many=True),
                },
            ),
            400: OpenApiResponse(description="400 Bad Request: Parámetro 'estado' o paginación inválidos."),
        }),
    )
    def get(self, request):
        estado_raw = request.query_params.get("estado")
        filtros = {}
        if estado_raw is not None and str(estado_raw).strip() != "":
            estado = str(estado_raw).strip().lower()
            estados_validos = {c for c, _ in Reporte.Estado.choices}
            if estado not in estados_validos:
                return Response(
                    {"estado": ["Estado inválido. Use: pendiente, en_revision, resuelto o descartado."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            filtros["estado"] = estado

        try:
            page = max(int(request.query_params.get("page", 1)), 1)
            page_size = min(max(int(request.query_params.get("page_size", 20)), 1), 100)
        except (TypeError, ValueError):
            return Response({"detail": "Parámetros de paginación inválidos."}, status=status.HTTP_400_BAD_REQUEST)

        qs = Reporte.objects.filter(**filtros).order_by("-fecha_reporte")
        total = qs.count()
        inicio = (page - 1) * page_size
        items = list(qs[inicio : inicio + page_size])

        return Response(
            {
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": AdminReporteSerializer(items, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class AdminReporteDetalleView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Detalle de reporte (Admin)",
        description="Devuelve objetivo, motivos, detalle, copia del contenido (snapshot), reportante y resolución.",
        responses=respuestas_http({
            200: AdminReporteSerializer,
            400: OpenApiResponse(description="400 Bad Request: ID inválido."),
            404: OpenApiResponse(description="404 Not Found: Reporte no encontrado."),
        }),
    )
    def get(self, request, reporte_id):
        try:
            oid = ObjectId(str(reporte_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de reporte inválido."}, status=status.HTTP_400_BAD_REQUEST)

        reporte = Reporte.objects.filter(pk=oid).first()
        if not reporte:
            return Response({"detail": "Reporte no encontrado."}, status=status.HTTP_404_NOT_FOUND)

        return Response(AdminReporteSerializer(reporte).data, status=status.HTTP_200_OK)


class AdminReporteResolverView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Resolver o descartar reporte (Admin)",
        description="Registra la resolución administrativa y ejecuta la acción preventiva (ocultar mensaje, bloquear actividad o suspender cuenta).",
        request=ResolverReporteSerializer,
        responses=respuestas_http({
            200: AdminReporteSerializer,
            400: OpenApiResponse(description="400 Bad Request: Datos inválidos o acción incompatible con el objetivo."),
            404: OpenApiResponse(description="404 Not Found: Reporte o elemento objetivo no encontrado."),
            409: OpenApiResponse(description="409 Conflict: El reporte ya fue resuelto."),
        }),
    )
    def post(self, request, reporte_id):
        try:
            oid = ObjectId(str(reporte_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de reporte inválido."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = ResolverReporteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data

        try:
            reporte = resolver_reporte(
                reporte_id=oid,
                admin=request.user,
                accion=datos["accion"],
                estado=datos["estado"],
                observacion=datos.get("observacion", ""),
            )
        except ReporteNoEncontrado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except ElementoReportadoNoEncontrado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except ActividadNoDisponible as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except ReporteYaResuelto as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except AccionModeracionInvalida as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(AdminReporteSerializer(reporte).data, status=status.HTTP_200_OK)


class AdminActividadBloquearView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Bloquear actividad preventivamente (Admin)",
        description="Cambia la actividad a estado 'bloqueada' sin reporte previo, registra moderación y deja su chat en solo lectura.",
        request=BloquearActividadSerializer,
        responses=respuestas_http({
            200: ActividadSerializer,
            400: OpenApiResponse(description="400 Bad Request: ID o motivo inválido."),
            404: OpenApiResponse(description="404 Not Found: Actividad no encontrada."),
            409: OpenApiResponse(description="409 Conflict: La actividad ya está bloqueada."),
        }),
    )
    def post(self, request, actividad_id):
        try:
            oid = ObjectId(str(actividad_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de actividad inválido."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = BloquearActividadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            actividad = bloquear_actividad(oid, request.user, serializer.validated_data["motivo"])
        except ActividadNoDisponible as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except ActividadYaBloqueada as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        return Response(ActividadSerializer(actividad, context={"request": request}).data, status=status.HTTP_200_OK)


class AdminUsuarioListView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Listar y buscar usuarios (Admin)",
        description="Búsqueda paginada de cuentas por nombre o correo, filtrable por tipo_cuenta, rol y activo.",
        parameters=[
            OpenApiParameter(name="q", type=str, location=OpenApiParameter.QUERY, required=False),
            OpenApiParameter(name="tipo_cuenta", type=str, location=OpenApiParameter.QUERY, required=False, enum=[c for c, _ in Usuario.TipoCuenta.choices]),
            OpenApiParameter(name="rol", type=str, location=OpenApiParameter.QUERY, required=False, enum=[c for c, _ in Usuario.Rol.choices]),
            OpenApiParameter(name="activo", type=bool, location=OpenApiParameter.QUERY, required=False),
            OpenApiParameter(name="page", type=int, location=OpenApiParameter.QUERY, required=False, default=1),
            OpenApiParameter(name="page_size", type=int, location=OpenApiParameter.QUERY, required=False, default=20),
        ],
        responses=respuestas_http({200: AdminUsuarioListSerializer(many=True)}),
    )
    def get(self, request):
        filtros = {}
        tipo_cuenta = (request.query_params.get("tipo_cuenta") or "").strip().lower()
        if tipo_cuenta:
            if tipo_cuenta not in {c for c, _ in Usuario.TipoCuenta.choices}:
                return Response({"tipo_cuenta": ["Tipo de cuenta inválido."]}, status=status.HTTP_400_BAD_REQUEST)
            filtros["tipo_cuenta"] = tipo_cuenta

        rol = (request.query_params.get("rol") or "").strip().lower()
        if rol:
            if rol not in {c for c, _ in Usuario.Rol.choices}:
                return Response({"rol": ["Rol inválido."]}, status=status.HTTP_400_BAD_REQUEST)
            filtros["rol"] = rol

        activo_raw = request.query_params.get("activo")
        if activo_raw is not None and str(activo_raw).strip() != "":
            activo_str = str(activo_raw).strip().lower()
            if activo_str in ("true", "1"):
                filtros["is_active"] = True
            elif activo_str in ("false", "0"):
                filtros["is_active"] = False
            else:
                return Response({"activo": ["Use 'true' o 'false'."]}, status=status.HTTP_400_BAD_REQUEST)

        try:
            page = max(int(request.query_params.get("page", 1)), 1)
            page_size = min(max(int(request.query_params.get("page_size", 20)), 1), 100)
        except (TypeError, ValueError):
            return Response({"detail": "Parámetros de paginación inválidos."}, status=status.HTTP_400_BAD_REQUEST)

        qs = Usuario.objects.filter(**filtros).order_by("-fecha_registro")
        q = limpiar_espacios(str(request.query_params.get("q") or ""))
        if q:
            qs = qs.filter(Q(nombre_mostrar__icontains=q) | Q(correo__icontains=q))

        total = qs.count()
        inicio = (page - 1) * page_size
        items = list(qs[inicio : inicio + page_size])

        return Response(
            {
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": AdminUsuarioListSerializer(items, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class AdminUsuarioPerfilView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    def get(self, request, usuario_id):
        try:
            oid = ObjectId(str(usuario_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de usuario inválido."}, status=status.HTTP_400_BAD_REQUEST)

        usuario = Usuario.objects.filter(pk=oid).only("nombre_mostrar", "tipo_cuenta").first()
        if usuario is None:
            return Response({"detail": "Usuario no encontrado."}, status=status.HTTP_404_NOT_FOUND)

        return Response({
            "nombre_mostrar": usuario.nombre_mostrar,
            "tipo_cuenta": usuario.get_tipo_cuenta_display(),
        })


class AdminUsuarioDesactivarView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Desactivar cuenta de usuario (Admin)",
        description="Marca is_active=False, deshabilita en Firebase y revoca tokens. Un admin no puede desactivarse a sí mismo.",
        request=DesactivarUsuarioSerializer,
        responses=respuestas_http({200: AdminUsuarioListSerializer}),
    )
    def post(self, request, usuario_id):
        try:
            oid = ObjectId(str(usuario_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de usuario inválido."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = DesactivarUsuarioSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            usuario = desactivar_usuario_admin(oid, request.user, serializer.validated_data["motivo"])
        except ElementoReportadoNoEncontrado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except AccionModeracionInvalida as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(AdminUsuarioListSerializer(usuario).data, status=status.HTTP_200_OK)


class AdminUsuarioReactivarView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Reactivar cuenta de usuario (Admin)",
        description="Marca is_active=True y vuelve a habilitar el acceso en Firebase Auth.",
        request=None,
        responses=respuestas_http({200: AdminUsuarioListSerializer}),
    )
    def post(self, request, usuario_id):
        try:
            oid = ObjectId(str(usuario_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de usuario inválido."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            usuario = reactivar_usuario_admin(oid, request.user)
        except ElementoReportadoNoEncontrado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)

        return Response(AdminUsuarioListSerializer(usuario).data, status=status.HTTP_200_OK)


class AdminTaxonomiaListCreateView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Listar todas las taxonomías (Admin)",
        description="Lista taxonomías activas e inactivas, filtrable por ?tipo=.",
        parameters=[
            OpenApiParameter(name="tipo", type=str, location=OpenApiParameter.QUERY, required=False, enum=[c for c, _ in Taxonomia.Tipo.choices]),
        ],
        responses=respuestas_http({200: AdminTaxonomiaSerializer(many=True)}),
    )
    def get(self, request):
        tipo = (request.query_params.get("tipo") or "").strip().lower()
        qs = Taxonomia.objects.all().order_by("tipo", "nombre")
        if tipo:
            if tipo not in {c for c, _ in Taxonomia.Tipo.choices}:
                return Response({"tipo": ["Tipo de taxonomía inválido."]}, status=status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(tipo=tipo)
        return Response(AdminTaxonomiaSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Crear taxonomía (Admin)",
        description="Crea una nueva taxonomía. Responde 409 si ya existe (tipo + slug).",
        request=AdminTaxonomiaCreateSerializer,
        responses=respuestas_http({
            201: AdminTaxonomiaSerializer,
            409: OpenApiResponse(description="409 Conflict: Nombre duplicado en este tipo."),
        }),
    )
    def post(self, request):
        serializer = AdminTaxonomiaCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data

        try:
            tax = crear_taxonomia_admin(
                admin=request.user,
                tipo=datos["tipo"],
                nombre=datos["nombre"],
                descripcion=datos.get("descripcion", ""),
                activa=datos.get("activa", True),
            )
        except TaxonomiaDuplicada as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except ErrorServicio as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(AdminTaxonomiaSerializer(tax).data, status=status.HTTP_201_CREATED)


class AdminTaxonomiaUpdateView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Editar o desactivar taxonomía (Admin)",
        description="Actualiza nombre, descripción o estado activo. Responde 409 si el nuevo nombre choca con otra del mismo tipo.",
        request=AdminTaxonomiaUpdateSerializer,
        responses=respuestas_http({
            200: AdminTaxonomiaSerializer,
            404: OpenApiResponse(description="404 Not Found: Taxonomía no encontrada."),
            409: OpenApiResponse(description="409 Conflict: Nombre duplicado en este tipo."),
        }),
    )
    def patch(self, request, taxonomia_id):
        try:
            oid = ObjectId(str(taxonomia_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de taxonomía inválido."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = AdminTaxonomiaUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        try:
            tax = actualizar_taxonomia_admin(oid, serializer.validated_data)
        except ElementoReportadoNoEncontrado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except TaxonomiaDuplicada as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except ErrorServicio as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(AdminTaxonomiaSerializer(tax).data, status=status.HTTP_200_OK)


class AdminOrganizacionListView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Listar solicitudes de organizaciones (Admin)",
        description="Lista empresas/instituciones con solicitud de verificación, filtrable por ?estado=pendiente|aprobada|rechazada.",
        parameters=[
            OpenApiParameter(
                name="estado",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                enum=[c for c, _ in VerificacionPublicador.Estado.choices],
            ),
        ],
        responses=respuestas_http({200: AdminOrganizacionListSerializer(many=True)}),
    )
    def get(self, request):
        estado = (request.query_params.get("estado") or "").strip().lower()
        filtros = {
            "tipo_cuenta__in": [Usuario.TipoCuenta.EMPRESA, Usuario.TipoCuenta.INSTITUCION],
            "verificacion_publicador__isnull": False,
        }
        if estado:
            if estado not in {c for c, _ in VerificacionPublicador.Estado.choices}:
                return Response(
                    {"estado": ["Estado inválido. Use: pendiente, aprobada o rechazada."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            filtros["verificacion_publicador__estado"] = estado

        orgs = list(Usuario.objects.filter(**filtros))
        orgs.sort(
            key=lambda o: o.verificacion_publicador.fecha_solicitud if o.verificacion_publicador else o.fecha_registro,
            reverse=True,
        )
        return Response(AdminOrganizacionListSerializer(orgs, many=True).data, status=status.HTTP_200_OK)


class AdminOrganizacionDetalleView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Detalle y documentos firmados de organización (Admin)",
        description="Genera URLs firmadas de Cloudinary (5 min de vigencia) al vuelo. Nunca se guardan ni se loguean.",
        responses=respuestas_http({
            200: OpenApiResponse(description="200 OK: Detalle de la organización con URLs firmadas temporales."),
            404: OpenApiResponse(description="404 Not Found: Organización no encontrada."),
        }),
    )
    def get(self, request, usuario_id):
        try:
            oid = ObjectId(str(usuario_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de organización inválido."}, status=status.HTTP_400_BAD_REQUEST)

        org = Usuario.objects.filter(
            pk=oid,
            tipo_cuenta__in=[Usuario.TipoCuenta.EMPRESA, Usuario.TipoCuenta.INSTITUCION],
        ).first()
        if not org:
            return Response({"detail": "Organización no encontrada."}, status=status.HTTP_404_NOT_FOUND)

        documentos_firmados = {}
        docs = org.verificacion_publicador.documentos if org.verificacion_publicador else None
        if docs:
            for campo in ("erut", "documento_representacion", "cedula_anverso", "cedula_reverso"):
                doc = getattr(docs, campo, None)
                if doc:
                    documentos_firmados[campo] = {
                        "formato": doc.formato,
                        "subido_en": doc.subido_en,
                        "url_firmada": generar_url_firmada(doc, segundos=300),
                    }

        datos = AdminOrganizacionListSerializer(org).data
        datos["observacion"] = (
            org.verificacion_publicador.revision_admin.observacion
            if org.verificacion_publicador and org.verificacion_publicador.revision_admin
            else ""
        )
        datos["documentos"] = documentos_firmados

        respuesta = Response(datos, status=status.HTTP_200_OK)
        respuesta["Cache-Control"] = "no-store"
        return respuesta


class AdminOrganizacionAprobarView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Aprobar organización (Admin)",
        description="Cambia verificación a 'aprobada', registra revisión y promueve rol a 'publicador'.",
        request=AprobarOrganizacionSerializer,
        responses=respuestas_http({200: AdminOrganizacionListSerializer}),
    )
    def post(self, request, usuario_id):
        try:
            oid = ObjectId(str(usuario_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de organización inválido."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = AprobarOrganizacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            org = aprobar_organizacion(oid, request.user, serializer.validated_data.get("observacion", ""))
        except ElementoReportadoNoEncontrado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except (OrganizacionInvalida, DjangoValidationError) as exc:
            detalle = exc.message_dict if hasattr(exc, "message_dict") else {"detail": str(exc)}
            return Response(detalle, status=status.HTTP_400_BAD_REQUEST)

        return Response(AdminOrganizacionListSerializer(org).data, status=status.HTTP_200_OK)


class AdminOrganizacionRechazarView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Rechazar organización (Admin)",
        description="Cambia verificación a 'rechazada' guardando el motivo obligatorio.",
        request=RechazarOrganizacionSerializer,
        responses=respuestas_http({200: AdminOrganizacionListSerializer}),
    )
    def post(self, request, usuario_id):
        return self._guardar(request, usuario_id, rechazar_organizacion)

    @extend_schema(
        summary="Editar el motivo de una solicitud rechazada (Admin)",
        request=RechazarOrganizacionSerializer,
        responses=respuestas_http({200: AdminOrganizacionListSerializer}),
    )
    def patch(self, request, usuario_id):
        return self._guardar(request, usuario_id, editar_motivo_organizacion_rechazada)

    def _guardar(self, request, usuario_id, guardar):
        try:
            oid = ObjectId(str(usuario_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de organización inválido."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = RechazarOrganizacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            org = guardar(oid, request.user, serializer.validated_data["motivo"])
        except ElementoReportadoNoEncontrado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except OrganizacionInvalida as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(AdminOrganizacionListSerializer(org).data, status=status.HTTP_200_OK)


class AdminOrganizacionRevocarView(APIView):
    permission_classes = [IsAuthenticated, EsAdmin]

    @extend_schema(
        summary="Revocar permiso de publicador a organización (Admin)",
        description="Devuelve el rol de la organización a 'cliente' para que deje de poder publicar.",
        request=RevocarOrganizacionSerializer,
        responses=respuestas_http({200: AdminOrganizacionListSerializer}),
    )
    def post(self, request, usuario_id):
        try:
            oid = ObjectId(str(usuario_id))
        except (InvalidId, TypeError):
            return Response({"detail": "ID de organización inválido."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = RevocarOrganizacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            org = revocar_organizacion(oid, request.user, serializer.validated_data.get("motivo", ""))
        except ElementoReportadoNoEncontrado as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except OrganizacionInvalida as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(AdminOrganizacionListSerializer(org).data, status=status.HTTP_200_OK)