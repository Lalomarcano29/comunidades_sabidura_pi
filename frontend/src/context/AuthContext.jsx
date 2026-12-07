import { useCallback, useRef, useState } from "react";
import {
  browserSessionPersistence,
  inMemoryPersistence,
  setPersistence,
  signInWithCustomToken,
  signOut,
} from "firebase/auth";
import { auth } from "../firebase.js";
import { AuthContext } from "./useAuth.js";

const CLAVE_SESION = "cs_sesion_v1";

function leerSesionSessionStorage() {
  try {
    const raw = window.sessionStorage.getItem(CLAVE_SESION);
    if (!raw) return null;

    const sesion = JSON.parse(raw);
    return sesion?.id_token ? sesion : null;
  } catch {
    return null;
  }
}

function escribirSesionSessionStorage(sesion) {
  try {
    if (!sesion || sesion.recordarme === false) {
      window.sessionStorage.removeItem(CLAVE_SESION);
      return;
    }

    window.sessionStorage.setItem(CLAVE_SESION, JSON.stringify(sesion));
  } catch {
    // La sesión sigue disponible en memoria si sessionStorage falla.
  }
}

export function AuthProvider({ children }) {
  const [sesion, setSesion] = useState(leerSesionSessionStorage);
  const [avisoSesion, setAvisoSesion] = useState("");
  const renovacionEnCurso = useRef(null);
  const perfil = sesion?.perfil ?? null;
  const token = sesion?.id_token ?? null;
  const apiBase = import.meta.env.VITE_API_URL?.trim().replace(/\/+$/, "");

  const activarCustomTokenFirebase = useCallback(
    async (customToken, recordarme) => {
      if (!customToken) return;

      try {
        await setPersistence(
          auth,
          recordarme ? browserSessionPersistence : inMemoryPersistence,
        );
        await signInWithCustomToken(auth, customToken);
      } catch {
        // La sesión de Django puede continuar si Firebase falla.
      }
    },
    [],
  );

  const guardarSesion = useCallback(
    (datosLogin, recordarme) => {
      const expiraEnSegundos = Number(datosLogin.expires_in || 3600);
      const nuevaSesion = {
        recordarme: Boolean(recordarme),
        id_token: datosLogin.id_token,
        refresh_token: datosLogin.refresh_token || "",
        expires_at: Date.now() + expiraEnSegundos * 1000,
        perfil: datosLogin.perfil ?? null,
      };

      renovacionEnCurso.current?.intento.abort();
      renovacionEnCurso.current = null;
      setAvisoSesion("");
      escribirSesionSessionStorage(nuevaSesion);
      setSesion(nuevaSesion);

      void activarCustomTokenFirebase(
        datosLogin.firebase_custom_token,
        nuevaSesion.recordarme,
      );
    },
    [activarCustomTokenFirebase],
  );

  const actualizarPerfilLocal = useCallback((nuevoPerfil) => {
    setSesion((prev) => {
      if (!prev) return prev;

      const actualizada = { ...prev, perfil: nuevoPerfil };
      escribirSesionSessionStorage(actualizada);
      return actualizada;
    });
  }, []);

  const limpiarSesion = useCallback(() => {
    renovacionEnCurso.current?.intento.abort();
    renovacionEnCurso.current = null;

    escribirSesionSessionStorage(null);
    setSesion(null);
    void signOut(auth).catch(() => {});
  }, []);

  const expirarSesion = useCallback(() => {
    limpiarSesion();
    setAvisoSesion("Tu sesión expiró. Vuelve a iniciar sesión.");
  }, [limpiarSesion]);

  const renovarToken = useCallback(async () => {
    if (!sesion) return null;
    if (renovacionEnCurso.current) return renovacionEnCurso.current.promesa;

    const refreshToken = sesion.refresh_token;
    if (!refreshToken) {
      expirarSesion();
      return null;
    }

    if (!apiBase) {
      throw new Error("Falta configurar la dirección de la API.");
    }

    const intento = new AbortController();

    const renovar = async () => {
      let respuesta;
      try {
        respuesta = await fetch(`${apiBase}/api/usuarios/refresh/`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refreshToken }),
          signal: intento.signal,
        });
      } catch {
        if (intento.signal.aborted) return null;
        throw new Error("No pudimos conectar para renovar tu sesión. Inténtalo nuevamente.");
      }

      if (intento.signal.aborted) return null;

      if (respuesta.status === 401 || respuesta.status === 403) {
        expirarSesion();
        return null;
      }

      if (!respuesta.ok) {
        throw new Error("No pudimos renovar tu sesión. Inténtalo nuevamente.");
      }

      const datos = await respuesta.json();
      if (intento.signal.aborted) return null;
      if (!datos?.id_token) {
        throw new Error("La API no devolvió un token de sesión nuevo.");
      }

      const expiraEnSegundos = Number(datos.expires_in || 3600);
      const actualizada = {
        ...sesion,
        id_token: datos.id_token,
        refresh_token: datos.refresh_token || refreshToken,
        expires_at: Date.now() + expiraEnSegundos * 1000,
        perfil: datos.perfil ?? sesion.perfil,
      };

      escribirSesionSessionStorage(actualizada);
      setSesion(actualizada);
      return actualizada.id_token;
    };

    const promesa = renovar().finally(() => {
      if (renovacionEnCurso.current?.intento === intento) {
        renovacionEnCurso.current = null;
      }
    });

    renovacionEnCurso.current = { intento, promesa };
    return promesa;
  }, [apiBase, expirarSesion, sesion]);

  const obtenerTokenValido = useCallback(async () => {
    if (!sesion?.id_token) return null;

    if (sesion.expires_at && Date.now() >= sesion.expires_at - 60_000) {
      return renovarToken();
    }

    return sesion.id_token;
  }, [renovarToken, sesion]);

  const cerrarSesion = useCallback(async () => {
    const tokenActual = sesion?.id_token;
    limpiarSesion();
    setAvisoSesion("");

    if (tokenActual && apiBase) {
      try {
        await fetch(`${apiBase}/api/auth/cerrar/`, {
          method: "POST",
          headers: { Authorization: `Bearer ${tokenActual}` },
        });
      } catch {
        // La sesión local ya se cerró.
      }
    }
  }, [apiBase, limpiarSesion, sesion]);

  return (
    <AuthContext.Provider
      value={{
        sesion,
        perfil,
        token,
        estaAutenticado: Boolean(token && perfil),
        avisoSesion,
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
