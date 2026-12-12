import { useEffect, useId, useRef, useState } from "react";
import {
  crearReporte,
  ejecutarSolicitudAutenticada,
  obtenerTaxonomiasAgrupadas,
} from "../api.js";
import { useAuth } from "../context/useAuth.js";


export default function DialogoReporte({ objetivo, onCerrar }) {
  const dialogoRef = useRef(null);
  const tituloId = useId();
  const motivoId = useId();
  const detalleId = useId();
  const { obtenerTokenValido, renovarToken } = useAuth();

  const [motivos, setMotivos] = useState(null);
  const [errorCarga, setErrorCarga] = useState("");
  const [motivo, setMotivo] = useState("");
  const [detalle, setDetalle] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState("");
  const [resultado, setResultado] = useState("");

  useEffect(() => {
    const dialogo = dialogoRef.current;
    dialogo.showModal();
    return () => dialogo.close();
  }, []);

  useEffect(() => {
    let activo = true;

    obtenerTaxonomiasAgrupadas()
      .then((catalogo) => {
        if (activo) setMotivos(catalogo.motivo_reporte ?? []);
      })
      .catch(() => {
        if (activo) setErrorCarga("No pudimos cargar los motivos de reporte.");
      });

    return () => {
      activo = false;
    };
  }, []);

  async function enviarReporte(evento) {
    evento.preventDefault();
    if (!motivo || enviando || resultado) return;

    setEnviando(true);
    setError("");

    try {
      await ejecutarSolicitudAutenticada(
        (token) =>
          crearReporte(token, {
            ...objetivo,
            motivos: [motivo],
            detalle: detalle.trim(),
          }),
        { obtenerTokenValido, renovarToken },
      );
      setResultado("Recibimos tu reporte. Un administrador lo revisará.");
    } catch (errorReporte) {
      if (errorReporte.status === 409) {
        setResultado("Ya reportaste este contenido.");
      } else {
        setError(errorReporte.message || "No pudimos enviar el reporte.");
      }
    } finally {
      setEnviando(false);
    }
  }

  return (
    <dialog
      className="dialogo-reporte"
      ref={dialogoRef}
      aria-labelledby={tituloId}
      onCancel={(evento) => {
        evento.preventDefault();
        if (!enviando) onCerrar();
      }}
    >
      <h2 id={tituloId}>Reportar contenido</h2>

      {resultado ? (
        <>
          <p role="status">{resultado}</p>
          <button type="button" onClick={onCerrar}>
            Cerrar
          </button>
        </>
      ) : (
        <form onSubmit={enviarReporte}>
          {errorCarga ? (
            <p role="alert">{errorCarga}</p>
          ) : motivos === null ? (
            <p role="status">Cargando motivos…</p>
          ) : motivos.length === 0 ? (
            <p role="status">No hay motivos de reporte disponibles.</p>
          ) : (
            <>
              <label htmlFor={motivoId}>Motivo</label>
              <select
                id={motivoId}
                value={motivo}
                onChange={(evento) => setMotivo(evento.target.value)}
                disabled={enviando}
                required
              >
                <option value="">Selecciona un motivo</option>
                {motivos.map(({ id, nombre }) => (
                  <option key={id} value={id}>{nombre}</option>
                ))}
              </select>

              <label htmlFor={detalleId}>Detalle (opcional)</label>
              <textarea
                id={detalleId}
                value={detalle}
                onChange={(evento) => setDetalle(evento.target.value)}
                maxLength={500}
                disabled={enviando}
              />

              {error && <p role="alert">{error}</p>}

              <button type="submit" disabled={!motivo || enviando}>
                {enviando ? "Enviando…" : "Enviar reporte"}
              </button>
            </>
          )}

          <button type="button" onClick={onCerrar} disabled={enviando}>
            Cancelar
          </button>
        </form>
      )}
    </dialog>
  );
}