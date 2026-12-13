import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ejecutarSolicitudAutenticada, obtenerPerfilReportadoAdmin } from "../api.js";
import { useAuth } from "../context/useAuth.js";

function PerfilReportado({ reporteId, usuarioId }) {
  const { obtenerTokenValido, renovarToken } = useAuth();
  const [intento, setIntento] = useState(0);
  const [resultado, setResultado] = useState(null);
  const respuesta = resultado?.intento === intento ? resultado : null;
  const perfil = respuesta?.perfil;

  useEffect(() => {
    let activo = true;
    ejecutarSolicitudAutenticada(
      (token) => obtenerPerfilReportadoAdmin(token, usuarioId),
      { obtenerTokenValido, renovarToken },
    )
      .then((perfil) => {
        if (activo) setResultado({ intento, perfil });
      })
      .catch((error) => {
        if (activo) setResultado({ intento, error: error.message || "No se pudo cargar el perfil." });
      });

    return () => {
      activo = false;
    };
  }, [intento, usuarioId, obtenerTokenValido, renovarToken]);

  return (
    <main className="login-page inicio-sesion">
      <section className="login-container">
        <h1>Perfil reportado</h1>
        <Link to={`/admin-panel/reportes/${encodeURIComponent(reporteId)}`}>
          Volver al reporte
        </Link>
        {!respuesta && <p role="status">Cargando perfil…</p>}
        {respuesta?.error && (
          <>
            <p role="alert">{respuesta.error}</p>
            <button type="button" onClick={() => setIntento((valor) => valor + 1)}>
              Reintentar
            </button>
          </>
        )}
        {perfil && (
          <dl>
            <dt>Nombre público</dt>
            <dd>{perfil.nombre_mostrar}</dd>
            <dt>Tipo de cuenta</dt>
            <dd>{perfil.tipo_cuenta}</dd>
          </dl>
        )}
      </section>
    </main>
  );
}

export default function PanelPerfilReportado() {
  const { reporteId, usuarioId } = useParams();
  return <PerfilReportado key={usuarioId} reporteId={reporteId} usuarioId={usuarioId} />;
}
