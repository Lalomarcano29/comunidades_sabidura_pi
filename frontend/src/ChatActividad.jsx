import { useEffect, useState } from "react";
import { getIdTokenResult, onAuthStateChanged } from "firebase/auth";
import {
  addDoc,
  collection,
  doc,
  onSnapshot,
  orderBy,
  query,
  serverTimestamp,
  where,
} from "firebase/firestore";
import { Link, useParams } from "react-router-dom";
import { ejecutarSolicitudAutenticada, ocultarMensajeChat } from "./api.js";
import { useAuth } from "./context/useAuth.js";
import { auth, db } from "./firebase.js";
import DialogoReporte from "./components/DialogoReporte.jsx";

export default function ChatActividad() {
  const { id } = useParams();
  const { obtenerTokenValido, renovarToken } = useAuth();
  const [usuarioUid, setUsuarioUid] = useState(null);
  const [objetivoReporte, setObjetivoReporte] = useState(null);
  const [estado, setEstado] = useState("cargando");
  const [consultaMensajes, setConsultaMensajes] = useState(null);
  const [sala, setSala] = useState(null);
  const [moderacion, setModeracion] = useState(null);
  const puedeEscribir =
    sala?.id === id && sala.estado === "publicada" && !sala.soloLectura;
  const puedeOcultar = sala?.id === id && sala.esOrganizador;
  const moderacionActual = moderacion?.idSala === id ? moderacion : null;
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [errorEnvio, setErrorEnvio] = useState("");

  useEffect(() => {
    let dejarDeEscucharSala;

    const dejarDeEscucharAuth = onAuthStateChanged(auth, (usuario) => {
      dejarDeEscucharSala?.();
      setUsuarioUid(usuario?.uid ?? null);
      setObjetivoReporte(null);

      if (!usuario) {
        setEstado("sin-firebase");
        return;
      }

      setEstado("cargando");
      dejarDeEscucharSala = onSnapshot(
        doc(db, "actividades", id),
        (sala) => {
          const datos = sala.data();
          setSala({
            id,
            estado: datos?.estado ?? null,
            soloLectura: datos?.solo_lectura === true,
            esOrganizador: datos?.creador_firebase_uid === usuario.uid,
          });
          setEstado(sala.exists() ? "disponible" : "sin-sala");
        },
        (error) =>
          setEstado(
            error.code === "permission-denied" ? "sin-acceso" : "error",
          ),
      );
    });

    return () => {
      dejarDeEscucharAuth();
      dejarDeEscucharSala?.();
    };
  }, [id]);

  useEffect(() => {
    if (estado !== "disponible") return;

    const mensajesVisibles = query(
      collection(db, "actividades", id, "mensajes"),
      where("oculto", "==", false),
      orderBy("creado_en", "asc"),
    );

    return onSnapshot(
      mensajesVisibles,
      (resultado) => {
        setConsultaMensajes({
          idSala: id,
          filas: resultado.docs.map((mensaje) => ({
            id: mensaje.id,
            ...mensaje.data(),
          })),
          error: "",
        });
      },
      () => {
        setConsultaMensajes({
          idSala: id,
          filas: [],
          error: "No se pudieron cargar los mensajes.",
        });
      },
    );
  }, [estado, id]);
  async function ocultarMensaje(mensajeId) {
    if (!puedeOcultar || moderacionActual?.pendiente) return;
    setModeracion({ idSala: id, mensajeId, pendiente: true });

    try {
      await ejecutarSolicitudAutenticada(
        (token) => ocultarMensajeChat(token, id, mensajeId),
        { obtenerTokenValido, renovarToken },
      );
      setModeracion({ idSala: id, aviso: "Mensaje ocultado." });
    } catch (error) {
      setModeracion({
        idSala: id,
        error: error.message || "No se pudo ocultar el mensaje.",
      });
    }
  }

  async function enviarMensaje(evento) {
    evento.preventDefault();

    const mensaje = texto.trim();
    if (!mensaje || mensaje.length > 1000 || enviando) return;
    if (estado !== "disponible" || !puedeEscribir) return;

    const usuario = auth.currentUser;
    if (!usuario) {
      setErrorEnvio("Vuelve a iniciar sesión para enviar mensajes.");
      return;
    }

    setEnviando(true);
    setErrorEnvio("");

    try {
      const { claims } = await getIdTokenResult(usuario);
      const nombre = claims.nombre;

      if (typeof nombre !== "string" || !nombre.trim()) {
        setErrorEnvio(
          "Vuelve a iniciar sesión para actualizar tu nombre en el chat.",
        );
        return;
      }

      await addDoc(collection(db, "actividades", id, "mensajes"), {
        autor_uid: usuario.uid,
        autor_nombre: nombre,
        texto: mensaje,
        creado_en: serverTimestamp(),
        oculto: false,
      });

      setTexto("");
    } catch (error) {
      setErrorEnvio(
        error.code === "permission-denied"
          ? "No tienes permiso para enviar mensajes en esta sala."
          : "No se pudo enviar el mensaje. Inténtalo nuevamente.",
      );
    } finally {
      setEnviando(false);
    }
  }
  const mensajes = {
    cargando: "Comprobando acceso al chat…",
    "sin-firebase": "La sesión de Firebase aún no está disponible.",
    disponible: "Tienes acceso a la sala.",
    "sin-sala": "La sala de esta actividad todavía no está disponible.",
    "sin-acceso": "No tienes acceso a este chat.",
    error: "No pudimos abrir el chat. Inténtalo nuevamente.",
  };

  return (
    <main className="login-page inicio-sesion">
      <section className="login-container">
        <h1>Chat de la actividad</h1>
        <p className="login-subtitle" role="status">
          {mensajes[estado]}
        </p>
        {estado === "disponible" && (
          <section aria-label="Mensajes del chat">
            {moderacionActual?.aviso && (
              <p role="status">{moderacionActual.aviso}</p>
            )}
            {moderacionActual?.error && (
              <p role="alert">{moderacionActual.error}</p>
            )}
            {consultaMensajes?.idSala !== id ? (
              <p role="status">Cargando mensajes…</p>
            ) : consultaMensajes.error ? (
              <p role="alert">{consultaMensajes.error}</p>
            ) : consultaMensajes.filas.length === 0 ? (
              <p>Aún no hay mensajes en esta sala.</p>
            ) : (
              <ul>
                {consultaMensajes.filas.map((mensaje) => (
                  <li key={mensaje.id}>
                    <strong>{mensaje.autor_nombre}</strong>
                    <p>{mensaje.texto}</p>
                    {usuarioUid &&
                      mensaje.autor_uid &&
                      mensaje.autor_uid !== usuarioUid && (
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() =>
                            setObjetivoReporte({
                              tipo: "mensaje_chat",
                              elemento_id: mensaje.id,
                              actividad_id: id,
                            })
                          }
                        >
                          Reportar mensaje
                        </button>
                      )}
                    {puedeOcultar && (
                      <button
                        type="button"
                        className="btn-secondary"
                        disabled={Boolean(moderacionActual?.pendiente)}
                        onClick={() => ocultarMensaje(mensaje.id)}
                      >
                        {moderacionActual?.mensajeId === mensaje.id
                          ? "Ocultando…"
                          : "Ocultar mensaje"}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
        {estado === "disponible" &&
          (puedeEscribir ? (
            <form onSubmit={enviarMensaje}>
              <label htmlFor="mensaje-chat">Escribe un mensaje</label>
              <input
                id="mensaje-chat"
                type="text"
                value={texto}
                maxLength={1000}
                disabled={enviando}
                aria-describedby="contador-chat"
                onChange={(evento) => setTexto(evento.target.value)}
              />
              <small id="contador-chat">{texto.length}/1000</small>
              {errorEnvio && <p role="alert">{errorEnvio}</p>}
              <button
                type="submit"
                className="btn-primary"
                disabled={enviando || !texto.trim()}
              >
                {enviando ? "Enviando…" : "Enviar"}
              </button>
            </form>
          ) : (
            <p role="status">Este chat está en modo de solo lectura.</p>
          ))}
        <Link to={`/actividades/${encodeURIComponent(id)}`}>
          Volver a la ficha
        </Link>
        {estado === "disponible" && objetivoReporte?.actividad_id === id && (
          <DialogoReporte
            objetivo={objetivoReporte}
            onCerrar={() => setObjetivoReporte(null)}
          />
        )}
      </section>
    </main>
  );
}
