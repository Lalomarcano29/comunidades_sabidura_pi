import os
import secrets
import struct
import sys
import zlib
from datetime import date, timedelta

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import BaseCommand, CommandError
from django.utils import timezone
from django.utils.text import slugify
from firebase_admin import auth as fb_auth

from usuarios.models import (
    Actividad,
    Clasificacion,
    Costo,
    Creador,
    Cupos,
    DatosEntidad,
    DatosPersona,
    DocumentosVerificacion,
    Horario,
    Inscripcion,
    PuntoGeoJSON,
    RevisionAdmin,
    Taxonomia,
    TaxonomiaRef,
    Ubicacion,
    Usuario,
    VerificacionPublicador,
)
from usuarios.services import (
    _firebase_app,
    crear_indices_nativos,
    sincronizar_sala_chat_actividad,
    subir_documento,
    subir_imagen,
)

DOMINIOS_DEMO_PERMITIDOS = ("@demo.cl", "@sabiduria.cl")

TAXONOMIAS_SEED = {
    Taxonomia.Tipo.CATEGORIA: [
        ("Manualidades", "Talleres de creación artesanal, tejidos, cerámica y trabajos manuales."),
        ("Tecnología", "Alfabetización digital, uso de smartphones, computadores y herramientas web."),
        ("Salud y bienestar", "Actividad física adaptada, autocuidado, nutrición y salud mental."),
        ("Cocina", "Preparaciones tradicionales, repostería, panadería y cocina saludable."),
        ("Jardinería", "Cultivo de huertos urbanos, cuidado de plantas y compostaje."),
        ("Música", "Práctica instrumental, canto grupal, apreciación musical y folclore."),
        ("Idiomas", "Aprendizaje y práctica conversacional de lenguas extranjeras y originarias."),
        ("Trámites", "Orientación práctica para gestiones digitales, bancarias y servicios públicos."),
    ],
    Taxonomia.Tipo.NIVEL_ESFUERZO: [
        ("Bajo", "Actividad sedentaria o de movilidad suave, apta para todo público."),
        ("Medio", "Requiere desplazamiento moderado o concentración sostenida."),
        ("Alto", "Demanda esfuerzo físico o coordinación activa durante toda la sesión."),
    ],
    Taxonomia.Tipo.ACCESIBILIDAD: [
        ("Acceso para silla de ruedas", "Recinto con rampas, pasillos amplios y acceso sin escalones."),
        ("Baño adaptado", "Servicios higiénicos habilitados para movilidad reducida."),
        ("Intérprete de lengua de señas", "Sesión con apoyo de intérprete en Lengua de Señas Chilena (LSCh)."),
        ("Material con letra grande", "Guías impresas y presentaciones en tipografía ampliada de alto contraste."),
        ("Acompañamiento personalizado", "Monitores de apoyo disponibles durante el desarrollo de la actividad."),
        ("Espacio libre de ruido excesivo", "Ambiente acústicamente controlado para mayor comodidad sensorial."),
    ],
    Taxonomia.Tipo.HABILIDAD: [
        ("Tejido y bordado", "Técnicas de palillos, crochet y bordado tradicional."),
        ("Carpintería básica", "Reparación y construcción de objetos simples en madera."),
        ("Uso de smartphone y WhatsApp", "Manejo cotidiano de teléfonos inteligentes y mensajería."),
        ("Trámites digitales y ClaveÚnica", "Gestión de certificados y plataformas del Estado en línea."),
        ("Cocina tradicional chilena", "Recetas patrimoniales y técnicas de cocina casera."),
        ("Repostería casera", "Preparación de masas dulces, queques y pastelería básica."),
        ("Huerta urbana y compostaje", "Siembra en macetas, almácigos y reciclaje orgánico."),
        ("Cuidado de plantas ornamentales", "Poda, riego y reproducción de plantas de interior y jardín."),
        ("Guitarra acústica", "Acordes básicos, rasgueos y acompañamiento de canciones."),
        ("Canto coral", "Técnica vocal básica y armonización en grupo."),
        ("Inglés conversacional", "Vocabulario práctico para viajes y conversación cotidiana."),
        ("Primeros auxilios básicos", "Prevención de accidentes domésticos y respuesta inicial."),
        ("Yoga suave y estiramiento", "Ejercicios de movilidad articular, respiración y relajación."),
        ("Pintura en acuarela", "Técnicas iniciales de color, agua y composición."),
        ("Contabilidad básica del hogar", "Organización de presupuestos familiares y ahorro."),
    ],
    Taxonomia.Tipo.MOTIVO_REPORTE: [
        ("Contenido ofensivo o discriminatorio", "Lenguaje agresivo, discriminación por edad u otras condiciones."),
        ("Información falsa o engañosa", "Datos incorrectos sobre horarios, costos, ubicación o requisitos."),
        ("Spam o publicidad no autorizada", "Promoción comercial ajena a los fines comunitarios de la plataforma."),
        ("Actividad insegura o riesgosa", "Condiciones que comprometen la integridad física de los asistentes."),
        ("Suplantación de identidad", "Uso indebido de datos o representación de terceros sin autorización."),
    ],
}


