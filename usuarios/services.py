import json
import logging
import os
import time
from functools import lru_cache
import cloudinary
import cloudinary.exceptions
import cloudinary.uploader
import cloudinary.utils
import firebase_admin
import requests
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connections, router, transaction, IntegrityError
from django.utils import timezone
from django.utils.text import slugify
from firebase_admin import auth as fb_auth
from firebase_admin import credentials as fb_credentials
from firebase_admin import firestore as fb_firestore
from firebase_admin.exceptions import FirebaseError
from pymongo import MongoClient
from pymongo.errors import PyMongoError, DuplicateKeyError
from bson.objectid import ObjectId
from PIL import Image, UnidentifiedImageError
from .models import (
    Actividad,
    ActividadResumen,
    AuditoriaInscripcion,
    DocumentoPrivado,
    Imagen,
    Inscripcion,
    ObjetivoReporte,
    ParticipanteResumen,
    Reporte,
    Reportante,
    Usuario,
    Moderacion,
    ResolucionAdmin,
    RevisionAdmin,
    Taxonomia,
)

logger = logging.getLogger(__name__)

_MAX_REINTENTOS = 3

_TAMANO_MAX_IMAGEN = 5 * 1024 * 1024
_TAMANO_MAX_DOCUMENTO = 10 * 1024 * 1024
_TIPOS_IMAGEN = {"image/jpeg", "image/png", "image/webp"}
_TIPOS_DOCUMENTO = _TIPOS_IMAGEN | {"application/pdf"}
_EXTENSIONES_IMAGEN = {".jpg", ".jpeg", ".png", ".webp"}
_EXTENSIONES_DOCUMENTO = _EXTENSIONES_IMAGEN | {".pdf"}
_FORMATOS_CLOUDINARY_DOC = ["jpg", "jpeg", "png", "webp", "pdf"]


# Errores de negocio
class ErrorServicio(Exception):
    """Base de errores esperables; la vista los traduce a respuestas 4xx."""


class TokenFirebaseInvalido(ErrorServicio):
    """El ID token de Firebase es inválido, expiró o fue revocado."""


class ActividadNoDisponible(ErrorServicio):
    pass


class SinCupos(ErrorServicio):
    pass


class YaInscrito(ErrorServicio):
    pass


class InscripcionNoEncontrada(ErrorServicio):
    pass


class ArchivoInvalido(ErrorServicio):
    pass


class ArchivosInvalidos(ArchivoInvalido):
    """Uno o más archivos de un lote fueron rechazados. `errores` = {campo: mensaje}."""

    def __init__(self, errores: dict[str, str]):
        self.errores = errores
        super().__init__("; ".join(errores.values()))


class ErrorAlmacenamiento(ErrorServicio):
    """Cloudinary no está disponible o falló por causas ajenas al archivo (-> 502)."""


class CredencialesInvalidas(ErrorServicio):
    """Correo/contraseña incorrectos. Mensaje deliberadamente genérico."""


class DemasiadosIntentos(ErrorServicio):
    """Firebase bloqueó temporalmente los intentos de inicio de sesión."""


class ServicioAutenticacionNoDisponible(ErrorServicio):
    """No se pudo contactar o configurar Firebase Auth."""


class ElementoReportadoNoEncontrado(ErrorServicio):
    """La actividad, usuario o mensaje de chat que se quiere reportar no existe (-> 404)."""


class AutoReporte(ErrorServicio):
    """El usuario intentó reportar su propio contenido o su propia cuenta (-> 400)."""


class ReporteDuplicado(ErrorServicio):
    """Ya existe un reporte con la misma huella reportante:tipo:elemento (-> 409)."""


class ChatNoDisponible(ErrorServicio):
    """Firestore no respondió al leer un mensaje del chat (-> 502)."""


# FIREBASE ADMIN & CLOUD FIRESTORE
@lru_cache(maxsize=1)
def _obtener_credenciales():
    cred_dict = getattr(settings, "FIREBASE_CREDENTIALS_DICT", None)
    if isinstance(cred_dict, dict) and cred_dict:
        return fb_credentials.Certificate(cred_dict)

    cred_json = getattr(settings, "FIREBASE_CREDENTIALS_JSON", "")
    if cred_json:
        parsed = json.loads(cred_json) if isinstance(cred_json, str) else cred_json
        return fb_credentials.Certificate(parsed)

    cred_file = getattr(settings, "FIREBASE_CREDENTIALS_FILE", "") or getattr(
        settings, "FIREBASE_CREDENTIALS_PATH", ""
    )
    if cred_file:
        return fb_credentials.Certificate(str(cred_file))

    return fb_credentials.ApplicationDefault()


@lru_cache(maxsize=1)
def _firebase_app() -> firebase_admin.App:
    if firebase_admin._apps:
        return firebase_admin.get_app()

    cred = _obtener_credenciales()
    options = {}
    project_id = getattr(settings, "FIREBASE_PROJECT_ID", "")
    if project_id:
        options["projectId"] = project_id

    return firebase_admin.initialize_app(cred, options or None)


def verificar_token(token: str) -> dict:
    """Devuelve el payload decodificado del ID token o lanza TokenFirebaseInvalido."""
    app = _firebase_app()
    clock_skew = getattr(settings, "FIREBASE_AUTH_CLOCK_SKEW_SECONDS", 10)
    check_revoked = getattr(settings, "FIREBASE_AUTH_CHECK_REVOKED", False)

    try:
        return fb_auth.verify_id_token(
            token,
            app=app,
            check_revoked=check_revoked,
            clock_skew_seconds=clock_skew,
        )
    except fb_auth.RevokedIdTokenError as exc:
        raise TokenFirebaseInvalido("El token ha sido revocado. Inicia sesión nuevamente.") from exc
    except fb_auth.ExpiredIdTokenError as exc:
        raise TokenFirebaseInvalido("El token ha expirado. Renueva tu sesión.") from exc
    except (ValueError, fb_auth.InvalidIdTokenError, FirebaseError) as exc:
        raise TokenFirebaseInvalido("Token de Firebase inválido o expirado.") from exc


_FIREBASE_SIGNIN_URL = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"


