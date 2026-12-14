import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ejecutarSolicitudAutenticada, solicitarTaxonomiaAdmin } from "../api.js";
import { useAuth } from "../context/useAuth.js";

const tipos = {
  categoria: "Categorías",
  nivel_esfuerzo: "Esfuerzo",
  accesibilidad: "Accesibilidad",
  habilidad: "Habilidades",
  motivo_reporte: "Motivos de reporte",
};

export default function PanelTaxonomias() {
  const [tipo, setTipo] = useState("categoria");
  return (
    <main className="login-page inicio-sesion">
      <section className="login-container">
        <h1>Taxonomías</h1>
        <Link to="/admin-panel">Volver al panel de administración</Link>
        <nav aria-label="Tipos de taxonomía" className="admin-panel-enlaces">
          {Object.entries(tipos).map(([clave, etiqueta]) => (
            <button
              key={clave}
              type="button"
              className={tipo === clave ? "btn-primary" : "btn-secondary"}
              aria-pressed={tipo === clave}
              onClick={() => setTipo(clave)}
            >
              {etiqueta}
            </button>
          ))}
        </nav>
        <ListadoTaxonomias key={tipo} tipo={tipo} />
      </section>
    </main>
  );
}

function ListadoTaxonomias({ tipo }) {
  const { obtenerTokenValido, renovarToken } = useAuth();
  const [lista, setLista] = useState(null);
  const [errorCarga, setErrorCarga] = useState(false);
  const [recarga, setRecarga] = useState(0);
  const [edicion, setEdicion] = useState(null);
  const [cambioEstado, setCambioEstado] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const envio = useRef(false);

  useEffect(() => {
    let vigente = true;
    ejecutarSolicitudAutenticada(
      (token) => solicitarTaxonomiaAdmin(token, { tipo }),
      { obtenerTokenValido, renovarToken },
    ).then(
      (datos) => { if (vigente) setLista(datos); },
      () => { if (vigente) setErrorCarga(true); },
    );
    return () => { vigente = false; };
  }, [tipo, recarga, obtenerTokenValido, renovarToken]);

  function recargar() {
    setLista(null);
    setErrorCarga(false);
    setRecarga((valor) => valor + 1);
  }

  async function guardar(id, datos, mensaje) {
    if (envio.current) return;
    envio.current = true;
    setGuardando(true);
    setAviso(null);
    try {
      await ejecutarSolicitudAutenticada(
        (token) => solicitarTaxonomiaAdmin(token, { tipo, id, datos }),
        { obtenerTokenValido, renovarToken },
      );
      setEdicion(null);
      setCambioEstado(null);
      setAviso({ texto: mensaje });
      recargar();
    } catch (error) {
      setAviso({ error: true, texto: error.message || "No se pudo guardar el cambio." });
    } finally {
      envio.current = false;
      setGuardando(false);
    }
  }

  function guardarEdicion(evento) {
    evento.preventDefault();
    const formulario = new FormData(evento.currentTarget);
    const nombre = String(formulario.get("nombre") ?? "").trim();
    const descripcion = String(formulario.get("descripcion") ?? "").trim();
    if (nombre.length < 2) {
      setAviso({ error: true, texto: "Escribe un nombre de al menos 2 caracteres." });
      return;
    }
    guardar(edicion.id, { nombre, descripcion }, edicion.id ? "Elemento actualizado." : "Elemento creado.");
  }

  function cancelar() {
    setEdicion(null);
    setCambioEstado(null);
    setAviso(null);
  }

  const formularioAbierto = Boolean(edicion || cambioEstado);
  return (
    <section aria-label={tipos[tipo]}>
      {aviso && <p role={aviso.error ? "alert" : "status"}>{aviso.texto}</p>}
      {errorCarga ? (
        <>
          <p role="alert">No se pudieron cargar los elementos.</p>
          <button type="button" className="btn-secondary" onClick={recargar}>Reintentar</button>
        </>
      ) : !lista && <p role="status">Cargando elementos…</p>}
      {lista && (
        <>
          <button type="button" className="btn-primary" disabled={formularioAbierto} onClick={() => {
            setAviso(null);
            setEdicion({});
          }}>
            Crear elemento
          </button>
          {edicion && (
            <form onSubmit={guardarEdicion} aria-label={edicion.id ? "Editar elemento" : "Crear elemento"}>
              <div className="form-field">
                <label htmlFor="taxonomia-nombre">Nombre</label>
                <input id="taxonomia-nombre" name="nombre" defaultValue={edicion.nombre} minLength={2} maxLength={100} required disabled={guardando} />
              </div>
              <div className="form-field">
                <label htmlFor="taxonomia-descripcion">Descripción (opcional)</label>
                <textarea id="taxonomia-descripcion" name="descripcion" defaultValue={edicion.descripcion} maxLength={500} disabled={guardando} />
              </div>
              <button type="submit" className="btn-primary" disabled={guardando}>Guardar</button>
              <button type="button" className="btn-secondary" disabled={guardando} onClick={cancelar}>Cancelar</button>
            </form>
          )}
          {cambioEstado && (
            <form onSubmit={(evento) => {
              evento.preventDefault();
              const activa = !cambioEstado.activa;
              guardar(cambioEstado.id, { activa }, activa ? "Elemento activado." : "Elemento desactivado.");
            }}>
              <p>¿Confirmas {cambioEstado.activa ? "desactivar" : "activar"} <strong>{cambioEstado.nombre}</strong>?</p>
              <button type="submit" className="btn-primary" disabled={guardando}>Confirmar</button>
              <button type="button" className="btn-secondary" disabled={guardando} onClick={cancelar}>Cancelar</button>
            </form>
          )}
          {lista.length ? (
            <ul>
              {lista.map((elemento) => (
                <li key={elemento.id}>
                  <strong>{elemento.nombre}</strong>
                  {elemento.descripcion && <p>{elemento.descripcion}</p>}
                  <p>{elemento.activa ? "Activo" : "Inactivo"}</p>
                  <button type="button" className="btn-secondary" disabled={formularioAbierto} onClick={() => {
                    setAviso(null);
                    setEdicion(elemento);
                  }}>
                    Editar
                  </button>
                  <button type="button" className="btn-secondary" disabled={formularioAbierto} onClick={() => {
                    setAviso(null);
                    setCambioEstado(elemento);
                  }}>
                    {elemento.activa ? "Desactivar" : "Activar"}
                  </button>
                </li>
              ))}
            </ul>
          ) : <p role="status">No hay elementos en esta sección.</p>}
        </>
      )}
    </section>
  );
}
