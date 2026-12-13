import re

from bson import ObjectId
from rest_framework import serializers
import cloudinary.utils
from .permissions import puede_publicar
from django.core.exceptions import ValidationError as DjangoValidationError
from .validators import separar_rut, validar_rut_partes, normalizar_telefono_cl, validar_telefono_cl, calcular_edad, normalizar_comuna
from .models import (
    Taxonomia,
    TaxonomiaRef,
    Usuario,
    Actividad,
    ObjetivoReporte,
    Reporte,
    ResolucionAdmin,
)

class ImagenSerializer(serializers.Serializer):
    public_id = serializers.CharField(read_only=True)
    url = serializers.CharField(read_only=True)
    subido_en = serializers.DateTimeField(read_only=True)

class TaxonomiaRefSerializer(serializers.Serializer):
    taxonomia_id = serializers.CharField()
    nombre = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_taxonomia_id(self, value):
        if not ObjectId.is_valid(value):
            raise serializers.ValidationError("taxonomia_id debe ser un ObjectId válido.")
        return ObjectId(value)

class RutSerializer(serializers.Serializer):
    numero = serializers.IntegerField(min_value=1_000_000, max_value=99_999_999)
    dv = serializers.CharField(max_length=1)

    def validate_dv(self, value):
        limpio = str(value or "").strip().upper()
        if not limpio:
            raise serializers.ValidationError("El dígito verificador es obligatorio.")
        return limpio

    def validate(self, attrs):
        # Bloquea la edición si ya existe un RUT registrado, salvo autorización explícita
        permitir_edicion = bool(self.context.get("permitir_cambio_rut", False))
        rut_actual = getattr(self.instance, "rut", None) if self.instance is not None else None

        if rut_actual and not permitir_edicion:
            raise serializers.ValidationError(
                {"rut": "El RUT no puede modificarse una vez registrado."}
            )

        numero = attrs["numero"]
        dv = attrs["dv"]

        try:
            rut_completo = validar_rut_partes(numero, dv)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"rut": exc.messages})
        
        return {
            "numero": numero,
            "dv": dv,
            "rut_completo": rut_completo
        }

    def to_representation(self, instance):
        if isinstance(instance, str):
            try:
                partes = separar_rut(instance)
                if partes:
                    return {"numero": partes[0], "dv": partes[1]}
            except DjangoValidationError:
                pass
        elif isinstance(instance, dict):
            return {"numero": instance.get("numero"), "dv": instance.get("dv")}
        return super().to_representation(instance)

MAX_HABILIDADES_USUARIO = 15

def resolver_habilidades_validas(items: list[dict]) -> list[TaxonomiaRef]:
    """
    Valida que cada ID exista en Taxonomia (tipo=habilidad, activa=True),
    elimina duplicados preservando el orden y fuerza el nombre real de la BD.
    """
    ids_unicos = []
    vistos = set()
    for item in items:
        tax_id = item["taxonomia_id"]
        if tax_id not in vistos:
            vistos.add(tax_id)
            ids_unicos.append(tax_id)

    if not ids_unicos:
        return []

    taxonomias_db = {
        tax.pk: tax.nombre
        for tax in Taxonomia.objects.filter(
            pk__in=ids_unicos,
            tipo=Taxonomia.Tipo.HABILIDAD,
            activa=True,
        )
    }

    resueltas = []
    for tax_id in ids_unicos:
        nombre_oficial = taxonomias_db.get(tax_id)
        if not nombre_oficial:
            raise serializers.ValidationError("La habilidad seleccionada no existe")
        resueltas.append(TaxonomiaRef(taxonomia_id=tax_id, nombre=nombre_oficial))

    return resueltas