def _rut_valido(cuerpo: int) -> str:
    """Calcula un RUT chileno completo con dígito verificador Módulo 11 válido."""
    suma = 0
    multiplo = 2
    for digito in reversed(str(cuerpo)):
        suma += int(digito) * multiplo
        multiplo = 2 if multiplo == 7 else multiplo + 1
    resto = 11 - (suma % 11)
    dv = "0" if resto == 11 else ("K" if resto == 10 else str(resto))
    return f"{cuerpo}-{dv}"


def _png_solido(r: int, g: int, b: int, ancho: int = 120, alto: int = 120) -> bytes:
    """Genera un archivo PNG RGB válido en memoria sin dependencias externas."""
    fila = b"\x00" + bytes([r, g, b]) * ancho
    raw = fila * alto

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack("!I", len(data))
            + tag
            + data
            + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack("!IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _pdf_demo(titulo: str) -> bytes:
    """Genera un PDF 1.4 válido en memoria para documentos de verificación demo."""
    texto = titulo.encode("ascii", errors="ignore").decode("ascii")
    contenido = f"BT /F1 14 Tf 50 750 Td ({texto}) Tj ET".encode("ascii")
    objetos = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(contenido)} >> stream\n".encode("ascii")
        + contenido
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objetos:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer << /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


