import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from unittest.mock import patch

from django.test import TransactionTestCase
from django.utils import timezone
from django.urls import reverse

from rest_framework.test import APIClient
from rest_framework import status

from usuarios.authentication import IdentidadFirebase
from usuarios.models import (
    Actividad,
    Clasificacion,
    Costo,
    Creador,
    Cupos,
    DatosPersona,
    Horario,
    Inscripcion,
    TaxonomiaRef,
    Usuario,
    DatosEntidad,
)
from usuarios.services import (
    ActividadNoDisponible,
    InscripcionNoEncontrada,
    SinCupos,
    YaInscrito,
    _obtener_db_nativa,
    cancelar_inscripcion,
    inscribir,
)


class CuposConcurrencyTestCase(TransactionTestCase):
    """
    Suite de pruebas de concurrencia y resiliencia para gestión de cupos (PS-01).
    Usa TransactionTestCase para permitir que múltiples hilos accedan a los datos
    confirmados en la base de datos temporal de pruebas de MongoDB.
    """

    def setUp(self):
        # 1. Asegurar que PyMongo apunte a la BD temporal de pruebas ("test_...")
        _obtener_db_nativa.cache_clear()

        # 2. Limpiar colecciones de prueba antes de cada caso
        Inscripcion.objects.all().delete()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()

        # 3. Crear 20 usuarios válidos (mayores de 18 años según regla de modelo)
        self.usuarios = []
        fecha_nac_adulto = date(1995, 5, 15)
        for i in range(20):
            u = Usuario.objects.create(
                firebase_uid=f"uid_test_{i}_{uuid.uuid4().hex[:6]}",
                correo=f"test{i}@ejemplo.com",
                tipo_cuenta=Usuario.TipoCuenta.PERSONA,
                nombre_mostrar=f"Usuario {i}",
                datos_persona=DatosPersona(
                    nombres=f"Nombre {i}",
                    apellidos=f"Apellido {i}",
                    fecha_nacimiento=fecha_nac_adulto,
                ),
            )
            self.usuarios.append(u)

        # 4. Crear organizador de la actividad
        self.organizador = Usuario.objects.create(
            firebase_uid=f"uid_org_{uuid.uuid4().hex[:6]}",
            correo="org@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar="Organizador",
            datos_persona=DatosPersona(
                nombres="Organizador",
                apellidos="Principal",
                fecha_nacimiento=fecha_nac_adulto,
            ),
        )

        # 5. Crear actividad con exactamente 5 cupos
        inicio = timezone.now() + timedelta(days=1)
        fin = inicio + timedelta(hours=2)
        self.actividad = Actividad.objects.create(
            titulo="Taller de Concurrencia",
            descripcion="Prueba de estrés de cupos",
            modalidad=Actividad.Modalidad.ONLINE,
            estado=Actividad.Estado.PUBLICADA,
            clasificacion=Clasificacion(
                categoria=TaxonomiaRef(
                    taxonomia_id="000000000000000000000001", nombre="Educación"
                ),
                nivel_esfuerzo=TaxonomiaRef(
                    taxonomia_id="000000000000000000000002", nombre="Bajo"
                ),
            ),
            horario=Horario(inicio=inicio, fin=fin),
            cupos=Cupos(total=5, disponible=5),
            costo=Costo(monto=0),
            creador=Creador(
                usuario_id=self.organizador.pk,
                nombre_mostrar="Organizador",
                tipo_cuenta="persona",
            ),
        )

    @patch("usuarios.services.crear_notificacion_usuario")
    @patch("usuarios.services.agregar_miembro_chat")
    @patch("usuarios.services.quitar_miembro_chat")
    def test_1_concurrencia_inscribir_20_usuarios_5_cupos(
        self, mock_quitar, mock_agregar, mock_notif
    ):
        """PS-01 / CA 4: 20 solicitudes en paralelo para 5 cupos -> 5 confirmadas, 0 cupos, 15 SinCupos."""
        excepciones = []
        confirmadas = 0
        otros_errores = []

        def tarea(usuario):
            try:
                return inscribir(usuario, self.actividad.pk, ip_origen="127.0.0.1")
            except Exception as e:
                return e

        with ThreadPoolExecutor(max_workers=20) as executor:
            futuros = [executor.submit(tarea, u) for u in self.usuarios]
            for futuro in as_completed(futuros):
                resultado = futuro.result()
                if isinstance(resultado, SinCupos):
                    excepciones.append(resultado)
                elif isinstance(resultado, Inscripcion):
                    confirmadas += 1
                else:
                    otros_errores.append(resultado)

        self.actividad.refresh_from_db()

        self.assertEqual(otros_errores, [], f"Errores inesperados: {otros_errores}")
        self.assertEqual(confirmadas, 5)
        self.assertEqual(len(excepciones), 15)
        self.assertEqual(self.actividad.cupos.disponible, 0)
        self.assertEqual(
            Inscripcion.objects.filter(
                actividad=self.actividad, estado=Inscripcion.Estado.CONFIRMADA
            ).count(),
            5,
        )

    @patch("usuarios.services.crear_notificacion_usuario")
    @patch("usuarios.services.agregar_miembro_chat")
    @patch("usuarios.services.quitar_miembro_chat")
    def test_2_cancelacion_concurrente_devuelve_cupo_una_vez(
        self, mock_quitar, mock_agregar, mock_notif
    ):
        """Cancelar 2 veces en paralelo la misma inscripción devuelve el cupo una sola vez."""
        usuario = self.usuarios[0]
        inscribir(usuario, self.actividad.pk, ip_origen="127.0.0.1")

        self.actividad.refresh_from_db()
        self.assertEqual(self.actividad.cupos.disponible, 4)

        def tarea():
            try:
                return cancelar_inscripcion(usuario, self.actividad.pk)
            except Exception as e:
                return e

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuros = [executor.submit(tarea) for _ in range(2)]
            resultados = [f.result() for f in as_completed(futuros)]

        exitosas = [r for r in resultados if isinstance(r, Inscripcion)]
        no_encontradas = [r for r in resultados if isinstance(r, InscripcionNoEncontrada)]

        self.actividad.refresh_from_db()
        self.assertEqual(len(exitosas), 1)
        self.assertEqual(len(no_encontradas), 1)
        self.assertEqual(self.actividad.cupos.disponible, 5)

    @patch("usuarios.services.crear_notificacion_usuario")
    @patch("usuarios.services.agregar_miembro_chat")
    @patch("usuarios.services.quitar_miembro_chat")
    def test_3_reinscripcion(self, mock_quitar, mock_agregar, mock_notif):
        """Cancelar y volver a inscribirse reutiliza el registro y deja 1 inscripción confirmada."""
        usuario = self.usuarios[1]
        insc1 = inscribir(usuario, self.actividad.pk, ip_origen="127.0.0.1")

        cancelar_inscripcion(usuario, self.actividad.pk)
        self.actividad.refresh_from_db()
        self.assertEqual(self.actividad.cupos.disponible, 5)

        insc2 = inscribir(usuario, self.actividad.pk, ip_origen="127.0.0.1")
        self.assertEqual(insc1.pk, insc2.pk)
        self.assertEqual(insc2.estado, Inscripcion.Estado.CONFIRMADA)

        self.actividad.refresh_from_db()
        self.assertEqual(self.actividad.cupos.disponible, 4)
        self.assertEqual(
            Inscripcion.objects.filter(
                usuario=usuario, estado=Inscripcion.Estado.CONFIRMADA
            ).count(),
            1,
        )

    @patch("usuarios.services.crear_notificacion_usuario")
    @patch(
        "usuarios.services.agregar_miembro_chat",
        side_effect=Exception("Firestore Timeout"),
    )
    def test_4_firestore_falla_mantiene_inscripcion(self, mock_agregar, mock_notif):
        """Simular caída de Firestore (Timeout): la inscripción debe guardarse exitosamente en MongoDB."""
        usuario = self.usuarios[2]

        inscripcion = inscribir(usuario, self.actividad.pk, ip_origen="127.0.0.1")

        self.assertEqual(inscripcion.estado, Inscripcion.Estado.CONFIRMADA)
        self.actividad.refresh_from_db()
        self.assertEqual(self.actividad.cupos.disponible, 4)

    @patch("usuarios.services.crear_notificacion_usuario")
    @patch("usuarios.services.agregar_miembro_chat")
    @patch("usuarios.services.quitar_miembro_chat")
    @patch(
        "usuarios.models.Inscripcion.objects.create",
        side_effect=Exception("Error de BD Simulado"),
    )
    def test_5_error_en_guardado_devuelve_cupo(
        self, mock_create, mock_quitar, mock_agregar, mock_notif
    ):
        """Si falla el guardado en Django tras descontar cupo en PyMongo, el cupo debe restituirse."""
        usuario = self.usuarios[3]

        with self.assertRaises(Exception):
            inscribir(usuario, self.actividad.pk, ip_origen="127.0.0.1")

        self.actividad.refresh_from_db()
        self.assertEqual(self.actividad.cupos.disponible, 5)


