import re
from datetime import date
import getpass

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.utils import timezone
from firebase_admin import auth as fb_auth

from usuarios.models import DatosPersona, Usuario
from usuarios.services import ErrorServicio, _firebase_app, enviar_correo_recuperacion


class Command(BaseCommand):
    help = "Crea una cuenta de administrador en Firebase Auth y MongoDB, o promueve una cuenta existente."

    def add_arguments(self, parser):
        parser.add_argument("--correo", required=True, help="Correo electrónico del administrador.")
        parser.add_argument("--nombre", required=True, help="Nombre para mostrar del administrador.")
        parser.add_argument(
            "--enviar-correo",
            action="store_true",
            help="Crea la cuenta sin contraseña y envía el correo de restablecimiento.",
        )

    def _confirmar_promocion(self) -> bool:
        respuesta = input("¿Promover esta cuenta a admin? (s/n): ").strip().lower()
        return respuesta in ("s", "si", "sí", "y", "yes")

    def _pedir_password(self) -> str:
        password = getpass.getpass("Contraseña (mín. 6 caracteres): ")
        if len(password) < 6:
            raise CommandError("La contraseña debe tener al menos 6 caracteres.")
        confirmacion = getpass.getpass("Confirmar contraseña: ")
        if password != confirmacion:
            raise CommandError("Las contraseñas no coinciden.")
        return password

    def _datos_persona_minimos(self, nombre: str) -> DatosPersona:
        solo_letras = re.sub(r"[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ '-]", " ", nombre)
        partes = [p for p in solo_letras.split() if len(p) >= 2]
        nombres = partes[0][:100] if partes else "Admin"
        apellidos = " ".join(partes[1:])[:100] if len(partes) > 1 else "Sistema"
        return DatosPersona(
            nombres=nombres,
            apellidos=apellidos,
            fecha_nacimiento=date(1990, 1, 1),
        )

    def handle(self, *args, **options):
        correo = options["correo"].strip().lower()
        nombre = " ".join(options["nombre"].split()).strip()
        enviar_correo = options["enviar_correo"]

        try:
            validate_email(correo)
        except ValidationError as exc:
            raise CommandError(f"Correo inválido: {correo}") from exc

        if len(nombre) < 2:
            raise CommandError("El nombre debe tener al menos 2 caracteres.")

        app = _firebase_app()

        # 1. Verificar si ya existe en MongoDB
        usuario_db = Usuario.objects.filter(correo=correo).first()
        if usuario_db is not None:
            if usuario_db.rol == Usuario.Rol.ADMIN:
                self.stdout.write(self.style.WARNING(f"La cuenta {correo} ya es administrador."))
                return
            if not usuario_db.is_active:
                raise CommandError(f"La cuenta {correo} está desactivada/suspendida. No se puede promover a admin.")
            if usuario_db.tipo_cuenta != Usuario.TipoCuenta.PERSONA:
                raise CommandError(
                    f"La cuenta {correo} es de tipo '{usuario_db.tipo_cuenta}'. "
                    "Solo se pueden promover cuentas de tipo persona."
                )

            self.stdout.write(
                self.style.WARNING(
                    "\nCuenta existente encontrada en MongoDB:\n"
                    f"  - ID: {usuario_db.pk}\n"
                    f"  - Correo: {usuario_db.correo}\n"
                    f"  - Nombre: {usuario_db.nombre_mostrar}\n"
                    f"  - Tipo: {usuario_db.tipo_cuenta}\n"
                    f"  - Rol actual: {usuario_db.rol}\n"
                    f"  - Firebase UID: {usuario_db.firebase_uid}\n"
                )
            )
            if not self._confirmar_promocion():
                self.stdout.write("Operación cancelada.")
                return
            usuario_db.rol = Usuario.Rol.ADMIN
            usuario_db.save(update_fields=["rol"])
            self.stdout.write(self.style.SUCCESS(f"Cuenta {correo} promovida a admin exitosamente."))
            return

        # 2. Verificar si ya existe en Firebase Auth (sin perfil en MongoDB)
        fb_user = None
        try:
            fb_user = fb_auth.get_user_by_email(correo, app=app)
        except fb_auth.UserNotFoundError:
            fb_user = None

        creado_en_firebase = False
        if fb_user is not None:
            if getattr(fb_user, "disabled", False):
                raise CommandError(f"La cuenta {correo} está deshabilitada en Firebase Auth.")
            self.stdout.write(
                self.style.WARNING(
                    "\nCuenta existente encontrada en Firebase Auth (sin perfil en MongoDB):\n"
                    f"  - UID: {fb_user.uid}\n"
                    f"  - Correo: {fb_user.email}\n"
                    f"  - Nombre en Firebase: {fb_user.display_name or '(sin nombre)'}\n"
                )
            )
            if not self._confirmar_promocion():
                self.stdout.write("Operación cancelada.")
                return
        else:
            if enviar_correo:
                fb_user = fb_auth.create_user(email=correo, display_name=nombre, app=app)
            else:
                password = self._pedir_password()
                fb_user = fb_auth.create_user(email=correo, password=password, display_name=nombre, app=app)
            creado_en_firebase = True

        # 3. Crear perfil en MongoDB (con rollback en Firebase si falla)
        try:
            Usuario.objects.create(
                firebase_uid=fb_user.uid,
                correo=correo,
                tipo_cuenta=Usuario.TipoCuenta.PERSONA,
                rol=Usuario.Rol.ADMIN,
                nombre_mostrar=nombre,
                datos_persona=self._datos_persona_minimos(nombre),
                privacidad_aceptada_en=timezone.now(),
            )
        except Exception as exc:
            if creado_en_firebase:
                try:
                    fb_auth.delete_user(fb_user.uid, app=app)
                except Exception:
                    pass
            raise CommandError(f"No se pudo crear el perfil en MongoDB: {exc}") from exc

        if enviar_correo and creado_en_firebase:
            try:
                enviar_correo_recuperacion(correo)
                self.stdout.write(self.style.SUCCESS(f"Admin {correo} creado y correo de restablecimiento enviado."))
            except ErrorServicio as exc:
                self.stdout.write(
                    self.style.WARNING(
                        f"Admin {correo} creado, pero no se pudo enviar el correo de restablecimiento ({exc}). "
                        "El usuario deberá restablecer su contraseña manualmente."
                    )
                )
        else:
            self.stdout.write(self.style.SUCCESS(f"Admin {correo} creado exitosamente."))