class DatosPersonaSerializer(serializers.Serializer):
    nombres = serializers.CharField(max_length=100)
    apellidos = serializers.CharField(max_length=100)
    fecha_nacimiento = serializers.DateField()
    habilidades = TaxonomiaRefSerializer(many=True, required=False, default=list, max_length=MAX_HABILIDADES_USUARIO)

    def validate_fecha_nacimiento(self, value):
        try:
            edad = calcular_edad(value)
            if edad is not None and edad < 18:
                raise serializers.ValidationError("Usuario menor de edad, no puede registrarse.")
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)
        return value
    
    def validate_habilidades(self, items):
        return resolver_habilidades_validas(items)

class DatosEntidadSerializer(serializers.Serializer):
    rut = RutSerializer(required=True)
    razon_social = serializers.CharField(max_length=200)
    fecha_creacion = serializers.DateField()

def validar_telefono_disponible(telefono, usuario=None):
    if not telefono:
        return telefono

    coincidencias = Usuario.objects.filter(telefono=telefono)
    if usuario is not None:
        coincidencias = coincidencias.exclude(pk=usuario.pk)
    if coincidencias.exists():
        raise serializers.ValidationError("Ese teléfono ya está asociado a otra cuenta.")
    return telefono


class RegistroUsuarioSerializer(serializers.Serializer):
    tipo_cuenta = serializers.ChoiceField(choices=Usuario.TipoCuenta.choices)
    nombre_mostrar = serializers.CharField(max_length=100)
    biografia = serializers.CharField(required=False, allow_blank=True, default="")
    telefono = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=False,
    )
    datos_persona = DatosPersonaSerializer(required=False, allow_null=True)
    datos_entidad = DatosEntidadSerializer(required=False, allow_null=True)
    acepta_privacidad = serializers.BooleanField(required=True, write_only=True)

    def validate_telefono(self, value):
        if not value:
            return ""

        if re.fullmatch(r"\+56\(9\) [0-9]{8}", value) is None:
            raise serializers.ValidationError(
                "Ingresa el teléfono con el formato +56(9) XXXXXXXX."
            )

        return validar_telefono_disponible(normalizar_telefono_cl(value))

    def validate(self, attrs):
        if not attrs.get("acepta_privacidad"):
            raise serializers.ValidationError({"acepta_privacidad": "Debes aceptar el aviso de privacidad para registrarte."})
        
        tipo_cuenta = attrs.get("tipo_cuenta")
        if tipo_cuenta == Usuario.TipoCuenta.PERSONA and not attrs.get("datos_persona"):
            raise serializers.ValidationError({"datos_persona": "Requerido para cuentas de tipo persona."})
        if tipo_cuenta in (Usuario.TipoCuenta.EMPRESA, Usuario.TipoCuenta.INSTITUCION) and not attrs.get("datos_entidad"):
            raise serializers.ValidationError({"datos_entidad": "Requerido para organizaciones."})
        return attrs

class PerfilConsultaSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True, source="pk")
    foto_perfil = ImagenSerializer(read_only=True)
    datos_persona = DatosPersonaSerializer(read_only=True)
    datos_entidad = DatosEntidadSerializer(read_only=True)
    habilidades_destacadas = serializers.SerializerMethodField()
    puede_publicar_actividades = serializers.SerializerMethodField()
    estado_verificacion = serializers.SerializerMethodField()

    class Meta:
        model = Usuario
        fields = [
            "id",
            "correo",
            "tipo_cuenta",
            "rol",
            "nombre_mostrar",
            "foto_perfil",
            "biografia",
            "comuna",
            "telefono",
            "datos_persona",
            "datos_entidad",
            "habilidades_destacadas",
            "puede_publicar_actividades",
            "fecha_registro",
            "estado_verificacion",
        ]
        read_only_fields = fields

    def get_habilidades_destacadas(self, obj):
        if not obj.datos_persona or not obj.datos_persona.habilidades:
            return []
        return [
            {
                "taxonomia_id": str(item.taxonomia_id),
                "nombre": item.nombre,
            }
            for item in obj.datos_persona.habilidades
        ]

    def get_puede_publicar_actividades(self, obj) -> bool:
        return puede_publicar(obj)

    def get_estado_verificacion(self, obj):
        if not obj.verificacion_publicador:
            return None
        return {
            "estado": obj.verificacion_publicador.estado,
            "observacion": obj.verificacion_publicador.revision_admin.observacion if obj.verificacion_publicador.revision_admin else ""
        }

