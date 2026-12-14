import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ejecutarSolicitudAutenticada, listarOrganizacionesAdmin } from "../api.js";
import { useAuth } from "../context/useAuth.js";

const estados = {
  pendiente: "Pendiente",
  aprobada: "Aprobada",
  rechazada: "Rechazada",
};

export default function PanelOrganizaciones() {
  const { obtenerTokenValido, renovarToken } = useAuth();
  const [estado, setEstado] = useState("pendiente");
  const [resultado, setResultado] = useState(null);

  useEffect(() => {
    let vigente = true;
    ejecutarSolicitudAutenticada(
      (token) => listarOrganizacionesAdmin(token, estado),
      { obtenerTokenValido, renovarToken },
    ).then(
      (solicitudes) => {
        if (vigente) setResultado({ solicitudes });
      },
      () => {
        if (vigente) setResultado({ error: true });
      },
    );

    return () => {
      vigente = false;
    };
  }, [estado, obtenerTokenValido, renovarToken]);

  return (
    <main className="login-page inicio-sesion">
      <section className="login-container">
        <h1>Organizaciones</h1>
        <Link to="/admin-panel">Volver al panel de administración</Link>
        <div className="form-field">
          <label htmlFor="estado-solicitud">Estado de la solicitud</label>
          <select
            id="estado-solicitud"
            value={estado}
            onChange={(evento) => {
              setResultado(null);
              setEstado(evento.target.value);
            }}
          >
            <option value="">Todos los estados</option>
            {Object.entries(estados).map(([valor, etiqueta]) => (
              <option key={valor} value={valor}>{etiqueta}</option>
            ))}
          </select>
        </div>
        {!resultado && <p role="status">Cargando solicitudes…</p>}
        {resultado?.error && <p role="alert">No se pudieron cargar las solicitudes.</p>}
        {resultado?.solicitudes?.length === 0 && <p role="status">No hay solicitudes para este estado.</p>}
        {resultado?.solicitudes?.length > 0 && (
          <ul>
            {resultado.solicitudes.map((solicitud) => (
              <li key={solicitud.id}>
                <Link to={"/admin-panel/organizaciones/" + solicitud.id}>
                  {solicitud.razon_social}
                </Link>
                <p>{solicitud.tipo_cuenta === "empresa" ? "Empresa" : "Institución"}</p>
                <p>{estados[solicitud.estado] ?? solicitud.estado}</p>
                {solicitud.fecha_solicitud && (
                  <p>{new Date(solicitud.fecha_solicitud).toLocaleDateString("es-CL")}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
