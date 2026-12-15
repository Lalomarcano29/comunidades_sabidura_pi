import { obtenerImagenActividad } from "./utils/imagenesActividades.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import {
  actualizarActividad,
  bloquearActividadAdmin,
  buscarActividadesCercanas,
  cancelarInscripcionActividad,
  ejecutarSolicitudAutenticada,
  inscribirActividad,
  listarActividades,
  listarMisInscripciones,
  obtenerCatalogoCategorias,
  obtenerDetalleActividad,
} from "./api.js";
import { useAuth } from "./context/useAuth.js";
import TarjetaActividad from "./components/TarjetaActividad.jsx";
import IconoSilueta from "./components/IconoSilueta.jsx";
import DialogoReporte from "./components/DialogoReporte.jsx";

function formatearFechaHora(inicioIso, finIso) {
  if (!inicioIso) return "Horario por confirmar";
  const inicio = new Date(inicioIso);
  if (Number.isNaN(inicio.getTime())) return String(inicioIso);

  const fechaTexto = inicio.toLocaleDateString("es-CL", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });

  const horaInicio = inicio.toLocaleTimeString("es-CL", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });

  if (!finIso) return `${fechaTexto} · ${horaInicio} hrs`;
  const fin = new Date(finIso);
  if (Number.isNaN(fin.getTime())) return `${fechaTexto} · ${horaInicio} hrs`;

  const horaFin = fin.toLocaleTimeString("es-CL", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });

  return `${fechaTexto} · ${horaInicio} a ${horaFin} hrs`;
}

function formatearCosto(costo) {
  if (!costo || costo.es_gratuito || Number(costo.monto || 0) === 0) {
    return "Gratuito";
  }
  return `$${Number(costo.monto).toLocaleString("es-CL")} CLP`;
}