class PerfilUpdateSerializer(serializers.Serializer):
    comuna = serializers.CharField(max_length=100, required=False, allow_blank=True)
    nombre_mostrar = serializers.CharField(max_length=100, required=False)
    biografia = serializers.CharField(required=False, allow_blank=True)
    telefono = serializers.CharField(max_length=20, required=False, allow_blank=True)
    
    # Para Persona
    nombres = serializers.CharField(max_length=100, required=False)
    apellidos = serializers.CharField(max_length=100, required=False)
    fecha_nacimiento = serializers.DateField(required=False)
    
    # Para Entidad
    razon_social = serializers.CharField(max_length=200, required=False)

    def validate_telefono(self, value):
        limpio = str(value or "").strip()
        if not limpio:
            return ""
        normalizado = normalizar_telefono_cl(limpio)
        try:
            validar_telefono_cl(normalizado)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return validar_telefono_disponible(normalizado, self.instance)

    def validate_fecha_nacimiento(self, value):
        try:
            edad = calcular_edad(value)
            if edad is not None and edad < 18:
                raise serializers.ValidationError("Debes ser mayor de 18 años.")
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)
        return value

class CorreoPerfilSerializer(serializers.Serializer):
    correo = serializers.EmailField()

    def validate_correo(self, value):
        correo = value.strip().lower()
        usuario = self.context["request"].user
        if correo == usuario.correo:
            raise serializers.ValidationError("Ingresa un correo distinto al actual.")
        if Usuario.objects.filter(correo=correo).exclude(pk=usuario.pk).exists():
            raise serializers.ValidationError("Ese correo ya está asociado a otra cuenta.")
        return correo


class HabilidadesUpdateSerializer(serializers.Serializer):
    habilidades = TaxonomiaRefSerializer(many=True, max_length=MAX_HABILIDADES_USUARIO,)

    def validate_habilidades(self, items):
        return resolver_habilidades_validas(items)

class ClasificacionSerializer(serializers.Serializer):
    categoria = TaxonomiaRefSerializer()
    nivel_esfuerzo = TaxonomiaRefSerializer()
    accesibilidad = TaxonomiaRefSerializer(many=True, required=False, default=list)

    def _validar_taxonomia(self, tax_data, tipo_esperado):
        tax_id = tax_data["taxonomia_id"]
        tax = Taxonomia.objects.filter(pk=tax_id, tipo=tipo_esperado, activa=True).first()
        if not tax:
            raise serializers.ValidationError(f"La taxonomía '{tax_id}' no existe o no es de tipo '{tipo_esperado}'.")
        # Forzamos el nombre real de la BD para asegurar consistencia
        tax_data["nombre"] = tax.nombre
        return tax_data

    def validate(self, attrs):
        if "categoria" in attrs:
            attrs["categoria"] = self._validar_taxonomia(attrs["categoria"], Taxonomia.Tipo.CATEGORIA)
        if "nivel_esfuerzo" in attrs:
            attrs["nivel_esfuerzo"] = self._validar_taxonomia(attrs["nivel_esfuerzo"], Taxonomia.Tipo.NIVEL_ESFUERZO)
        
        if "accesibilidad" in attrs:
            resueltas = []
            for item in attrs["accesibilidad"]:
                resueltas.append(self._validar_taxonomia(item, Taxonomia.Tipo.ACCESIBILIDAD))
            attrs["accesibilidad"] = resueltas
            
        return attrs

class HorarioSerializer(serializers.Serializer):
    inicio = serializers.DateTimeField()
    fin = serializers.DateTimeField()
    duracion_minutos = serializers.IntegerField(read_only=True)

