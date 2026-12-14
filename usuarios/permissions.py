from django.core.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from .models import Usuario
from .validators import calcular_edad

EDAD_MINIMA_PUBLICAR = 18


def puede_publicar(usuario) -> bool:
    if not usuario or not getattr(usuario, "is_authenticated", False):
        return False
    if not getattr(usuario, "is_active", False):
        return False

    tipo = getattr(usuario, "tipo_cuenta", None)
    if tipo == Usuario.TipoCuenta.PERSONA:
        datos = getattr(usuario, "datos_persona", None)
        if not datos:
            return False
        try:
            edad = calcular_edad(datos.fecha_nacimiento)
        except ValidationError:
            return False
        return edad is not None and edad >= EDAD_MINIMA_PUBLICAR

    if tipo in (Usuario.TipoCuenta.EMPRESA, Usuario.TipoCuenta.INSTITUCION):
        return bool(usuario.es_publicador)

    return False


class PuedePublicarActividad(BasePermission):
    message = "Solo personas de 18 años o más y organizaciones autorizadas (publicadores) pueden crear actividades."

    def has_permission(self, request, view):
        return puede_publicar(request.user)


class EsAdmin(BasePermission):
    message = "Solo los administradores activos pueden acceder a este recurso."

    def has_permission(self, request, view):
        usuario = request.user
        return bool(
            usuario
            and getattr(usuario, "is_authenticated", False)
            and getattr(usuario, "is_active", False)
            and getattr(usuario, "es_admin", False)
        )


class NoEsOrganizacion(BasePermission):
    message = "Las organizaciones no pueden inscribirse en actividades."

    def has_permission(self, request, view):
        usuario = request.user
        if not usuario or not getattr(usuario, "is_authenticated", False):
            return False
        return getattr(usuario, "tipo_cuenta", None) not in (
            Usuario.TipoCuenta.EMPRESA,
            Usuario.TipoCuenta.INSTITUCION,
        )


# Alias de compatibilidad
EsPersonaFisica = NoEsOrganizacion