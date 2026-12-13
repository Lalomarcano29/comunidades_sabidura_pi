from django.urls import path
from usuarios.views import (
    ActividadDetalleView,
    ActividadFotoView,
    ActividadInscripcionView,
    ActividadListCreateView,
    ActividadesCercanasView,
    CerrarSesionView,
    DocumentosEntidadView,
    HabilidadesPerfilView,
    LoginView,
    PerfilDetalleView,
    CorreoPerfilDisponibleView,
    PerfilFotoView,
    RegistroUsuarioView,
    RecuperarPasswordView,
    SolicitudVerificacionPersonaView,
    TaxonomiaListView,
    RenovarSesionView,
    ModerarMensajeChatView,
    MisInscripcionesView,
    ReporteCreateView,
    AdminActividadBloquearView,
    AdminReporteDetalleView,
    AdminReporteListView,
    AdminReporteResolverView,
    AdminOrganizacionAprobarView,
    AdminOrganizacionDetalleView,
    AdminOrganizacionListView,
    AdminOrganizacionRechazarView,
    AdminOrganizacionRevocarView,
    AdminTaxonomiaListCreateView,
    AdminTaxonomiaUpdateView,
    AdminUsuarioDesactivarView,
    AdminUsuarioListView,
    AdminUsuarioPerfilView,
    AdminUsuarioReactivarView,
)


urlpatterns = [
    # Auth & Usuarios
    path("usuarios/login/", LoginView.as_view(), name="usuarios-login"),
    path("usuarios/refresh/", RenovarSesionView.as_view(), name="usuarios-refresh"),
    path("auth/registro/", RegistroUsuarioView.as_view(), name="auth-registro"),
    path("auth/cerrar/", CerrarSesionView.as_view(), name="auth-cerrar"),
    path("auth/recuperar-clave/", RecuperarPasswordView.as_view(), name="auth-recuperar-clave"),

    # Catálogos
    # Catálogos (endpoint público: funciona sin sesión o con perfil aún incompleto en registro)
    # - GET /api/taxonomias/                -> objeto agrupado por tipo (categoria, nivel_esfuerzo, accesibilidad, habilidad, motivo_reporte)
    # - GET /api/taxonomias/?tipo=habilidad -> lista plana filtrada por ese tipo específico
    # - GET /api/taxonomias/?q=texto        -> búsqueda por nombre o descripción insensible a tildes y mayúsculas (combinable con ?tipo=)
    path("taxonomias/", TaxonomiaListView.as_view(), name="taxonomias-list"),
    
    # Perfil
    path("perfil/", PerfilDetalleView.as_view(), name="perfil-detalle"),
    path("perfil/correo/disponibilidad/", CorreoPerfilDisponibleView.as_view(), name="perfil-correo-disponibilidad"),
    path("perfil/foto/", PerfilFotoView.as_view(), name="perfil-foto"),
    path("perfil/habilidades/", HabilidadesPerfilView.as_view(), name="perfil-habilidades"),

    # Actividades
    path("actividades/", ActividadListCreateView.as_view(), name="actividades-list-create"),
    path("actividades/cercanas/", ActividadesCercanasView.as_view(), name="actividades-cercanas"),
    path("actividades/<str:actividad_id>/", ActividadDetalleView.as_view(), name="actividades-detalle"),
    path("actividades/<str:actividad_id>/portada/", ActividadFotoView.as_view(), name="actividades-portada"),
    path("actividades/<str:actividad_id>/inscribir/", ActividadInscripcionView.as_view(), name="actividades-inscribir"),
    path("inscripciones/mias/", MisInscripcionesView.as_view(), name="inscripciones-mias"),

    #Chat
    path("actividades/<str:actividad_id>/chat/mensajes/<str:mensaje_id>/ocultar/", ModerarMensajeChatView.as_view(), name="actividades-chat-ocultar"),

    # Reportes
    path("reportes/", ReporteCreateView.as_view(), name="reportes-crear"),

    # Documentos y Verificación
    path("perfil/documentos/", DocumentosEntidadView.as_view(), name="perfil-documentos-empresa"),
    path("perfil/verificacion-persona/", SolicitudVerificacionPersonaView.as_view(), name="perfil-verificacion-persona"),

    # Administración: Moderación
    path("admin/reportes/", AdminReporteListView.as_view(), name="admin-reportes-list"),
    path("admin/reportes/<str:reporte_id>/", AdminReporteDetalleView.as_view(), name="admin-reportes-detalle"),
    path("admin/reportes/<str:reporte_id>/resolver/", AdminReporteResolverView.as_view(), name="admin-reportes-resolver"),
    path("admin/actividades/<str:actividad_id>/bloquear/", AdminActividadBloquearView.as_view(), name="admin-actividades-bloquear"),

    # Administración: Usuarios y Taxonomías
    path("admin/usuarios/", AdminUsuarioListView.as_view(), name="admin-usuarios-list"),
    path("admin/usuarios/<str:usuario_id>/perfil/", AdminUsuarioPerfilView.as_view(), name="admin-usuarios-perfil"),
    path("admin/usuarios/<str:usuario_id>/desactivar/", AdminUsuarioDesactivarView.as_view(), name="admin-usuarios-desactivar"),
    path("admin/usuarios/<str:usuario_id>/reactivar/", AdminUsuarioReactivarView.as_view(), name="admin-usuarios-reactivar"),
    path("admin/taxonomias/", AdminTaxonomiaListCreateView.as_view(), name="admin-taxonomias-list-create"),
    path("admin/taxonomias/<str:taxonomia_id>/", AdminTaxonomiaUpdateView.as_view(), name="admin-taxonomias-update"),

    # Administración: Organizaciones
    path("admin/organizaciones/", AdminOrganizacionListView.as_view(), name="admin-organizaciones-list"),
    path("admin/organizaciones/<str:usuario_id>/", AdminOrganizacionDetalleView.as_view(), name="admin-organizaciones-detalle"),
    path("admin/organizaciones/<str:usuario_id>/aprobar/", AdminOrganizacionAprobarView.as_view(), name="admin-organizaciones-aprobar"),
    path("admin/organizaciones/<str:usuario_id>/rechazar/", AdminOrganizacionRechazarView.as_view(), name="admin-organizaciones-rechazar"),
    path("admin/organizaciones/<str:usuario_id>/revocar/", AdminOrganizacionRevocarView.as_view(), name="admin-organizaciones-revocar"),
]