class CuposSerializer(serializers.Serializer):
    total = serializers.IntegerField(min_value=1)
    disponible = serializers.IntegerField(read_only=True)
    sin_cupos = serializers.SerializerMethodField()

    def get_sin_cupos(self, obj) -> bool:
        disponible = getattr(obj, "disponible", None)
        if disponible is None and isinstance(obj, dict):
            disponible = obj.get("disponible")
        return (disponible or 0) <= 0

class CostoSerializer(serializers.Serializer):
    monto = serializers.IntegerField(min_value=0, default=0, help_text="0 significa gratuita")
    es_gratuito = serializers.SerializerMethodField()

    def get_es_gratuito(self, obj) -> bool:
        monto = getattr(obj, "monto", None)
        if monto is None and isinstance(obj, dict):
            monto = obj.get("monto", 0)
        return (monto or 0) == 0

class PuntoGeoJSONSerializer(serializers.Serializer):
    coordinates = serializers.ListField(
        child=serializers.FloatField(), min_length=2, max_length=2,
        help_text="[longitud, latitud]"
    )

class UbicacionSerializer(serializers.Serializer):
    comuna = serializers.CharField(max_length=100)
    direccion_privada = serializers.CharField(
        max_length=255,
        help_text="Visible para cualquier usuario autenticado (decisión del equipo, HU-018).",
    )
    # write_only: se acepta al crear/editar y se usa solo dentro del backend ($geoNear).
    # Nunca aparece en una respuesta, ni para el creador.
    geo_exacta = PuntoGeoJSONSerializer(
        write_only=True,
        help_text="[lng, lat]. Solo escritura: las coordenadas exactas nunca se devuelven en la API.",
    )

    def validate_comuna(self, value):
        return normalizar_comuna(value)

class CreadorSerializer(serializers.Serializer):
    usuario_id = serializers.CharField(read_only=True)
    nombre_mostrar = serializers.CharField(read_only=True)
    tipo_cuenta = serializers.CharField(read_only=True)

class ActividadSerializer(serializers.Serializer):
    id = serializers.CharField(read_only=True, source="pk")
    titulo = serializers.CharField(max_length=150)
    descripcion = serializers.CharField()
    modalidad = serializers.ChoiceField(choices=Actividad.Modalidad.choices)
    imagen_portada = ImagenSerializer(read_only=True)
    clasificacion = ClasificacionSerializer()
    horario = HorarioSerializer()
    cupos = CuposSerializer()
    costo = CostoSerializer(required=False)
    ubicacion = UbicacionSerializer(
        required=False,
        allow_null=True,
        help_text="{comuna, direccion_privada} en actividades presenciales o mixtas; null si es online.",
    )
    creador = CreadorSerializer(read_only=True)
    estado = serializers.ChoiceField(choices=Actividad.Estado.choices, read_only=True)

    def validate(self, attrs):
        horario = attrs.get('horario')
        if horario and horario['inicio'] and horario['fin']:
            if horario['fin'] <= horario['inicio']:
                raise serializers.ValidationError({"horario": "La fecha/hora de término debe ser posterior al inicio."})

        modalidad = attrs.get('modalidad')
        if modalidad in (Actividad.Modalidad.PRESENCIAL, Actividad.Modalidad.MIXTA):
            if not attrs.get('ubicacion'):
                raise serializers.ValidationError({"ubicacion": "La ubicación es obligatoria para actividades presenciales o mixtas."})
            
            coords = attrs['ubicacion']['geo_exacta']['coordinates']
            if not (-180 <= coords[0] <= 180 and -90 <= coords[1] <= 90):
                raise serializers.ValidationError({"ubicacion": "Coordenadas geográficas fuera de rango."})

        if modalidad == Actividad.Modalidad.ONLINE:
            # Una actividad online no tiene ubicación física.
            attrs["ubicacion"] = None

        return attrs

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        # Actividad online: no hay ubicación física.
        # Las coordenadas no se filtran aquí: geo_exacta es write_only, por lo que
        # no existe en ninguna respuesta (ficha, catálogo, cercanas, PATCH, portada, inscripción).
        if instance.modalidad == Actividad.Modalidad.ONLINE:
            ret["ubicacion"] = None
        return ret


