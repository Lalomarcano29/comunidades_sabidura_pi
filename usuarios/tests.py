import io
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
import os
import unittest
from unittest.mock import patch, MagicMock
import time
import cloudinary.exceptions
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.core.cache import cache
from rest_framework import status
from PIL import Image
from rest_framework.test import APIClient

from usuarios.authentication import IdentidadFirebase
from usuarios.models import (
    Actividad,
    Clasificacion,
    Costo,
    Creador,
    Cupos,
    DatosEntidad,
    DatosPersona,
    DocumentoPrivado,
    Horario,
    Inscripcion,
    TaxonomiaRef,
    Usuario,
    Taxonomia,
    Ubicacion,
    PuntoGeoJSON,
    Reporte,
)
from usuarios.services import (
    ArchivoInvalido,
    ArchivosInvalidos,
    ErrorAlmacenamiento,
    InscripcionNoEncontrada,
    SinCupos,
    _obtener_db_nativa,
    cancelar_inscripcion,
    crear_indices_nativos,
    eliminar_documento,
    inscribir,
    subir_documento,
    subir_documentos,
    subir_imagen,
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
    """Pruebas de permisos para inscripción en actividades"""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Inscripcion.objects.all().delete()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()

        self.organizador = Usuario.objects.create(
            firebase_uid="uid_org_1",
            correo="org@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar="Organizador",
            datos_persona=DatosPersona(
                nombres="A", apellidos="B", fecha_nacimiento=date(1990, 1, 1)
            ),
        )
        self.actividad = Actividad.objects.create(
            titulo="Taller",
            descripcion="Desc",
            modalidad=Actividad.Modalidad.ONLINE,
            estado=Actividad.Estado.PUBLICADA,
            clasificacion=Clasificacion(
                categoria=TaxonomiaRef(
                    taxonomia_id="000000000000000000000001", nombre="Edu"
                ),
                nivel_esfuerzo=TaxonomiaRef(
                    taxonomia_id="000000000000000000000002", nombre="Bajo"
                ),
            ),
            horario=Horario(
                inicio=timezone.now() + timedelta(days=1),
                fin=timezone.now() + timedelta(days=1, hours=2),
            ),
            cupos=Cupos(total=5, disponible=5),
            creador=Creador(
                usuario_id=self.organizador.pk,
                nombre_mostrar="O",
                tipo_cuenta="persona",
            ),
        )

        self.client = APIClient()

    def test_organizacion_recibe_403_al_inscribirse(self):
        """Una cuenta de organización no puede inscribirse en actividades."""
        empresa = Usuario.objects.create(
            firebase_uid="uid_empresa_1",
            correo="empresa@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.EMPRESA,
            nombre_mostrar="Mi Empresa SpA",
            datos_entidad=DatosEntidad(
                rut="76000000-K",
                razon_social="Mi Empresa SpA",
                fecha_creacion=date(2020, 1, 1),
            ),
        )

        self.client.force_authenticate(user=empresa)
        url = reverse(
            "actividades-inscribir", kwargs={"actividad_id": str(self.actividad.pk)}
        )

        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            response.data["detail"],
            "Las organizaciones no pueden inscribirse en actividades.",
        )


class RegistroUsuarioTestCase(TransactionTestCase):
    """Pruebas de registro de usuarios, rollback en Firebase y reglas de seguridad"""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Usuario.objects.all().delete()
        self.client = APIClient()

    @patch("usuarios.views.fb_auth.delete_user")
    @patch("usuarios.views._firebase_app")
    def test_registro_menor_de_edad_falla_y_hace_rollback(
        self, mock_firebase_app, mock_delete_user
    ):
        """Menor de 18 años recibe 400, mensaje exacto, no se guarda y borra cuenta en Firebase."""
        identidad = IdentidadFirebase(
            firebase_uid="uid_menor_123",
            correo="menor@ejemplo.com",
        )
        self.client.force_authenticate(user=identidad)

        hace_15_anos = date.today() - timedelta(days=15 * 365)

        payload = {
            "tipo_cuenta": "persona",
            "nombre_mostrar": "Estudiante Joven",
            "datos_persona": {
                "nombres": "Juan",
                "apellidos": "Pérez",
                "fecha_nacimiento": hace_15_anos.strftime("%Y-%m-%d"),
            },
            "acepta_privacidad": True,
        }

        url = reverse("auth-registro")
        response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("datos_persona", response.data)
        self.assertIn("fecha_nacimiento", response.data["datos_persona"])
        self.assertEqual(
            response.data["datos_persona"]["fecha_nacimiento"][0],
            "Usuario menor de edad, no puede registrarse.",
        )
        self.assertFalse(
            Usuario.objects.filter(firebase_uid="uid_menor_123").exists()
        )
        mock_delete_user.assert_called_once_with(
            "uid_menor_123", app=mock_firebase_app.return_value
        )

    @patch("usuarios.views.fb_auth.delete_user")
    @patch("usuarios.views._firebase_app")
    def test_correo_viene_solo_del_token_e_ignora_el_del_body(
        self, mock_firebase_app, mock_delete_user
    ):
        """Usa el correo del token de Firebase, ignora campos extra y registra privacidad_aceptada_en."""
        identidad = IdentidadFirebase(
            firebase_uid="uid_token_correo_1",
            correo="real_token@ejemplo.com",
        )
        self.client.force_authenticate(user=identidad)

        payload = {
            "tipo_cuenta": "persona",
            "nombre_mostrar": "Usuario Token",
            "correo": "falso_en_body@ejemplo.com",
            "rol": "admin",
            "is_active": False,
            "datos_persona": {
                "nombres": "Ana",
                "apellidos": "Soto",
                "fecha_nacimiento": "1995-03-10",
            },
            "acepta_privacidad": True,
        }

        url = reverse("auth-registro")
        response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["correo"], "real_token@ejemplo.com")

        usuario = Usuario.objects.get(firebase_uid="uid_token_correo_1")
        self.assertEqual(usuario.correo, "real_token@ejemplo.com")
        self.assertEqual(usuario.rol, Usuario.Rol.CLIENTE)
        self.assertTrue(usuario.is_active)
        self.assertIsNotNone(usuario.privacidad_aceptada_en)
        mock_delete_user.assert_not_called()

    @patch("usuarios.views.fb_auth.delete_user")
    @patch("usuarios.views._firebase_app")
    def test_sin_correo_en_token_responde_400_y_hace_rollback(
        self, mock_firebase_app, mock_delete_user
    ):
        """Si el token no trae correo, responde 400 y elimina la cuenta huérfana en Firebase."""
        identidad = IdentidadFirebase(
            firebase_uid="uid_sin_correo_1",
            correo="",
        )
        self.client.force_authenticate(user=identidad)

        payload = {
            "tipo_cuenta": "persona",
            "nombre_mostrar": "Sin Correo",
            "correo": "inventado@ejemplo.com",
            "datos_persona": {
                "nombres": "Luis",
                "apellidos": "Ríos",
                "fecha_nacimiento": "1992-07-20",
            },
            "acepta_privacidad": True,
        }

        url = reverse("auth-registro")
        response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("correo", response.data)
        self.assertFalse(
            Usuario.objects.filter(firebase_uid="uid_sin_correo_1").exists()
        )
        mock_delete_user.assert_called_once_with(
            "uid_sin_correo_1", app=mock_firebase_app.return_value
        )

    @patch("usuarios.views.fb_auth.delete_user")
    @patch("usuarios.views._firebase_app")
    def test_sin_aceptar_privacidad_responde_400_y_hace_rollback(
        self, mock_firebase_app, mock_delete_user
    ):
        """Si acepta_privacidad es False o falta, responde 400 y hace rollback en Firebase."""
        identidad = IdentidadFirebase(
            firebase_uid="uid_sin_priv_1",
            correo="privacidad@ejemplo.com",
        )
        self.client.force_authenticate(user=identidad)

        payload = {
            "tipo_cuenta": "persona",
            "nombre_mostrar": "Sin Privacidad",
            "datos_persona": {
                "nombres": "Sofía",
                "apellidos": "Mora",
                "fecha_nacimiento": "1994-11-05",
            },
            "acepta_privacidad": False,
        }

        url = reverse("auth-registro")
        response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("acepta_privacidad", response.data)
        self.assertFalse(
            Usuario.objects.filter(firebase_uid="uid_sin_priv_1").exists()
        )
        mock_delete_user.assert_called_once_with(
            "uid_sin_priv_1", app=mock_firebase_app.return_value
        )

    @patch("usuarios.views.fb_auth.delete_user")
    @patch("usuarios.views._firebase_app")
    def test_telefono_duplicado_responde_409_y_hace_rollback(
        self, mock_firebase_app, mock_delete_user
    ):
        """Si el teléfono ya está registrado, responde 409 y elimina la cuenta huérfana en Firebase."""
        crear_indices_nativos()

        Usuario.objects.create(
            firebase_uid="uid_existente_tel",
            correo="existente@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar="Existente",
            telefono="+56911112222",
            datos_persona=DatosPersona(
                nombres="Pedro",
                apellidos="Díaz",
                fecha_nacimiento=date(1990, 1, 1),
            ),
        )

        identidad = IdentidadFirebase(
            firebase_uid="uid_nuevo_tel_duplicado",
            correo="nuevo_tel@ejemplo.com",
        )
        self.client.force_authenticate(user=identidad)

        payload = {
            "tipo_cuenta": "persona",
            "nombre_mostrar": "Duplicado Tel",
            "telefono": "911112222",
            "datos_persona": {
                "nombres": "Pedro",
                "apellidos": "Duplicado",
                "fecha_nacimiento": "1991-02-02",
            },
            "acepta_privacidad": True,
        }

        url = reverse("auth-registro")
        response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(
            Usuario.objects.filter(firebase_uid="uid_nuevo_tel_duplicado").exists()
        )
        mock_delete_user.assert_called_once_with(
            "uid_nuevo_tel_duplicado", app=mock_firebase_app.return_value
        )