def iniciar_sesion_firebase(correo: str, password: str) -> dict:
    """
    Verifica correo/contraseña contra Firebase Auth (REST signInWithPassword).
    El Admin SDK no puede validar contraseñas, por eso se usa la Web API Key.
    La contraseña solo viaja hacia Firebase: nunca se guarda ni se registra.
    Devuelve: idToken, refreshToken, expiresIn, localId.
    """
    api_key = getattr(settings, "FIREBASE_WEB_API_KEY", "")
    if not api_key:
        logger.error("FIREBASE_WEB_API_KEY no está configurada; login deshabilitado.")
        raise ServicioAutenticacionNoDisponible("Servicio de autenticación no configurado.")

    try:
        resp = requests.post(
            _FIREBASE_SIGNIN_URL,
            params={"key": api_key},
            json={"email": correo, "password": password, "returnSecureToken": True},
            timeout=10,
        )
    except requests.RequestException as exc:
        logger.warning("Fallo de red al contactar Firebase Auth: %s", type(exc).__name__)
        raise ServicioAutenticacionNoDisponible("Servicio de autenticación no disponible.") from exc

    if resp.status_code == 200:
        return resp.json()

    try:
        codigo = (resp.json().get("error") or {}).get("message", "")
    except ValueError:
        codigo = ""

    if resp.status_code == 400:
        if codigo.startswith("TOO_MANY_ATTEMPTS_TRY_LATER"):
            raise DemasiadosIntentos("Demasiados intentos.")
        logger.info("Login rechazado por Firebase: %s", codigo or "desconocido")
        raise CredencialesInvalidas("Credenciales inválidas.")

    logger.error("Respuesta inesperada de Firebase Auth (HTTP %s): %s", resp.status_code, codigo)
    raise ServicioAutenticacionNoDisponible("Servicio de autenticación no disponible.")


def validar_token(token: str) -> bool:
    try:
        verificar_token(token)
        return True
    except TokenFirebaseInvalido:
        return False


def obtener_uid(token: str) -> str:
    return verificar_token(token)["uid"]


def _firestore():
    return fb_firestore.client(app=_firebase_app())


def _doc_actividad(actividad_id):
    return _firestore().collection("actividades").document(str(actividad_id))


def coleccion_actividad_chat(actividad_id):
    return _doc_actividad(actividad_id).collection("mensajes")


def sincronizar_sala_chat_actividad(actividad: Actividad) -> None:
    try:
        creador = Usuario.objects.only("firebase_uid").get(pk=actividad.creador.usuario_id)
        solo_lectura = actividad.estado in (
            Actividad.Estado.BLOQUEADA,
            Actividad.Estado.CANCELADA,
            Actividad.Estado.FINALIZADA,
        )
        _doc_actividad(actividad.pk).set(
            {
                "actividad_id": str(actividad.pk),
                "titulo": actividad.titulo,
                "creador_usuario_id": str(actividad.creador.usuario_id),
                "creador_firebase_uid": creador.firebase_uid,
                "estado": actividad.estado,
                "solo_lectura": solo_lectura,
                "horario_fin": actividad.horario.fin,
                "actualizado_en": fb_firestore.SERVER_TIMESTAMP,
            },
            merge=True,
        )
    except Exception:
        logger.exception("No se pudo sincronizar sala de chat en Firestore (%s)", actividad.pk)


def agregar_miembro_chat(actividad_id, firebase_uid: str) -> None:
    _doc_actividad(actividad_id).collection("miembros").document(firebase_uid).set(
        {"activo": True, "desde": fb_firestore.SERVER_TIMESTAMP}
    )


def quitar_miembro_chat(actividad_id, firebase_uid: str) -> None:
    _doc_actividad(actividad_id).collection("miembros").document(firebase_uid).delete()


def moderar_chat(actividad_id, mensaje_id, admin_id) -> bool:
    """Oculta (no borra) un mensaje para conservar evidencia."""
    ref = coleccion_actividad_chat(actividad_id).document(str(mensaje_id))
    if not ref.get().exists:
        return False
    ref.update(
        {
            "oculto": True,
            "moderado_por": str(admin_id),
            "moderado_en": fb_firestore.SERVER_TIMESTAMP,
        }
    )
    return True


def crear_notificacion_usuario(
    firebase_uid: str,
    titulo: str,
    mensaje: str,
    tipo: str = "general",
    metadata: dict | None = None,
) -> bool:
    """Crea una notificación en Firestore con hasta 2 reintentos rápidos. Retorna True solo si se confirmó."""
    if not firebase_uid:
        return False

    payload = {
        "titulo": titulo,
        "mensaje": mensaje,
        "tipo": tipo,
        "leida": False,
        "metadata": metadata or {},
        "creado_en": fb_firestore.SERVER_TIMESTAMP,
    }

    for intento in range(3):
        try:
            _firestore().collection("usuarios_notificaciones").document(firebase_uid).collection(
                "items"
            ).add(payload)
            return True
        except Exception:
            if intento < 2:
                time.sleep(0.2 * (intento + 1))
                continue
            logger.exception("No se pudo crear notificación en Firestore para uid %s tras 3 intentos", firebase_uid)
            return False


# CLOUDINARY
def _configurar_cloudinary() -> None:
    cloud_name = getattr(settings, "CLOUDINARY_CLOUD_NAME", "")
    api_key = getattr(settings, "CLOUDINARY_API_KEY", "")
    api_secret = getattr(settings, "CLOUDINARY_API_SECRET", "")
    if cloud_name and api_key and api_secret:
        cloudinary.config(
            cloud_name=cloud_name,
            api_key=api_key,
            api_secret=api_secret,
            secure=True,
        )


_TIPO_POR_EXTENSION = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}


def _detectar_tipo_real(archivo) -> str | None:
    """Detecta el tipo por firma (magic bytes), ignorando nombre y Content-Type del cliente."""
    archivo.seek(0)
    cabecera = archivo.read(12)
    archivo.seek(0)
    if cabecera.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if cabecera.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if cabecera[:4] == b"RIFF" and cabecera[8:12] == b"WEBP":
        return "image/webp"
    if cabecera.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def _verificar_imagen_decodificable(archivo) -> None:
    """Descarta imágenes corruptas o truncadas antes de gastar una llamada a Cloudinary."""
    try:
        with Image.open(archivo) as img:
            img.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise ArchivoInvalido("La imagen está dañada o no se pudo leer.") from exc
    finally:
        archivo.seek(0)


def _subir_a_cloudinary(archivo, **opciones):
    """Envuelve uploader.upload traduciendo sus errores a excepciones de negocio."""
    try:
        return cloudinary.uploader.upload(archivo, **opciones)
    except cloudinary.exceptions.BadRequest as exc:
        logger.warning("Cloudinary rechazó el archivo: %s", exc)
        raise ArchivoInvalido("El servicio de imágenes rechazó el archivo. Verifica que sea válido.") from exc
    except Exception as exc:
        logger.exception("Fallo al subir a Cloudinary")
        raise ErrorAlmacenamiento("No fue posible guardar el archivo. Intenta nuevamente más tarde.") from exc