class ProximidadSerializer(serializers.Serializer):
    latitud = serializers.FloatField(min_value=-90, max_value=90)
    longitud = serializers.FloatField(min_value=-180, max_value=180)
    radio_km = serializers.FloatField(min_value=0.5, max_value=100, default=10)
    comuna = serializers.CharField(max_length=100, required=False, allow_blank=True)


class LoginSerializer(serializers.Serializer):
    correo = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class RecuperarPasswordSerializer(serializers.Serializer):
    correo = serializers.EmailField()


class SolicitudVerificacionPersonaSerializer(serializers.Serializer):
    rut_numero = serializers.IntegerField(min_value=1_000_000, max_value=99_999_999)
    rut_dv = serializers.CharField(max_length=1)

    def validate_rut_dv(self, value):
        limpio = str(value or "").strip().upper()
        if not limpio:
            raise serializers.ValidationError("El dígito verificador es obligatorio.")
        return limpio

    def validate(self, attrs):
        try:
            rut_completo = validar_rut_partes(attrs["rut_numero"], attrs["rut_dv"])
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"rut": exc.messages})
        
        attrs["rut_completo"] = rut_completo
        return attrs


class TaxonomiaCatalogoSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True, source="pk")

    class Meta:
        model = Taxonomia
        fields = ["id", "tipo", "nombre", "slug", "descripcion"]
        read_only_fields = fields


class TaxonomiaFiltroSerializer(serializers.Serializer):
    tipo = serializers.ChoiceField(choices=Taxonomia.Tipo.choices, required=False)
    q = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    search = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")


class ActividadUpdateSerializer(serializers.Serializer):
    titulo = serializers.CharField(max_length=150, required=False)
    descripcion = serializers.CharField(required=False)
    horario = HorarioSerializer(required=False)
    estado = serializers.ChoiceField(choices=[Actividad.Estado.CANCELADA], required=False)

    def validate(self, attrs):
        horario = attrs.get('horario')
        if horario and horario['inicio'] and horario['fin']:
            if horario['fin'] <= horario['inicio']:
                raise serializers.ValidationError({"horario": "La fecha/hora de término debe ser posterior al inicio."})
        return attrs


class ActividadResumenConsultaSerializer(serializers.Serializer):
    titulo = serializers.CharField(read_only=True)
    fecha_inicio = serializers.DateTimeField(read_only=True)
    comuna = serializers.CharField(read_only=True)
    portada = serializers.SerializerMethodField()

    def get_portada(self, obj) -> str | None:
        public_id = getattr(obj, "imagen_portada_public_id", "") or ""
        if not public_id:
            return None
        return cloudinary.utils.cloudinary_url(public_id, secure=True)[0]


class MiInscripcionSerializer(serializers.Serializer):
    id = serializers.CharField(read_only=True, source="pk")
    actividad_id = serializers.SerializerMethodField()
    estado = serializers.CharField(read_only=True)
    fecha_inscripcion = serializers.DateTimeField(read_only=True)
    fecha_cancelacion = serializers.DateTimeField(read_only=True, allow_null=True)
    actividad_resumen = ActividadResumenConsultaSerializer(read_only=True)

    def get_actividad_id(self, obj) -> str:
        return str(obj.actividad_id)


MAX_MOTIVOS_REPORTE = 5
MAX_DETALLE_REPORTE = 1000


