import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ejecutarSolicitudAutenticada, listarReportesAdmin } from "../api.js";
import { useAuth } from "../context/useAuth.js";

const estados = {
  pendiente: "Pendiente",
  en_revision: "En revisión",
  resuelto: "Resuelto",
  descartado: "Descartado",
};

const tipos = {
  actividad: "Actividad",
  usuario: "Perfil",
  mensaje_chat: "Mensaje del chat",
};

export default function PanelReportes() {
  const { obtenerTokenValido, renovarToken } = useAuth();
  const [estado, setEstado] = useState("");
  const [pagina, setPagina] = useState(1);
  const [intento, setIntento] = useState(0);
  const [resultado, setResultado] = useState(null);
  const clave = `${estado}:${pagina}:${intento}`;
  const respuesta = resultado?.clave === clave ? resultado : null;
  const datos = respuesta?.datos;

  useEffect(() => {
    let activo = true;

    ejecutarSolicitudAutenticada(
      (token) => listarReportesAdmin(token, { estado, pagina }),
      { obtenerTokenValido, renovarToken },
    )
      .then((datos) => {
        if (activo) setResultado({ clave, datos });
      })
      .catch((error) => {
        if (!activo) return;
        setResultado({
          clave,
          error: error?.status === 403
            ? "No tienes permiso para consultar los reportes."
            : "No se pudieron cargar los reportes.",
        });
      });

    return () => {
      activo = false;
    };
  }, [clave, estado, pagina, obtenerTokenValido, renovarToken]);

  return (
    <main className="login-page inicio-sesion">
      <section className="login-container">
        <h1>Reportes</h1>
        <Link to="/admin-panel">Volver al panel de administración</Link>

        <label htmlFor="estado-reporte">Filtrar por estado</label>
        <select
          id="estado-reporte"
          value={estado}
          onChange={(evento) => {
            setEstado(evento.target.value);
            setPagina(1);
            setIntento((valor) => valor + 1);
          }}
        >
          <option value="">Todos los estados</option>
          {Object.entries(estados).map(([valor, etiqueta]) => (
            <option key={valor} value={valor}>{etiqueta}</option>
          ))}
        </select>

        {!respuesta && <p role="status">Cargando reportes…</p>}

        {respuesta?.error && (
          <>
            <p role="alert">{respuesta.error}</p>
            <button type="button" onClick={() => setIntento((valor) => valor + 1)}>
              Reintentar
            </button>
          </>
        )}

        {datos && (
          <>
            {datos.results.length === 0 ? (
              <p>No hay reportes para este filtro.</p>
            ) : (
              <ul aria-label="Listado de reportes">
                {datos.results.map((reporte) => (
                  <li key={reporte.id}>
                    <strong>{tipos[reporte.objetivo.tipo] ?? reporte.objetivo.tipo}</strong>
                    <p>Estado: {estados[reporte.estado] ?? reporte.estado}</p>
                    <p>
                      Fecha:{" "}
                      {new Date(reporte.fecha_reporte).toLocaleString("es-CL")}
                    </p>
                    <p>Motivos: {reporte.motivos.map(({ nombre }) => nombre).join(", ")}</p>
                    <Link to={`/admin-panel/reportes/${encodeURIComponent(reporte.id)}`}>
                      Ver detalle
                    </Link>
                  </li>
                ))}
              </ul>
            )}

            <p role="status">Página {datos.page} · {datos.count} reportes</p>
            <button
              type="button"
              disabled={pagina <= 1}
              onClick={() => {
                setPagina((valor) => valor - 1);
                setIntento((valor) => valor + 1);
              }}
            >
              Anterior
            </button>
            <button
              type="button"
              disabled={datos.page * datos.page_size >= datos.count}
              onClick={() => {
                setPagina((valor) => valor + 1);
                setIntento((valor) => valor + 1);
              }}
            >
              Siguiente
            </button>
          </>
        )}
      </section>
    </main>
  );
}