def _validar_archivo(
    archivo,
    tipos_mime: set[str],
    extensiones: set[str],
    tamano_max: int,
) -> str:
    nombre = getattr(archivo, "name", "") or ""
    extension = os.path.splitext(nombre)[1].lower()
    if extension not in extensiones:
        raise ArchivoInvalido("Extensión de archivo no permitida.")

    content_type = (getattr(archivo, "content_type", None) or "").lower()
    if content_type not in tipos_mime:
        raise ArchivoInvalido("Tipo de archivo no permitido.")

    if extension == ".pdf" and content_type != "application/pdf":
        raise ArchivoInvalido("El contenido no coincide con un archivo PDF válido.")
    if extension != ".pdf" and not content_type.startswith("image/"):
        raise ArchivoInvalido("El contenido no coincide con una imagen válida.")

    tamano = getattr(archivo, "size", 0) or 0
    if tamano <= 0 or tamano > tamano_max:
        raise ArchivoInvalido("El tamaño del archivo no es válido o supera el máximo permitido.")

    tipo_real = _detectar_tipo_real(archivo)
    if tipo_real is None or tipo_real not in tipos_mime:
        raise ArchivoInvalido("El contenido del archivo no corresponde a un formato permitido.")
    if _TIPO_POR_EXTENSION[extension] != tipo_real:
        raise ArchivoInvalido("La extensión del archivo no coincide con su contenido.")
    if tipo_real != "application/pdf":
        _verificar_imagen_decodificable(archivo)

    return extension


def subir_imagen(archivo, carpeta: str = "actividades") -> Imagen:
    """Sube una imagen pública y devuelve el embebido Imagen (solo public_id)."""
    _validar_archivo(archivo, _TIPOS_IMAGEN, _EXTENSIONES_IMAGEN, _TAMANO_MAX_IMAGEN)
    _configurar_cloudinary()
    resultado = _subir_a_cloudinary(
        archivo,
        folder=carpeta,
        resource_type="image",
        type="upload",
        allowed_formats=["jpg", "jpeg", "png", "webp"],
    )
    return Imagen(public_id=resultado["public_id"])


def _validar_documento(archivo) -> str:
    return _validar_archivo(archivo, _TIPOS_DOCUMENTO, _EXTENSIONES_DOCUMENTO, _TAMANO_MAX_DOCUMENTO)


def _enviar_documento(archivo, extension: str, carpeta: str) -> DocumentoPrivado:
    """Sube un documento ya validado como type='authenticated' con formatos estrictos."""
    _configurar_cloudinary()
    es_pdf = extension == ".pdf"
    recurso_cloudinary = "raw" if es_pdf else "image"

    resultado = _subir_a_cloudinary(
        archivo,
        folder=carpeta,
        resource_type=recurso_cloudinary,
        type="authenticated",
        allowed_formats=_FORMATOS_CLOUDINARY_DOC,
    )
    formato = (resultado.get("format") or extension.lstrip(".")).lower()
    return DocumentoPrivado(
        public_id=resultado["public_id"],
        resource_type=(
            DocumentoPrivado.TipoRecurso.ARCHIVO
            if es_pdf
            else DocumentoPrivado.TipoRecurso.IMAGEN
        ),
        formato=formato,
    )


def subir_documento(archivo, carpeta: str = "verificaciones") -> DocumentoPrivado:
    """Valida y sube un único documento sensible."""
    return _enviar_documento(archivo, _validar_documento(archivo), carpeta)


def subir_documentos(archivos: dict, carpeta: str = "verificaciones") -> dict[str, DocumentoPrivado]:
    """
    Sube varios documentos como una unidad (todo o nada).

    1. Valida TODOS antes de subir cualquiera; reporta los errores de cada campo juntos.
    2. Si algo falla durante la subida, borra de Cloudinary lo ya subido y relanza.
    """
    errores, extensiones = {}, {}
    for campo, archivo in archivos.items():
        try:
            extensiones[campo] = _validar_documento(archivo)
        except ArchivoInvalido as exc:
            errores[campo] = str(exc)
    if errores:
        raise ArchivosInvalidos(errores)

    subidos: dict[str, DocumentoPrivado] = {}
    try:
        for campo, archivo in archivos.items():
            subidos[campo] = _enviar_documento(archivo, extensiones[campo], carpeta)
    except ArchivoInvalido as exc:
        eliminar_documentos(subidos.values())
        raise ArchivosInvalidos({campo: str(exc)}) from exc
    except Exception:
        eliminar_documentos(subidos.values())
        raise
    return subidos


def eliminar_documento(documento: DocumentoPrivado) -> None:
    """Borra un documento privado de Cloudinary. Mejor esfuerzo: nunca lanza."""
    try:
        _configurar_cloudinary()
        cloudinary.uploader.destroy(
            documento.public_id,
            resource_type=documento.resource_type,
            type="authenticated",
            invalidate=True,
        )
    except Exception:
        logger.exception("No se pudo eliminar documento huérfano en Cloudinary: %s", documento.public_id)


def eliminar_documentos(documentos) -> None:
    for documento in list(documentos):
        eliminar_documento(documento)


def eliminar_imagen(imagen: Imagen) -> None:
    """Borra una imagen pública de Cloudinary. Mejor esfuerzo: nunca lanza."""
    try:
        _configurar_cloudinary()
        cloudinary.uploader.destroy(imagen.public_id, resource_type="image", type="upload", invalidate=True)
    except Exception:
        logger.exception("No se pudo eliminar imagen huérfana en Cloudinary: %s", imagen.public_id)


def generar_url_firmada(documento: DocumentoPrivado, segundos: int = 300) -> str:
    """URL de descarga con vencimiento para un DocumentoPrivado. Solo para admins."""
    _configurar_cloudinary()
    return cloudinary.utils.private_download_url(
        documento.public_id,
        documento.formato,
        resource_type=documento.resource_type,
        type="authenticated",
        expires_at=int(time.time()) + segundos,
    )


# MONGODB: ÍNDICES NATIVOS E INSCRIPCIONES ATÓMICAS
@lru_cache(maxsize=1)
def _obtener_db_nativa():
    """Conexión cruda y directa a PyMongo, saltando todos los wrappers de Django."""
    db_settings = settings.DATABASES["default"]
    cliente = MongoClient(db_settings["HOST"])
    return cliente[db_settings["NAME"]]


def _coleccion_actividades():
    return _obtener_db_nativa()[Actividad._meta.db_table]


def _coleccion_inscripciones():
    return _obtener_db_nativa()[Inscripcion._meta.db_table]


def _coleccion_usuarios():
    return _obtener_db_nativa()[Usuario._meta.db_table]


def crear_indices_nativos() -> None:
    """Crea índices complejos en MongoDB que el ORM aún no soporta nativamente."""
    _coleccion_actividades().create_index(
        [("ubicacion.geo_exacta", "2dsphere")],
        name="idx_act_geo_2dsphere",
    )

    _coleccion_usuarios().create_index(
        [("verificacion_publicador.rut", 1)],
        name="uniq_usuario_rut",
        unique=True,
        partialFilterExpression={"verificacion_publicador.rut": {"$type": "string"}},
    )

    _coleccion_usuarios().create_index(
        [("telefono", 1)],
        name="uniq_usuario_telefono",
        unique=True,
        partialFilterExpression={"telefono": {"$gt": ""}},
    )