def _contiene_clave(obj, claves) -> bool:
    """True si alguna clave de `claves` aparece en cualquier nivel de un JSON (dicts/listas)."""
    if isinstance(obj, dict):
        return any(k in claves or _contiene_clave(v, claves) for k, v in obj.items())
    if isinstance(obj, (list, tuple)):
        return any(_contiene_clave(v, claves) for v in obj)
    return False


class CatalogoFiltrosTestCase(TransactionTestCase):
    """Pruebas para el catálogo de actividades, filtros por comuna y privacidad"""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()
        Taxonomia.objects.all().delete()

        self.client = APIClient()

        # 1. Crear taxonomías requeridas para publicar
        self.cat = Taxonomia.objects.create(tipo=Taxonomia.Tipo.CATEGORIA, nombre="Taller", activa=True)
        self.esf = Taxonomia.objects.create(tipo=Taxonomia.Tipo.NIVEL_ESFUERZO, nombre="Bajo", activa=True)

        # 2. Crear un usuario público verificado para crear la actividad
        from usuarios.models import VerificacionPublicador, DocumentosVerificacion
        self.publicador = Usuario.objects.create(
            firebase_uid="uid_pub_1",
            correo="pub@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            rol=Usuario.Rol.PUBLICADOR,
            nombre_mostrar="Publicador Test",
            datos_persona=DatosPersona(
                nombres="Juan", apellidos="Pérez", fecha_nacimiento=date(1990, 1, 1)
            ),
            verificacion_publicador=VerificacionPublicador(
                estado=VerificacionPublicador.Estado.APROBADA,
                rut="12345678-5",
                documentos=DocumentosVerificacion()
            )
        )

    def test_catalogo_filtro_comuna_y_privacidad_coordenadas(self):
        """
        Verifica que la comuna se guarde normalizada, el filtro responda a mayúsculas/minúsculas,
        y que el catálogo muestre comuna y dirección pero nunca coordenadas.
        """
        self.client.force_authenticate(user=self.publicador)

        comuna_entrada_sucia = "   pUeNtE aLTo   "
        print("\n--- INICIO PRUEBA DE COMUNAS ---")
        print(f"1. Ingresando actividad con comuna cruda: '{comuna_entrada_sucia}'")

        # 1. Crear actividad con comuna sucia
        inicio = timezone.now() + timedelta(days=2)
        fin = inicio + timedelta(hours=2)
        payload = {
            "titulo": "Taller de Prueba",
            "descripcion": "Probando filtros de catálogo",
            "modalidad": "presencial",
            "clasificacion": {
                "categoria": {"taxonomia_id": str(self.cat.pk)},
                "nivel_esfuerzo": {"taxonomia_id": str(self.esf.pk)}
            },
            "horario": {
                "inicio": inicio.isoformat(),
                "fin": fin.isoformat()
            },
            "cupos": {"total": 10},
            "ubicacion": {
                "comuna": comuna_entrada_sucia,
                "direccion_privada": "Calle Falsa 123",
                "geo_exacta": {"coordinates": [-70.57, -33.61]}
            }
        }

        url_catalogo = reverse("actividades-list-create")
        resp_crear = self.client.post(url_catalogo, payload, format="json")
        self.assertEqual(resp_crear.status_code, status.HTTP_201_CREATED)
        
        comuna_guardada = resp_crear.data["ubicacion"]["comuna"]
        print(f"-> ¡Éxito! Guardado en base de datos como: '{comuna_guardada}'")
        self.assertEqual(comuna_guardada, "puente alto")
        self.assertNotIn("geo_exacta", resp_crear.data["ubicacion"], "La respuesta de creación filtró coordenadas.")

        # 2. Filtrar catálogo con otra variación de la misma comuna (mayúsculas)
        comuna_busqueda_cruda = "PUENTE ALTO "
        print(f"\n2. Buscando en catálogo con query param: ?comuna='{comuna_busqueda_cruda}'")
        resp_filtro = self.client.get(url_catalogo, {"comuna": comuna_busqueda_cruda})
        
        self.assertEqual(resp_filtro.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_filtro.data), 1)
        print(f"-> ¡Match exacto en MongoDB! Actividades encontradas: {len(resp_filtro.data)}")

        actividad_devuelta = resp_filtro.data[0]
        self.assertEqual(actividad_devuelta["titulo"], "Taller de Prueba")

        # 3. Verificar privacidad: el catálogo muestra comuna y dirección, nunca coordenadas
        ubicacion_devuelta = actividad_devuelta["ubicacion"]
        self.assertEqual(ubicacion_devuelta["comuna"], "puente alto")
        self.assertEqual(ubicacion_devuelta["direccion_privada"], "Calle Falsa 123")
        self.assertNotIn("geo_exacta", ubicacion_devuelta, "Las coordenadas se filtraron al catálogo.")
        print(f"\n3. Privacidad verificada: el catálogo devolvió '{ubicacion_devuelta['comuna']}' y su dirección, sin coordenadas.")

        # 4. Probar descarte con una comuna diferente
        comuna_descarte = "SANTIAGO"
        print(f"\n4. Buscando comuna de descarte: ?comuna='{comuna_descarte}'")
        resp_vacio = self.client.get(url_catalogo, {"comuna": comuna_descarte})
        self.assertEqual(resp_vacio.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_vacio.data), 0, "No debe traer actividades de otras comunas.")
        print(f"-> Actividades devueltas: {len(resp_vacio.data)} (Descarte correcto)")
        print("--- FIN PRUEBA DE COMUNAS ---\n")

    def _crear_actividad_directa(self, titulo, modalidad, ubicacion):
        ahora = timezone.now()
        return Actividad.objects.create(
            titulo=titulo,
            descripcion="Prueba de privacidad de ubicación",
            modalidad=modalidad,
            estado=Actividad.Estado.PUBLICADA,
            horario=Horario(inicio=ahora + timedelta(days=1), fin=ahora + timedelta(days=1, hours=2)),
            ubicacion=ubicacion,
            cupos=Cupos(total=10, disponible=10),
            costo=Costo(monto=0),
            clasificacion=Clasificacion(
                categoria=TaxonomiaRef(taxonomia_id="000000000000000000000001", nombre="Cat"),
                nivel_esfuerzo=TaxonomiaRef(taxonomia_id="000000000000000000000002", nombre="Esf"),
            ),
            creador=Creador(
                usuario_id=self.publicador.pk, nombre_mostrar="Publicador Test", tipo_cuenta="persona"
            ),
        )

    def test_ninguna_respuesta_expone_coordenadas_y_la_ficha_muestra_direccion(self):
        """Ficha, catálogo y cercanas devuelven comuna y dirección, jamás coordenadas."""
        crear_indices_nativos()
        presencial = self._crear_actividad_directa(
            "Taller de carpintería QA",
            Actividad.Modalidad.PRESENCIAL,
            Ubicacion(
                comuna="Santiago",
                direccion_privada="Av. Prueba 123",
                geo_exacta=PuntoGeoJSON(coordinates=[-70.6506, -33.4372]),
            ),
        )
        online = self._crear_actividad_directa("Taller online QA", Actividad.Modalidad.ONLINE, None)

        otro = Usuario.objects.create(
            firebase_uid="uid_otro_priv",
            correo="otro@ejemplo.com",
            tipo_cuenta="persona",
            nombre_mostrar="Otra Persona",
            datos_persona=DatosPersona(nombres="Ana", apellidos="Soto", fecha_nacimiento=date(1992, 5, 5)),
        )

        url_lista = reverse("actividades-list-create")
        url_ficha = reverse("actividades-detalle", args=[str(presencial.pk)])
        url_ficha_online = reverse("actividades-detalle", args=[str(online.pk)])
        url_cercanas = reverse("actividades-cercanas")
        payload_cercanas = {"latitud": -33.4489, "longitud": -70.6693, "radio_km": 10}

        # El creador y un usuario cualquiera deben ver exactamente lo mismo
        for usuario in (self.publicador, otro):
            self.client.force_authenticate(user=usuario)
            resp_lista = self.client.get(url_lista)
            resp_ficha = self.client.get(url_ficha)
            resp_online = self.client.get(url_ficha_online)
            resp_cercanas = self.client.post(url_cercanas, payload_cercanas, format="json")

            for resp in (resp_lista, resp_ficha, resp_online, resp_cercanas):
                self.assertEqual(resp.status_code, status.HTTP_200_OK)
                self.assertFalse(
                    _contiene_clave(resp.json(), {"geo_exacta", "coordinates"}),
                    "Una respuesta de la API contiene coordenadas exactas.",
                )

            # La ficha muestra exactamente comuna y dirección (ni más ni menos)
            self.assertEqual(
                resp_ficha.json()["ubicacion"],
                {"comuna": "Santiago", "direccion_privada": "Av. Prueba 123"},
            )
            self.assertIsNone(resp_online.json()["ubicacion"])

            en_lista = next(a for a in resp_lista.json() if a["titulo"] == "Taller de carpintería QA")
            self.assertEqual(en_lista["ubicacion"], resp_ficha.json()["ubicacion"])
            en_cercanas = next(a for a in resp_cercanas.json() if a["titulo"] == "Taller de carpintería QA")
            self.assertEqual(en_cercanas["ubicacion"], resp_ficha.json()["ubicacion"])


