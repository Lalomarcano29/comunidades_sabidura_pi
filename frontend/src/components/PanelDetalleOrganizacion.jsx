import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  consultarSolicitudOrganizacion,
  ejecutarSolicitudAutenticada,
  resolverSolicitudOrganizacion,
} from "../api.js";
import { useAuth } from "../context/useAuth.js";

const documentos = {
  erut: "e-RUT de la organización",
  documento_representacion: "Documento de representación legal",
  cedula_anverso: "Cédula del representante (frente)",
  cedula_reverso: "Cédula del representante (reverso)",
};

const motivosRechazo = {
  incorrecto: "El documento no corresponde",
  desactualizado: "El documento debe actualizarse",
  ilegible: "El documento no es legible",
  otro: "Otro motivo",
};

const estados = {
  pendiente: "Pendiente",
  aprobada: "Aprobada",
  rechazada: "Rechazada",
};

export default function PanelDetalleOrganizacion() {
  const { id } = useParams();
  return <DetalleSolicitud key={id} id={id} />;
}

function DetalleSolicitud({ id }) {
  const { obtenerTokenValido, renovarToken } = useAuth();
  const [solicitud, setSolicitud] = useState(null);
  const [errorCarga, setErrorCarga] = useState("");
  const [recarga, setRecarga] = useState(0);
  const [accion, setAccion] = useState("");
  const [tipoMotivo, setTipoMotivo] = useState("");
  const [procesando, setProcesando] = useState(false);
  const [aviso, setAviso] = useState(null);
  const envio = useRef(false);

  useEffect(() => {
    let vigente = true;
    ejecutarSolicitudAutenticada(
      (token) => consultarSolicitudOrganizacion(token, id),
      { obtenerTokenValido, renovarToken },
    ).then(
      (detalle) => {
        if (vigente) setSolicitud(detalle);
      },
      (error) => {
        if (vigente) setErrorCarga(error.message || "No se pudo cargar la solicitud.");
      },
    );
    return () => {
      vigente = false;
    };
  }, [id, recarga, obtenerTokenValido, renovarToken]);

  function actualizarDocumentos() {
    setSolicitud(null);
    setErrorCarga("");
    setRecarga((valor) => valor + 1);
  }

  async function confirmar(evento) {
    evento.preventDefault();
    const editarMotivo = accion === "editar-motivo";
    const estadoRequerido = editarMotivo ? "rechazada" : "pendiente";
    if (!accion || envio.current || solicitud?.estado !== estadoRequerido) return;
    const formulario = new FormData(evento.currentTarget);
    const detalle = String(formulario.get("revision") ?? "").trim();
    const rechazar = accion === "rechazar";
    const documento = documentos[formulario.get("documento")];
    const motivo = [
      motivosRechazo[tipoMotivo],
      documento,
      detalle,
    ].filter(Boolean).join(" — ");
    const texto = rechazar ? motivo : detalle;
    if (rechazar && (!motivosRechazo[tipoMotivo] ||
      (tipoMotivo !== "otro" && !documento) ||
      (tipoMotivo === "otro" && detalle.length < 5))) {
      setAviso({ error: true, texto: "Selecciona un motivo e indica el documento o describe el problema." });
      return;
    }
    if (editarMotivo && texto.length < 5) {
      setAviso({ error: true, texto: "Escribe un motivo de al menos 5 caracteres." });
      return;
    }
    if (texto.length > 1000) {
      setAviso({ error: true, texto: "Reduce el detalle para que el motivo completo tenga hasta 1000 caracteres." });
      return;
    }

    envio.current = true;
    setProcesando(true);
    setAviso(null);
    try {
      const datos = rechazar || editarMotivo ? { motivo: texto } : { observacion: texto };
      const actualizada = await ejecutarSolicitudAutenticada(
        (token) => resolverSolicitudOrganizacion(token, id, accion, datos),
        { obtenerTokenValido, renovarToken },
      );
      setSolicitud((anterior) => ({ ...anterior, ...actualizada, observacion: texto }));
      setAccion("");
      setAviso({
        texto: editarMotivo ? "Motivo actualizado." : rechazar ? "Solicitud rechazada." : "Solicitud aprobada.",
      });
    } catch (error) {
      setAviso({ error: true, texto: error.message || "No se pudo guardar la revisión." });
    } finally {
      envio.current = false;
      setProcesando(false);
    }
  }

  return (
    <main className="login-page inicio-sesion">
      <section className="login-container detalle-organizacion">
        <h1>Detalle de la solicitud</h1>
        <Link to="/admin-panel/organizaciones">Volver a Organizaciones</Link>
        {errorCarga ? (
          <>
            <p role="alert">{errorCarga}</p>
            <button type="button" className="btn-secondary" onClick={actualizarDocumentos}>Reintentar</button>
          </>
        ) : !solicitud && <p role="status">Cargando solicitud…</p>}
        {solicitud && (
          <>
            <h2>{solicitud.razon_social}</h2>
            <p>{solicitud.tipo_cuenta === "empresa" ? "Empresa" : "Institución"}</p>
            <p>Estado de la solicitud: <strong>{estados[solicitud.estado] ?? solicitud.estado}</strong></p>
            {solicitud.observacion && <p>Observación: {solicitud.observacion}</p>}
            <h2>Documentos</h2>
            <ul>
              {Object.entries(documentos).map(([campo, nombre]) => {
                const enlace = solicitud.documentos?.[campo]?.url_firmada;
                return (
                  <li key={campo}>
                    {enlace ? (
                      <a href={enlace} target="_blank" rel="noopener noreferrer">{nombre} (abre otra pestaña)</a>
                    ) : `${nombre} · No disponible`}
                  </li>
                );
              })}
            </ul>
            <button type="button" className="btn-secondary" disabled={procesando} onClick={actualizarDocumentos}>
              Actualizar enlaces de documentos
            </button>
            {solicitud.estado === "pendiente" && !accion && (
              <div className="admin-panel-enlaces">
                <button type="button" className="btn-primary" onClick={() => setAccion("aprobar")}>Aprobar solicitud</button>
                <button type="button" className="btn-secondary" onClick={() => setAccion("rechazar")}>Rechazar solicitud</button>
              </div>
            )}
            {solicitud.estado === "rechazada" && !accion && (
              <button type="button" className="btn-secondary" onClick={() => {
                setAviso(null);
                setAccion("editar-motivo");
              }}>
                Editar motivo
              </button>
            )}
            {solicitud.estado === "rechazada" && accion === "editar-motivo" && (
              <form onSubmit={confirmar}>
                <h2>Editar motivo del rechazo</h2>
                <div className="form-field">
                  <label htmlFor="motivo-editado">Motivo del rechazo</label>
                  <textarea
                    id="motivo-editado"
                    name="revision"
                    defaultValue={solicitud.observacion ?? ""}
                    required
                    minLength={5}
                    maxLength={1000}
                    disabled={procesando}
                  />
                </div>
                <button type="submit" className="btn-primary" disabled={procesando}>
                  {procesando ? "Guardando…" : "Guardar motivo"}
                </button>
                <button type="button" className="btn-secondary" disabled={procesando} onClick={() => {
                  setAccion("");
                  setAviso(null);
                }}>
                  Cancelar
                </button>
              </form>
            )}
            {solicitud.estado === "pendiente" && accion && (
              <form onSubmit={confirmar}>
                <h2>{accion === "rechazar" ? "Confirmar rechazo" : "Confirmar aprobación"}</h2>
                {accion === "rechazar" && (
                  <>
                    <div className="form-field">
                      <label htmlFor="tipo-rechazo">Motivo del rechazo</label>
                      <select
                        id="tipo-rechazo"
                        value={tipoMotivo}
                        onChange={(evento) => setTipoMotivo(evento.target.value)}
                        required
                        disabled={procesando}
                      >
                        <option value="">Selecciona un motivo</option>
                        {Object.entries(motivosRechazo).map(([valor, etiqueta]) => (
                          <option key={valor} value={valor}>{etiqueta}</option>
                        ))}
                      </select>
                    </div>
                    {tipoMotivo && tipoMotivo !== "otro" && (
                      <div className="form-field">
                        <label htmlFor="documento-rechazo">Documento que debe corregirse</label>
                        <select id="documento-rechazo" name="documento" required disabled={procesando}>
                          <option value="">Selecciona un documento</option>
                          {Object.entries(documentos).map(([valor, etiqueta]) => (
                            <option key={valor} value={valor}>{etiqueta}</option>
                          ))}
                        </select>
                      </div>
                    )}
                  </>
                )}
                <div className="form-field">
                  <label htmlFor="revision-organizacion">
                    {accion === "rechazar" && tipoMotivo === "otro" ? "Describe el motivo" : "Observación (opcional)"}
                  </label>
                  <textarea
                    id="revision-organizacion"
                    name="revision"
                    required={accion === "rechazar" && tipoMotivo === "otro"}
                    minLength={accion === "rechazar" && tipoMotivo === "otro" ? 5 : undefined}
                    maxLength={1000}
                    disabled={procesando}
                  />
                </div>
                <button type="submit" className="btn-primary" disabled={procesando}>
                  {procesando ? "Guardando…" : accion === "rechazar" ? "Confirmar rechazo" : "Confirmar aprobación"}
                </button>
                <button type="button" className="btn-secondary" disabled={procesando} onClick={() => {
                  setAccion("");
                  setTipoMotivo("");
                  setAviso(null);
                }}>
                  Cancelar
                </button>
              </form>
            )}
          </>
        )}
        {aviso && (
          <p role={aviso.error ? "alert" : "status"} className={aviso.error ? "perfil-alerta-error" : "perfil-alerta-estado"}>
            {aviso.texto}
          </p>
        )}
      </section>
    </main>
  );
}