def _descontar_cupo_atomico(actividad_id) -> bool:
    resultado = _coleccion_actividades().find_one_and_update(
        filter={
            "_id": ObjectId(str(actividad_id)),
            "estado": Actividad.Estado.PUBLICADA.value,
            "cupos.disponible": {"$gt": 0},
        },
        update={
            "$inc": {"cupos.disponible": -1},
            "$set": {"auditoria.actualizado_el": timezone.now()},
        },
        return_document=True,
    )
    return resultado is not None


def _devolver_cupo_atomico(actividad_id) -> bool:
    resultado = _coleccion_actividades().find_one_and_update(
        filter={
            "_id": ObjectId(str(actividad_id)),
            "$expr": {"$lt": ["$cupos.disponible", "$cupos.total"]},
        },
        update={
            "$inc": {"cupos.disponible": 1},
            "$set": {"auditoria.actualizado_el": timezone.now()},
        },
        return_document=True,
    )
    return resultado is not None


def _marcar_inscripcion_cancelada_atomica(inscripcion_id, fecha_cancelacion) -> bool:
    """Transiciona de forma atómica una inscripción confirmada a cancelada una sola vez."""
    resultado = _coleccion_inscripciones().update_one(
        filter={
            "_id": ObjectId(str(inscripcion_id)),
            "estado": Inscripcion.Estado.CONFIRMADA.value,
        },
        update={
            "$set": {
                "estado": Inscripcion.Estado.CANCELADA.value,
                "fecha_cancelacion": fecha_cancelacion,
            }
        },
    )
    return resultado.modified_count == 1


def _es_conflicto_transitorio(exc) -> bool:
    for _ in range(5):
        if exc is None:
            return False
        if isinstance(exc, PyMongoError) and exc.has_error_label("TransientTransactionError"):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def _sincronizar_chat_seguro(accion, actividad_pk, firebase_uid: str) -> None:
    try:
        accion(actividad_pk, firebase_uid)
    except Exception:
        logger.exception(
            "No se pudo sincronizar membresía de chat (actividad=%s, uid=%s)",
            actividad_pk,
            firebase_uid,
        )


def finalizar_actividades_vencidas() -> int:
    """Marca como FINALIZADA las actividades publicadas cuyo horario.fin ya pasó y pone su chat en solo lectura."""
    ahora = timezone.now()
    vencidas = list(
        Actividad.objects.filter(
            estado=Actividad.Estado.PUBLICADA,
            horario__fin__lte=ahora,
        )
    )
    for actividad in vencidas:
        actividad.estado = Actividad.Estado.FINALIZADA
        actividad.save(update_fields=["estado", "auditoria"])
        sincronizar_sala_chat_actividad(actividad)
    return len(vencidas)


def inscribir(usuario, actividad_id, ip_origen=None, dispositivo: str = "") -> Inscripcion:
    """Inscribe o reactiva inscripción con control atómico de cupos."""
    for intento in range(_MAX_REINTENTOS):
        try:
            try:
                actividad = Actividad.objects.get(pk=actividad_id)
            except Actividad.DoesNotExist as exc:
                raise ActividadNoDisponible("La actividad no existe.") from exc

            ahora = timezone.now()
            if actividad.estado != Actividad.Estado.PUBLICADA or actividad.horario.inicio <= ahora:
                raise ActividadNoDisponible("La actividad no admite inscripciones.")
            if actividad.creador.usuario_id == usuario.pk:
                raise ActividadNoDisponible("No puedes inscribirte en tu propia actividad.")

            inscripcion_existente = Inscripcion.objects.filter(
                actividad=actividad, usuario=usuario
            ).first()
            if inscripcion_existente and inscripcion_existente.estado == Inscripcion.Estado.CONFIRMADA:
                raise YaInscrito("Ya estás inscrito en esta actividad.")

            if not _descontar_cupo_atomico(actividad.pk):
                raise SinCupos("No quedan cupos disponibles.")

            try:
                resumen = ActividadResumen(
                    titulo=actividad.titulo,
                    fecha_inicio=actividad.horario.inicio,
                    comuna=actividad.ubicacion.comuna if actividad.ubicacion else "",
                    imagen_portada_public_id=(
                        actividad.imagen_portada.public_id if actividad.imagen_portada else ""
                    ),
                )
                participante = ParticipanteResumen(
                    nombre_mostrar=usuario.nombre_mostrar,
                    correo=usuario.correo,
                    telefono=usuario.telefono or "",
                )
                auditoria = AuditoriaInscripcion(
                    ip_origen=ip_origen, dispositivo=dispositivo[:255]
                )

                with transaction.atomic():
                    if inscripcion_existente:
                        inscripcion_existente.estado = Inscripcion.Estado.CONFIRMADA
                        inscripcion_existente.fecha_inscripcion = ahora
                        inscripcion_existente.fecha_cancelacion = None
                        inscripcion_existente.actividad_resumen = resumen
                        inscripcion_existente.participante_resumen = participante
                        inscripcion_existente.auditoria = auditoria
                        inscripcion_existente.save()
                        inscripcion = inscripcion_existente
                    else:
                        inscripcion = Inscripcion.objects.create(
                            actividad=actividad,
                            usuario=usuario,
                            actividad_resumen=resumen,
                            participante_resumen=participante,
                            auditoria=auditoria,
                        )
            except Exception:
                _devolver_cupo_atomico(actividad.pk)
                raise

            break
        except ErrorServicio:
            raise
        except Exception as exc:
            if _es_conflicto_transitorio(exc) and intento < _MAX_REINTENTOS - 1:
                continue
            raise

    actividad_pk_canonico = actividad.pk
    _sincronizar_chat_seguro(agregar_miembro_chat, actividad_pk_canonico, usuario.firebase_uid)
    crear_notificacion_usuario(
        firebase_uid=usuario.firebase_uid,
        titulo="Inscripción confirmada",
        mensaje=f"Tu cupo en '{actividad.titulo}' quedó confirmado.",
        tipo="inscripcion_confirmada",
        metadata={
            "actividad_id": str(actividad_pk_canonico),
            "inscripcion_id": str(inscripcion.pk),
        },
    )
    return inscripcion