class PermisosInscripcionTestCase(TransactionTestCase):
    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Inscripcion.objects.all().delete()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()

        self.organizador = Usuario.objects.create(
            firebase_uid="uid_org_1", correo="org@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA, nombre_mostrar="Organizador",
            datos_persona=DatosPersona(nombres="A", apellidos="B", fecha_nacimiento=date(1990, 1, 1))
        )
        self.actividad = Actividad.objects.create(
            titulo="Taller", descripcion="Desc", modalidad=Actividad.Modalidad.ONLINE,
            estado=Actividad.Estado.PUBLICADA,
            clasificacion=Clasificacion(
                categoria=TaxonomiaRef(taxonomia_id="000000000000000000000001", nombre="Edu"),
                nivel_esfuerzo=TaxonomiaRef(taxonomia_id="000000000000000000000002", nombre="Bajo")
            ),
            horario=Horario(inicio=timezone.now() + timedelta(days=1), fin=timezone.now() + timedelta(days=1, hours=2)),
            cupos=Cupos(total=5, disponible=5),
            creador=Creador(usuario_id=self.organizador.pk, nombre_mostrar="O", tipo_cuenta="persona")
        )

        self.client = APIClient()

    def test_organizacion_recibe_403_al_inscribirse(self):
        empresa = Usuario.objects.create(
            firebase_uid="uid_empresa_1",
            correo="empresa@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.EMPRESA,
            nombre_mostrar="Mi Empresa SpA",
            datos_entidad=DatosEntidad(rut="76000000-K", razon_social="Mi Empresa SpA", fecha_creacion=date(2020, 1, 1))
        )
        
        self.client.force_authenticate(user=empresa)
        url = reverse("actividades-inscribir", kwargs={"actividad_id": str(self.actividad.pk)})
        
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["detail"], "Las organizaciones no pueden inscribirse en actividades.")