class CrearReporteSerializer(serializers.Serializer):
    """
    Cuerpo de POST /api/reportes/. El reportante NO es parte del cuerpo:
    se toma siempre del token (cualquier campo extra se ignora).
    """
    tipo = serializers.ChoiceField(choices=ObjetivoReporte.Tipo.choices)
    elemento_id = serializers.CharField(max_length=128)
    actividad_id = serializers.CharField(
        required=False, allow_null=True, allow_blank=True,
        help_text="Obligatorio solo si tipo = mensaje_chat.",
    )
    motivos = serializers.ListField(
        child=serializers.CharField(),
        allow_empty=False,
        min_length=1,
        max_length=MAX_MOTIVOS_REPORTE,
        help_text="IDs de taxonomías activas de tipo motivo_reporte.",
    )
    detalle = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=MAX_DETALLE_REPORTE,
    )

    def validate_elemento_id(self, value):
        # El ID de un mensaje es un id de documento de Firestore: no puede contener "/".
        if "/" in value:
            raise serializers.ValidationError("elemento_id inválido.")
        return value

    def validate_motivos(self, valores):
        ids = []
        for valor in valores:
            if not ObjectId.is_valid(valor):
                raise serializers.ValidationError("Uno o más motivos son inválidos.")
            oid = ObjectId(valor)
            if oid not in ids:  # sin duplicados, conservando el orden
                ids.append(oid)

        nombres = {
            tax.pk: tax.nombre
            for tax in Taxonomia.objects.filter(
                pk__in=ids,
                tipo=Taxonomia.Tipo.MOTIVO_REPORTE,
                activa=True,
            )
        }
        if any(oid not in nombres for oid in ids):
            raise serializers.ValidationError("Uno o más motivos no existen o no están activos.")
        # El nombre se fuerza desde la BD, nunca desde el cliente.
        return [TaxonomiaRef(taxonomia_id=oid, nombre=nombres[oid]) for oid in ids]

    def validate(self, attrs):
        tipo = attrs["tipo"]

        if tipo == ObjetivoReporte.Tipo.MENSAJE_CHAT:
            actividad_id = (attrs.get("actividad_id") or "").strip()
            if not actividad_id:
                raise serializers.ValidationError(
                    {"actividad_id": "Obligatorio al reportar un mensaje de chat."}
                )
            if not ObjectId.is_valid(actividad_id):
                raise serializers.ValidationError({"actividad_id": "actividad_id inválido."})
            attrs["actividad_id"] = ObjectId(actividad_id)
        else:
            if not ObjectId.is_valid(attrs["elemento_id"]):
                raise serializers.ValidationError({"elemento_id": "elemento_id inválido."})
            attrs["actividad_id"] = None

        return attrs


class AdminReportanteSerializer(serializers.Serializer):
    usuario_id = serializers.CharField(read_only=True)
    nombre_mostrar = serializers.CharField(read_only=True)


class AdminObjetivoReporteSerializer(serializers.Serializer):
    tipo = serializers.CharField(read_only=True)
    elemento_id = serializers.CharField(read_only=True)
    actividad_id = serializers.SerializerMethodField()
    snapshot_contenido = serializers.CharField(read_only=True)

    def get_actividad_id(self, obj) -> str | None:
        return str(obj.actividad_id) if obj.actividad_id else None


class AdminResolucionSerializer(serializers.Serializer):
    admin_id = serializers.CharField(read_only=True)
    accion_tomada = serializers.CharField(read_only=True)
    observacion = serializers.CharField(read_only=True)
    fecha_resolucion = serializers.DateTimeField(read_only=True)


class AdminReporteSerializer(serializers.Serializer):
    id = serializers.CharField(read_only=True, source="pk")
    estado = serializers.CharField(read_only=True)
    fecha_reporte = serializers.DateTimeField(read_only=True)
    reportante = AdminReportanteSerializer(read_only=True)
    objetivo = AdminObjetivoReporteSerializer(read_only=True)
    motivos = TaxonomiaRefSerializer(source="motivo", many=True, read_only=True)
    detalle_usuario = serializers.CharField(read_only=True)
    resolucion_admin = AdminResolucionSerializer(read_only=True, allow_null=True)


