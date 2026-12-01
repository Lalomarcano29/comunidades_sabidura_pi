const apiUrl = import.meta.env.VITE_API_URL?.trim().replace(/\/+$/, "");

function urlApi(ruta) {
  if (!apiUrl) {
    throw new Error("Falta configurar VITE_API_URL.");
  }

  return `${apiUrl}${ruta}`;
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
    const error = new Error(`Django respondió con HTTP ${respuesta.status}.`);
    error.status = respuesta.status;
    throw error;
  }

  return respuesta.json();
}