def cancelar_inscripcion(usuario, actividad_id) -> Inscripcion:
    """Cancela una inscripción confirmada y devuelve el cupo de forma atómica."""
    for intento in range(_MAX_REINTENTOS):
        try:
            inscripcion = Inscripcion.objects.filter(
                actividad_id=actividad_id,
                usuario=usuario,
                estado=Inscripcion.Estado.CONFIRMADA,
            ).first()
            if not inscripcion:
                raise InscripcionNoEncontrada("No tienes una inscripción activa.")

            try:
                actividad = Actividad.objects.get(pk=inscripcion.actividad_id)
            except Actividad.DoesNotExist as exc:
                raise ActividadNoDisponible("La actividad no existe.") from exc

            if actividad.horario.inicio <= timezone.now():
                raise ActividadNoDisponible("La actividad ya comenzó.")

            ahora = timezone.now()
            if not _marcar_inscripcion_cancelada_atomica(inscripcion.pk, ahora):
                raise InscripcionNoEncontrada("No tienes una inscripción activa.")

            try:
                if not _devolver_cupo_atomico(actividad.pk):
                    raise ErrorServicio("No fue posible restituir el cupo disponible de la actividad")
            except Exception:
                _coleccion_inscripciones().update_one(
                    {"_id": ObjectId(str(inscripcion.pk))},
                    {"$set": {"estado": Inscripcion.Estado.CONFIRMADA.value, "fecha_cancelacion": None}},
                )
                logger.exception("Inconsistencia detectada y revertida al cancelar inscripción %s", inscripcion.pk)
                raise ErrorServicio("Ocurrió un error al cancelar. Por favor, inténtalo nuevamente.")

            inscripcion.refresh_from_db()
            break

        except ErrorServicio:
            raise
        except Exception as exc:
            if _es_conflicto_transitorio(exc) and intento < _MAX_REINTENTOS - 1:
                continue
            raise

    actividad_pk_canonico = actividad.pk
    _sincronizar_chat_seguro(quitar_miembro_chat, actividad_pk_canonico, usuario.firebase_uid)
    crear_notificacion_usuario(
        firebase_uid=usuario.firebase_uid,
        titulo="Inscripción cancelada",
        mensaje=f"Cancelaste tu inscripción en '{inscripcion.actividad_resumen.titulo}'.",
        tipo="inscripcion_cancelada",
        metadata={
            "actividad_id": str(actividad_pk_canonico),
            "inscripcion_id": str(inscripcion.pk),
        },
    )
    return inscripcion


_FIREBASE_OOB_URL = "https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode"


def enviar_correo_recuperacion(correo: str) -> None:
    api_key = getattr(settings, "FIREBASE_WEB_API_KEY", "")
    if not api_key:
        logger.error("FIREBASE_WEB_API_KEY no está configurada.")
        raise ServicioAutenticacionNoDisponible("Servicio de autenticación no configurado.")

    try:
        resp = requests.post(
            _FIREBASE_OOB_URL,
            params={"key": api_key},
            json={"requestType": "PASSWORD_RESET", "email": correo},
            timeout=10,
        )
    except requests.RequestException as exc:
        logger.warning("Fallo de red al contactar Firebase Auth: %s", type(exc).__name__)
        raise ServicioAutenticacionNoDisponible("Servicio de autenticación no disponible.") from exc

    if resp.status_code != 200:
        codigo_fb = ""
        try:
            codigo_fb = ((resp.json() or {}).get("error") or {}).get("message", "")
        except ValueError:
            codigo_fb = ""
        logger.warning(
            "Error enviando recuperación a Firebase (HTTP %s, código %s)",
            resp.status_code,
            codigo_fb or "desconocido",
        )
        raise ErrorServicio("No fue posible procesar la solicitud de recuperación.")


def procesar_cancelacion_actividad(actividad_id, por_moderacion: bool = False) -> int:
    """
    Cancela en lote todas las inscripciones confirmadas de una actividad cancelada o bloqueada
    y notifica a los usuarios afectados.
    Retorna la cantidad de notificaciones efectivamente confirmadas por Firestore.
    """
    inscripciones_afectadas = list(
        Inscripcion.objects.filter(
            actividad_id=actividad_id,
            estado=Inscripcion.Estado.CONFIRMADA,
        ).select_related("usuario")
    )
    if not inscripciones_afectadas:
        return 0

    ahora = timezone.now()
    ids_afectados = [ObjectId(str(insc.pk)) for insc in inscripciones_afectadas]

    _coleccion_inscripciones().update_many(
        filter={
            "_id": {"$in": ids_afectados},
            "estado": Inscripcion.Estado.CONFIRMADA.value,
        },
        update={
            "$set": {
                "estado": Inscripcion.Estado.CANCELADA.value,
                "fecha_cancelacion": ahora,
            }
        },
    )

    notificados = 0
    for inscripcion in inscripciones_afectadas:
        titulo_act = inscripcion.actividad_resumen.titulo
        if por_moderacion:
            titulo_notif = "Actividad bloqueada"
            mensaje_notif = (
                f"Lamentamos informarte que la actividad '{titulo_act}' "
                "ha sido suspendida por moderación."
            )
            tipo_notif = "actividad_bloqueada"
        else:
            titulo_notif = "Actividad suspendida"
            mensaje_notif = (
                f"Lamentamos informarte que la actividad '{titulo_act}' "
                "ha sido cancelada por el organizador."
            )
            tipo_notif = "actividad_cancelada"

        if crear_notificacion_usuario(
            firebase_uid=inscripcion.usuario.firebase_uid,
            titulo=titulo_notif,
            mensaje=mensaje_notif,
            tipo=tipo_notif,
            metadata={
                "actividad_id": str(actividad_id),
                "inscripcion_id": str(inscripcion.pk),
            },
        ):
            notificados += 1

    return notificados


_FIREBASE_TOKEN_URL = "https://securetoken.googleapis.com/v1/token"


def renovar_sesion_firebase(refresh_token: str) -> dict:
    """
    Intercambia un refresh_token válido por un nuevo id_token en Firebase Auth.
    Devuelve: id_token, refresh_token, expires_in, user_id.
    """
    api_key = getattr(settings, "FIREBASE_WEB_API_KEY", "")
    if not api_key:
        raise ServicioAutenticacionNoDisponible("FIREBASE_WEB_API_KEY no configurada.")

    try:
        resp = requests.post(
            _FIREBASE_TOKEN_URL,
            params={"key": api_key},
            json={"grant_type": "refresh_token", "refresh_token": refresh_token},
            timeout=10,
        )
    except requests.RequestException as exc:
        logger.warning("Fallo de red al contactar Firebase Auth Token API: %s", type(exc).__name__)
        raise ServicioAutenticacionNoDisponible("Servicio de autenticación no disponible.") from exc

    if resp.status_code == 200:
        return resp.json()

    if resp.status_code in (400, 401, 403):
        raise TokenFirebaseInvalido("El refresh token es inválido o ha sido revocado.")

    raise ServicioAutenticacionNoDisponible("Error inesperado al renovar la sesión.")


