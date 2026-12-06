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

  return new Error(mensaje || `Django respondió con HTTP ${respuesta.status}.`);
}
export async function obtenerCatalogoHabilidades() {
  const respuesta = await fetch(urlApi("/api/taxonomias/?tipo=habilidad"));

  if (!respuesta.ok) {
    throw await leerErrorDjango(respuesta);
  }

  return respuesta.json();
}
export async function obtenerMiPerfil(usuarioFirebase) {
  const token = await usuarioFirebase.getIdToken();

  const respuesta = await fetch(urlApi("/api/perfil/"), {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });

  if (!respuesta.ok) {
    throw new Error(`Django respondió con el estado ${respuesta.status}.`);
  }

  return respuesta.json();
}
export async function registrarPerfil(usuarioFirebase, datosPerfil) {
  const token = await usuarioFirebase.getIdToken();

  const respuesta = await fetch(urlApi("/api/auth/registro/"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(datosPerfil),
  });

  if (!respuesta.ok) {
    const datosError = await respuesta.json().catch(() => null);
    const error = new Error(
      typeof datosError?.detail === "string"
        ? datosError.detail
        : `Django respondió con HTTP ${respuesta.status}.`,
    );

    error.status = respuesta.status;
    error.datos = datosError;
    throw error;
  }

  return respuesta.json();
}
export async function actualizarMiPerfil(usuarioFirebase, cambios) {
  const token = await usuarioFirebase.getIdToken();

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
export async function actualizarFotoPerfil(usuarioFirebase, archivo) {
  const token = await usuarioFirebase.getIdToken();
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

export async function actualizarHabilidadesPerfil(
  usuarioFirebase,
  habilidades,
) {
  const token = await usuarioFirebase.getIdToken();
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

export async function enviarDocumentosOrganizacion(usuarioFirebase, datos) {
  const token = await usuarioFirebase.getIdToken();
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