class Command(BaseCommand):
    help = "Carga datos idempotentes para la demo en MongoDB, Firebase Auth, Cloudinary y Firestore."

    def add_arguments(self, parser):
        parser.add_argument(
            "--recrear-media",
            action="store_true",
            help="Vuelve a subir imágenes y documentos a Cloudinary aunque ya existan en MongoDB.",
        )
        parser.add_argument(
            "--omitir-cloudinary",
            action="store_true",
            help="Omite la subida de archivos a Cloudinary si aún no están configuradas sus credenciales.",
        )
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Sobrescribe las contraseñas en Firebase Auth para cuentas demo ya existentes.",
        )

    def handle(self, *args, **options):
        self._validar_entorno_demo()

        recrear_media = options["recrear_media"]
        reset_passwords = options["reset_passwords"]
        usar_cloudinary = not options["omitir_cloudinary"] and bool(
            getattr(settings, "CLOUDINARY_CLOUD_NAME", "")
            and getattr(settings, "CLOUDINARY_API_KEY", "")
            and getattr(settings, "CLOUDINARY_API_SECRET", "")
        )

        if not options["omitir_cloudinary"] and not usar_cloudinary:
            self.stdout.write(
                self.style.WARNING(
                    "⚠ Variables de Cloudinary no configuradas; se omitirá la subida de archivos multimedia."
                )
            )

        self.stdout.write(self.style.MIGRATE_HEADING("Iniciando carga de datos de demo..."))

        crear_indices_nativos()
        self.stdout.write(self.style.SUCCESS("✔ Índices nativos verificados/creados en MongoDB."))

        taxonomias = self._cargar_taxonomias()
        usuarios, credenciales_generadas = self._cargar_usuarios(
            usar_cloudinary=usar_cloudinary,
            recrear_media=recrear_media,
            reset_passwords=reset_passwords,
        )
        total_actividades = self._cargar_actividades(
            taxonomias=taxonomias,
            usuarios=usuarios,
            usar_cloudinary=usar_cloudinary,
            recrear_media=recrear_media,
        )

        self._guardar_resumen_credenciales_local(credenciales_generadas)

        self.stdout.write(
            self.style.SUCCESS(
                f"\n✔ Carga de demo completada con éxito: "
                f"{sum(len(v) for v in taxonomias.values())} taxonomías, "
                f"{len(usuarios)} usuarios (Firebase + MongoDB) y {total_actividades} actividades."
            )
        )

    def _validar_entorno_demo(self):
        db_name = str(settings.DATABASES.get("default", {}).get("NAME", "")).lower()
        ejecutando_tests = (
            "test" in db_name
            or "pytest" in sys.modules
            or "test" in sys.argv
            or bool(os.environ.get("PYTEST_CURRENT_TEST"))
        )
        if ejecutando_tests:
            raise CommandError(
                f"Operación abortada: se detectó entorno o base de pruebas ('{db_name}'). "
                "Este comando solo puede ejecutarse contra la base de datos de demo."
            )

        permitido_por_env = os.environ.get("ALLOW_DEMO_SEED", "").strip().lower() in (
            "1",
            "true",
            "yes",
        )
        if not settings.DEBUG and not permitido_por_env:
            raise CommandError(
                "Operación abortada: este comando está restringido a desarrollo/demo. "
                "Ejecútalo con DJANGO_DEBUG=True o define ALLOW_DEMO_SEED=true explícitamente."
            )

    def _password_usuario(self, env_key: str) -> str:
        valor = (os.environ.get(env_key) or "").strip()
        if valor:
            if len(valor) < 6:
                raise CommandError(f"La variable {env_key} debe tener al menos 6 caracteres (requisito de Firebase).")
            return valor
        return f"Demo.{secrets.token_urlsafe(9)}!"

    def _obtener_o_crear_firebase_uid(
        self,
        correo: str,
        password: str,
        nombre_mostrar: str,
        reset_passwords: bool = False,
    ) -> tuple[str, bool]:
        """Retorna (uid, password_aplicada). No sobrescribe contraseñas existentes salvo --reset-passwords."""
        app = _firebase_app()
        try:
            fb_user = fb_auth.get_user_by_email(correo, app=app)
            if reset_passwords:
                fb_auth.update_user(
                    fb_user.uid,
                    password=password,
                    display_name=nombre_mostrar,
                    email_verified=True,
                    disabled=False,
                    app=app,
                )
                return fb_user.uid, True
            return fb_user.uid, False
        except fb_auth.UserNotFoundError:
            fb_user = fb_auth.create_user(
                email=correo,
                password=password,
                display_name=nombre_mostrar,
                email_verified=True,
                app=app,
            )
            return fb_user.uid, True

    def _subir_avatar_si_falta(
        self, usuario: Usuario, color: tuple[int, int, int], usar_cloudinary: bool, recrear_media: bool
    ):
        if not usar_cloudinary:
            return
        if usuario.foto_perfil and not recrear_media:
            return
        archivo = SimpleUploadedFile(
            f"avatar_{slugify(usuario.nombre_mostrar)}.png",
            _png_solido(*color),
            content_type="image/png",
        )
        usuario.foto_perfil = subir_imagen(archivo, carpeta="perfiles")

    def _subir_docs_si_faltan(
        self,
        usuario: Usuario,
        es_organizacion: bool,
        usar_cloudinary: bool,
        recrear_media: bool,
    ) -> DocumentosVerificacion:
        actuales = (
            usuario.verificacion_publicador.documentos
            if usuario.verificacion_publicador and usuario.verificacion_publicador.documentos
            else DocumentosVerificacion()
        )
        if not usar_cloudinary:
            return actuales

        prefijo = slugify(usuario.nombre_mostrar)

        if recrear_media or not actuales.cedula_anverso:
            actuales.cedula_anverso = subir_documento(
                SimpleUploadedFile(f"{prefijo}_anverso.png", _png_solido(45, 95, 145), content_type="image/png"),
                carpeta="verificaciones",
            )
        if recrear_media or not actuales.cedula_reverso:
            actuales.cedula_reverso = subir_documento(
                SimpleUploadedFile(f"{prefijo}_reverso.png", _png_solido(65, 115, 165), content_type="image/png"),
                carpeta="verificaciones",
            )

        if es_organizacion:
            if recrear_media or not actuales.erut:
                actuales.erut = subir_documento(
                    SimpleUploadedFile(
                        f"{prefijo}_erut.pdf",
                        _pdf_demo(f"e-RUT Demo - {usuario.nombre_mostrar}"),
                        content_type="application/pdf",
                    ),
                    carpeta="verificaciones",
                )
            if recrear_media or not actuales.documento_representacion:
                actuales.documento_representacion = subir_documento(
                    SimpleUploadedFile(
                        f"{prefijo}_representacion.pdf",
                        _pdf_demo(f"Representacion Legal Demo - {usuario.nombre_mostrar}"),
                        content_type="application/pdf",
                    ),
                    carpeta="verificaciones",
                )

        return actuales

    def _cargar_taxonomias(self) -> dict[str, dict[str, Taxonomia]]:
        resultado: dict[str, dict[str, Taxonomia]] = {}
        creadas = 0

        for tipo, items in TAXONOMIAS_SEED.items():
            resultado[tipo] = {}
            for nombre, descripcion in items:
                slug = slugify(nombre)
                tax = Taxonomia.objects.filter(tipo=tipo, slug=slug).first()
                if tax is None:
                    tax = Taxonomia(
                        tipo=tipo,
                        nombre=nombre,
                        slug=slug,
                        descripcion=descripcion,
                        activa=True,
                    )
                    creadas += 1
                else:
                    tax.nombre = nombre
                    tax.descripcion = descripcion
                    tax.activa = True
                tax.save()
                resultado[tipo][slug] = tax

        self.stdout.write(self.style.SUCCESS(f"✔ Taxonomías listas ({creadas} nuevas)."))
        return resultado

    def _cargar_admin(
        self,
        usar_cloudinary: bool,
        recrear_media: bool,
        reset_passwords: bool,
        credenciales: list[dict],
    ) -> Usuario:
        correo_admin = os.environ.get("DEMO_ADMIN_EMAIL", "admin.demo@sabiduria.cl").strip().lower()
        if not correo_admin.endswith(DOMINIOS_DEMO_PERMITIDOS):
            raise CommandError(
                f"DEMO_ADMIN_EMAIL ('{correo_admin}') debe pertenecer a un dominio demo permitido "
                f"{DOMINIOS_DEMO_PERMITIDOS} para evitar modificar cuentas reales."
            )

        pass_admin = self._password_usuario("DEMO_PASS_ADMIN")
        nombre_admin = "Carlos Mendoza (Admin)"

        uid_admin, pass_aplicada = self._obtener_o_crear_firebase_uid(
            correo_admin, pass_admin, nombre_admin, reset_passwords=reset_passwords
        )
        admin = Usuario.objects.filter(correo=correo_admin).first() or Usuario(
            firebase_uid=uid_admin,
            correo=correo_admin,
        )
        admin.firebase_uid = uid_admin
        admin.tipo_cuenta = Usuario.TipoCuenta.PERSONA
        admin.rol = Usuario.Rol.ADMIN
        admin.nombre_mostrar = nombre_admin
        admin.telefono = "+56981000001"
        admin.is_active = True
        admin.datos_entidad = None
        admin.datos_persona = DatosPersona(
            nombres="Carlos Alberto",
            apellidos="Mendoza Rojas",
            fecha_nacimiento=date(1985, 4, 12),
            habilidades=[],
        )
        self._subir_avatar_si_falta(admin, (20, 120, 84), usar_cloudinary, recrear_media)
        admin.save()

        credenciales.append(
            {
                "perfil": "Admin",
                "correo": correo_admin,
                "password": pass_admin if pass_aplicada else "(sin cambios - cuenta ya existía)",
                "env_var": "DEMO_PASS_ADMIN",
                "rol": admin.rol,
            }
        )
        return admin

    def _cargar_usuarios(
        self,
        usar_cloudinary: bool,
        recrear_media: bool,
        reset_passwords: bool,
    ) -> tuple[dict[str, Usuario], list[dict]]:
        credenciales: list[dict] = []
        admin = self._cargar_admin(usar_cloudinary, recrear_media, reset_passwords, credenciales)
        usuarios: dict[str, Usuario] = {"admin": admin}

        habilidades_db = list(Taxonomia.objects.filter(tipo=Taxonomia.Tipo.HABILIDAD, activa=True))

        def refs_habilidades(indices: list[int]) -> list[TaxonomiaRef]:
            return [
                TaxonomiaRef(taxonomia_id=habilidades_db[i].pk, nombre=habilidades_db[i].nombre)
                for i in indices
                if i < len(habilidades_db)
            ]

        personas_cfg = [
            {
                "alias": "mayor_publicadora_1",
                "perfil": "Persona mayor 1 (Publicadora)",
                "env_var": "DEMO_PASS_MAYOR_1",
                "correo": "marta.gonzalez@demo.cl",
                "nombre_mostrar": "Marta González",
                "telefono": "+56981000002",
                "biografia": "Tejedora y amante de la huerta urbana con 30 años de experiencia.",
                "nombres": "Marta Elena",
                "apellidos": "González Muñoz",
                "fecha_nacimiento": date(1956, 6, 18),
                "habilidades": refs_habilidades([0, 6, 7]),
                "rut": _rut_valido(10_234_567),
                "rol": Usuario.Rol.PUBLICADOR,
                "verificada": True,
                "color": (180, 90, 60),
            },
            {
                "alias": "mayor_publicador_2",
                "perfil": "Persona mayor 2 (Publicador)",
                "env_var": "DEMO_PASS_MAYOR_2",
                "correo": "hector.valdes@demo.cl",
                "nombre_mostrar": "Héctor Valdés",
                "telefono": "+56981000003",
                "biografia": "Profesor jubilado, guitarrista aficionado y tutor de trámites digitales.",
                "nombres": "Héctor Ramón",
                "apellidos": "Valdés Soto",
                "fecha_nacimiento": date(1953, 11, 4),
                "habilidades": refs_habilidades([2, 3, 8, 9]),
                "rut": _rut_valido(11_345_678),
                "rol": Usuario.Rol.PUBLICADOR,
                "verificada": True,
                "color": (50, 110, 160),
            },
            {
                "alias": "mayor_cliente_3",
                "perfil": "Persona mayor 3 (Cliente con habilidades)",
                "env_var": "DEMO_PASS_MAYOR_3",
                "correo": "rosa.contreras@demo.cl",
                "nombre_mostrar": "Rosa Contreras",
                "telefono": "+56981000004",
                "biografia": "Aficionada a la repostería, la acuarela y el yoga suave.",
                "nombres": "Rosa Amelia",
                "apellidos": "Contreras Díaz",
                "fecha_nacimiento": date(1959, 9, 25),
                "habilidades": refs_habilidades([4, 5, 12, 13]),
                "rut": None,
                "rol": Usuario.Rol.CLIENTE,
                "verificada": False,
                "color": (150, 75, 130),
            },
            {
                "alias": "joven_cliente",
                "perfil": "Persona joven (Cliente)",
                "env_var": "DEMO_PASS_JOVEN",
                "correo": "diego.araya@demo.cl",
                "nombre_mostrar": "Diego Araya",
                "telefono": "+56981000005",
                "biografia": "Estudiante universitario interesado en aprender oficios y cocina tradicional.",
                "nombres": "Diego Andrés",
                "apellidos": "Araya Fuentes",
                "fecha_nacimiento": date(2002, 3, 14),
                "habilidades": refs_habilidades([2, 10]),
                "rut": None,
                "rol": Usuario.Rol.CLIENTE,
                "verificada": False,
                "color": (40, 150, 120),
            },
        ]

        for cfg in personas_cfg:
            password = self._password_usuario(cfg["env_var"])
            uid, pass_aplicada = self._obtener_o_crear_firebase_uid(
                cfg["correo"], password, cfg["nombre_mostrar"], reset_passwords=reset_passwords
            )
            usr = Usuario.objects.filter(correo=cfg["correo"]).first() or Usuario(
                firebase_uid=uid,
                correo=cfg["correo"],
            )
            usr.firebase_uid = uid
            usr.tipo_cuenta = Usuario.TipoCuenta.PERSONA
            usr.rol = cfg["rol"]
            usr.nombre_mostrar = cfg["nombre_mostrar"]
            usr.biografia = cfg["biografia"]
            usr.telefono = cfg["telefono"]
            usr.is_active = True
            usr.datos_entidad = None
            usr.datos_persona = DatosPersona(
                nombres=cfg["nombres"],
                apellidos=cfg["apellidos"],
                fecha_nacimiento=cfg["fecha_nacimiento"],
                habilidades=cfg["habilidades"],
            )

            self._subir_avatar_si_falta(usr, cfg["color"], usar_cloudinary, recrear_media)

            if cfg["verificada"]:
                docs = self._subir_docs_si_faltan(usr, False, usar_cloudinary, recrear_media)
                usr.verificacion_publicador = VerificacionPublicador(
                    estado=VerificacionPublicador.Estado.APROBADA,
                    rut=cfg["rut"],
                    documentos=docs,
                    revision_admin=RevisionAdmin(
                        admin_id=admin.pk,
                        observacion="Identidad verificada para cuenta demo.",
                    ),
                )
            else:
                usr.verificacion_publicador = None

            usr.save()
            usuarios[cfg["alias"]] = usr
            credenciales.append(
                {
                    "perfil": cfg["perfil"],
                    "correo": cfg["correo"],
                    "password": password if pass_aplicada else "(sin cambios - cuenta ya existía)",
                    "env_var": cfg["env_var"],
                    "rol": usr.rol,
                }
            )

        # Empresa aprobada (rol PUBLICADOR)
        correo_emp = "contacto@talleresraices.cl"
        pass_emp = self._password_usuario("DEMO_PASS_EMPRESA")
        nombre_emp = "Talleres Raíces SpA"
        uid_emp, pass_emp_aplicada = self._obtener_o_crear_firebase_uid(
            correo_emp, pass_emp, nombre_emp, reset_passwords=reset_passwords
        )
        empresa = Usuario.objects.filter(correo=correo_emp).first() or Usuario(
            firebase_uid=uid_emp,
            correo=correo_emp,
        )
        empresa.firebase_uid = uid_emp
        empresa.tipo_cuenta = Usuario.TipoCuenta.EMPRESA
        empresa.rol = Usuario.Rol.PUBLICADOR
        empresa.nombre_mostrar = nombre_emp
        empresa.biografia = "Centro cultural y de oficios intergeneracionales en Santiago."
        empresa.telefono = "+56981000006"
        empresa.is_active = True
        empresa.datos_persona = None
        empresa.datos_entidad = DatosEntidad(
            rut=_rut_valido(76_543_210),
            razon_social="Talleres Raíces SpA",
            fecha_creacion=date(2019, 8, 10),
        )
        self._subir_avatar_si_falta(empresa, (35, 130, 90), usar_cloudinary, recrear_media)
        docs_emp = self._subir_docs_si_faltan(empresa, True, usar_cloudinary, recrear_media)
        empresa.verificacion_publicador = VerificacionPublicador(
            estado=VerificacionPublicador.Estado.APROBADA,
            rut=None,
            documentos=docs_emp,
            revision_admin=RevisionAdmin(
                admin_id=admin.pk,
                observacion="Documentación legal y e-RUT aprobados.",
            ),
        )
        empresa.save()
        usuarios["empresa_aprobada"] = empresa
        credenciales.append(
            {
                "perfil": "Empresa aprobada (Publicadora)",
                "correo": correo_emp,
                "password": pass_emp if pass_emp_aplicada else "(sin cambios - cuenta ya existía)",
                "env_var": "DEMO_PASS_EMPRESA",
                "rol": empresa.rol,
            }
        )

        # Institución pendiente (rol CLIENTE, lista para aprobar en vivo con el admin)
        correo_inst = "vinculacion@fundacionpuente.cl"
        pass_inst = self._password_usuario("DEMO_PASS_INSTITUCION")
        nombre_inst = "Fundación Puente Mayor"
        uid_inst, pass_inst_aplicada = self._obtener_o_crear_firebase_uid(
            correo_inst, pass_inst, nombre_inst, reset_passwords=reset_passwords
        )
        institucion = Usuario.objects.filter(correo=correo_inst).first() or Usuario(
            firebase_uid=uid_inst,
            correo=correo_inst,
        )
        institucion.firebase_uid = uid_inst
        institucion.tipo_cuenta = Usuario.TipoCuenta.INSTITUCION
        institucion.rol = Usuario.Rol.CLIENTE
        institucion.nombre_mostrar = nombre_inst
        institucion.biografia = "Organización sin fines de lucro dedicada al envejecimiento activo."
        institucion.telefono = "+56981000007"
        institucion.is_active = True
        institucion.datos_persona = None
        institucion.datos_entidad = DatosEntidad(
            rut=_rut_valido(65_432_198),
            razon_social="Fundación Comunitaria Puente Mayor",
            fecha_creacion=date(2016, 5, 20),
        )
        self._subir_avatar_si_falta(institucion, (190, 130, 40), usar_cloudinary, recrear_media)
        docs_inst = self._subir_docs_si_faltan(institucion, True, usar_cloudinary, recrear_media)
        institucion.verificacion_publicador = VerificacionPublicador(
            estado=VerificacionPublicador.Estado.PENDIENTE,
            rut=None,
            documentos=docs_inst,
            revision_admin=None,
        )
        institucion.save()
        usuarios["institucion_pendiente"] = institucion
        credenciales.append(
            {
                "perfil": "Institución pendiente (Lista para aprobar)",
                "correo": correo_inst,
                "password": pass_inst if pass_inst_aplicada else "(sin cambios - cuenta ya existía)",
                "env_var": "DEMO_PASS_INSTITUCION",
                "rol": institucion.rol,
            }
        )

        self.stdout.write(self.style.SUCCESS("✔ Usuarios creados/actualizados en Firebase, MongoDB y Cloudinary."))
        return usuarios, credenciales

    def _cargar_actividades(
        self,
        taxonomias: dict[str, dict[str, Taxonomia]],
        usuarios: dict[str, Usuario],
        usar_cloudinary: bool,
        recrear_media: bool,
    ) -> int:
        cats = taxonomias[Taxonomia.Tipo.CATEGORIA]
        esf = taxonomias[Taxonomia.Tipo.NIVEL_ESFUERZO]
        acc = taxonomias[Taxonomia.Tipo.ACCESIBILIDAD]

        def ref(tax: Taxonomia) -> TaxonomiaRef:
            return TaxonomiaRef(taxonomia_id=tax.pk, nombre=tax.nombre)

        base_inicio = (timezone.now() + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)

        marta = usuarios["mayor_publicadora_1"]
        hector = usuarios["mayor_publicador_2"]
        empresa = usuarios["empresa_aprobada"]

        actividades_cfg = [
            {
                "titulo": "Taller Exclusivo de Tejido a Telar Mapuche (Último Cupo)",
                "descripcion": "Sesión práctica de urdimbre y simbología textil tradicional con materiales incluidos.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": marta,
                "categoria": "manualidades",
                "esfuerzo": "bajo",
                "accesibilidades": ["acceso-para-silla-de-ruedas", "bano-adaptado"],
                "dias_offset": 2,
                "duracion_horas": 2,
                "cupos_total": 1,
                "cupos_disponible": 1,
                "costo": 0,
                "comuna": "Providencia",
                "direccion": "Av. Providencia 1420, Sala 3",
                "coords": [-70.6152, -33.4288],
                "color": (165, 80, 65),
            },
            {
                "titulo": "Cocina Chilena Patrimonial: Empanadas y Pebre (Cupos Agotados)",
                "descripcion": "Preparación paso a paso de masa tradicional y horneado comunitario.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": empresa,
                "categoria": "cocina",
                "esfuerzo": "medio",
                "accesibilidades": ["acceso-para-silla-de-ruedas", "acompanamiento-personalizado"],
                "dias_offset": 3,
                "duracion_horas": 3,
                "cupos_total": 10,
                "cupos_disponible": 0,
                "costo": 5000,
                "comuna": "Ñuñoa",
                "direccion": "Irarrázaval 2850, Cocina Taller",
                "coords": [-70.6012, -33.4545],
                "color": (195, 110, 45),
            },
            {
                "titulo": "Clínica Práctica de ClaveÚnica y Trámites en Línea",
                "descripcion": "Aprende a descargar certificados, pedir horas médicas y proteger tus claves.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": hector,
                "categoria": "tramites",
                "esfuerzo": "bajo",
                "accesibilidades": ["material-con-letra-grande", "acompanamiento-personalizado"],
                "dias_offset": 4,
                "duracion_horas": 2,
                "cupos_total": 15,
                "cupos_disponible": 12,
                "costo": 0,
                "comuna": "La Florida",
                "direccion": "Av. Vicuña Mackenna Poniente 6950",
                "coords": [-70.6068, -33.5162],
                "color": (55, 105, 165),
            },
            {
                "titulo": "Huerta Urbana en Balcones y Compostaje Doméstico",
                "descripcion": "Cómo cultivar hierbas medicinales y hortalizas en espacios reducidos.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": marta,
                "categoria": "jardineria",
                "esfuerzo": "medio",
                "accesibilidades": ["acceso-para-silla-de-ruedas", "bano-adaptado"],
                "dias_offset": 5,
                "duracion_horas": 2,
                "cupos_total": 12,
                "cupos_disponible": 9,
                "costo": 3500,
                "comuna": "Santiago",
                "direccion": "Huérfanos 1140, Patio Interior",
                "coords": [-70.6534, -33.4396],
                "color": (45, 145, 85),
            },
            {
                "titulo": "Guitarra Acústica y Cancionero Latinoamericano",
                "descripcion": "Taller grupal de acordes fundamentales y ritmo de cueca y tonada.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": hector,
                "categoria": "musica",
                "esfuerzo": "bajo",
                "accesibilidades": ["espacio-libre-de-ruido-excesivo"],
                "dias_offset": 6,
                "duracion_horas": 2,
                "cupos_total": 14,
                "cupos_disponible": 11,
                "costo": 4000,
                "comuna": "Maipú",
                "direccion": "Av. Pajaritos 2045, Centro Cultural",
                "coords": [-70.7568, -33.5089],
                "color": (135, 75, 145),
            },
            {
                "titulo": "Yoga Suave y Movilidad Articular Matinal",
                "descripcion": "Rutina guiada de respiración, equilibrio y flexibilidad segura.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": empresa,
                "categoria": "salud-y-bienestar",
                "esfuerzo": "bajo",
                "accesibilidades": [
                    "acceso-para-silla-de-ruedas",
                    "bano-adaptado",
                    "espacio-libre-de-ruido-excesivo",
                ],
                "dias_offset": 7,
                "duracion_horas": 1,
                "cupos_total": 20,
                "cupos_disponible": 16,
                "costo": 0,
                "comuna": "Las Condes",
                "direccion": "Av. Apoquindo 4800, Salón Parque",
                "coords": [-70.5782, -33.4135],
                "color": (40, 155, 145),
            },
            {
                "titulo": "Uso Seguro de WhatsApp, Videollamadas y Banca Móvil",
                "descripcion": "Prevención de estafas telefónicas y configuración de privacidad en Android e iPhone.",
                "modalidad": Actividad.Modalidad.MIXTA,
                "creador": hector,
                "categoria": "tecnologia",
                "esfuerzo": "bajo",
                "accesibilidades": ["material-con-letra-grande", "interprete-de-lengua-de-senas"],
                "dias_offset": 8,
                "duracion_horas": 2,
                "cupos_total": 18,
                "cupos_disponible": 15,
                "costo": 0,
                "comuna": "Puente Alto",
                "direccion": "Av. Concha y Toro 1820, Sala Digital",
                "coords": [-70.5754, -33.6098],
                "color": (50, 90, 155),
            },
            {
                "titulo": "Inglés Práctico para Viajes y Conversación Cotidiana",
                "descripcion": "Frases esenciales para aeropuertos, restaurantes y lectura básica sin presión.",
                "modalidad": Actividad.Modalidad.ONLINE,
                "creador": empresa,
                "categoria": "idiomas",
                "esfuerzo": "bajo",
                "accesibilidades": ["material-con-letra-grande", "interprete-de-lengua-de-senas"],
                "dias_offset": 9,
                "duracion_horas": 2,
                "cupos_total": 25,
                "cupos_disponible": 20,
                "costo": 6000,
                "comuna": "",
                "direccion": "",
                "coords": None,
                "color": (75, 115, 175),
            },
            {
                "titulo": "Pan Amasado Integral y Masa Madre desde Cero",
                "descripcion": "Amasado, fermentación y horneado casero con degustación final.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": empresa,
                "categoria": "cocina",
                "esfuerzo": "medio",
                "accesibilidades": ["acceso-para-silla-de-ruedas", "bano-adaptado"],
                "dias_offset": 10,
                "duracion_horas": 3,
                "cupos_total": 12,
                "cupos_disponible": 7,
                "costo": 7500,
                "comuna": "San Miguel",
                "direccion": "Gran Avenida José Miguel Carrera 3418",
                "coords": [-70.6518, -33.4852],
                "color": (185, 125, 55),
            },
            {
                "titulo": "Caminata Activa y Ejercicios de Fuerza Funcional en Parque",
                "descripcion": "Circuito progresivo de resistencia cardiovascular y fortalecimiento muscular.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": empresa,
                "categoria": "salud-y-bienestar",
                "esfuerzo": "alto",
                "accesibilidades": ["acompanamiento-personalizado"],
                "dias_offset": 11,
                "duracion_horas": 2,
                "cupos_total": 16,
                "cupos_disponible": 14,
                "costo": 0,
                "comuna": "Peñalolén",
                "direccion": "Av. Grecia 8735, Acceso Parque",
                "coords": [-70.5465, -33.4678],
                "color": (35, 145, 95),
            },
            {
                "titulo": "Bordado Botánico en Bastidor para Principiantes",
                "descripcion": "Puntos básicos de bordado libre sobre tela de algodón con kit inicial.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": marta,
                "categoria": "manualidades",
                "esfuerzo": "bajo",
                "accesibilidades": ["material-con-letra-grande", "espacio-libre-de-ruido-excesivo"],
                "dias_offset": 12,
                "duracion_horas": 2,
                "cupos_total": 10,
                "cupos_disponible": 6,
                "costo": 4500,
                "comuna": "Recoleta",
                "direccion": "Av. Recoleta 2774, Taller Comunitario",
                "coords": [-70.6419, -33.4091],
                "color": (175, 85, 115),
            },
            {
                "titulo": "Propagación de Suculentas y Control Natural de Plagas",
                "descripcion": "Técnicas de esquejes, sustratos drenantes y preparados orgánicos.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": marta,
                "categoria": "jardineria",
                "esfuerzo": "bajo",
                "accesibilidades": ["acceso-para-silla-de-ruedas"],
                "dias_offset": 13,
                "duracion_horas": 2,
                "cupos_total": 15,
                "cupos_disponible": 13,
                "costo": 0,
                "comuna": "Macul",
                "direccion": "Av. Macul 3210, Vivero Vecinal",
                "coords": [-70.5985, -33.4894],
                "color": (60, 155, 75),
            },
            {
                "titulo": "Coro Comunitario: Voces sin Edad",
                "descripcion": "Ensayo abierto de repertorio popular chileno y ejercicios de respiración.",
                "modalidad": Actividad.Modalidad.PRESENCIAL,
                "creador": hector,
                "categoria": "musica",
                "esfuerzo": "medio",
                "accesibilidades": [
                    "acceso-para-silla-de-ruedas",
                    "bano-adaptado",
                    "material-con-letra-grande",
                ],
                "dias_offset": 14,
                "duracion_horas": 2,
                "cupos_total": 22,
                "cupos_disponible": 18,
                "costo": 0,
                "comuna": "La Reina",
                "direccion": "Av. Alcalde Fernando Castillo Velasco 8580",
                "coords": [-70.5481, -33.4482],
                "color": (120, 70, 150),
            },
            {
                "titulo": "Mapudungun Inicial: Saludos y Naturaleza",
                "descripcion": "Introducción respetuosa a la fonética, saludos y conceptos cotidianos.",
                "modalidad": Actividad.Modalidad.ONLINE,
                "creador": empresa,
                "categoria": "idiomas",
                "esfuerzo": "bajo",
                "accesibilidades": ["material-con-letra-grande"],
                "dias_offset": 15,
                "duracion_horas": 2,
                "cupos_total": 30,
                "cupos_disponible": 24,
                "costo": 0,
                "comuna": "",
                "direccion": "",
                "coords": None,
                "color": (45, 125, 145),
            },
            {
                "titulo": "Orden de Cuentas, Subsidios y Beneficios Previsionales",
                "descripcion": "Revisión práctica de postulaciones vigentes y planificación mensual.",
                "modalidad": Actividad.Modalidad.MIXTA,
                "creador": hector,
                "categoria": "tramites",
                "esfuerzo": "bajo",
                "accesibilidades": [
                    "acceso-para-silla-de-ruedas",
                    "acompanamiento-personalizado",
                    "material-con-letra-grande",
                ],
                "dias_offset": 16,
                "duracion_horas": 2,
                "cupos_total": 16,
                "cupos_disponible": 11,
                "costo": 0,
                "comuna": "Independencia",
                "direccion": "Av. Independencia 1560, Sala de Orientación",
                "coords": [-70.6561, -33.4182],
                "color": (65, 110, 145),
            },
        ]

        # Limpia inscripciones previas de los usuarios demo para que los ensayos sean repetibles
        ids_demo = [u.pk for u in usuarios.values()]
        Inscripcion.objects.filter(usuario_id__in=ids_demo).delete()

        for item in actividades_cfg:
            creador_usr = item["creador"]
            inicio = base_inicio + timedelta(days=item["dias_offset"])
            fin = inicio + timedelta(hours=item["duracion_horas"])

            clasificacion = Clasificacion(
                categoria=ref(cats[item["categoria"]]),
                nivel_esfuerzo=ref(esf[item["esfuerzo"]]),
                accesibilidad=[ref(acc[slug]) for slug in item["accesibilidades"]],
            )

            ubicacion = None
            if item["modalidad"] != Actividad.Modalidad.ONLINE and item["coords"]:
                ubicacion = Ubicacion(
                    comuna=item["comuna"],
                    direccion_privada=item["direccion"],
                    geo_exacta=PuntoGeoJSON(coordinates=item["coords"]),
                )

            actividad = Actividad.objects.filter(
                titulo=item["titulo"],
                creador__usuario_id=creador_usr.pk,
            ).first()

            if actividad is None:
                actividad = Actividad(
                    titulo=item["titulo"],
                    creador=Creador(
                        usuario_id=creador_usr.pk,
                        nombre_mostrar=creador_usr.nombre_mostrar,
                        tipo_cuenta=creador_usr.tipo_cuenta,
                    ),
                )

            actividad.descripcion = item["descripcion"]
            actividad.modalidad = item["modalidad"]
            actividad.clasificacion = clasificacion
            actividad.horario = Horario(inicio=inicio, fin=fin)
            actividad.cupos = Cupos(
                total=item["cupos_total"],
                disponible=item["cupos_disponible"],
            )
            actividad.costo = Costo(monto=item["costo"])
            actividad.ubicacion = ubicacion
            actividad.estado = Actividad.Estado.PUBLICADA

            if usar_cloudinary and (recrear_media or not actividad.imagen_portada):
                portada = SimpleUploadedFile(
                    f"portada_{slugify(item['titulo'][:40])}.png",
                    _png_solido(*item["color"], ancho=640, alto=360),
                    content_type="image/png",
                )
                actividad.imagen_portada = subir_imagen(portada, carpeta="actividades")

            actividad.save()
            sincronizar_sala_chat_actividad(actividad)

        self.stdout.write(self.style.SUCCESS(f"✔ {len(actividades_cfg)} actividades futuras listas (MongoDB + Firestore)."))
        return len(actividades_cfg)

    def _guardar_resumen_credenciales_local(self, credenciales: list[dict]) -> None:
        ruta_local = os.path.join(settings.BASE_DIR, "credenciales_demo.local.txt")
        lineas = [
            "CREDENCIALES USUARIOS DEMO (NO SUBIR AL REPOSITORIO)",
            "Copia esta tabla al espacio privado del equipo y elimina este archivo local.",
            "=" * 78,
        ]
        for c in credenciales:
            lineas.append(
                f"- {c['perfil']}\n"
                f"  Correo:     {c['correo']}\n"
                f"  Contraseña: {c['password']}  (env: {c['env_var']})\n"
                f"  Rol:        {c['rol']}\n"
            )
        with open(ruta_local, "w", encoding="utf-8") as f:
            f.write("\n".join(lineas))

        self.stdout.write(
            self.style.WARNING(
                f"🔐 Credenciales individuales escritas en '{ruta_local}'. "
                "Guárdalas en el gestor privado del equipo y asegúrate de que '*.local.*' esté en .gitignore."
            )
        )