class RegistroUsuarioTestCase(TransactionTestCase):
    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Usuario.objects.all().delete()
        self.client = APIClient()

    @patch("usuarios.views.fb_auth.delete_user")
    @patch("usuarios.views._firebase_app")
    def test_registro_menor_de_edad_falla_y_hace_rollback(self, mock_firebase_app, mock_delete_user):
        # 1. Simular la identidad temporal que Firebase Auth pasa a Django antes del registro
        identidad = IdentidadFirebase(
            firebase_uid="uid_menor_123",
            correo="menor@ejemplo.com"
        )
        self.client.force_authenticate(user=identidad)

        # 2. Crear fecha de nacimiento de alguien con 15 años
        hace_15_anos = date.today() - timedelta(days=15 * 365)
        
        payload = {
            "tipo_cuenta": "persona",
            "nombre_mostrar": "Estudiante Joven",
            "datos_persona": {
                "nombres": "Juan",
                "apellidos": "Pérez",
                "fecha_nacimiento": hace_15_anos.strftime("%Y-%m-%d")
            },
            "acepta_privacidad": True
        }

        url = reverse("auth-registro")
        response = self.client.post(url, payload, format="json")

        # 3. Validar rechazo HTTP 400
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Validar que el mensaje exacto viaje en el nodo correcto del JSON
        self.assertIn("datos_persona", response.data)
        self.assertIn("fecha_nacimiento", response.data["datos_persona"])
        self.assertEqual(
            response.data["datos_persona"]["fecha_nacimiento"][0],
            "Usuario menor de edad, no puede registrarse."
        )

        # 5. Comprobar que Django no guardó el documento en MongoDB
        self.assertFalse(Usuario.objects.filter(firebase_uid="uid_menor_123").exists())

        # 6. Comprobar que el backend ordenó a Firebase borrar la cuenta huérfana
        mock_delete_user.assert_called_once_with("uid_menor_123", app=mock_firebase_app.return_value)