export default function Actividades({
  perfil,
  onCerrarSesion,
  onIrAPerfil,
  onIrACrear,
  abrirInscritasInicial = false,
  avisoExterno = "",
}) {
  const navegar = useNavigate();
  const { id: idFicha } = useParams();
  const ubicacion = useLocation();
  const rutaRegresoFicha =
    ubicacion.state?.desde === "/mis-inscripciones"
      ? "/mis-inscripciones"
      : "/actividades";
  const { obtenerTokenValido, renovarToken } = useAuth();

  const [actividades, setActividades] = useState([]);
  const [categorias, setCategorias] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [mensajeError, setMensajeError] = useState("");
  const ultimaConsultaCatalogo = useRef({
    usarCercania: false,
    comunaParam: "",
  });
  const [mensajeAccion, setMensajeAccion] = useState("");
  const [errorAccion, setErrorAccion] = useState(false);
  const [resultadoInscripcion, setResultadoInscripcion] = useState(null);
  const soloMisInscripciones = abrirInscritasInicial;
  const [actividadEnProcesoId, setActividadEnProcesoId] = useState(null);
  const [objetivoReporteFicha, setObjetivoReporteFicha] = useState(null);
  const [actividadDetalleId, setActividadDetalleId] = useState(null);
  const [actividadACancelarInscripcion, setActividadACancelarInscripcion] =
    useState(null);

  const dialogCancelarRef = useRef(null);
  const botonNoCancelarRef = useRef(null);
  const disparadorCancelarRef = useRef(null);

  const dialogResultadoRef = useRef(null);
  const botonCerrarResultadoRef = useRef(null);

  const [inscripciones, setInscripciones] = useState([]);
  const [cargandoInscripciones, setCargandoInscripciones] = useState(true);
  const [errorInscripciones, setErrorInscripciones] = useState("");
  const [horaConsultaInscripciones, setHoraConsultaInscripciones] = useState(0);
  const consultaInscripcionesRef = useRef(0);
  const [detalleInscripcion, setDetalleInscripcion] = useState(null);
  const [errorFicha, setErrorFicha] = useState("");

  const inscritasIds = useMemo(
    () =>
      inscripciones
        .filter((inscripcion) => inscripcion.estado === "confirmada")
        .map((inscripcion) => String(inscripcion.actividad_id)),
    [inscripciones],
  );

  const [confirmandoCancelarActividadId, setConfirmandoCancelarActividadId] =
    useState(null);
  const puedePublicar = Boolean(perfil?.puede_publicar_actividades);

  const [busqueda, setBusqueda] = useState("");
  const [categoriaSeleccionada, setCategoriaSeleccionada] = useState("todas");
  const [comunaFiltro, setComunaFiltro] = useState("");
  const [filtroAplicado, setFiltroAplicado] = useState({ comuna: "", cercania: false });
  const [orden, setOrden] = useState("recientes");

  const [modoCercania, setModoCercania] = useState(false);
  const [latitud, setLatitud] = useState("-33.5167");
  const [longitud, setLongitud] = useState("-70.5978");
  const [radioKm, setRadioKm] = useState("10");
  const [estadoUbicacion, setEstadoUbicacion] = useState("");

  const cerrarDialogoCancelacion = useCallback(() => {
    const dialog = dialogCancelarRef.current;
    if (dialog?.open) {
      dialog.close();
    }
    setActividadACancelarInscripcion(null);
    if (disparadorCancelarRef.current) {
      disparadorCancelarRef.current.focus();
      disparadorCancelarRef.current = null;
    }
  }, []);

  useEffect(() => {
    const dialog = dialogCancelarRef.current;
    if (!dialog) return;

    if (actividadACancelarInscripcion && !dialog.open) {
      dialog.showModal();
      setTimeout(() => {
        botonNoCancelarRef.current?.focus();
      }, 0);
    } else if (!actividadACancelarInscripcion && dialog.open) {
      dialog.close();
    }
  }, [actividadACancelarInscripcion]);

  const cerrarDialogoResultado = useCallback(() => {
    const dialog = dialogResultadoRef.current;
    if (dialog?.open) {
      dialog.close();
    }
    setResultadoInscripcion(null);
  }, []);

  useEffect(() => {
    const dialog = dialogResultadoRef.current;
    if (!dialog) return;

    if (resultadoInscripcion && !dialog.open) {
      dialog.showModal();
      setTimeout(() => {
        botonCerrarResultadoRef.current?.focus();
      }, 0);
    } else if (!resultadoInscripcion && dialog.open) {
      dialog.close();
    }
  }, [resultadoInscripcion]);

  const ejecutarConAuth = useCallback(
    (operacion) =>
      ejecutarSolicitudAutenticada(operacion, {
        obtenerTokenValido,
        renovarToken,
      }),
    [obtenerTokenValido, renovarToken],
  );

  useEffect(() => {
    if (!idFicha) return;

    let vigente = true;

    async function cargarFicha() {
      try {
        const detalle = await ejecutarConAuth((token) =>
          obtenerDetalleActividad(token, idFicha),
        );
        if (!vigente) return;

        setDetalleInscripcion(detalle);
        setActividadDetalleId(idFicha);
        setErrorFicha("");
      } catch (error) {
        if (!vigente) return;

        setErrorFicha(
          error.status === 404
            ? "Actividad no encontrada."
            : "No se pudo cargar la ficha de la actividad.",
        );
      }
    }

    void cargarFicha();

    return () => {
      vigente = false;
    };
  }, [ejecutarConAuth, idFicha]);

  const cargarMisInscripciones = useCallback(async () => {
    const consulta = ++consultaInscripcionesRef.current;
    setCargandoInscripciones(true);
    setErrorInscripciones("");

    try {
      const lista = await ejecutarConAuth(listarMisInscripciones);
      if (consulta !== consultaInscripcionesRef.current) return;
      if (!Array.isArray(lista))
        throw new Error("Respuesta de inscripciones inválida.");

      setInscripciones(lista);
      setHoraConsultaInscripciones(Date.now());
    } catch {
      if (consulta !== consultaInscripcionesRef.current) return;
      setErrorInscripciones(
        "No se pudieron cargar tus inscripciones. Inténtalo nuevamente.",
      );
    } finally {
      if (consulta === consultaInscripcionesRef.current) {
        setCargandoInscripciones(false);
      }
    }
  }, [ejecutarConAuth]);

  useEffect(() => {
    let activa = true;
    queueMicrotask(() => {
      if (activa) void cargarMisInscripciones();
    });
    return () => {
      activa = false;
      consultaInscripcionesRef.current += 1;
    };
  }, [cargarMisInscripciones]);

  const cargarDatosIniciales = useCallback(
    async ({ usarCercania = false, comunaParam = "", signal } = {}) => {
      ultimaConsultaCatalogo.current = { usarCercania, comunaParam };
      setCargando(true);
      setMensajeError("");

      try {
        const [listaCategorias, listaActividades] = await Promise.all([
          obtenerCatalogoCategorias().catch(() => []),
          usarCercania
            ? ejecutarConAuth((tk) =>
                buscarActividadesCercanas(tk, {
                  latitud: Number(latitud),
                  longitud: Number(longitud),
                  radio_km: Number(radioKm) || 10,
                  ...(comunaParam.trim() ? { comuna: comunaParam.trim() } : {}),
                }),
              )
            : ejecutarConAuth((tk) =>
                listarActividades(tk, { comuna: comunaParam }),
              ),
        ]);

        if (signal?.aborted) return;

        setFiltroAplicado({ comuna: comunaParam.trim(), cercania: usarCercania });
        setCategorias(Array.isArray(listaCategorias) ? listaCategorias : []);
        setActividades(Array.isArray(listaActividades) ? listaActividades : []);
      } catch (error) {
        if (signal?.aborted) return;
        setMensajeError(
          error instanceof TypeError
            ? "No pudimos conectarnos. Puedes volver a intentarlo."
            : error.message || "No se pudieron cargar las actividades.",
        );
      } finally {
        if (!signal?.aborted) {
          setCargando(false);
        }
      }
    },
    [ejecutarConAuth, latitud, longitud, radioKm],
  );

  useEffect(() => {
    const carga = new AbortController();

    queueMicrotask(() => {
      if (!carga.signal.aborted) {
        void cargarDatosIniciales({ signal: carga.signal });
      }
    });

    return () => carga.abort();
  }, [cargarDatosIniciales]);

  function ajustarCupoLocal(actividadId, delta) {
    function actualizarCupo(act) {
      if (!act || String(act.id) !== String(actividadId)) return act;

      const total = Number(act.cupos?.total ?? 0);
      const disponible = Number(act.cupos?.disponible ?? 0);
      const siguienteDisponible = Math.max(
        0,
        Math.min(total, disponible + delta),
      );

      return {
        ...act,
        cupos: {
          ...act.cupos,
          disponible: siguienteDisponible,
          sin_cupos: siguienteDisponible <= 0,
        },
      };
    }

    setActividades((prev) => prev.map(actualizarCupo));
    setDetalleInscripcion(actualizarCupo);
  }

  async function manejarInscribirse(actividad) {
    if (!actividad?.id || actividadEnProcesoId) return;

    setActividadEnProcesoId(String(actividad.id));
    setMensajeAccion("");
    setErrorAccion(false);
    setResultadoInscripcion(null);

    try {
      const resp = await ejecutarConAuth((tk) =>
        inscribirActividad(tk, actividad.id),
      );
      void cargarMisInscripciones();
      ajustarCupoLocal(actividad.id, -1);

      const tituloAct = resp?.actividad_resumen?.titulo || actividad.titulo;
      const fechaAct = formatearFechaHora(
        resp?.actividad_resumen?.fecha_inicio || actividad?.horario?.inicio,
        actividad?.horario?.fin,
      );
      const comunaAct =
        resp?.actividad_resumen?.comuna ||
        actividad?.ubicacion?.comuna ||
        "Modalidad online";

      setResultadoInscripcion({
        tipo: "exito",
        role: "status",
        icono: "exito",
        titulo: `¡Listo! Quedaste inscrito en «${tituloAct}»`,
        detalle: `Fecha: ${fechaAct} · Comuna: ${comunaAct}`,
        actividadId: String(actividad.id),
      });
    } catch (error) {
      const detalleBackend =
        typeof error?.datos?.detail === "string"
          ? error.datos.detail.trim()
          : (error?.message || "").trim();

      const esRedOTiempoEspera =
        error instanceof TypeError ||
        error?.name === "AbortError" ||
        error?.name === "TimeoutError" ||
        !error?.status ||
        detalleBackend.toLowerCase().includes("failed to fetch") ||
        detalleBackend.toLowerCase().includes("network") ||
        detalleBackend.toLowerCase().includes("timeout");

      if (esRedOTiempoEspera) {
        void cargarMisInscripciones();
        setResultadoInscripcion({
          tipo: "red",
          role: "alert",
          icono: "alerta",
          titulo:
            "No pudimos confirmar tu inscripción. Revisa «Mis inscripciones» antes de intentarlo de nuevo",
          detalle: "",
          actividadId: String(actividad.id),
        });
        return;
      }

      if (error.status === 409) {
        if (detalleBackend.toLowerCase().includes("ya estás inscrito")) {
          void cargarMisInscripciones();
          setResultadoInscripcion({
            tipo: "ya_inscrito",
            role: "status",
            icono: "info",
            titulo: "Ya estás inscrito en esta actividad",
            detalle: detalleBackend,
            actividadId: String(actividad.id),
          });
          return;
        }

        ajustarCupoLocal(
          actividad.id,
          -Number(actividad?.cupos?.disponible ?? 0),
        );
        setResultadoInscripcion({
          tipo: "sin_cupos",
          role: "alert",
          icono: "cerrar",
          titulo: "No quedan cupos disponibles",
          detalle: detalleBackend,
          actividadId: String(actividad.id),
        });
        return;
      }

      setResultadoInscripcion({
        tipo: "error_estado",
        role: "alert",
        icono: "alerta",
        titulo:
          detalleBackend ||
          (error.status === 404
            ? "La actividad no fue encontrada."
            : "La actividad no está disponible para inscripción."),
        detalle: "",
        actividadId: String(actividad.id),
      });
    } finally {
      setActividadEnProcesoId(null);
    }
  }

  async function manejarCancelarInscripcion(actividad) {
    if (!actividad?.id || actividadEnProcesoId) return;

    const idStr = String(actividad.id);
    setActividadEnProcesoId(idStr);
    setMensajeAccion("");
    setErrorAccion(false);

    try {
      await ejecutarConAuth((tk) =>
        cancelarInscripcionActividad(tk, actividad.id),
      );
      void cargarMisInscripciones();
      ajustarCupoLocal(actividad.id, 1);

      if (resultadoInscripcion?.actividadId === idStr) {
        setResultadoInscripcion(null);
      }

      setErrorAccion(false);
      setMensajeAccion(
        `¡Listo! Cancelaste tu inscripción en «${actividad.titulo}» y tu cupo quedó liberado.`,
      );
      cerrarDialogoCancelacion();
    } catch (error) {
      const detalleBackend =
        typeof error?.datos?.detail === "string"
          ? error.datos.detail.trim()
          : (error?.message || "").trim();
      cerrarDialogoCancelacion();

      if (error?.status === 404) {
        void cargarMisInscripciones();
        setErrorAccion(true);
        setMensajeAccion(detalleBackend || "No tienes una inscripción activa");
        return;
      }

      setErrorAccion(true);
      setMensajeAccion(detalleBackend || "No se pudo cancelar la inscripción.");
    } finally {
      setActividadEnProcesoId(null);
    }
  }

  async function manejarBloquearActividad(evento, actividad) {
    evento.preventDefault();

    if (perfil?.rol !== "admin" || actividad?.estado !== "publicada" || actividadEnProcesoId) {
      return;
    }

    const motivo = String(new FormData(evento.currentTarget).get("motivo") ?? "").trim();
    if (motivo.length < 5 || motivo.length > 1000) {
      setErrorAccion(true);
      setMensajeAccion("Escribe un motivo de entre 5 y 1.000 caracteres.");
      return;
    }

    if (!window.confirm("¿Confirmas bloquear esta actividad? Su chat quedará en solo lectura.")) {
      return;
    }

    const id = String(actividad.id);
    setActividadEnProcesoId(id);
    setErrorAccion(false);
    setMensajeAccion("");

    try {
      const actualizada = await ejecutarConAuth((token) =>
        bloquearActividadAdmin(token, id, motivo),
      );
      setDetalleInscripcion((anterior) =>
        String(anterior?.id) === id ? { ...anterior, ...actualizada } : anterior,
      );
      setActividades((anteriores) =>
        anteriores.filter((item) => String(item.id) !== id),
      );
      setMensajeAccion("Actividad bloqueada.");
    } catch (error) {
      setErrorAccion(true);
      setMensajeAccion(error.message || "No se pudo bloquear la actividad.");
    } finally {
      setActividadEnProcesoId(null);
    }
  }

  async function manejarCancelarActividad(actividad) {
    if (!actividad?.id || actividadEnProcesoId) return;

    setActividadEnProcesoId(String(actividad.id));
    setMensajeAccion("");
    setErrorAccion(false);
    setResultadoInscripcion(null);

    try {
      await ejecutarConAuth((tk) =>
        actualizarActividad(tk, actividad.id, { estado: "cancelada" }),
      );
      void cargarMisInscripciones();
      setActividades((prev) =>
        prev.filter((item) => String(item.id) !== String(actividad.id)),
      );
      if (String(actividadDetalleId) === String(actividad.id)) {
        setActividadDetalleId(null);
      }
      setConfirmandoCancelarActividadId(null);
      setErrorAccion(false);
      setMensajeAccion(
        `La actividad «${actividad.titulo}» fue cancelada y se notificó a los inscritos.`,
      );
    } catch (error) {
      setErrorAccion(true);
      setMensajeAccion(error?.message || "No se pudo cancelar la actividad.");
    } finally {
      setActividadEnProcesoId(null);
    }
  }

  function solicitarGpsNavegador() {
    setEstadoUbicacion("");
    if (!navigator.geolocation) {
      setEstadoUbicacion(
        "Tu navegador no soporta geolocalización; puedes ingresar coordenadas manualmente.",
      );
      return;
    }

    setEstadoUbicacion("Obteniendo ubicación…");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const lat = pos.coords.latitude.toFixed(6);
        const lng = pos.coords.longitude.toFixed(6);
        setLatitud(lat);
        setLongitud(lng);
        setModoCercania(true);
        setEstadoUbicacion("Ubicación GPS obtenida.");
      },
      () => {
        setEstadoUbicacion(
          "No se obtuvo permiso GPS; puedes usar las coordenadas indicadas.",
        );
      },
    );
  }

  async function manejarAplicarFiltros(e) {
    e.preventDefault();
    await cargarDatosIniciales({
      usarCercania: modoCercania,
      comunaParam: comunaFiltro,
    });
  }

  function limpiarFiltros() {
    setBusqueda("");
    setCategoriaSeleccionada("todas");
    setComunaFiltro("");
    setModoCercania(false);
    setEstadoUbicacion("");
    setMensajeAccion("");
    setErrorAccion(false);
    setResultadoInscripcion(null);
    cargarDatosIniciales({ usarCercania: false, comunaParam: "" });
  }

  const actividadesFiltradas = useMemo(() => {
    const aguja = busqueda.trim().toLowerCase();

    const filtradas = actividades.filter((act) => {
      const catId = String(act?.clasificacion?.categoria?.taxonomia_id || "");
      const catNombre = String(act?.clasificacion?.categoria?.nombre || "");

      if (
        categoriaSeleccionada !== "todas" &&
        catId !== categoriaSeleccionada &&
        catNombre.toLowerCase() !== categoriaSeleccionada.toLowerCase()
      ) {
        return false;
      }

      if (!aguja) return true;

      const camposTexto = [
        act?.titulo,
        act?.descripcion,
        act?.ubicacion?.comuna,
        act?.ubicacion?.direccion_privada,
        act?.creador?.nombre_mostrar,
        catNombre,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();

      return camposTexto.includes(aguja);
    });

    const ordenadas = [...filtradas];
    if (orden === "cercanas") {
      ordenadas.sort(
        (a, b) =>
          (a?.distancia_aprox_km ?? Number.POSITIVE_INFINITY) -
          (b?.distancia_aprox_km ?? Number.POSITIVE_INFINITY),
      );
    } else if (orden === "cupos") {
      ordenadas.sort(
        (a, b) =>
          Number(b?.cupos?.disponible ?? 0) - Number(a?.cupos?.disponible ?? 0),
      );
    } else {
      ordenadas.sort(
        (a, b) =>
          new Date(a?.horario?.inicio || 0) - new Date(b?.horario?.inicio || 0),
      );
    }

    return ordenadas;
  }, [actividades, busqueda, categoriaSeleccionada, orden]);

  const actividadDetalle = useMemo(
    () =>
      actividades.find(
        (act) => String(act.id) === String(actividadDetalleId),
      ) ||
      (String(detalleInscripcion?.id) === actividadDetalleId
        ? detalleInscripcion
        : null),
    [actividades, actividadDetalleId, detalleInscripcion],
  );

  const proximasInscripciones = inscripciones.filter(
    (inscripcion) =>
      inscripcion.estado === "confirmada" &&
      Date.parse(inscripcion.actividad_resumen?.fecha_inicio) >
        horaConsultaInscripciones,
  );
  const idsProximas = new Set(
    proximasInscripciones.map((inscripcion) => inscripcion.id),
  );
  const gruposInscripciones = [
    { titulo: "Próximas", filas: proximasInscripciones, permiteCancelar: true },
    {
      titulo: "Historial",
      filas: inscripciones.filter(
        (inscripcion) => !idsProximas.has(inscripcion.id),
      ),
      permiteCancelar: false,
    },
  ].filter(({ filas }) => filas.length > 0);

  function renderBarraInferior() {
    return (
      <nav className="app-bottom-nav" aria-label="Navegación principal">
        <button
          type="button"
          className={`app-bottom-nav__btn ${
            !soloMisInscripciones && !actividadDetalle
              ? "app-bottom-nav__btn--activa"
              : ""
          }`}
          onClick={() => {
            setActividadDetalleId(null);
            if (soloMisInscripciones || idFicha) navegar("/actividades");
          }}
        >
          <IconoSilueta nombre="explorar" />
          <span>Explorar</span>
        </button>

        <button
          type="button"
          className={`app-bottom-nav__btn ${
            soloMisInscripciones ? "app-bottom-nav__btn--activa" : ""
          }`}
          onClick={() => {
            setActividadDetalleId(null);
            if (!soloMisInscripciones) navegar("/mis-inscripciones");
          }}
        >
          <IconoSilueta nombre="inscritas" />
          <span>Inscritas ({inscritasIds.length})</span>
        </button>

        {puedePublicar && typeof onIrACrear === "function" && (
          <button
            type="button"
            className="app-bottom-nav__btn"
            onClick={onIrACrear}
          >
            <IconoSilueta nombre="publicar" />
            <span>Publicar</span>
          </button>
        )}

        {typeof onIrAPerfil === "function" && (
          <button
            type="button"
            className="app-bottom-nav__btn"
            onClick={onIrAPerfil}
          >
            <IconoSilueta nombre="perfil" />
            <span>Perfil</span>
          </button>
        )}
      </nav>
    );
  }

  function renderDialogoConfirmacionCancelacion() {
    const ocupada =
      actividadACancelarInscripcion &&
      actividadEnProcesoId === String(actividadACancelarInscripcion.id);

    return (
      <dialog
        ref={dialogCancelarRef}
        aria-labelledby="titulo-confirmar-cancelar"
        onCancel={(e) => {
          e.preventDefault();
          if (!ocupada) {
            cerrarDialogoCancelacion();
          }
        }}
        style={{
          maxWidth: "380px",
          width: "calc(100% - 32px)",
          borderRadius: "20px",
          border: "1px solid #ced8cf",
          background: "#fffefa",
          color: "#172526",
          padding: "20px",
        }}
      >
        <div className="perfil-bloque-stack" style={{ marginTop: 0 }}>
          <h2 id="titulo-confirmar-cancelar" className="tarjeta-titulo">
            ¿Seguro que quieres liberar tu cupo?
          </h2>
          {actividadACancelarInscripcion && (
            <p className="tarjeta-subtitulo" style={{ margin: 0 }}>
              Actividad: {actividadACancelarInscripcion.titulo}. No tiene
              penalización y podrás volver a inscribirte si quedan cupos.
            </p>
          )}
          <div className="form-acciones">
            <button
              ref={botonNoCancelarRef}
              type="button"
              className="btn-secondary"
              disabled={ocupada}
              onClick={cerrarDialogoCancelacion}
            >
              No
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={ocupada || !actividadACancelarInscripcion}
              onClick={() =>
                actividadACancelarInscripcion &&
                manejarCancelarInscripcion(actividadACancelarInscripcion)
              }
            >
              {ocupada ? "Cancelando…" : "Sí, cancelar"}
            </button>
          </div>
        </div>
      </dialog>
    );
  }

  function renderResultadoInscripcion() {
    const esAlerta = resultadoInscripcion?.role === "alert";
    const mostrarBotonChat =
      resultadoInscripcion?.tipo === "exito" &&
      inscritasIds.includes(String(resultadoInscripcion?.actividadId));

    return (
      <dialog
        ref={dialogResultadoRef}
        aria-labelledby="titulo-popup-inscripcion"
        onCancel={(e) => {
          e.preventDefault();
          cerrarDialogoResultado();
        }}
        style={{
          maxWidth: "400px",
          width: "calc(100% - 32px)",
          borderRadius: "20px",
          border: "1px solid #ced8cf",
          background: "#fffefa",
          color: "#172526",
          padding: "20px",
        }}
      >
        {resultadoInscripcion && (
          <div
            role={resultadoInscripcion.role}
            className={
              esAlerta ? "perfil-alerta-error" : "perfil-alerta-estado"
            }
            style={{ display: "grid", gap: "10px" }}
          >
            <div className="popup-encabezado">
              <IconoSilueta nombre={resultadoInscripcion.icono} tamano={20} />
              <h2
                id="titulo-popup-inscripcion"
                className="tarjeta-titulo"
                style={{ margin: 0, color: "inherit" }}
              >
                {resultadoInscripcion.titulo}
              </h2>
            </div>

            {resultadoInscripcion.detalle && (
              <p style={{ margin: 0 }}>{resultadoInscripcion.detalle}</p>
            )}

            {resultadoInscripcion.tipo === "exito" && (
              <div className="form-acciones" style={{ marginTop: "4px" }}>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    setActividadDetalleId(null);
                    cerrarDialogoResultado();
                    if (!soloMisInscripciones) navegar("/mis-inscripciones");
                  }}
                >
                  Ver mis inscripciones
                </button>
                {mostrarBotonChat && (
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      const id = String(resultadoInscripcion.actividadId);
                      cerrarDialogoResultado();
                      navegar(`/actividades/${encodeURIComponent(id)}/chat`);
                    }}
                  >
                    Ir al chat
                  </button>
                )}
              </div>
            )}

            {resultadoInscripcion.tipo === "sin_cupos" && (
              <div className="form-acciones" style={{ marginTop: "4px" }}>
                <button
                  ref={botonCerrarResultadoRef}
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setActividadDetalleId(null);
                    cerrarDialogoResultado();
                  }}
                >
                  Volver al catálogo
                </button>
              </div>
            )}

            {resultadoInscripcion.tipo !== "sin_cupos" && (
              <div className="form-acciones" style={{ marginTop: "4px" }}>
                <button
                  ref={botonCerrarResultadoRef}
                  type="button"
                  className="btn-secondary"
                  onClick={cerrarDialogoResultado}
                >
                  Cerrar
                </button>
              </div>
            )}
          </div>
        )}
      </dialog>
    );
  }

  function renderControlesInscripcion(act) {
    if (act.estado === "bloqueada") {
      return <p role="status">Esta actividad está bloqueada.</p>;
    }

    const idStr = String(act.id);
    const yaInscrito = inscritasIds.includes(idStr);
    const esCreador =
      perfil?.id &&
      act?.creador?.usuario_id &&
      String(act.creador.usuario_id) === String(perfil.id);
    const disponibles = Number(act?.cupos?.disponible ?? 0);
    const sinCupos = Boolean(act?.cupos?.sin_cupos) || disponibles <= 0;
    const ocupada = actividadEnProcesoId === idStr;

    if (esCreador) {
      const cancelandoEsta = confirmandoCancelarActividadId === idStr;

      if (cancelandoEsta) {
        return (
          <div className="perfil-bloque-stack" style={{ marginTop: "12px" }}>
            <p className="perfil-alerta-estado" role="status">
              ¿Confirmas cancelar la actividad «{act.titulo}»? Se cancelarán las
              inscripciones activas y se notificará a los participantes.
            </p>
            <div className="form-acciones">
              <button
                type="button"
                className="btn-primary"
                disabled={ocupada}
                onClick={() => manejarCancelarActividad(act)}
              >
                {ocupada ? "Cancelando…" : "Confirmar cancelación de actividad"}
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={ocupada}
                onClick={() => setConfirmandoCancelarActividadId(null)}
              >
                Volver
              </button>
            </div>
          </div>
        );
      }

      return (
        <div className="form-acciones" style={{ marginTop: "12px" }}>
          <span className="badge-rol">Tu actividad</span>
          <button
            type="button"
            className="btn-secondary"
            disabled={ocupada}
            onClick={() => {
              setMensajeAccion("");
              setErrorAccion(false);
              setConfirmandoCancelarActividadId(idStr);
            }}
          >
            Cancelar actividad
          </button>
        </div>
      );
    }

    if (cargandoInscripciones || errorInscripciones) {
      return (
        <div className="form-acciones" style={{ marginTop: "12px" }}>
          <span role="status">
            {errorInscripciones || "Consultando tu inscripción…"}
          </span>
          {errorInscripciones && (
            <button
              type="button"
              className="btn-secondary"
              onClick={cargarMisInscripciones}
            >
              Reintentar
            </button>
          )}
        </div>
      );
    }

    if (yaInscrito) {
      return (
        <div className="form-acciones" style={{ marginTop: "12px" }}>
          <span className="badge-rol">Inscrito</span>
          <button
            type="button"
            className="btn-secondary"
            disabled={ocupada}
            onClick={(e) => {
              disparadorCancelarRef.current = e.currentTarget;
              setMensajeAccion("");
              setErrorAccion(false);
              setActividadACancelarInscripcion(act);
            }}
          >
            Cancelar inscripción
          </button>
        </div>
      );
    }

    if (sinCupos) {
      return (
        <div className="perfil-bloque-stack" style={{ marginTop: "12px" }}>
          <p className="perfil-alerta-error" role="status">
            No quedan cupos disponibles
          </p>
        </div>
      );
    }

    return (
      <div className="form-acciones" style={{ marginTop: "12px" }}>
        <button
          type="button"
          className="btn-primary"
          disabled={ocupada}
          onClick={() => manejarInscribirse(act)}
        >
          {ocupada ? "Inscribiendo…" : "Inscribirme"}
        </button>
      </div>
    );
  }
  if (idFicha && !actividadDetalle) {
    return (
      <main className="perfil-tarjeta">
        <p role={errorFicha ? "alert" : "status"}>
          {errorFicha || "Cargando la ficha…"}
        </p>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => navegar("/actividades")}
        >
          Volver al catálogo
        </button>
      </main>
    );
  }

  if (actividadDetalle) {
    const idActividadFicha = String(actividadDetalle.id);
    const idCreadorFicha = actividadDetalle.creador?.usuario_id;
    const puedeReportarActividad =
      Boolean(perfil?.id && idCreadorFicha) &&
      String(perfil.id) !== String(idCreadorFicha);
    const disponibles = Number(actividadDetalle?.cupos?.disponible ?? 0);
    const total = Number(actividadDetalle?.cupos?.total ?? 0);
    const sinCupos =
      Boolean(actividadDetalle?.cupos?.sin_cupos) || disponibles <= 0;
    const nivelEsfuerzo =
      actividadDetalle?.clasificacion?.nivel_esfuerzo?.nombre || "No informado";
    const condicionesAccesibilidad = Array.isArray(
      actividadDetalle?.clasificacion?.accesibilidad,
    )
      ? actividadDetalle.clasificacion.accesibilidad
      : [];

    return (
      <main className="perfil-pagina">
        {renderDialogoConfirmacionCancelacion()}
        {renderResultadoInscripcion()}
        <div className="perfil-contenedor catalogo-contenedor">
          <header className="perfil-cabecera">
            <div className="perfil-cabecera-top">
              <div>
                <h1>Detalle de actividad</h1>
                <p>Revisa la información y gestiona tu cupo.</p>
              </div>
              <div className="perfil-cabecera-acciones">
                <button
                  type="button"
                  className="perfil-btn-mini"
                  onClick={() => {
                    setActividadDetalleId(null);
                    setConfirmandoCancelarActividadId(null);
                    setResultadoInscripcion(null);
                    if (idFicha) navegar(rutaRegresoFicha);
                  }}
                >
                  Volver
                </button>
              </div>
            </div>
          </header>

          {(avisoExterno || mensajeAccion) && (
            <p
              role={errorAccion ? "alert" : "status"}
              className={
                errorAccion ? "perfil-alerta-error" : "perfil-alerta-estado"
              }
            >
              {mensajeAccion || avisoExterno}
            </p>
          )}

          <article className="perfil-tarjeta">
            <img
              src={obtenerImagenActividad(actividadDetalle)}
              alt={actividadDetalle?.titulo || "Actividad comunitaria"}
              className="tarjeta-actividad-portada"
            />

            <div className="tarjeta-actividad-meta">
              {actividadDetalle?.clasificacion?.categoria?.nombre && (
                <span className="badge-rol">
                  {actividadDetalle.clasificacion.categoria.nombre}
                </span>
              )}
              <span className="perfil-ubicacion">
                {formatearCosto(actividadDetalle?.costo)}
              </span>
            </div>

            <h2 className="tarjeta-titulo">{actividadDetalle.titulo}</h2>
            <p className="tarjeta-subtitulo">{actividadDetalle.descripcion}</p>

            <div className="info-row">
              <p className="info-label">Horario</p>
              <p className="info-valor">
                {formatearFechaHora(
                  actividadDetalle?.horario?.inicio,
                  actividadDetalle?.horario?.fin,
                )}
              </p>
            </div>

            {actividadDetalle?.horario?.duracion_minutos > 0 && (
              <div className="info-row">
                <p className="info-label">Duración</p>
                <p className="info-valor">
                  {actividadDetalle.horario.duracion_minutos} minutos
                </p>
              </div>
            )}

            <div className="info-row">
              <p className="info-label">Lugar</p>
              <p className="info-valor">
                {actividadDetalle?.ubicacion?.comuna || "Modalidad online"}
              </p>
            </div>

            <div className="info-row">
              <p className="info-label">Cupos</p>
              <p className="info-valor">
                {sinCupos
                  ? `Sin cupos (${total} total)`
                  : `${disponibles} de ${total} disponibles`}
              </p>
            </div>

            {actividadDetalle?.creador?.nombre_mostrar && (
              <div className="info-row">
                <p className="info-label">Organiza</p>
                <p className="info-valor">
                  {actividadDetalle.creador.nombre_mostrar}
                </p>
                <details
                  key={idActividadFicha}
                  className="perfil-organizador-resumen"
                >
                  <summary>Ver perfil de quien organiza</summary>
                  <p>
                    <strong>Nombre público:</strong>{" "}
                    {actividadDetalle.creador.nombre_mostrar}
                  </p>
                  {actividadDetalle.creador.tipo_cuenta && (
                    <p>
                      Tipo de cuenta: {actividadDetalle.creador.tipo_cuenta}
                    </p>
                  )}

                  {puedeReportarActividad && (
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() =>
                        setObjetivoReporteFicha({
                          fichaId: idActividadFicha,
                          datos: {
                            tipo: "usuario",
                            elemento_id: String(idCreadorFicha),
                          },
                        })
                      }
                    >
                      Reportar perfil
                    </button>
                  )}
                </details>
              </div>
            )}

            <section
              aria-labelledby="titulo-accesibilidad-esfuerzo"
              className="aviso-privacidad-caja"
              style={{ display: "grid", gap: "8px" }}
            >
              <h3 id="titulo-accesibilidad-esfuerzo" className="tarjeta-titulo">
                Accesibilidad y esfuerzo
              </h3>

              <div className="info-row" style={{ padding: "4px 0" }}>
                <p className="info-label">Esfuerzo físico</p>
                <p className="info-valor">{nivelEsfuerzo}</p>
              </div>

              <div>
                <p className="info-label" style={{ marginBottom: "6px" }}>
                  Condiciones de accesibilidad
                </p>
                {condicionesAccesibilidad.length > 0 ? (
                  <ul className="habilidades-lista">
                    {condicionesAccesibilidad.map((cond, i) => (
                      <li
                        key={cond?.taxonomia_id || i}
                        className="habilidad-pill"
                      >
                        <span>{cond?.nombre || ""}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="tarjeta-subtitulo" style={{ margin: 0 }}>
                    Quien organiza no informó condiciones de accesibilidad
                  </p>
                )}
              </div>
            </section>

            {renderControlesInscripcion(actividadDetalle)}

            {perfil?.rol === "admin" && actividadDetalle.estado === "publicada" && (
              <details key={actividadDetalle.id}>
                <summary>Bloquear actividad</summary>
                <form onSubmit={(evento) => manejarBloquearActividad(evento, actividadDetalle)}>
                  <fieldset disabled={Boolean(actividadEnProcesoId)}>
                    <label htmlFor="motivo-bloqueo-actividad">Motivo del bloqueo</label>
                    <textarea
                      id="motivo-bloqueo-actividad"
                      name="motivo"
                      minLength={5}
                      maxLength={1000}
                      required
                    />
                    <button type="submit" className="btn-secondary">
                      {actividadEnProcesoId ? "Procesando…" : "Bloquear actividad"}
                    </button>
                  </fieldset>
                </form>
              </details>
            )}
            {puedeReportarActividad && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() =>
                  setObjetivoReporteFicha({
                    fichaId: idActividadFicha,
                    datos: {
                      tipo: "actividad",
                      elemento_id: idActividadFicha,
                    },
                  })
                }
              >
                Reportar actividad
              </button>
            )}
            {puedeReportarActividad &&
              objetivoReporteFicha?.fichaId === idActividadFicha && (
                <DialogoReporte
                  objetivo={objetivoReporteFicha.datos}
                  onCerrar={() => setObjetivoReporteFicha(null)}
                />
              )}
            {(inscritasIds.includes(String(actividadDetalle.id)) ||
              (perfil?.id &&
                String(perfil.id) ===
                  String(actividadDetalle.creador?.usuario_id))) && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() =>
                  navegar(
                    `/actividades/${encodeURIComponent(String(actividadDetalle.id))}/chat`,
                  )
                }
              >
                Ir al chat
              </button>
            )}
          </article>
        </div>
        {renderBarraInferior()}
      </main>
    );
  }

  return (
    <main className="perfil-pagina">
      {renderDialogoConfirmacionCancelacion()}
      {renderResultadoInscripcion()}
      <div className="perfil-contenedor catalogo-contenedor">
        <header className="perfil-cabecera">
          <div className="perfil-cabecera-top">
            <div>
              <h1>
                {soloMisInscripciones ? "Mis inscripciones" : "Actividades"}
              </h1>
              <p>Hola, {perfil?.nombre_mostrar || "participante"}.</p>
            </div>
            <div className="perfil-cabecera-acciones">
              {typeof onCerrarSesion === "function" && (
                <button
                  type="button"
                  className="perfil-btn-mini perfil-btn-salir"
                  onClick={onCerrarSesion}
                >
                  Cerrar sesión
                </button>
              )}
            </div>
          </div>
          {!soloMisInscripciones && perfil?.rol === "admin" && (
            <button
              type="button"
              className="perfil-btn-mini catalogo-acceso-admin"
              onClick={() => navegar("/admin-panel")}
            >
              Panel de administración
            </button>
          )}
        </header>

        {(avisoExterno || mensajeAccion) && (
          <p
            role={errorAccion ? "alert" : "status"}
            className={
              errorAccion ? "perfil-alerta-error" : "perfil-alerta-estado"
            }
          >
            {mensajeAccion || avisoExterno}
          </p>
        )}

        {soloMisInscripciones ? (
          cargandoInscripciones ? (
            <section className="perfil-tarjeta" aria-busy="true">
              <p className="tarjeta-subtitulo" role="status">
                Cargando tus inscripciones…
              </p>
            </section>
          ) : errorInscripciones ? (
            <section className="perfil-tarjeta">
              <p className="perfil-alerta-error" role="alert">
                {errorInscripciones}
              </p>
              <button
                type="button"
                className="btn-secondary"
                onClick={cargarMisInscripciones}
              >
                Reintentar
              </button>
            </section>
          ) : inscripciones.length === 0 ? (
            <section className="perfil-tarjeta">
              <h2 className="tarjeta-titulo">Aún no tienes inscripciones</h2>
              <p className="tarjeta-subtitulo">
                Explora el catálogo e inscríbete en alguna actividad disponible.
              </p>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => navegar("/actividades")}
              >
                Ver catálogo
              </button>
            </section>
          ) : (
            <div className="perfil-bloque-stack">
              {gruposInscripciones.map(({ titulo, filas, permiteCancelar }) => (
                <section key={titulo}>
                  <h2 className="tarjeta-titulo">{titulo}</h2>
                  <div className="catalogo-grid">
                    {filas.map((inscripcion) => {
                      const id = String(inscripcion.actividad_id);
                      const resumen = inscripcion.actividad_resumen;
                      const tituloActividad =
                        resumen?.titulo || "Actividad comunitaria";

                      return (
                        <article
                          key={inscripcion.id}
                          className="perfil-tarjeta inscripcion-resumen-card"
                        >
                          <div className="inscripcion-resumen-top">
                            <div>
                              <span className="badge-rol">
                                {inscripcion.estado === "confirmada"
                                  ? "Inscripción confirmada"
                                  : "Inscripción cancelada"}
                              </span>
                              <h3
                                className="tarjeta-titulo"
                                style={{ marginTop: "4px" }}
                              >
                                {tituloActividad}
                              </h3>
                            </div>
                            <button
                              type="button"
                              className="perfil-btn-mini"
                              onClick={() =>
                                navegar(
                                  `/actividades/${encodeURIComponent(id)}`,
                                  {
                                    state: { desde: "/mis-inscripciones" },
                                  },
                                )
                              }
                            >
                              Ver ficha
                            </button>
                          </div>
                          <p
                            className="tarjeta-subtitulo"
                            style={{ margin: 0 }}
                          >
                            {formatearFechaHora(resumen?.fecha_inicio)} ·{" "}
                            {resumen?.comuna || "Modalidad online"}
                          </p>
                          {inscripcion.estado === "confirmada" && (
                            <button
                              type="button"
                              className="btn-secondary"
                              onClick={() =>
                                navegar(
                                  `/actividades/${encodeURIComponent(id)}/chat`,
                                )
                              }
                            >
                              Ir al chat
                            </button>
                          )}
                          {permiteCancelar && (
                            <button
                              type="button"
                              className="btn-secondary"
                              disabled={Boolean(actividadEnProcesoId)}
                              onClick={(e) => {
                                disparadorCancelarRef.current = e.currentTarget;
                                setMensajeAccion("");
                                setErrorAccion(false);
                                setActividadACancelarInscripcion({
                                  id,
                                  titulo: tituloActividad,
                                });
                              }}
                            >
                              Cancelar inscripción
                            </button>
                          )}
                        </article>
                      );
                    })}
                  </div>
                </section>
              ))}
            </div>
          )
        ) : (
          <>
            <details className="perfil-tarjeta">
              <summary>Filtros de actividades</summary>
              <form
                onSubmit={manejarAplicarFiltros}
                className="perfil-bloque-stack"
              >
                <div className="form-field">
                  <label htmlFor="buscar-actividad">Buscar actividades</label>
                  <input
                    id="buscar-actividad"
                    type="search"
                    placeholder="Ej.: tejido, huerto, ajedrez…"
                    value={busqueda}
                    onChange={(e) => setBusqueda(e.target.value)}
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="filtro-comuna">Comuna (opcional)</label>
                  <input
                    id="filtro-comuna"
                    type="text"
                    placeholder="Ej.: Ñuñoa, Santiago, La Florida"
                    value={comunaFiltro}
                    onChange={(e) => setComunaFiltro(e.target.value)}
                  />
                </div>

                <div className="form-field">
                  <span className="info-label">Categoría</span>
                  <div className="habilidades-lista">
                    <button
                      type="button"
                      className={
                        categoriaSeleccionada === "todas"
                          ? "habilidad-pill"
                          : "perfil-btn-mini"
                      }
                      onClick={() => setCategoriaSeleccionada("todas")}
                    >
                      Todas
                    </button>
                    {categorias.map((cat) => {
                      const activa = categoriaSeleccionada === String(cat.id);
                      return (
                        <button
                          key={cat.id}
                          type="button"
                          className={
                            activa ? "habilidad-pill" : "perfil-btn-mini"
                          }
                          onClick={() =>
                            setCategoriaSeleccionada(String(cat.id))
                          }
                        >
                          {cat.nombre}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="form-field">
                  <label
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "8px",
                      cursor: "pointer",
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={modoCercania}
                      onChange={(e) => setModoCercania(e.target.checked)}
                      style={{ width: "auto", minHeight: "auto" }}
                    />
                    Buscar por cercanía (GPS / coordenadas)
                  </label>
                </div>

                {modoCercania && (
                  <div className="perfil-bloque-stack">
                    <div className="form-acciones">
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={solicitarGpsNavegador}
                      >
                        Usar mi ubicación GPS
                      </button>
                    </div>
                    {estadoUbicacion && (
                      <p className="perfil-alerta-estado" role="status">
                        {estadoUbicacion}
                      </p>
                    )}
                    <div className="campos-dos-columnas">
                      <div className="form-field">
                        <label htmlFor="gps-lat">Latitud</label>
                        <input
                          id="gps-lat"
                          type="number"
                          step="any"
                          value={latitud}
                          onChange={(e) => setLatitud(e.target.value)}
                          required
                        />
                      </div>
                      <div className="form-field">
                        <label htmlFor="gps-lng">Longitud</label>
                        <input
                          id="gps-lng"
                          type="number"
                          step="any"
                          value={longitud}
                          onChange={(e) => setLongitud(e.target.value)}
                          required
                        />
                      </div>
                    </div>
                    <div className="form-field">
                      <label htmlFor="gps-radio">Radio máximo (km)</label>
                      <input
                        id="gps-radio"
                        type="number"
                        min="0.5"
                        max="100"
                        step="0.5"
                        value={radioKm}
                        onChange={(e) => setRadioKm(e.target.value)}
                        required
                      />
                    </div>
                  </div>
                )}

                <div className="form-field">
                  <label htmlFor="orden-actividades">Ordenar por</label>
                  <select
                    id="orden-actividades"
                    className="perfil-select"
                    value={orden}
                    onChange={(e) => setOrden(e.target.value)}
                  >
                    <option value="recientes">Próximas por fecha</option>
                    <option value="cercanas">Más cercanas (km)</option>
                    <option value="cupos">Mayor disponibilidad de cupos</option>
                  </select>
                </div>

                <div className="form-acciones">
                  <button
                    type="submit"
                    className="btn-primary"
                    disabled={cargando}
                  >
                    {cargando ? "Buscando…" : "Aplicar filtros"}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={limpiarFiltros}
                    disabled={cargando}
                  >
                    Limpiar
                  </button>
                </div>
              </form>
            </details>

            {mensajeError && (
              <div className="perfil-bloque-stack">
                <p role="alert" className="perfil-alerta-error">
                  {mensajeError}
                </p>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={cargando}
                  onClick={() =>
                    cargarDatosIniciales(ultimaConsultaCatalogo.current)
                  }
                >
                  Reintentar
                </button>
              </div>
            )}

            {cargando ? (
              <section className="perfil-tarjeta">
                <p className="tarjeta-subtitulo">Cargando actividades…</p>
              </section>
            ) : actividadesFiltradas.length === 0 ? (
              !mensajeError && (
                <section className="perfil-tarjeta" role="status">
                  <h2 className="tarjeta-titulo">
                    {filtroAplicado.comuna
                      ? `No hay talleres en ${filtroAplicado.comuna}`
                      : "No se encontraron actividades"}
                  </h2>
                  {(filtroAplicado.comuna || filtroAplicado.cercania ||
                    busqueda.trim() || categoriaSeleccionada !== "todas") && (
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={limpiarFiltros}
                    >
                      Quitar filtro
                    </button>
                  )}
                </section>
              )
            ) : (
              <div className="catalogo-grid">
                {actividadesFiltradas.map((act, indice) => (
                  <TarjetaActividad
                    key={act.id}
                    actividad={act}
                    cargaPrioritaria={indice === 0}
                    onSeleccionar={(item) => {
                      setMensajeAccion("");
                      setErrorAccion(false);
                      setResultadoInscripcion(null);
                      navegar(
                        `/actividades/${encodeURIComponent(String(item.id))}`,
                      );
                    }}
                  >
                    {renderControlesInscripcion(act)}
                  </TarjetaActividad>
                ))}
              </div>
            )}
          </>
        )}
      </div>
      {renderBarraInferior()}
    </main>
  );
}