class ResolverReporteSerializer(serializers.Serializer):
    accion = serializers.ChoiceField(choices=ResolucionAdmin.Accion.choices)
    estado = serializers.ChoiceField(
        choices=[Reporte.Estado.RESUELTO, Reporte.Estado.DESCARTADO]
    )
    observacion = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=1000
    )


class BloquearActividadSerializer(serializers.Serializer):
    motivo = serializers.CharField(min_length=5, max_length=1000)

    def validate_motivo(self, value):
        limpio = value.strip()
        if len(limpio) < 5:
            raise serializers.ValidationError("El motivo debe tener al menos 5 caracteres.")
        return limpio


class AdminUsuarioListSerializer(serializers.Serializer):
    id = serializers.CharField(read_only=True, source="pk")
    correo = serializers.EmailField(read_only=True)
    nombre_mostrar = serializers.CharField(read_only=True)
    tipo_cuenta = serializers.CharField(read_only=True)
    rol = serializers.CharField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    fecha_registro = serializers.DateTimeField(read_only=True)


class DesactivarUsuarioSerializer(serializers.Serializer):
    motivo = serializers.CharField(min_length=5, max_length=1000)

    def validate_motivo(self, value):
        limpio = value.strip()
        if len(limpio) < 5:
            raise serializers.ValidationError("El motivo debe tener al menos 5 caracteres.")
        return limpio


class AdminTaxonomiaSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True, source="pk")

    class Meta:
        model = Taxonomia
        fields = ["id", "tipo", "nombre", "slug", "descripcion", "activa"]
        read_only_fields = ["id", "slug"]


class AdminTaxonomiaCreateSerializer(serializers.Serializer):
    tipo = serializers.ChoiceField(choices=Taxonomia.Tipo.choices)
    nombre = serializers.CharField(min_length=2, max_length=100)
    descripcion = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)
    activa = serializers.BooleanField(required=False, default=True)


class AdminTaxonomiaUpdateSerializer(serializers.Serializer):
    nombre = serializers.CharField(min_length=2, max_length=100, required=False)
    descripcion = serializers.CharField(required=False, allow_blank=True, max_length=500)
    activa = serializers.BooleanField(required=False)


class AdminOrganizacionListSerializer(serializers.Serializer):
    id = serializers.CharField(read_only=True, source="pk")
    correo = serializers.EmailField(read_only=True)
    tipo_cuenta = serializers.CharField(read_only=True)
    rol = serializers.CharField(read_only=True)
    razon_social = serializers.SerializerMethodField()
    rut = serializers.SerializerMethodField()
    fecha_solicitud = serializers.SerializerMethodField()
    estado = serializers.SerializerMethodField()

    def get_razon_social(self, obj) -> str:
        return obj.datos_entidad.razon_social if obj.datos_entidad else obj.nombre_mostrar

    def get_rut(self, obj) -> str:
        return obj.datos_entidad.rut if obj.datos_entidad else ""

    def get_fecha_solicitud(self, obj):
        return obj.verificacion_publicador.fecha_solicitud if obj.verificacion_publicador else None

    def get_estado(self, obj) -> str | None:
        return obj.verificacion_publicador.estado if obj.verificacion_publicador else None


class AprobarOrganizacionSerializer(serializers.Serializer):
    observacion = serializers.CharField(required=False, allow_blank=True, default="", max_length=1000)


class RechazarOrganizacionSerializer(serializers.Serializer):
    motivo = serializers.CharField(min_length=5, max_length=1000)

    def validate_motivo(self, value):
        limpio = value.strip()
        if len(limpio) < 5:
            raise serializers.ValidationError("El motivo debe tener al menos 5 caracteres.")
        return limpio


class RevocarOrganizacionSerializer(serializers.Serializer):
    motivo = serializers.CharField(required=False, allow_blank=True, default="", max_length=1000)