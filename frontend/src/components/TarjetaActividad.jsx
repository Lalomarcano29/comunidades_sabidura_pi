
import { obtenerImagenActividad } from "../utils/imagenesActividades.js";

function formatearFechaCorta(inicioIso) {
  if (!inicioIso) return "Horario por confirmar";

  const fecha = new Date(inicioIso);

  if (Number.isNaN(fecha.getTime())) return inicioIso;

  return fecha.toLocaleDateString("es-CL", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

function formatearHorario(inicioIso, finIso) {
  if (!inicioIso) return "";
  const inicio = new Date(inicioIso);
  if (Number.isNaN(inicio.getTime())) return "";

  const hInicio = inicio.toLocaleTimeString("es-CL", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });

  if (!finIso) return `${hInicio} hrs`;
  const fin = new Date(finIso);
  if (Number.isNaN(fin.getTime())) return `${hInicio} hrs`;

  const hFin = fin.toLocaleTimeString("es-CL", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });

  return `${hInicio} a ${hFin} hrs`;
}

function formatearCosto(costo) {
  if (!costo || costo.es_gratuito || Number(costo.monto || 0) === 0) {
    return "Gratuito";
  }
  return `$${Number(costo.monto).toLocaleString("es-CL")} CLP`;
}

export default function TarjetaActividad({
  actividad,
  onSeleccionar,
  children,
  cargaPrioritaria = false,
}) {
  const titulo = actividad?.titulo || "Actividad comunitaria";

  const imagenSrc = obtenerImagenActividad(actividad);

  const categoriaNombre =
    actividad?.clasificacion?.categoria?.nombre || "Comunidad";

  const fechaTexto = formatearFechaCorta(actividad?.horario?.inicio);

  const horarioTexto = formatearHorario(
    actividad?.horario?.inicio,
    actividad?.horario?.fin,
  );

  const lugarTexto = actividad?.ubicacion?.comuna || "Modalidad online";

  const disponibles = Number(actividad?.cupos?.disponible ?? 0);

  const total = Number(actividad?.cupos?.total ?? 0);

  const sinCupos =
    Boolean(actividad?.cupos?.sin_cupos) || disponibles <= 0;

  const costoTexto = formatearCosto(actividad?.costo);

  const organizador = actividad?.creador?.nombre_mostrar || "";

  const tipoOrganizador =
    actividad?.creador?.tipo_cuenta === "persona"
      ? "Persona"
      : actividad?.creador?.tipo_cuenta
        ? "Organización"
        : "";

  function manejarTecla(e) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (typeof onSeleccionar === "function") {
        onSeleccionar(actividad);
      }
    }
  }

  return (
    <article className="perfil-tarjeta tarjeta-actividad-item">
      <div
        role="button"
        tabIndex={0}
        aria-label={`Ver detalle de ${titulo}`}
        className="tarjeta-actividad-trigger"
        onClick={() => {
          if (typeof onSeleccionar === "function") {
            onSeleccionar(actividad);
          }
        }}
        onKeyDown={manejarTecla}
      >
        <img
          src={imagenSrc}
          loading={cargaPrioritaria ? "eager" : "lazy"}
          alt={titulo}
          className="tarjeta-actividad-portada"
        />

        <div className="tarjeta-actividad-meta">
          <span className="badge-rol">{categoriaNombre}</span>
          <span className="perfil-ubicacion">{costoTexto}</span>
          {typeof actividad?.distancia_aprox_km === "number" && (
            <span className="badge-rol">
              Aprox. {actividad.distancia_aprox_km} km
            </span>
          )}
        </div>

        <h2 className="tarjeta-titulo">{titulo}</h2>
        <p className="tarjeta-subtitulo tarjeta-actividad-resumen">
          {actividad?.descripcion || ""}
        </p>

        <div className="info-row">
          <p className="info-label">Fecha y hora</p>
          <p className="info-valor">
            {horarioTexto ? `${fechaTexto} · ${horarioTexto}` : fechaTexto}
          </p>
        </div>

        <div className="info-row">
          <p className="info-label">Lugar</p>
          <p className="info-valor">{lugarTexto}</p>
        </div>

        <div className="info-row">
          <p className="info-label">Cupos</p>
          <p className="info-valor">
            {sinCupos
              ? `Sin cupos (${total} total)`
              : `${disponibles} de ${total} disponibles`}
          </p>
        </div>

        {organizador && (
          <div className="info-row">
            <p className="info-label">Ofrece</p>
            <p className="info-valor">
              {tipoOrganizador ? `${organizador} (${tipoOrganizador})` : organizador}
            </p>
          </div>
        )}
      </div>

      {children}
    </article>
  );
}