class RecuperarPasswordTestCase(TransactionTestCase):
    """Pruebas de recuperación de contraseña por backend."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.url = reverse("auth-recuperar-clave")

    def test_1_correo_invalido_responde_400(self):
        """Formato de correo inválido devuelve 400 sin llamar a Firebase."""
        with patch("usuarios.services.requests.post") as mock_post:
            resp = self.client.post(self.url, {"correo": "no-es-un-correo"}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("correo", resp.data)
        mock_post.assert_not_called()

    @override_settings(FIREBASE_WEB_API_KEY="api-key-prueba")
    def test_2_respuesta_generica_en_correo_existente_e_inexistente(self):
        """Responde 200 con el mismo mensaje neutral exista o no la cuenta."""
        mensaje_esperado = (
            "Si el correo está registrado, en breve recibirás instrucciones para "
            "restablecer tu contraseña."
        )
        respuesta_ok = MagicMock(status_code=200)

        with patch("usuarios.services.requests.post", return_value=respuesta_ok) as mock_post:
            resp_existe = self.client.post(
                self.url, {"correo": "  Usuario@Ejemplo.com  "}, format="json"
            )
            resp_no_existe = self.client.post(
                self.url, {"correo": "nadie@ejemplo.com"}, format="json"
            )

        self.assertEqual(resp_existe.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_existe.data["detail"], mensaje_esperado)
        self.assertEqual(resp_no_existe.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_no_existe.data["detail"], mensaje_esperado)
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(
            mock_post.call_args_list[0].kwargs["json"]["email"], "usuario@ejemplo.com"
        )

    @override_settings(FIREBASE_WEB_API_KEY="api-key-prueba")
    def test_3_error_firebase_responde_200_y_log_no_expone_correo_ni_body(self):
        """Si Firebase falla (ej. 400/500), mantiene 200 neutral y no loguea el correo ni resp.text."""
        correo_sensible = "privado.usuario@ejemplo.com"
        respuesta_error = MagicMock(
            status_code=400,
            text=f"Error detallado para {correo_sensible}",
        )
        respuesta_error.json.return_value = {"error": {"message": "INVALID_EMAIL"}}

        with (
            patch("usuarios.services.requests.post", return_value=respuesta_error),
            self.assertLogs("usuarios.services", level="WARNING") as logs,
        ):
            resp = self.client.post(self.url, {"correo": correo_sensible}, format="json")

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        texto_logs = "\n".join(logs.output)
        self.assertNotIn(correo_sensible, texto_logs)
        self.assertNotIn("Error detallado para", texto_logs)
        self.assertIn("400", texto_logs)
        self.assertIn("INVALID_EMAIL", texto_logs)

    @override_settings(
        REST_FRAMEWORK={
            "DEFAULT_AUTHENTICATION_CLASSES": [
                "usuarios.authentication.FirebaseAuthentication",
            ],
            "DEFAULT_PERMISSION_CLASSES": [
                "rest_framework.permissions.IsAuthenticated",
            ],
            "UNAUTHENTICATED_USER": None,
            "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
            "DEFAULT_RENDERER_CLASSES": [
                "rest_framework.renderers.JSONRenderer",
            ],
            "DEFAULT_THROTTLE_CLASSES": [
                "rest_framework.throttling.AnonRateThrottle",
            ],
            "DEFAULT_THROTTLE_RATES": {
                "anon": "10/min",
                "login": "10/min",
            },
        }
    )
    def test_4_limite_mas_de_10_solicitudes_por_minuto_devuelve_429(self):
        """Al superar las 10 solicitudes por minuto, responde 429 con 'Demasiados intentos.'."""
        from usuarios.views import LoginRateThrottle

        timer_anterior = getattr(LoginRateThrottle, "timer", None)
        LoginRateThrottle.timer = time.time
        cache.clear()

        try:
            with patch("usuarios.services.enviar_correo_recuperacion"):
                for _ in range(10):
                    r = self.client.post(self.url, {"correo": "test@ejemplo.com"}, format="json")
                    self.assertEqual(r.status_code, status.HTTP_200_OK)

                r_bloqueada = self.client.post(
                    self.url, {"correo": "test@ejemplo.com"}, format="json"
                )

            self.assertEqual(r_bloqueada.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
            self.assertEqual(r_bloqueada.data["detail"], "Demasiados intentos.")
        finally:
            LoginRateThrottle.timer = timer_anterior
            cache.clear()


class MisInscripcionesTestCase(TransactionTestCase):
    """Pruebas para GET /api/inscripciones/mias/."""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Inscripcion.objects.all().delete()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()

        self.client = APIClient()
        self.url = reverse("inscripciones-mias")
        fecha_nac = date(1992, 4, 10)

        self.usuario_a = Usuario.objects.create(
            firebase_uid="uid_user_a",
            correo="user_a@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar="Usuario A",
            datos_persona=DatosPersona(
                nombres="Ana", apellidos="Araya", fecha_nacimiento=fecha_nac
            ),
        )
        self.usuario_b = Usuario.objects.create(
            firebase_uid="uid_user_b",
            correo="user_b@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar="Usuario B",
            datos_persona=DatosPersona(
                nombres="Beto", apellidos="Bravo", fecha_nacimiento=fecha_nac
            ),
        )
        self.organizador = Usuario.objects.create(
            firebase_uid="uid_org_hu023",
            correo="org_hu023@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar="Org HU023",
            datos_persona=DatosPersona(
                nombres="Carla", apellidos="Cádiz", fecha_nacimiento=fecha_nac
            ),
        )

        ahora = timezone.now()
        self.act_futura_cercana = self._crear_actividad(
            "Taller Futuro Cercano", ahora + timedelta(days=2)
        )
        self.act_futura_lejana = self._crear_actividad(
            "Taller Futuro Lejano", ahora + timedelta(days=5)
        )
        # TRUCO AQUÍ: La creamos a futuro para que inscribir() lo permita
        self.act_pasada = self._crear_actividad(
            "Taller Pasado", ahora + timedelta(days=10)
        )
        self.act_user_b = self._crear_actividad(
            "Actividad Solo Usuario B", ahora + timedelta(days=1)
        )

    def _crear_actividad(self, titulo: str, inicio):
        return Actividad.objects.create(
            titulo=titulo,
            descripcion="Descripción de prueba",
            modalidad=Actividad.Modalidad.ONLINE,
            estado=Actividad.Estado.PUBLICADA,
            clasificacion=Clasificacion(
                categoria=TaxonomiaRef(
                    taxonomia_id="000000000000000000000001", nombre="Taller"
                ),
                nivel_esfuerzo=TaxonomiaRef(
                    taxonomia_id="000000000000000000000002", nombre="Bajo"
                ),
            ),
            horario=Horario(inicio=inicio, fin=inicio + timedelta(hours=2)),
            cupos=Cupos(total=10, disponible=10),
            creador=Creador(
                usuario_id=self.organizador.pk,
                nombre_mostrar="Org HU023",
                tipo_cuenta="persona",
            ),
        )

    @patch("usuarios.services.crear_notificacion_usuario")
    @patch("usuarios.services.agregar_miembro_chat")
    @patch("usuarios.services.quitar_miembro_chat")
    def test_usuario_a_no_ve_inscripciones_de_usuario_b_y_respeta_orden(
        self, mock_quitar, mock_agregar, mock_notif
    ):
        """Asegura aislamiento A/B, orden (confirmadas futuras asc, luego resto) y sin datos sensibles."""
        ahora = timezone.now()

        insc_lejana = inscribir(self.usuario_a, self.act_futura_lejana.pk)
        insc_cercana = inscribir(self.usuario_a, self.act_futura_cercana.pk)
        
        # Inscribimos al usuario y luego "envejecemos" la inscripción mandándola al pasado
        insc_pasada = inscribir(self.usuario_a, self.act_pasada.pk)
        insc_pasada.estado = Inscripcion.Estado.CANCELADA
        insc_pasada.actividad_resumen.fecha_inicio = ahora - timedelta(days=3)
        insc_pasada.save()

        # Usuario B se inscribe en su actividad
        insc_b = inscribir(self.usuario_b, self.act_user_b.pk)

        self.client.force_authenticate(user=self.usuario_a)
        resp = self.client.get(self.url, {"usuario": str(self.usuario_b.pk)})

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        ids_devueltos = [item["id"] for item in resp.data]
        self.assertNotIn(str(insc_b.pk), ids_devueltos)
        self.assertEqual(
            ids_devueltos,
            [str(insc_cercana.pk), str(insc_lejana.pk), str(insc_pasada.pk)],
        )

        for item in resp.data:
            self.assertNotIn("participante_resumen", item)
            self.assertIn("actividad_resumen", item)
            self.assertIn("portada", item["actividad_resumen"])

        # Filtro opcional ?estado=cancelada
        resp_canceladas = self.client.get(self.url, {"estado": "cancelada"})
        self.assertEqual(resp_canceladas.status_code, status.HTTP_200_OK)
        self.assertEqual([i["id"] for i in resp_canceladas.data], [str(insc_pasada.pk)])


class ActividadesCercanasTestCase(TransactionTestCase):
    """Pruebas para búsqueda espacial con $geoNear en MongoDB."""

    def setUp(self):
        ahora = timezone.now()
        _obtener_db_nativa.cache_clear()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()

        # Crítico: El índice 2dsphere debe existir en la BD de pruebas para que $geoNear no falle
        crear_indices_nativos()

        self.client = APIClient()
        self.url = reverse("actividades-cercanas")

        self.usuario = Usuario.objects.create(
            firebase_uid="uid_test_geo",
            correo="geo@ejemplo.com",
            tipo_cuenta="persona",
            nombre_mostrar="Usuario Geo",
            datos_persona=DatosPersona(
                nombres="A", apellidos="B", fecha_nacimiento=date(1990, 1, 1)
            )
        )
        self.client.force_authenticate(user=self.usuario)

        # Actividad en Providencia (Aprox 5-6 km del centro de Santiago)
        self.act_cercana = self._crear_actividad("Taller Providencia", -70.6120, -33.4320, ahora)
        
        # Actividad en Curacaví (Aprox 45 km) para que no supere el max_value=100 del serializador
        self.act_lejana = self._crear_actividad("Taller Lejano", -71.1396, -33.4022, ahora)

    def _crear_actividad(self, titulo, lng, lat, ahora):
        return Actividad.objects.create(
            titulo=titulo,
            descripcion="Prueba de geolocalización",
            modalidad=Actividad.Modalidad.PRESENCIAL,
            estado=Actividad.Estado.PUBLICADA,
            horario=Horario(inicio=ahora + timedelta(days=1), fin=ahora + timedelta(days=1, hours=2)),
            ubicacion=Ubicacion(
                comuna="Comuna Test",
                direccion_privada="Calle Falsa 123",
                geo_exacta=PuntoGeoJSON(coordinates=[lng, lat])
            ),
            cupos=Cupos(total=10, disponible=10),
            costo=Costo(monto=0),
            clasificacion=Clasificacion(
                categoria=TaxonomiaRef(taxonomia_id="000000000000000000000001", nombre="Cat"),
                nivel_esfuerzo=TaxonomiaRef(taxonomia_id="000000000000000000000002", nombre="Esf")
            ),
            creador=Creador(
                usuario_id=self.usuario.pk, nombre_mostrar="Creador", tipo_cuenta="persona"
            )
        )

    def test_geonear_filtra_radio_y_oculta_coordenadas(self):
        """Verifica que $geoNear filtre por radio, calcule distancia y omita geo_exacta (comuna y dirección sí se devuelven)."""
        
        # Búsqueda desde el centro de Santiago con radio de 15 km
        payload = {
            "latitud": -33.4489,
            "longitud": -70.6693,
            "radio_km": 15
        }
        
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        
        # 1. Validar que solo trae la de Providencia, descartando la lejana
        self.assertEqual(len(resp.data), 1)
        actividad_devuelta = resp.data[0]
        self.assertEqual(actividad_devuelta["titulo"], "Taller Providencia")
        
        # 2. Validar cálculo de distancia en KM enteros
        self.assertIn("distancia_aprox_km", actividad_devuelta)
        self.assertTrue(isinstance(actividad_devuelta["distancia_aprox_km"], int))
        self.assertTrue(3 <= actividad_devuelta["distancia_aprox_km"] <= 8)
        
        # 3. Validar privacidad (Cache-Control y ocultamiento de geo_exacta)
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        self.assertNotIn("geo_exacta", actividad_devuelta["ubicacion"])
        self.assertEqual(actividad_devuelta["ubicacion"]["direccion_privada"], "Calle Falsa 123")
        self.assertFalse(_contiene_clave(resp.json(), {"geo_exacta", "coordinates"}))

    def test_geonear_ordena_por_proximidad(self):
        """Si el radio es lo suficientemente grande, la más cercana aparece primero."""
        payload = {
            "latitud": -33.4489,
            "longitud": -70.6693,
            "radio_km": 100
        }
        resp = self.client.post(self.url, payload, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 2)
        
        # Providencia debe estar en índice 0, Curacaví en índice 1
        self.assertEqual(resp.data[0]["titulo"], "Taller Providencia")
        self.assertEqual(resp.data[1]["titulo"], "Taller Lejano")
        self.assertTrue(resp.data[0]["distancia_aprox_km"] < resp.data[1]["distancia_aprox_km"])


# SUBIDA DE ARCHIVOS (Cloudinary)
def _imagen_bytes(formato="JPEG") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, formato)
    return buf.getvalue()


def _archivo_subido(nombre, contenido, tipo):
    return SimpleUploadedFile(nombre, contenido, content_type=tipo)


class ValidacionContenidoRealTestCase(SimpleTestCase):
    """El contenido real manda, no la extensión ni el Content-Type."""

    @patch("usuarios.services.cloudinary.uploader.upload")
    def test_texto_con_extension_jpg_se_rechaza_sin_llamar_a_cloudinary(self, mock_upload):
        with self.assertRaises(ArchivoInvalido):
            subir_imagen(_archivo_subido("foto.jpg", b"esto es texto", "image/jpeg"))
        mock_upload.assert_not_called()

    @patch("usuarios.services.cloudinary.uploader.upload")
    def test_extension_no_coincide_con_contenido(self, mock_upload):
        with self.assertRaises(ArchivoInvalido):
            subir_imagen(_archivo_subido("foto.jpg", _imagen_bytes("PNG"), "image/jpeg"))
        mock_upload.assert_not_called()

    @patch("usuarios.services.cloudinary.uploader.upload")
    def test_imagen_truncada_se_rechaza(self, mock_upload):
        with self.assertRaises(ArchivoInvalido):
            subir_imagen(_archivo_subido("foto.jpg", _imagen_bytes()[:60], "image/jpeg"))
        mock_upload.assert_not_called()

    @patch("usuarios.services.cloudinary.uploader.upload", return_value={"public_id": "perfiles/x"})
    def test_imagen_valida_pasa(self, mock_upload):
        self.assertEqual(subir_imagen(_archivo_subido("foto.jpg", _imagen_bytes(), "image/jpeg")).public_id, "perfiles/x")

    @patch("usuarios.services.cloudinary.uploader.upload")
    def test_texto_como_pdf_se_rechaza(self, mock_upload):
        with self.assertRaises(ArchivoInvalido):
            subir_documento(_archivo_subido("doc.pdf", b"no soy pdf", "application/pdf"))
        mock_upload.assert_not_called()


class ErroresCloudinaryTestCase(SimpleTestCase):
    @patch("usuarios.services.cloudinary.uploader.upload", side_effect=cloudinary.exceptions.BadRequest("Invalid image file"))
    def test_bad_request_de_cloudinary_es_archivo_invalido(self, _):
        with self.assertRaises(ArchivoInvalido):
            subir_imagen(_archivo_subido("foto.jpg", _imagen_bytes(), "image/jpeg"))

    @patch("usuarios.services.cloudinary.uploader.upload", side_effect=cloudinary.exceptions.AuthorizationRequired("key"))
    def test_error_de_credenciales_es_error_de_almacenamiento(self, _):
        with self.assertRaises(ErrorAlmacenamiento):
            subir_imagen(_archivo_subido("foto.jpg", _imagen_bytes(), "image/jpeg"))

    @patch("usuarios.services.cloudinary.uploader.upload", side_effect=ConnectionError("sin red"))
    def test_error_de_red_es_error_de_almacenamiento(self, _):
        with self.assertRaises(ErrorAlmacenamiento):
            subir_imagen(_archivo_subido("foto.jpg", _imagen_bytes(), "image/jpeg"))



class SubidaDocumentosTodoONadaTestCase(SimpleTestCase):
    """Un lote de documentos se sube completo o no se deja nada en Cloudinary."""

    def _lote(self, **extra):
        lote = {
            "cedula_anverso": _archivo_subido("a.jpg", _imagen_bytes(), "image/jpeg"),
            "cedula_reverso": _archivo_subido("b.jpg", _imagen_bytes(), "image/jpeg"),
        }
        lote.update(extra)
        return lote

    @patch("usuarios.services.cloudinary.uploader.destroy")
    @patch("usuarios.services.cloudinary.uploader.upload")
    def test_un_documento_invalido_no_sube_ninguno_y_reporta_por_campo(self, mock_upload, mock_destroy):
        lote = self._lote(cedula_reverso=_archivo_subido("b.jpg", b"texto", "image/jpeg"))
        with self.assertRaises(ArchivosInvalidos) as ctx:
            subir_documentos(lote)
        self.assertEqual(list(ctx.exception.errores), ["cedula_reverso"])
        mock_upload.assert_not_called()
        mock_destroy.assert_not_called()

    @patch("usuarios.services.cloudinary.uploader.destroy")
    @patch("usuarios.services.cloudinary.uploader.upload")
    def test_se_reportan_todos_los_campos_invalidos_juntos(self, mock_upload, _):
        lote = {
            "erut": _archivo_subido("a.jpg", b"x", "image/jpeg"),
            "cedula_anverso": _archivo_subido("b.pdf", b"y", "application/pdf"),
        }
        with self.assertRaises(ArchivosInvalidos) as ctx:
            subir_documentos(lote)
        self.assertEqual(set(ctx.exception.errores), {"erut", "cedula_anverso"})
        mock_upload.assert_not_called()

    @patch("usuarios.services.cloudinary.uploader.destroy")
    @patch(
        "usuarios.services.cloudinary.uploader.upload",
        side_effect=[{"public_id": "verificaciones/1", "format": "jpg"}, ConnectionError("sin red")],
    )
    def test_si_falla_el_segundo_se_borra_el_primero(self, _, mock_destroy):
        with self.assertRaises(ErrorAlmacenamiento):
            subir_documentos(self._lote())
        mock_destroy.assert_called_once()
        self.assertEqual(mock_destroy.call_args.args[0], "verificaciones/1")
        self.assertEqual(mock_destroy.call_args.kwargs["type"], "authenticated")

    @patch("usuarios.services.cloudinary.uploader.destroy")
    @patch(
        "usuarios.services.cloudinary.uploader.upload",
        side_effect=[
            {"public_id": "verificaciones/1", "format": "jpg"},
            cloudinary.exceptions.BadRequest("Invalid image file"),
        ],
    )
    def test_si_cloudinary_rechaza_el_segundo_se_borra_el_primero_y_es_400(self, _, mock_destroy):
        with self.assertRaises(ArchivosInvalidos) as ctx:
            subir_documentos(self._lote())
        self.assertEqual(list(ctx.exception.errores), ["cedula_reverso"])
        mock_destroy.assert_called_once()

    @patch("usuarios.services.cloudinary.uploader.upload", return_value={"public_id": "v/1", "format": "jpg"})
    def test_lote_valido_devuelve_todos(self, _):
        subidos = subir_documentos(self._lote())
        self.assertEqual(set(subidos), {"cedula_anverso", "cedula_reverso"})

    @patch("usuarios.services.cloudinary.uploader.destroy", side_effect=RuntimeError("caído"))
    def test_eliminar_documento_nunca_lanza(self, _):
        eliminar_documento(DocumentoPrivado(public_id="v/1", resource_type="image", formato="jpg"))


class ReportesTestCase(TransactionTestCase):
    """POST /api/reportes/: los tres tipos de contenido, duplicado (409) y snapshot del mensaje."""

    URL = "/api/reportes/"

    def _usuario(self, n):
        return Usuario.objects.create(
            firebase_uid=f"uid_rep_{n}_{uuid.uuid4().hex[:6]}",
            correo=f"rep{n}@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar=f"Usuario {n}",
            datos_persona=DatosPersona(
                nombres="Ana", apellidos="Perez", fecha_nacimiento=date(1990, 1, 1)
            ),
        )

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Reporte.objects.all().delete()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()
        Taxonomia.objects.all().delete()

        self.reportante = self._usuario(1)
        self.otro = self._usuario(2)
        self.motivo = Taxonomia.objects.create(
            tipo=Taxonomia.Tipo.MOTIVO_REPORTE, nombre="Spam"
        )
        self.actividad = Actividad.objects.create(
            titulo="Taller",
            descripcion="Desc",
            modalidad=Actividad.Modalidad.ONLINE,
            estado=Actividad.Estado.PUBLICADA,
            clasificacion=Clasificacion(
                categoria=TaxonomiaRef(taxonomia_id="000000000000000000000001", nombre="Edu"),
                nivel_esfuerzo=TaxonomiaRef(taxonomia_id="000000000000000000000002", nombre="Bajo"),
            ),
            horario=Horario(
                inicio=timezone.now() + timedelta(days=1),
                fin=timezone.now() + timedelta(days=1, hours=2),
            ),
            cupos=Cupos(total=5, disponible=5),
            creador=Creador(
                usuario_id=self.otro.pk, nombre_mostrar="Usuario 2", tipo_cuenta="persona"
            ),
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.reportante)

    def _cuerpo(self, **extra):
        base = {
            "tipo": "actividad",
            "elemento_id": str(self.actividad.pk),
            "motivos": [str(self.motivo.pk)],
        }
        base.update(extra)
        return base

    def _cuerpo_mensaje(self):
        return self._cuerpo(
            tipo="mensaje_chat",
            elemento_id="msgABC123",
            actividad_id=str(self.actividad.pk),
        )

    def test_reportar_actividad(self):
        r = self.client.post(self.URL, self._cuerpo(), format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["estado"], "pendiente")
        self.assertEqual(Reporte.objects.get(pk=r.data["id"]).reportante.usuario_id, self.reportante.pk)

    def test_reportar_usuario(self):
        r = self.client.post(
            self.URL, self._cuerpo(tipo="usuario", elemento_id=str(self.otro.pk)), format="json"
        )
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["estado"], "pendiente")

    def test_reportar_mensaje_chat_copia_el_texto(self):
        mensaje = {"autor_uid": "uid_ajeno", "texto": "mensaje ofensivo"}
        with patch("usuarios.services.obtener_mensaje_chat", return_value=mensaje):
            r = self.client.post(self.URL, self._cuerpo_mensaje(), format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        rep = Reporte.objects.get(pk=r.data["id"])
        self.assertEqual(rep.objetivo.snapshot_contenido, "mensaje ofensivo")
        self.assertEqual(rep.objetivo.actividad_id, self.actividad.pk)

    def test_duplicado_da_409(self):
        self.assertEqual(
            self.client.post(self.URL, self._cuerpo(), format="json").status_code,
            status.HTTP_201_CREATED,
        )
        r = self.client.post(self.URL, self._cuerpo(), format="json")
        self.assertEqual(r.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(r.data["detail"], "Ya reportaste este contenido")
        self.assertEqual(Reporte.objects.count(), 1)


class AdminModeracionTestCase(TransactionTestCase):
    """Pruebas completas para HU-030: revisión de reportes y bloqueo preventivo."""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Reporte.objects.all().delete()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()
        Taxonomia.objects.all().delete()

        self.client = APIClient()
        fecha_nac = date(1990, 1, 1)

        self.admin = Usuario.objects.create(
            firebase_uid="uid_admin_hu030",
            correo="admin@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            rol=Usuario.Rol.ADMIN,
            nombre_mostrar="Admin Principal",
            datos_persona=DatosPersona(nombres="Admin", apellidos="Uno", fecha_nacimiento=fecha_nac),
        )
        self.normal = Usuario.objects.create(
            firebase_uid="uid_normal_hu030",
            correo="normal@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            rol=Usuario.Rol.CLIENTE,
            nombre_mostrar="Usuario Normal",
            datos_persona=DatosPersona(nombres="Juan", apellidos="Normal", fecha_nacimiento=fecha_nac),
        )
        self.infractor = Usuario.objects.create(
            firebase_uid="uid_infractor_hu030",
            correo="infractor@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            rol=Usuario.Rol.CLIENTE,
            nombre_mostrar="Usuario Infractor",
            datos_persona=DatosPersona(nombres="Pedro", apellidos="Infractor", fecha_nacimiento=fecha_nac),
        )
        self.motivo = Taxonomia.objects.create(tipo=Taxonomia.Tipo.MOTIVO_REPORTE, nombre="Contenido ofensivo")
        self.actividad = Actividad.objects.create(
            titulo="Taller Reportado",
            descripcion="Desc",
            modalidad=Actividad.Modalidad.ONLINE,
            estado=Actividad.Estado.PUBLICADA,
            clasificacion=Clasificacion(
                categoria=TaxonomiaRef(taxonomia_id="000000000000000000000001", nombre="Edu"),
                nivel_esfuerzo=TaxonomiaRef(taxonomia_id="000000000000000000000002", nombre="Bajo"),
            ),
            horario=Horario(
                inicio=timezone.now() + timedelta(days=2),
                fin=timezone.now() + timedelta(days=2, hours=2),
            ),
            cupos=Cupos(total=10, disponible=10),
            creador=Creador(usuario_id=self.infractor.pk, nombre_mostrar="Usuario Infractor", tipo_cuenta="persona"),
        )

    def _crear_reporte(self, tipo, elemento_id, actividad_id=None, snapshot=""):
        from usuarios.models import ObjetivoReporte, Reportante
        return Reporte.objects.create(
            reportante=Reportante(usuario_id=self.normal.pk, nombre_mostrar=self.normal.nombre_mostrar),
            objetivo=ObjetivoReporte(
                tipo=tipo,
                elemento_id=str(elemento_id),
                actividad_id=actividad_id,
                snapshot_contenido=snapshot,
            ),
            motivo=[TaxonomiaRef(taxonomia_id=self.motivo.pk, nombre=self.motivo.nombre)],
            detalle_usuario="Detalle de denuncia",
        )

    def test_usuario_normal_recibe_403_en_todos_los_endpoints_admin(self):
        rep = self._crear_reporte("actividad", self.actividad.pk)
        self.client.force_authenticate(user=self.normal)

        self.assertEqual(self.client.get(reverse("admin-reportes-list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin-reportes-detalle", args=[str(rep.pk)])).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse("admin-reportes-resolver", args=[str(rep.pk)]),
                {"accion": "sin_accion", "estado": "descartado"},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("admin-actividades-bloquear", args=[str(self.actividad.pk)]),
                {"motivo": "Bloqueo de prueba"},
                format="json",
            ).status_code,
            403,
        )

    def test_listar_filtrar_y_ver_detalle_reporte(self):
        rep = self._crear_reporte("actividad", self.actividad.pk)
        self.client.force_authenticate(user=self.admin)

        r_list = self.client.get(reverse("admin-reportes-list"), {"estado": "pendiente"})
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(r_list.data["count"], 1)
        self.assertEqual(r_list.data["results"][0]["id"], str(rep.pk))

        r_det = self.client.get(reverse("admin-reportes-detalle", args=[str(rep.pk)]))
        self.assertEqual(r_det.status_code, 200)
        self.assertEqual(r_det.data["reportante"]["nombre_mostrar"], self.normal.nombre_mostrar)
        self.assertEqual(r_det.data["objetivo"]["tipo"], "actividad")

    @patch("usuarios.services.crear_notificacion_usuario")
    @patch("usuarios.services.sincronizar_sala_chat_actividad")
    def test_resolver_reporte_bloquear_actividad_la_saca_del_catalogo(self, mock_sync, mock_notif):
        rep = self._crear_reporte("actividad", self.actividad.pk)
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post(
            reverse("admin-reportes-resolver", args=[str(rep.pk)]),
            {"accion": "actividad_bloqueada", "estado": "resuelto", "observacion": "Incumple normas"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["estado"], "resuelto")
        self.assertEqual(resp.data["resolucion_admin"]["accion_tomada"], "actividad_bloqueada")

        self.actividad.refresh_from_db()
        self.assertEqual(self.actividad.estado, Actividad.Estado.BLOQUEADA)
        self.assertEqual(self.actividad.moderacion.bloqueado_por_admin_id, self.admin.pk)
        mock_sync.assert_called_once()

        # Desaparece del catálogo público
        r_cat = self.client.get(reverse("actividades-list-create"))
        self.assertEqual(len(r_cat.data), 0)

        # Doble resolución -> 409
        resp_dup = self.client.post(
            reverse("admin-reportes-resolver", args=[str(rep.pk)]),
            {"accion": "sin_accion", "estado": "descartado"},
            format="json",
        )
        self.assertEqual(resp_dup.status_code, 409)

    @patch("usuarios.services.fb_auth.update_user")
    @patch("usuarios.services.fb_auth.revoke_refresh_tokens")
    @patch("usuarios.services._firebase_app")
    def test_resolver_reporte_suspender_cuenta(self, mock_app, mock_revoke, mock_update):
        rep = self._crear_reporte("usuario", self.infractor.pk)
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post(
            reverse("admin-reportes-resolver", args=[str(rep.pk)]),
            {"accion": "cuenta_suspendida", "estado": "resuelto", "observacion": "Acoso reiterado"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.infractor.refresh_from_db()
        self.assertFalse(self.infractor.is_active)
        mock_update.assert_called_once_with(
            self.infractor.firebase_uid, disabled=True, app=mock_app.return_value
        )
        mock_revoke.assert_called_once_with(
            self.infractor.firebase_uid, app=mock_app.return_value
        )

    @patch("usuarios.services.moderar_chat", return_value=True)
    def test_resolver_reporte_ocultar_mensaje_chat(self, mock_moderar):
        rep = self._crear_reporte("mensaje_chat", "msg999", actividad_id=self.actividad.pk, snapshot="insulto")
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post(
            reverse("admin-reportes-resolver", args=[str(rep.pk)]),
            {"accion": "contenido_ocultado", "estado": "resuelto", "observacion": "Lenguaje ofensivo"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        mock_moderar.assert_called_once_with(self.actividad.pk, "msg999", self.admin.pk)

    @patch("usuarios.services.crear_notificacion_usuario")
    @patch("usuarios.services.sincronizar_sala_chat_actividad")
    def test_bloquear_actividad_directo_sin_reporte(self, mock_sync, mock_notif):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(
            reverse("admin-actividades-bloquear", args=[str(self.actividad.pk)]),
            {"motivo": "Bloqueo preventivo por seguridad"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.actividad.refresh_from_db()
        self.assertEqual(self.actividad.estado, Actividad.Estado.BLOQUEADA)
        self.assertEqual(self.actividad.moderacion.motivo, "Bloqueo preventivo por seguridad")


class AutorizacionSeguridadTestCase(TransactionTestCase):
    """Pruebas HU-035: 401 sin token, 403 por rol, campos prohibidos e inyección NoSQL."""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Reporte.objects.all().delete()
        Inscripcion.objects.all().delete()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()

        self.client = APIClient()
        self.persona = Usuario.objects.create(
            firebase_uid="uid_seg_persona",
            correo="seg_persona@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            rol=Usuario.Rol.CLIENTE,
            nombre_mostrar="Persona Normal",
            datos_persona=DatosPersona(nombres="Ana", apellidos="Segura", fecha_nacimiento=date(1992, 1, 1)),
        )
        self.empresa_no_aprobada = Usuario.objects.create(
            firebase_uid="uid_seg_empresa",
            correo="seg_empresa@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.EMPRESA,
            rol=Usuario.Rol.CLIENTE,
            nombre_mostrar="Empresa No Verificada",
            datos_entidad=DatosEntidad(rut="76111222-3", razon_social="Empresa SpA", fecha_creacion=date(2020, 1, 1)),
        )
        self.fake_id = "000000000000000000000001"

    def test_endpoints_protegidos_sin_token_responden_401(self):
        rutas = [
            ("post", reverse("auth-cerrar")),
            ("get", reverse("perfil-detalle")),
            ("patch", reverse("perfil-detalle")),
            ("post", reverse("perfil-foto")),
            ("get", reverse("perfil-habilidades")),
            ("get", reverse("actividades-list-create")),
            ("post", reverse("actividades-list-create")),
            ("post", reverse("actividades-cercanas")),
            ("get", reverse("actividades-detalle", args=[self.fake_id])),
            ("patch", reverse("actividades-detalle", args=[self.fake_id])),
            ("post", reverse("actividades-portada", args=[self.fake_id])),
            ("post", reverse("actividades-inscribir", args=[self.fake_id])),
            ("delete", reverse("actividades-inscribir", args=[self.fake_id])),
            ("get", reverse("inscripciones-mias")),
            ("post", reverse("actividades-chat-ocultar", args=[self.fake_id, "m1"])),
            ("post", reverse("reportes-crear")),
            ("post", reverse("perfil-documentos-empresa")),
            ("post", reverse("perfil-verificacion-persona")),
            ("get", reverse("admin-reportes-list")),
            ("get", reverse("admin-reportes-detalle", args=[self.fake_id])),
            ("post", reverse("admin-reportes-resolver", args=[self.fake_id])),
            ("post", reverse("admin-actividades-bloquear", args=[self.fake_id])),
        ]
        for metodo, url in rutas:
            resp = getattr(self.client, metodo)(url, {}, format="json")
            self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED, f"Falló 401 en {metodo.upper()} {url}")

    @patch("usuarios.authentication.verificar_token")
    def test_403_por_rol_usando_firebase_authentication_simulado(self, mock_verify):
        # 1. Organización no aprobada intenta publicar -> 403
        mock_verify.return_value = {"uid": self.empresa_no_aprobada.firebase_uid, "email": self.empresa_no_aprobada.correo}
        headers = {"HTTP_AUTHORIZATION": "Bearer token-falso-empresa"}
        r_pub = self.client.post(reverse("actividades-list-create"), {}, format="json", **headers)
        self.assertEqual(r_pub.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Organización intenta inscribirse -> 403
        r_insc = self.client.post(reverse("actividades-inscribir", args=[self.fake_id]), {}, format="json", **headers)
        self.assertEqual(r_insc.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Usuario normal intenta entrar a admin -> 403
        mock_verify.return_value = {"uid": self.persona.firebase_uid, "email": self.persona.correo}
        headers_persona = {"HTTP_AUTHORIZATION": "Bearer token-falso-persona"}
        r_admin = self.client.get(reverse("admin-reportes-list"), **headers_persona)
        self.assertEqual(r_admin.status_code, status.HTTP_403_FORBIDDEN)

    def test_campos_prohibidos_son_ignorados_en_patch_perfil(self):
        self.client.force_authenticate(user=self.persona)
        resp = self.client.patch(
            reverse("perfil-detalle"),
            {
                "nombre_mostrar": "Ana Actualizada",
                "rol": "admin",
                "is_active": False,
                "firebase_uid": "uid_hackeado",
                "verificacion_publicador": {"estado": "aprobada"},
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.persona.refresh_from_db()
        self.assertEqual(self.persona.rol, Usuario.Rol.CLIENTE)
        self.assertTrue(self.persona.is_active)
        self.assertEqual(self.persona.firebase_uid, "uid_seg_persona")
        self.assertIsNone(self.persona.verificacion_publicador)

    def test_inyeccion_nosql_en_filtros_no_expone_datos(self):
        self.client.force_authenticate(user=self.persona)
        # Operador NoSQL como string en query param se trata como texto literal (sin inyección)
        r_cat = self.client.get(reverse("actividades-list-create"), {"comuna": '{"$ne": ""}'})
        self.assertEqual(r_cat.status_code, status.HTTP_200_OK)
        self.assertEqual(r_cat.data, [])

        # Operador NoSQL como dict en JSON body responde 400
        r_cerc = self.client.post(
            reverse("actividades-cercanas"),
            {"latitud": -33.45, "longitud": -70.66, "comuna": {"$ne": ""}},
            format="json",
        )
        self.assertEqual(r_cerc.status_code, status.HTTP_400_BAD_REQUEST)


class AdminPanelUsuariosTaxonomiasTestCase(TransactionTestCase):
    """Pruebas HU-031: gestión de usuarios y taxonomías por admin."""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Taxonomia.objects.all().delete()
        Usuario.objects.all().delete()
        self.client = APIClient()
        fecha_nac = date(1990, 1, 1)

        self.admin = Usuario.objects.create(
            firebase_uid="uid_admin_hu031",
            correo="admin31@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            rol=Usuario.Rol.ADMIN,
            nombre_mostrar="Admin Panel",
            datos_persona=DatosPersona(nombres="Admin", apellidos="Panel", fecha_nacimiento=fecha_nac),
        )
        self.usuario = Usuario.objects.create(
            firebase_uid="uid_user_hu031",
            correo="maria@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            rol=Usuario.Rol.CLIENTE,
            nombre_mostrar="María López",
            datos_persona=DatosPersona(nombres="María", apellidos="López", fecha_nacimiento=fecha_nac),
        )

    def test_usuario_normal_recibe_403(self):
        self.client.force_authenticate(user=self.usuario)
        self.assertEqual(self.client.get(reverse("admin-usuarios-list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin-taxonomias-list-create")).status_code, 403)

    @patch("usuarios.services.crear_notificacion_usuario")
    @patch("usuarios.services.fb_auth.update_user")
    @patch("usuarios.services.fb_auth.revoke_refresh_tokens")
    @patch("usuarios.services._firebase_app")
    def test_buscar_desactivar_reactivar_usuario_y_no_autodesactivarse(
        self, mock_app, mock_revoke, mock_update, mock_notif
    ):
        self.client.force_authenticate(user=self.admin)

        # Buscar por nombre/correo
        r_busq = self.client.get(reverse("admin-usuarios-list"), {"q": "maria"})
        self.assertEqual(r_busq.status_code, 200)
        self.assertEqual(r_busq.data["count"], 1)

        # No puede desactivarse a sí mismo -> 400
        r_self = self.client.post(
            reverse("admin-usuarios-desactivar", args=[str(self.admin.pk)]),
            {"motivo": "Intento de autodesactivación"},
            format="json",
        )
        self.assertEqual(r_self.status_code, 400)

        # Desactivar otro usuario
        r_des = self.client.post(
            reverse("admin-usuarios-desactivar", args=[str(self.usuario.pk)]),
            {"motivo": "Incumplimiento reiterado"},
            format="json",
        )
        self.assertEqual(r_des.status_code, 200)
        self.usuario.refresh_from_db()
        self.assertFalse(self.usuario.is_active)

        # Reactivar usuario
        r_reac = self.client.post(reverse("admin-usuarios-reactivar", args=[str(self.usuario.pk)]))
        self.assertEqual(r_reac.status_code, 200)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.is_active)

    def test_crud_taxonomias_y_duplicado_409(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse("admin-taxonomias-list-create")

        r1 = self.client.post(url, {"tipo": "categoria", "nombre": "Música"}, format="json")
        self.assertEqual(r1.status_code, 201)
        tax_id = r1.data["id"]

        # Duplicado (mismo tipo + slug) -> 409
        r_dup = self.client.post(url, {"tipo": "categoria", "nombre": "Musica"}, format="json")
        self.assertEqual(r_dup.status_code, 409)

        # Desactivar -> desaparece de GET /api/taxonomias/?tipo=categoria
        r_patch = self.client.patch(
            reverse("admin-taxonomias-update", args=[tax_id]),
            {"activa": False},
            format="json",
        )
        self.assertEqual(r_patch.status_code, 200)
        self.assertFalse(r_patch.data["activa"])

        r_pub = self.client.get(reverse("taxonomias-list"), {"tipo": "categoria"})
        self.assertEqual(r_pub.status_code, 200)
        self.assertEqual(len(r_pub.data), 0)


class AdminOrganizacionesTestCase(TransactionTestCase):
    """Pruebas HU-037: revisión, URLs firmadas, aprobación, rechazo y revocación de organizaciones."""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Usuario.objects.all().delete()
        self.client = APIClient()

        from usuarios.models import DocumentosVerificacion, VerificacionPublicador

        self.admin = Usuario.objects.create(
            firebase_uid="uid_admin_hu037",
            correo="admin37@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            rol=Usuario.Rol.ADMIN,
            nombre_mostrar="Admin Org",
            datos_persona=DatosPersona(nombres="Admin", apellidos="Org", fecha_nacimiento=date(1990, 1, 1)),
        )
        self.org = Usuario.objects.create(
            firebase_uid="uid_org_hu037",
            correo="org37@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.EMPRESA,
            rol=Usuario.Rol.CLIENTE,
            nombre_mostrar="Fundación Sabiduría",
            datos_entidad=DatosEntidad(
                rut="76111222-3", razon_social="Fundación Sabiduría", fecha_creacion=date(2019, 1, 1)
            ),
            verificacion_publicador=VerificacionPublicador(
                estado=VerificacionPublicador.Estado.PENDIENTE,
                documentos=DocumentosVerificacion(
                    erut=DocumentoPrivado(public_id="verif/erut1", resource_type="raw", formato="pdf"),
                    documento_representacion=DocumentoPrivado(public_id="verif/rep1", resource_type="raw", formato="pdf"),
                    cedula_anverso=DocumentoPrivado(public_id="verif/anv1", resource_type="image", formato="jpg"),
                    cedula_reverso=DocumentoPrivado(public_id="verif/rev1", resource_type="image", formato="jpg"),
                ),
            ),
        )

    @patch("usuarios.views.generar_url_firmada", return_value="https://cloudinary.test/firmada?exp=300")
    @patch("usuarios.services.crear_notificacion_usuario")
    def test_flujo_completo_organizacion(self, mock_notif, mock_url):
        self.client.force_authenticate(user=self.admin)

        # 1. Listar pendientes
        r_list = self.client.get(reverse("admin-organizaciones-list"), {"estado": "pendiente"})
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(len(r_list.data), 1)

        # 2. Detalle con URL firmada temporal y Cache-Control: no-store
        r_det = self.client.get(reverse("admin-organizaciones-detalle", args=[str(self.org.pk)]))
        self.assertEqual(r_det.status_code, 200)
        self.assertEqual(r_det.headers.get("Cache-Control"), "no-store")
        self.assertEqual(r_det.data["documentos"]["erut"]["url_firmada"], "https://cloudinary.test/firmada?exp=300")

        # 3. Aprobar -> rol publicador
        r_ap = self.client.post(
            reverse("admin-organizaciones-aprobar", args=[str(self.org.pk)]),
            {"observacion": "Documentos conformes"},
            format="json",
        )
        self.assertEqual(r_ap.status_code, 200)
        self.org.refresh_from_db()
        self.assertEqual(self.org.rol, Usuario.Rol.PUBLICADOR)
        self.assertEqual(self.org.verificacion_publicador.estado, "aprobada")

        # 4. Revocar -> rol vuelve a cliente
        r_rev = self.client.post(
            reverse("admin-organizaciones-revocar", args=[str(self.org.pk)]),
            {"motivo": "Incumplimiento de términos"},
            format="json",
        )
        self.assertEqual(r_rev.status_code, 200)
        self.org.refresh_from_db()
        self.assertEqual(self.org.rol, Usuario.Rol.CLIENTE)

        # 5. Rechazar sin motivo -> 400; con motivo -> 200
        self.assertEqual(
            self.client.post(reverse("admin-organizaciones-rechazar", args=[str(self.org.pk)]), {}, format="json").status_code,
            400,
        )
        r_rec = self.client.post(
            reverse("admin-organizaciones-rechazar", args=[str(self.org.pk)]),
            {"motivo": "e-RUT ilegible"},
            format="json",
        )
        self.assertEqual(r_rec.status_code, 200)
        self.org.refresh_from_db()
        self.assertEqual(self.org.verificacion_publicador.estado, "rechazada")
        self.assertEqual(self.org.verificacion_publicador.revision_admin.observacion, "e-RUT ilegible")


class CrearAdminCommandTestCase(TransactionTestCase):
    """Pruebas HU-038: comando manage.py crear_admin."""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Usuario.objects.all().delete()

    @patch("usuarios.management.commands.crear_admin.getpass.getpass", side_effect=["claveSegura123", "claveSegura123"])
    @patch("usuarios.management.commands.crear_admin.fb_auth.create_user")
    @patch("usuarios.management.commands.crear_admin.fb_auth.get_user_by_email")
    @patch("usuarios.management.commands.crear_admin._firebase_app")
    def test_crear_admin_nuevo_y_promover_existente(self, mock_app, mock_get_email, mock_create, mock_getpass):
        from django.core.management import call_command
        from firebase_admin import auth as fb_auth

        mock_get_email.side_effect = fb_auth.UserNotFoundError("no existe")
        mock_create.return_value = MagicMock(uid="uid_nuevo_admin_cmd")

        call_command("crear_admin", correo="nuevo_admin@ejemplo.cl", nombre="Admin Demo")
        admin = Usuario.objects.get(correo="nuevo_admin@ejemplo.cl")
        self.assertEqual(admin.rol, Usuario.Rol.ADMIN)
        self.assertEqual(admin.firebase_uid, "uid_nuevo_admin_cmd")

        # Promover usuario existente con confirmación
        normal = Usuario.objects.create(
            firebase_uid="uid_normal_promover",
            correo="normal@ejemplo.cl",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            rol=Usuario.Rol.CLIENTE,
            nombre_mostrar="Normal",
            datos_persona=DatosPersona(nombres="Normal", apellidos="Uno", fecha_nacimiento=date(1990, 1, 1)),
        )
        with patch("builtins.input", return_value="s"):
            call_command("crear_admin", correo="normal@ejemplo.cl", nombre="Normal")
        normal.refresh_from_db()
        self.assertEqual(normal.rol, Usuario.Rol.ADMIN)


class CancelacionMasivaYNotificacionesTestCase(TransactionTestCase):
    """Pruebas PI-132: cancelación en lote, conteo real de notificaciones y solo_lectura en FINALIZADA."""

    def setUp(self):
        _obtener_db_nativa.cache_clear()
        Inscripcion.objects.all().delete()
        Actividad.objects.all().delete()
        Usuario.objects.all().delete()

        fecha_nac = date(1990, 5, 10)
        self.organizador = Usuario.objects.create(
            firebase_uid="uid_org_pi132",
            correo="org_pi132@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar="Organizador PI132",
            datos_persona=DatosPersona(nombres="Org", apellidos="Uno", fecha_nacimiento=fecha_nac),
        )
        self.user1 = Usuario.objects.create(
            firebase_uid="uid_u1_pi132",
            correo="u1_pi132@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar="Participante Uno",
            datos_persona=DatosPersona(nombres="Ana", apellidos="Uno", fecha_nacimiento=fecha_nac),
        )
        self.user2 = Usuario.objects.create(
            firebase_uid="uid_u2_pi132",
            correo="u2_pi132@ejemplo.com",
            tipo_cuenta=Usuario.TipoCuenta.PERSONA,
            nombre_mostrar="Participante Dos",
            datos_persona=DatosPersona(nombres="Luis", apellidos="Dos", fecha_nacimiento=fecha_nac),
        )
        inicio = timezone.now() + timedelta(days=2)
        self.actividad = Actividad.objects.create(
            titulo="Taller PI-132",
            descripcion="Prueba cancelación masiva",
            modalidad=Actividad.Modalidad.ONLINE,
            estado=Actividad.Estado.PUBLICADA,
            clasificacion=Clasificacion(
                categoria=TaxonomiaRef(taxonomia_id="000000000000000000000001", nombre="Edu"),
                nivel_esfuerzo=TaxonomiaRef(taxonomia_id="000000000000000000000002", nombre="Bajo"),
            ),
            horario=Horario(inicio=inicio, fin=inicio + timedelta(hours=2)),
            cupos=Cupos(total=10, disponible=10),
            creador=Creador(
                usuario_id=self.organizador.pk,
                nombre_mostrar="Organizador PI132",
                tipo_cuenta="persona",
            ),
        )

    @patch("usuarios.services.crear_notificacion_usuario", return_value=True)
    @patch("usuarios.services.agregar_miembro_chat")
    def test_cancelacion_en_lote_y_conteo_real_cuando_firestore_falla(self, mock_chat, mock_notif):
        from usuarios.services import procesar_cancelacion_actividad

        inscribir(self.user1, self.actividad.pk)
        inscribir(self.user2, self.actividad.pk)

        with patch("usuarios.services.crear_notificacion_usuario", side_effect=[True, False]):
            notificados = procesar_cancelacion_actividad(self.actividad.pk)

        self.assertEqual(notificados, 1)
        self.assertEqual(
            Inscripcion.objects.filter(
                actividad=self.actividad, estado=Inscripcion.Estado.CONFIRMADA
            ).count(),
            0,
        )
        self.assertEqual(
            Inscripcion.objects.filter(
                actividad=self.actividad, estado=Inscripcion.Estado.CANCELADA
            ).count(),
            2,
        )

    @patch("usuarios.services._firestore")
    def test_crear_notificacion_retorna_false_si_firestore_falla(self, mock_fs):
        from usuarios.services import crear_notificacion_usuario

        mock_fs.side_effect = RuntimeError("Firestore caído")
        self.assertFalse(crear_notificacion_usuario("uid_x", "Hola", "Mensaje"))
        self.assertFalse(crear_notificacion_usuario("", "Hola", "Mensaje"))

    @patch("usuarios.services._doc_actividad")
    def test_sincronizar_sala_finalizada_activa_solo_lectura(self, mock_doc):
        from usuarios.services import sincronizar_sala_chat_actividad

        self.actividad.estado = Actividad.Estado.FINALIZADA
        sincronizar_sala_chat_actividad(self.actividad)

        mock_doc.return_value.set.assert_called_once()
        payload = mock_doc.return_value.set.call_args.args[0]
        self.assertTrue(payload["solo_lectura"])
        self.assertEqual(payload["estado"], Actividad.Estado.FINALIZADA)