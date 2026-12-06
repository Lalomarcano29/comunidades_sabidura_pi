import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { signInWithCustomToken, signOut } from "firebase/auth";
import { auth } from "../firebase.js";

const AuthContext = createContext(null);
const CLAVE_SESION = "cs_sesion_v1";

function leerSesionSessionStorage() {
  try {
    const raw = window.sessionStorage.getItem(CLAVE_SESION);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed?.id_token ? parsed : null;
  } catch {
    return null;
  }
}

function escribirSesionSessionStorage(sesion) {
  try {
    if (!sesion) {
      window.sessionStorage.removeItem(CLAVE_SESION);
      return;
    }
    window.sessionStorage.setItem(CLAVE_SESION, JSON.stringify(sesion));
  } catch {
    // Ignora si sessionStorage no está disponible
  }
}

export function AuthProvider({ children }) {
  const [sesion, setSesion] = useState(() => leerSesionSessionStorage());
  const [perfil, setPerfil] = useState(() => sesion?.perfil ?? null);
  const [token, setToken] = useState(() => sesion?.id_token ?? null);

  const apiBase = import.meta.env.VITE_API_URL?.trim().replace(/\/+$/, "");

  const activarCustomTokenFirebase = useCallback(async (customToken) => {
    if (!customToken) return;
    try {
      await signInWithCustomToken(auth, customToken);
    } catch {
      // No bloquea la sesión de la API si el custom token falla en cliente
    }
  }, []);

  const guardarSesion = useCallback(
    (datosLogin) => {
      const ahora = Date.now();
      const expiraEnSegundos = Number(datosLogin.expires_in || 3600);
      const nuevaSesion = {
        id_token: datosLogin.id_token,
        refresh_token: datosLogin.refresh_token || "",
        firebase_custom_token: datosLogin.firebase_custom_token || "",
        expires_at: ahora + expiraEnSegundos * 1000,
        perfil: datosLogin.perfil ?? null,
      };

      escribirSesionSessionStorage(nuevaSesion);
      setSesion(nuevaSesion);
      setToken(nuevaSesion.id_token);
      setPerfil(nuevaSesion.perfil);

      if (nuevaSesion.firebase_custom_token) {
        void activarCustomTokenFirebase(nuevaSesion.firebase_custom_token);
      }
    },
    [activarCustomTokenFirebase],
  );

  const actualizarPerfilLocal = useCallback(
    (nuevoPerfil) => {
      setPerfil(nuevoPerfil);
      setSesion((prev) => {
        if (!prev) return prev;
        const actualizada = { ...prev, perfil: nuevoPerfil };
        escribirSesionSessionStorage(actualizada);
        return actualizada;
      });
    },
    [],
  );

  const renovarToken = useCallback(async () => {
    const refreshToken = sesion?.refresh_token;
    if (!refreshToken || !apiBase) return null;

    const resp = await fetch(`${apiBase}/api/usuarios/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });

    if (!resp.ok) {
      return null;
    }

    const datos = await resp.json();
    const ahora = Date.now();
    const expiraEnSegundos = Number(datos.expires_in || 3600);
    const actualizada = {
      ...sesion,
      id_token: datos.id_token,
      refresh_token: datos.refresh_token || refreshToken,
      expires_at: ahora + expiraEnSegundos * 1000,
      perfil: datos.perfil ?? sesion.perfil,
    };

    escribirSesionSessionStorage(actualizada);
    setSesion(actualizada);
    setToken(actualizada.id_token);
    if (actualizada.perfil) {
      setPerfil(actualizada.perfil);
    }
    return actualizada.id_token;
  }, [apiBase, sesion]);

  const obtenerTokenValido = useCallback(async () => {
    if (!sesion?.id_token) {
      return auth.currentUser ? await auth.currentUser.getIdToken() : null;
    }

    if (sesion.expires_at && Date.now() >= sesion.expires_at - 60_000) {
      const renovado = await renovarToken();
      if (renovado) return renovado;
    }

    return sesion.id_token;
  }, [renovarToken, sesion]);

  const cerrarSesion = useCallback(async () => {
    const tokenActual = sesion?.id_token;
    if (tokenActual && apiBase) {
      try {
        await fetch(`${apiBase}/api/auth/cerrar/`, {
          method: "POST",
          headers: { Authorization: `Bearer ${tokenActual}` },
        });
      } catch {
        // Limpia la sesión local aunque falle la llamada de red
      }
    }

    try {
      await signOut(auth);
    } catch {
      // Ignora si no había sesión SDK activa
    }

    escribirSesionSessionStorage(null);
    setSesion(null);
    setToken(null);
    setPerfil(null);
  }, [apiBase, sesion]);

  useEffect(() => {
    setPerfil(sesion?.perfil ?? null);
    setToken(sesion?.id_token ?? null);
  }, [sesion]);

  return (
    <AuthContext.Provider
      value={{
        sesion,
        perfil,
        token,
        estaAutenticado: Boolean(token && perfil),
        guardarSesion,
        actualizarPerfilLocal,
        obtenerTokenValido,
        renovarToken,
        cerrarSesion,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const contexto = useContext(AuthContext);
  if (!contexto) {
    throw new Error("useAuth debe usarse dentro de un AuthProvider");
  }
  return contexto;
}