def obtener_mensaje_chat(actividad_id, mensaje_id) -> dict | None:
    """Lee un mensaje de Firestore (actividades/{id}/mensajes/{id}). None si no existe."""
    try:
        doc = coleccion_actividad_chat(actividad_id).document(str(mensaje_id)).get()
    except Exception as exc:
        logger.exception("No se pudo leer el mensaje %s de la actividad %s", mensaje_id, actividad_id)
        raise ChatNoDisponible("No fue posible consultar el chat. Intenta nuevamente más tarde.") from exc
    return doc.to_dict() if doc.exists else None


def crear_reporte(
    reportante: Usuario,
    tipo: str,
    elemento_id: str,
    motivos: list,
    detalle: str = "",
    actividad_id=None,
) -> Reporte:
    """
    Crea un reporte en estado 'pendiente'.
    """
    Tipo = ObjetivoReporte.Tipo
    elemento_id = str(elemento_id)
    actividad_oid = None
    snapshot = ""

    if tipo == Tipo.ACTIVIDAD:
        actividad = Actividad.objects.filter(pk=ObjectId(elemento_id)).first()
        if actividad is None:
            raise ElementoReportadoNoEncontrado("La actividad que intentas reportar no existe.")
        if actividad.creador.usuario_id == reportante.pk:
            raise AutoReporte("No puedes reportar tu propia actividad.")

    elif tipo == Tipo.USUARIO:
        objetivo = Usuario.objects.filter(pk=ObjectId(elemento_id)).only("pk").first()
        if objetivo is None:
            raise ElementoReportadoNoEncontrado("El usuario que intentas reportar no existe.")
        if objetivo.pk == reportante.pk:
            raise AutoReporte("No puedes reportarte a ti mismo.")

    elif tipo == Tipo.MENSAJE_CHAT:
        actividad_oid = ObjectId(str(actividad_id))
        if not Actividad.objects.filter(pk=actividad_oid).exists():
            raise ElementoReportadoNoEncontrado("La actividad del mensaje no existe.")
        mensaje = obtener_mensaje_chat(actividad_oid, elemento_id)
        if mensaje is None:
            raise ElementoReportadoNoEncontrado("El mensaje que intentas reportar no existe.")
        if mensaje.get("autor_uid") == reportante.firebase_uid:
            raise AutoReporte("No puedes reportar tus propios mensajes.")
        snapshot = str(mensaje.get("texto") or "")

    else:
        raise ErrorServicio("Tipo de reporte no soportado.")

    huella = f"{reportante.pk}:{tipo}:{elemento_id}"
    if Reporte.objects.filter(huella=huella).exists():
        raise ReporteDuplicado("Ya reportaste este contenido")

    reporte = Reporte(
        reportante=Reportante(usuario_id=reportante.pk, nombre_mostrar=reportante.nombre_mostrar),
        objetivo=ObjetivoReporte(
            tipo=tipo,
            elemento_id=elemento_id,
            actividad_id=actividad_oid,
            snapshot_contenido=snapshot,
        ),
        motivo=list(motivos),
        detalle_usuario=detalle or "",
        estado=Reporte.Estado.PENDIENTE,
        huella=huella,
    )
    try:
        reporte.save()
    except (IntegrityError, DuplicateKeyError) as exc:
        raise ReporteDuplicado("Ya reportaste este contenido") from exc
    except DjangoValidationError as exc:
        if hasattr(exc, "error_dict") and "huella" in exc.error_dict:
            raise ReporteDuplicado("Ya reportaste este contenido") from exc
        raise
    return reporte


class ReporteNoEncontrado(ErrorServicio):
    pass


class ReporteYaResuelto(ErrorServicio):
    pass


class AccionModeracionInvalida(ErrorServicio):
    pass


class ActividadYaBloqueada(ErrorServicio):
    pass


def bloquear_actividad(actividad_id, admin: Usuario, motivo: str) -> Actividad:
    """Bloquea una actividad preventivamente, cancela inscripciones activas y deja su chat en solo lectura."""
    actividad = Actividad.objects.filter(pk=ObjectId(str(actividad_id))).first()
    if actividad is None:
        raise ActividadNoDisponible("La actividad no existe.")
    if actividad.estado == Actividad.Estado.BLOQUEADA:
        raise ActividadYaBloqueada("La actividad ya se encuentra bloqueada.")

    actividad.estado = Actividad.Estado.BLOQUEADA
    actividad.moderacion = Moderacion(
        bloqueado_por_admin_id=admin.pk,
        motivo=motivo.strip(),
        fecha_bloqueo=timezone.now(),
    )
    actividad.save()
    sincronizar_sala_chat_actividad(actividad)
    procesar_cancelacion_actividad(actividad.pk, por_moderacion=True)

    creador = Usuario.objects.filter(pk=actividad.creador.usuario_id).only("firebase_uid").first()
    if creador:
        crear_notificacion_usuario(
            firebase_uid=creador.firebase_uid,
            titulo="Actividad bloqueada por moderación",
            mensaje=f"Tu actividad '{actividad.titulo}' fue bloqueada. Motivo: {motivo.strip()}",
            tipo="actividad_bloqueada",
            metadata={"actividad_id": str(actividad.pk)},
        )
    return actividad


def suspender_cuenta(usuario_id, admin: Usuario) -> Usuario:
    """Desactiva la cuenta (is_active=False), la deshabilita en Firebase Auth y revoca sus refresh tokens."""
    objetivo = Usuario.objects.filter(pk=ObjectId(str(usuario_id))).first()
    if objetivo is None:
        raise ElementoReportadoNoEncontrado("El usuario objetivo no existe.")
    if objetivo.pk == admin.pk:
        raise AccionModeracionInvalida("No puedes suspender tu propia cuenta de administrador.")
    if objetivo.es_admin:
        raise AccionModeracionInvalida("No se puede suspender a otro administrador desde la API.")

    objetivo.is_active = False
    objetivo.save(update_fields=["is_active"])

    try:
        app = _firebase_app()
        fb_auth.update_user(objetivo.firebase_uid, disabled=True, app=app)
        fb_auth.revoke_refresh_tokens(objetivo.firebase_uid, app=app)
    except Exception:
        logger.exception("Cuenta %s desactivada, pero falló la revocación/deshabilitación en Firebase.", objetivo.pk)
    return objetivo


