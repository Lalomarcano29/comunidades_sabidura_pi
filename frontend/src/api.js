export async function obtenerMiPerfil(usuarioFirebase) {
  const token = await usuarioFirebase.getIdToken();

  const respuesta = await fetch("http://127.0.0.1:8000/api/perfil/", {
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

  const respuesta = await fetch("http://127.0.0.1:8000/api/auth/registro/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(datosPerfil),
  });

  if (!respuesta.ok) {
    const error = new Error(`Django respondió con HTTP ${respuesta.status}.`);
    error.status = respuesta.status;
    throw error;
  }

  return respuesta.json();
}
export async function actualizarMiPerfil(usuarioFirebase, cambios) {
  const token = await usuarioFirebase.getIdToken();

  const respuesta = await fetch("http://127.0.0.1:8000/api/perfil/", {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(cambios),
  });

  if (!respuesta.ok) {
    throw new Error(`Django respondió con HTTP ${respuesta.status}.`);
  }

  return respuesta.json();
}
export async function actualizarFotoPerfil(usuarioFirebase, archivo) {
  const token = await usuarioFirebase.getIdToken();
  const datos = new FormData();
  datos.append("foto", archivo);

  const respuesta = await fetch("http://127.0.0.1:8000/api/perfil/foto/", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: datos,
  });

  if (!respuesta.ok) {
    throw new Error(`Django respondió con HTTP ${respuesta.status}.`);
  }

  return respuesta.json();
}
export async function actualizarHabilidadesPerfil(
  usuarioFirebase,
  habilidades,
) {
  const apiUrl = import.meta.env.VITE_API_URL?.trim().replace(/\/+$/, "");

  if (!apiUrl) {
    throw new Error("Falta configurar VITE_API_URL.");
  }

  const token = await usuarioFirebase.getIdToken();
  const respuesta = await fetch(`${apiUrl}/api/perfil/habilidades/`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ habilidades }),
  });

  if (!respuesta.ok) {
    throw new Error(`Django respondió con HTTP ${respuesta.status}.`);
  }

  return respuesta.json();
}
