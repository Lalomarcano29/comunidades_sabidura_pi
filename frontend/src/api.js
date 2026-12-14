const apiUrl = import.meta.env.VITE_API_URL?.trim().replace(/\/+$/, "");

function urlApi(ruta) {
  if (!apiUrl) {
    throw new Error("Falta configurar VITE_API_URL.");
  }

  return `${apiUrl}${ruta}`;
}

function textoDelError(datos) {
  if (typeof datos === "string") return datos.trim();
  if (!datos || typeof datos !== "object") return "";

  return Object.values(datos).map(textoDelError).filter(Boolean).join(" ");
}

async function leerErrorDjango(respuesta) {
  const datos = await respuesta.json().catch(() => null);
  const mensaje = textoDelError(datos?.detail) || textoDelError(datos);

  const error = new Error(
    mensaje || `Django respondió con HTTP ${respuesta.status}.`,
  );
  error.status = respuesta.status;
  error.datos = datos;
  return error;
}

async function resolverBearer(credencial) {
  if (typeof credencial === "string" && credencial.trim()) {
    return credencial.trim();
  }
  if (credencial && typeof credencial.getIdToken === "function") {
    return await credencial.getIdToken();
  }
  throw new Error("Sesión no válida o expirada.");
}
export async function ejecutarSolicitudAutenticada(
  operacion,
  { obtenerTokenValido, renovarToken },
) {
  const token = await obtenerTokenValido();

  if (!token) {
    throw new Error("Vuelve a iniciar sesión para continuar.");
  }

  try {
    return await operacion(token);
  } catch (error) {
    if (error?.status !== 401) throw error;

    const tokenRenovado = await renovarToken();
    if (!tokenRenovado) throw error;

    return operacion(tokenRenovado);
  }
}
export async function crearReporte(credencial, datos) {
  const token = await resolverBearer(credencial);

  const respuesta = await fetch(urlApi("/api/reportes/"), {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(datos),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function ocultarMensajeChat(credencial, actividadId, mensajeId) {
  const token = await resolverBearer(credencial);
  const actividad = encodeURIComponent(actividadId);
  const mensaje = encodeURIComponent(mensajeId);
  const respuesta = await fetch(
    urlApi(`/api/actividades/${actividad}/chat/mensajes/${mensaje}/ocultar/`),
    { method: "POST", headers: { Authorization: `Bearer ${token}` } },
  );

  if (!respuesta.ok) throw await leerErrorDjango(respuesta);
}

export async function listarMisInscripciones(credencial) {
  const token = await resolverBearer(credencial);

  const respuesta = await fetch(urlApi("/api/inscripciones/mias/"), {
    headers: { Authorization: `Bearer ${token}` },
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function solicitarTaxonomiaAdmin(credencial, { tipo, id, datos }) {
  const token = await resolverBearer(credencial);
  const base = "/api/admin/taxonomias/";
  const ruta = id ? `${base}${encodeURIComponent(id)}/` : datos ? base : `${base}?${new URLSearchParams({ tipo })}`;
  const opciones = { headers: { Authorization: `Bearer ${token}` } };
  if (datos) {
    opciones.method = id ? "PATCH" : "POST";
    opciones.headers["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(id ? datos : { ...datos, tipo });
  }
  const respuesta = await fetch(urlApi(ruta), opciones);
  if (!respuesta.ok) throw await leerErrorDjango(respuesta);
  return respuesta.json();
}

export async function listarOrganizacionesAdmin(credencial, estado) {
  const token = await resolverBearer(credencial);
  const parametros = new URLSearchParams();
  if (estado) parametros.set("estado", estado);
  const respuesta = await fetch(
    urlApi(`/api/admin/organizaciones/?${parametros.toString()}`),
    { headers: { Authorization: `Bearer ${token}` } },
  );
  if (!respuesta.ok) throw await leerErrorDjango(respuesta);
  return respuesta.json();
}

export async function consultarSolicitudOrganizacion(credencial, id) {
  const token = await resolverBearer(credencial);
  const respuesta = await fetch(
    urlApi(`/api/admin/organizaciones/${encodeURIComponent(id)}/`),
    { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" },
  );
  if (!respuesta.ok) throw await leerErrorDjango(respuesta);
  return respuesta.json();
}

export async function resolverSolicitudOrganizacion(credencial, id, accion, datos) {
  const token = await resolverBearer(credencial);
  const editarMotivo = accion === "editar-motivo";
  const operacion = editarMotivo ? "rechazar" : accion;
  const respuesta = await fetch(
    urlApi(`/api/admin/organizaciones/${encodeURIComponent(id)}/${operacion}/`),
    {
      method: editarMotivo ? "PATCH" : "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify(datos),
    },
  );
  if (!respuesta.ok) throw await leerErrorDjango(respuesta);
  return respuesta.json();
}

export async function listarUsuariosAdmin(
  credencial,
  { busqueda = "", pagina = 1 } = {},
) {
  const token = await resolverBearer(credencial);
  const parametros = new URLSearchParams({
    page: String(pagina),
    page_size: "20",
  });

  if (busqueda.trim()) {
    parametros.set("q", busqueda.trim());
  }

  const respuesta = await fetch(
    urlApi(`/api/admin/usuarios/?${parametros.toString()}`),
    { headers: { Authorization: `Bearer ${token}` } },
  );

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function cambiarEstadoUsuarioAdmin(
  credencial,
  usuarioId,
  { desactivar, motivo },
) {
  const token = await resolverBearer(credencial);
  const accion = desactivar ? "desactivar" : "reactivar";
  const id = encodeURIComponent(usuarioId);
  const respuesta = await fetch(urlApi(`/api/admin/usuarios/${id}/${accion}/`), {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      ...(desactivar ? { "Content-Type": "application/json" } : {}),
    },
    ...(desactivar ? { body: JSON.stringify({ motivo }) } : {}),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function listarReportesAdmin(
  credencial,
  { estado = "", pagina = 1 } = {},
) {
  const token = await resolverBearer(credencial);
  const parametros = new URLSearchParams({
    page: String(pagina),
    page_size: "20",
  });

  if (estado) parametros.set("estado", estado);

  const respuesta = await fetch(
    urlApi(`/api/admin/reportes/?${parametros.toString()}`),
    { headers: { Authorization: `Bearer ${token}` } },
  );

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function obtenerReporteAdmin(credencial, reporteId) {
  const token = await resolverBearer(credencial);
  const id = encodeURIComponent(reporteId);
  const respuesta = await fetch(urlApi(`/api/admin/reportes/${id}/`), {
    headers: { Authorization: `Bearer ${token}` },
  });

  if (!respuesta.ok) throw await leerErrorDjango(respuesta);
  return respuesta.json();
}

export async function resolverReporteAdmin(credencial, reporteId, datos) {
  const token = await resolverBearer(credencial);
  const id = encodeURIComponent(reporteId);
  const respuesta = await fetch(urlApi(`/api/admin/reportes/${id}/resolver/`), {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(datos),
  });

  if (!respuesta.ok) throw await leerErrorDjango(respuesta);
  return respuesta.json();
}
export async function bloquearActividadAdmin(credencial, actividadId, motivo) {
  const token = await resolverBearer(credencial);
  const id = encodeURIComponent(actividadId);

  const respuesta = await fetch(
    urlApi(`/api/admin/actividades/${id}/bloquear/`),
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ motivo: motivo.trim() }),
    },
  );

  if (!respuesta.ok) throw await leerErrorDjango(respuesta);
  return respuesta.json();
}

export async function obtenerPerfilReportadoAdmin(credencial, usuarioId) {
  const token = await resolverBearer(credencial);
  const id = encodeURIComponent(usuarioId);
  const respuesta = await fetch(urlApi(`/api/admin/usuarios/${id}/perfil/`), {
    headers: { Authorization: `Bearer ${token}` },
  });

  if (!respuesta.ok) throw await leerErrorDjango(respuesta);
  return respuesta.json();
}

export async function iniciarSesionBackend(correo, password) {
  const respuesta = await fetch(urlApi("/api/usuarios/login/"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ correo, password }),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function solicitarRecuperacionClave(correo) {
  const respuesta = await fetch(urlApi("/api/auth/recuperar-clave/"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ correo }),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function obtenerCatalogoHabilidades() {
  const respuesta = await fetch(urlApi("/api/taxonomias/?tipo=habilidad"));

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function obtenerMiPerfil(credencial) {
  const token = await resolverBearer(credencial);

  const respuesta = await fetch(urlApi("/api/perfil/"), {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function registrarPerfil(credencial, datosPerfil) {
  const token = await resolverBearer(credencial);

  const respuesta = await fetch(urlApi("/api/auth/registro/"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(datosPerfil),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function actualizarMiPerfil(credencial, cambios) {
  const token = await resolverBearer(credencial);

  const respuesta = await fetch(urlApi("/api/perfil/"), {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(cambios),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function comprobarCorreoPerfil(credencial, correo) {
  const token = await resolverBearer(credencial);
  const respuesta = await fetch(urlApi("/api/perfil/correo/disponibilidad/"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ correo }),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }
}

export async function actualizarFotoPerfil(credencial, archivo) {
  const token = await resolverBearer(credencial);
  const datos = new FormData();
  datos.append("foto", archivo);

  const respuesta = await fetch(urlApi("/api/perfil/foto/"), {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: datos,
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function actualizarHabilidadesPerfil(credencial, habilidades) {
  const token = await resolverBearer(credencial);
  const respuesta = await fetch(urlApi("/api/perfil/habilidades/"), {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ habilidades }),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function enviarDocumentosOrganizacion(credencial, datos) {
  const token = await resolverBearer(credencial);
  const respuesta = await fetch(urlApi("/api/perfil/documentos/"), {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: datos,
  });

  const resultado = await respuesta.json().catch(() => ({}));

  if (!respuesta.ok) {
    const detalle =
      resultado.detail ||
      Object.entries(resultado)
        .map(([campo, error]) => `${campo}: ${error}`)
        .join(" ");

    throw new Error(
      detalle || `Django respondió con HTTP ${respuesta.status}.`,
    );
  }

  return resultado;
}

export async function obtenerCatalogoCategorias() {
  const respuesta = await fetch(urlApi("/api/taxonomias/?tipo=categoria"));

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function listarActividades(credencial, { comuna = "" } = {}) {
  const token = await resolverBearer(credencial);
  const params = new URLSearchParams();
  if (comuna && comuna.trim()) {
    params.set("comuna", comuna.trim());
  }

  const query = params.toString();
  const ruta = query ? `/api/actividades/?${query}` : "/api/actividades/";

  const respuesta = await fetch(urlApi(ruta), {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function buscarActividadesCercanas(credencial, payload) {
  const token = await resolverBearer(credencial);

  const respuesta = await fetch(urlApi("/api/actividades/cercanas/"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function inscribirActividad(credencial, actividadId) {
  const token = await resolverBearer(credencial);
  const respuesta = await fetch(
    urlApi(`/api/actividades/${encodeURIComponent(actividadId)}/inscribir/`),
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
      },
    },
  );

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function cancelarInscripcionActividad(credencial, actividadId) {
  const token = await resolverBearer(credencial);
  const respuesta = await fetch(
    urlApi(`/api/actividades/${encodeURIComponent(actividadId)}/inscribir/`),
    {
      method: "DELETE",
      headers: {
        Authorization: `Bearer ${token}`,
      },
    },
  );

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function obtenerTaxonomiasAgrupadas() {
  const respuesta = await fetch(urlApi("/api/taxonomias/"));

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function crearActividad(credencial, payloadActividad) {
  const token = await resolverBearer(credencial);
  const respuesta = await fetch(urlApi("/api/actividades/"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payloadActividad),
  });

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function subirPortadaActividad(credencial, actividadId, archivo) {
  const token = await resolverBearer(credencial);
  const datos = new FormData();
  datos.append("foto", archivo);

  const respuesta = await fetch(
    urlApi(`/api/actividades/${encodeURIComponent(actividadId)}/portada/`),
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
      },
      body: datos,
    },
  );

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function obtenerDetalleActividad(credencial, actividadId) {
  const token = await resolverBearer(credencial);
  const respuesta = await fetch(
    urlApi(`/api/actividades/${encodeURIComponent(actividadId)}/`),
    {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    },
  );

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}

export async function actualizarActividad(credencial, actividadId, cambios) {
  const token = await resolverBearer(credencial);
  const respuesta = await fetch(
    urlApi(`/api/actividades/${encodeURIComponent(actividadId)}/`),
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(cambios),
    },
  );

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}