def resolver_reporte(
    reporte_id,
    admin: Usuario,
    accion: str,
    estado: str,
    observacion: str = "",
) -> Reporte:
    """Resuelve o descarta un reporte ejecutando la acción preventiva correspondiente."""
    reporte = Reporte.objects.filter(pk=ObjectId(str(reporte_id))).first()
    if reporte is None:
        raise ReporteNoEncontrado("El reporte no existe.")

    if reporte.estado in (Reporte.Estado.RESUELTO, Reporte.Estado.DESCARTADO):
        raise ReporteYaResuelto("Este reporte ya fue resuelto anteriormente.")

    if estado == Reporte.Estado.DESCARTADO and accion != ResolucionAdmin.Accion.SIN_ACCION:
        raise AccionModeracionInvalida(
            "Un reporte descartado solo puede registrarse con la acción 'sin_accion'."
        )

    tipo_obj = reporte.objetivo.tipo
    elem_id = reporte.objetivo.elemento_id
    obs_limpia = (observacion or "").strip()

    if accion == ResolucionAdmin.Accion.CONTENIDO_OCULTADO:
        if tipo_obj != ObjetivoReporte.Tipo.MENSAJE_CHAT or not reporte.objetivo.actividad_id:
            raise AccionModeracionInvalida(
                "La acción 'contenido_ocultado' solo aplica a reportes de mensajes de chat."
            )
        exito = moderar_chat(reporte.objetivo.actividad_id, elem_id, admin.pk)
        if not exito:
            raise ElementoReportadoNoEncontrado("El mensaje reportado ya no existe en Firestore.")

    elif accion == ResolucionAdmin.Accion.ACTIVIDAD_BLOQUEADA:
        if tipo_obj != ObjetivoReporte.Tipo.ACTIVIDAD:
            raise AccionModeracionInvalida(
                "La acción 'actividad_bloqueada' solo aplica a reportes de actividades."
            )
        motivo = obs_limpia or "Bloqueada por revisión de reporte comunitario."
        try:
            bloquear_actividad(elem_id, admin, motivo)
        except ActividadYaBloqueada:
            pass

    elif accion == ResolucionAdmin.Accion.CUENTA_SUSPENDIDA:
        if tipo_obj != ObjetivoReporte.Tipo.USUARIO:
            raise AccionModeracionInvalida(
                "La acción 'cuenta_suspendida' solo aplica a reportes de usuarios."
            )
        suspender_cuenta(elem_id, admin)

    elif accion == ResolucionAdmin.Accion.ADVERTENCIA:
        uid_destino = None
        if tipo_obj == ObjetivoReporte.Tipo.USUARIO:
            u = Usuario.objects.filter(pk=ObjectId(elem_id)).only("firebase_uid").first()
            uid_destino = u.firebase_uid if u else None
        elif tipo_obj == ObjetivoReporte.Tipo.ACTIVIDAD:
            act = Actividad.objects.filter(pk=ObjectId(elem_id)).first()
            if act:
                u = Usuario.objects.filter(pk=act.creador.usuario_id).only("firebase_uid").first()
                uid_destino = u.firebase_uid if u else None
        if uid_destino:
            crear_notificacion_usuario(
                firebase_uid=uid_destino,
                titulo="Advertencia de moderación",
                mensaje=obs_limpia or "Recibiste una advertencia por incumplimiento de normas comunitarias.",
                tipo="advertencia_moderacion",
                metadata={"reporte_id": str(reporte.pk)},
            )

    reporte.estado = estado
    reporte.resolucion_admin = ResolucionAdmin(
        admin_id=admin.pk,
        accion_tomada=accion,
        observacion=obs_limpia,
        fecha_resolucion=timezone.now(),
    )
    reporte.save()
    return reporte


class TaxonomiaDuplicada(ErrorServicio):
    """Ya existe una taxonomía con el mismo tipo y slug (-> 409)."""


class OrganizacionInvalida(ErrorServicio):
    """El usuario no es una organización o no tiene solicitud de verificación (-> 400)."""


def desactivar_usuario_admin(usuario_id, admin: Usuario, motivo: str) -> Usuario:
    """Desactiva una cuenta (is_active=False), la deshabilita en Firebase y revoca tokens."""
    objetivo = suspender_cuenta(usuario_id, admin)
    crear_notificacion_usuario(
        firebase_uid=objetivo.firebase_uid,
        titulo="Cuenta desactivada",
        mensaje=f"Tu cuenta fue desactivada por administración. Motivo: {motivo.strip()}",
        tipo="cuenta_desactivada",
        metadata={"admin_id": str(admin.pk)},
    )
    return objetivo


def reactivar_usuario_admin(usuario_id, admin: Usuario) -> Usuario:
    """Reactiva una cuenta desactivada en MongoDB y la habilita en Firebase Auth."""
    objetivo = Usuario.objects.filter(pk=ObjectId(str(usuario_id))).first()
    if objetivo is None:
        raise ElementoReportadoNoEncontrado("El usuario no existe.")

    objetivo.is_active = True
    objetivo.save(update_fields=["is_active"])

    try:
        fb_auth.update_user(objetivo.firebase_uid, disabled=False, app=_firebase_app())
    except Exception:
        logger.exception("Cuenta %s reactivada en BD, pero falló update_user(disabled=False) en Firebase.", objetivo.pk)

    crear_notificacion_usuario(
        firebase_uid=objetivo.firebase_uid,
        titulo="Cuenta reactivada",
        mensaje="Tu cuenta fue reactivada por administración. Ya puedes iniciar sesión nuevamente.",
        tipo="cuenta_reactivada",
        metadata={"admin_id": str(admin.pk)},
    )
    return objetivo


def crear_taxonomia_admin(admin: Usuario, tipo: str, nombre: str, descripcion: str = "", activa: bool = True) -> Taxonomia:
    """Crea una taxonomía validando unicidad (tipo + slug) y registrando auditoría."""
    from .models import Auditoria

    nombre_limpio = " ".join(str(nombre).split()).strip()
    slug_generado = slugify(nombre_limpio)
    if not slug_generado:
        raise ErrorServicio("El nombre no genera un slug válido.")

    if Taxonomia.objects.filter(tipo=tipo, slug=slug_generado).exists():
        raise TaxonomiaDuplicada("Ya existe una taxonomía con ese nombre en este tipo.")

    tax = Taxonomia(
        tipo=tipo,
        nombre=nombre_limpio,
        slug=slug_generado,
        descripcion=(descripcion or "").strip(),
        activa=bool(activa),
        auditoria=Auditoria(creado_por=admin.pk),
    )
    try:
        tax.save()
    except (IntegrityError, DuplicateKeyError) as exc:
        raise TaxonomiaDuplicada("Ya existe una taxonomía con ese nombre en este tipo.") from exc
    except DjangoValidationError as exc:
        if hasattr(exc, "error_dict") and ("slug" in exc.error_dict or "__all__" in exc.error_dict):
            raise TaxonomiaDuplicada("Ya existe una taxonomía con ese nombre en este tipo.") from exc
        raise
    return tax


