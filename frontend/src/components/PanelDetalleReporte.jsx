import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ejecutarSolicitudAutenticada,
  obtenerReporteAdmin,
  resolverReporteAdmin,
} from "../api.js";
import { useAuth } from "../context/useAuth.js";

const acciones = {
  sin_accion: "Sin acción",
  advertencia: "Enviar advertencia",
  contenido_ocultado: "Ocultar mensaje",
  actividad_bloqueada: "Bloquear actividad",
  cuenta_suspendida: "Suspender cuenta",
};

const accionesPorTipo = {
  actividad: ["advertencia", "actividad_bloqueada"],
  usuario: ["advertencia", "cuenta_suspendida"],
  mensaje_chat: ["contenido_ocultado"],
};

const tipos = {
  actividad: "Actividad",
  usuario: "Perfil",
  mensaje_chat: "Mensaje del chat",
};

const estados = {
  pendiente: "Pendiente",
  en_revision: "En revisión",
  resuelto: "Resuelto",
  descartado: "Descartado",
};

function DetalleReporte({ reporteId }) {
  const { obtenerTokenValido, renovarToken } = useAuth();
  const [intento, setIntento] = useState(0);
  const [resultado, setResultado] = useState(null);
  const [estado, setEstado] = useState("resuelto");
  const [accion, setAccion] = useState("sin_accion");
  const [observacion, setObservacion] = useState("");
  const [guardando, setGuardando] = useState(false);
  const [aviso, setAviso] = useState("");
  const [errorGuardar, setErrorGuardar] = useState("");
  const respuesta = resultado?.intento === intento ? resultado : null;
  const reporte = respuesta?.reporte;
  const idActividad = reporte?.objetivo.tipo === "actividad"
    ? reporte.objetivo.elemento_id
    : reporte?.objetivo.tipo === "mensaje_chat"
      ? reporte.objetivo.actividad_id
      : null;
  const puedeResolver = reporte?.estado === "pendiente" || reporte?.estado === "en_revision";

  useEffect(() => {
    let activo = true;

    ejecutarSolicitudAutenticada(
      (token) => obtenerReporteAdmin(token, reporteId),
      { obtenerTokenValido, renovarToken },
    )
      .then((reporte) => {
        if (activo) setResultado({ intento, reporte });
      })
      .catch((error) => {
        if (activo) {
          setResultado({ intento, error: error.message || "No se pudo cargar el reporte." });
        }
      });

    return () => {
      activo = false;
    };
  }, [reporteId, intento, obtenerTokenValido, renovarToken]);

  async function guardarResolucion(evento) {
    evento.preventDefault();
    if (!puedeResolver || guardando) return;

    const accionFinal = estado === "descartado" ? "sin_accion" : accion;
    const confirmacion = `¿Confirmas guardar el reporte como ${estados[estado].toLowerCase()} con la acción «${acciones[accionFinal]}»?`;
    if (!window.confirm(confirmacion)) return;

    setGuardando(true);
    setErrorGuardar("");
    setAviso("");

    try {
      const actualizado = await ejecutarSolicitudAutenticada(
        (token) =>
          resolverReporteAdmin(token, reporteId, {
            estado,
            accion: accionFinal,
            observacion: observacion.trim(),
          }),
        { obtenerTokenValido, renovarToken },
      );
      setResultado({ intento, reporte: actualizado });
      setAviso("Resolución guardada.");
    } catch (error) {
      setErrorGuardar(error.message || "No se pudo guardar la resolución.");
      if (error.status === 409) setIntento((valor) => valor + 1);
    } finally {
      setGuardando(false);
    }
  }

  return (
    <main className="login-page inicio-sesion">
      <section className="login-container">
        <h1>Detalle del reporte</h1>
        <Link to="/admin-panel/reportes">Volver a reportes</Link>
        {!respuesta && <p role="status">Cargando reporte…</p>}
        {respuesta?.error && (
          <>
            <p role="alert">{respuesta.error}</p>
            <button type="button" onClick={() => setIntento((valor) => valor + 1)}>
              Reintentar
            </button>
          </>
        )}
        {reporte && (
          <>
            <dl>
              <dt>Estado</dt>
              <dd>{estados[reporte.estado] ?? reporte.estado}</dd>
              <dt>Tipo de contenido</dt>
              <dd>{tipos[reporte.objetivo.tipo] ?? reporte.objetivo.tipo}</dd>
              <dt>Identificador del contenido</dt>
              <dd>{reporte.objetivo.elemento_id}</dd>
              {idActividad && (
                <>
                  <dt>Actividad asociada</dt>
                  <dd>
                    <Link to={`/actividades/${encodeURIComponent(idActividad)}`}>
                      Ver ficha de la actividad
                    </Link>
                  </dd>
                </>
              )}
              {reporte.objetivo.tipo === "usuario" && (
                <>
                  <dt>Cuenta reportada</dt>
                  <dd>
                    <Link to={`/admin-panel/reportes/${encodeURIComponent(reporteId)}/perfil/${encodeURIComponent(reporte.objetivo.elemento_id)}`}>
                      Ver perfil reportado
                    </Link>
                  </dd>
                </>
              )}
              <dt>Reportado por</dt>
              <dd>{reporte.reportante.nombre_mostrar}</dd>
              <dt>Fecha</dt>
              <dd>{new Date(reporte.fecha_reporte).toLocaleString("es-CL")}</dd>
              <dt>Motivos</dt>
              <dd>{reporte.motivos.map(({ nombre }) => nombre).join(", ")}</dd>
              <dt>Detalle del reporte</dt>
              <dd>{reporte.detalle_usuario || "Sin detalle."}</dd>
            </dl>
            {reporte.objetivo.snapshot_contenido && (
              <section aria-label="Contenido reportado">
                <h2>Contenido reportado</h2>
                <blockquote>{reporte.objetivo.snapshot_contenido}</blockquote>
              </section>
            )}
            {reporte.resolucion_admin && (
              <section aria-label="Resolución registrada">
                <h2>Resolución registrada</h2>
                <p>{acciones[reporte.resolucion_admin.accion_tomada]}</p>
                {reporte.resolucion_admin.observacion && (
                  <p>{reporte.resolucion_admin.observacion}</p>
                )}
              </section>
            )}
            {aviso && <p role="status">{aviso}</p>}
            {errorGuardar && <p role="alert">{errorGuardar}</p>}
            {puedeResolver && (
              <form onSubmit={guardarResolucion}>
                <fieldset disabled={guardando}>
                  <legend>Resolver reporte</legend>
                  <label htmlFor="estado-resolucion">Estado final</label>
                  <select
                    id="estado-resolucion"
                    value={estado}
                    onChange={(evento) => {
                      setEstado(evento.target.value);
                      setAccion("sin_accion");
                    }}
                  >
                    <option value="resuelto">Resuelto</option>
                    <option value="descartado">Descartado</option>
                  </select>
                  <label htmlFor="accion-resolucion">Acción</label>
                  <select
                    id="accion-resolucion"
                    value={accion}
                    onChange={(evento) => setAccion(evento.target.value)}
                    disabled={estado === "descartado"}
                  >
                    <option value="sin_accion">{acciones.sin_accion}</option>
                    {estado === "resuelto" &&
                      (accionesPorTipo[reporte.objetivo.tipo] ?? []).map((valor) => (
                        <option key={valor} value={valor}>{acciones[valor]}</option>
                      ))}
                  </select>
                  <label htmlFor="observacion-resolucion">Observación (opcional)</label>
                  <textarea
                    id="observacion-resolucion"
                    maxLength={1000}
                    value={observacion}
                    onChange={(evento) => setObservacion(evento.target.value)}
                  />
                  <button type="submit" className="btn-primary">
                    {guardando ? "Guardando…" : "Guardar resolución"}
                  </button>
                </fieldset>
              </form>
            )}
          </>
        )}
      </section>
    </main>
  );
}

export default function PanelDetalleReporte() {
  const { reporteId } = useParams();
  return <DetalleReporte key={reporteId} reporteId={reporteId} />;
}