def actualizar_taxonomia_admin(taxonomia_id, datos: dict) -> Taxonomia:
    """Actualiza nombre, descripción o estado activo de una taxonomía respetando (tipo + slug)."""
    tax = Taxonomia.objects.filter(pk=ObjectId(str(taxonomia_id))).first()
    if tax is None:
        raise ElementoReportadoNoEncontrado("La taxonomía no existe.")

    if "nombre" in datos:
        nombre_limpio = " ".join(str(datos["nombre"]).split()).strip()
        nuevo_slug = slugify(nombre_limpio)
        if not nuevo_slug:
            raise ErrorServicio("El nombre no genera un slug válido.")
        if Taxonomia.objects.filter(tipo=tax.tipo, slug=nuevo_slug).exclude(pk=tax.pk).exists():
            raise TaxonomiaDuplicada("Ya existe otra taxonomía con ese nombre en este tipo.")
        tax.nombre = nombre_limpio
        tax.slug = nuevo_slug

    if "descripcion" in datos:
        tax.descripcion = (datos["descripcion"] or "").strip()

    if "activa" in datos:
        tax.activa = bool(datos["activa"])

    try:
        tax.save()
    except (IntegrityError, DuplicateKeyError) as exc:
        raise TaxonomiaDuplicada("Ya existe otra taxonomía con ese nombre en este tipo.") from exc
    return tax


def _obtener_organizacion_o_error(usuario_id) -> Usuario:
    org = Usuario.objects.filter(pk=ObjectId(str(usuario_id))).first()
    if org is None:
        raise ElementoReportadoNoEncontrado("Organización no encontrada.")
    if org.tipo_cuenta not in (Usuario.TipoCuenta.EMPRESA, Usuario.TipoCuenta.INSTITUCION):
        raise OrganizacionInvalida("La cuenta indicada no corresponde a una organización.")
    return org


_DOCS_OBLIGATORIOS_ORG = ("erut", "documento_representacion", "cedula_anverso", "cedula_reverso")


def aprobar_organizacion(usuario_id, admin: Usuario, observacion: str = "") -> Usuario:
    """Aprueba la verificación de una organización y la promueve a rol publicador."""
    from .models import VerificacionPublicador

    org = _obtener_organizacion_o_error(usuario_id)
    if not org.verificacion_publicador or not org.verificacion_publicador.documentos:
        raise OrganizacionInvalida("La organización no ha enviado documentos de verificación.")
    if org.verificacion_publicador.estado == VerificacionPublicador.Estado.APROBADA:
        raise OrganizacionInvalida("La organización ya se encuentra aprobada.")
    if not org.datos_entidad or not org.datos_entidad.rut:
        raise OrganizacionInvalida("La organización no tiene un RUT válido registrado.")

    docs = org.verificacion_publicador.documentos
    faltantes = [c for c in _DOCS_OBLIGATORIOS_ORG if not getattr(docs, c, None)]
    if faltantes:
        raise OrganizacionInvalida(f"Faltan documentos obligatorios para aprobar: {', '.join(faltantes)}.")

    org.verificacion_publicador.estado = VerificacionPublicador.Estado.APROBADA
    org.verificacion_publicador.revision_admin = RevisionAdmin(
        admin_id=admin.pk,
        fecha=timezone.now(),
        observacion=(observacion or "").strip(),
    )
    org.rol = Usuario.Rol.PUBLICADOR
    org.save()

    crear_notificacion_usuario(
        firebase_uid=org.firebase_uid,
        titulo="Organización aprobada",
        mensaje="Tu solicitud de verificación fue aprobada. Ya puedes publicar actividades.",
        tipo="organizacion_aprobada",
        metadata={"usuario_id": str(org.pk)},
    )
    return org


def rechazar_organizacion(usuario_id, admin: Usuario, motivo: str) -> Usuario:
    """Rechaza la verificación de una organización registrando el motivo obligatorio."""
    from .models import VerificacionPublicador

    org = _obtener_organizacion_o_error(usuario_id)
    if not org.verificacion_publicador:
        raise OrganizacionInvalida("La organización no ha enviado documentos de verificación.")
    if org.verificacion_publicador.estado == VerificacionPublicador.Estado.APROBADA:
        raise OrganizacionInvalida("La organización ya está aprobada; debes revocar su permiso primero.")

    motivo_limpio = motivo.strip()
    org.verificacion_publicador.estado = VerificacionPublicador.Estado.RECHAZADA
    org.verificacion_publicador.revision_admin = RevisionAdmin(
        admin_id=admin.pk,
        fecha=timezone.now(),
        observacion=motivo_limpio,
    )
    if org.rol == Usuario.Rol.PUBLICADOR:
        org.rol = Usuario.Rol.CLIENTE
    org.save()

    crear_notificacion_usuario(
        firebase_uid=org.firebase_uid,
        titulo="Verificación rechazada",
        mensaje=f"Tu solicitud de verificación fue rechazada. Motivo: {motivo_limpio}",
        tipo="organizacion_rechazada",
        metadata={"usuario_id": str(org.pk)},
    )
    return org


def editar_motivo_organizacion_rechazada(usuario_id, admin: Usuario, motivo: str) -> Usuario:
    from .models import VerificacionPublicador

    org = _obtener_organizacion_o_error(usuario_id)
    verificacion = org.verificacion_publicador
    if not verificacion or verificacion.estado != VerificacionPublicador.Estado.RECHAZADA:
        raise OrganizacionInvalida("Solo puedes editar el motivo de una solicitud rechazada.")

    verificacion.revision_admin = RevisionAdmin(
        admin_id=admin.pk,
        fecha=timezone.now(),
        observacion=motivo.strip(),
    )
    actualizadas = Usuario.objects.filter(
        pk=org.pk,
        verificacion_publicador__estado=VerificacionPublicador.Estado.RECHAZADA,
    ).update(verificacion_publicador=verificacion)
    if not actualizadas:
        raise OrganizacionInvalida("La solicitud cambió de estado. Actualiza el detalle.")
    return org


def revocar_organizacion(usuario_id, admin: Usuario, motivo: str = "") -> Usuario:
    """Revoca el permiso de publicador de una organización devolviendo su rol a cliente."""
    from .models import VerificacionPublicador

    org = _obtener_organizacion_o_error(usuario_id)
    motivo_limpio = (motivo or "").strip()

    org.rol = Usuario.Rol.CLIENTE
    if org.verificacion_publicador:
        org.verificacion_publicador.estado = VerificacionPublicador.Estado.RECHAZADA
        org.verificacion_publicador.revision_admin = RevisionAdmin(
            admin_id=admin.pk,
            fecha=timezone.now(),
            observacion=motivo_limpio or "Permiso de publicador revocado por administración.",
        )
    org.save()

    crear_notificacion_usuario(
        firebase_uid=org.firebase_uid,
        titulo="Permiso de publicador revocado",
        mensaje=motivo_limpio or "Tu autorización para publicar actividades fue revocada por administración.",
        tipo="organizacion_revocada",
        metadata={"usuario_id": str(org.pk)},
    )
    return org