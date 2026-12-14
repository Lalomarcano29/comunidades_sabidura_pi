import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  cambiarEstadoUsuarioAdmin,
  ejecutarSolicitudAutenticada,
  listarUsuariosAdmin,
} from "../api.js";
import { useAuth } from "../context/useAuth.js";

const tiposCuenta = {
  persona: "Persona",
  empresa: "Empresa",
  institucion: "Institución",
};

const roles = {
  cliente: "Cliente",
  publicador: "Publicador",
  admin: "Administrador",
};

export default function PanelUsuarios() {
  const { perfil, obtenerTokenValido, renovarToken } = useAuth();
  const [filtro, setFiltro] = useState("");
  const [consulta, setConsulta] = useState({ busqueda: "", pagina: 1 });
  const [resultado, setResultado] = useState(null);
  const [seleccion, setSeleccion] = useState(null);
  const [procesando, setProcesando] = useState(false);
  const [aviso, setAviso] = useState(null);
  const formularioCambio = useRef(null);
  const { busqueda, pagina } = consulta;
  const respuesta = resultado?.consulta === consulta ? resultado : null;
  const datos = respuesta?.datos;

  useEffect(() => {
    let activo = true;

    ejecutarSolicitudAutenticada(
      (token) => listarUsuariosAdmin(token, { busqueda, pagina }),
      { obtenerTokenValido, renovarToken },
    )
      .then((datos) => {
        if (activo) setResultado({ consulta, datos });
      })
      .catch((error) => {
        if (activo) {
          setResultado({
            consulta,
            error: error?.status === 403
              ? "No tienes permiso para consultar usuarios."
              : "No se pudieron cargar los usuarios.",
          });
        }
      });

    return () => {
      activo = false;
    };
  }, [consulta, busqueda, pagina, obtenerTokenValido, renovarToken]);

  useEffect(() => {
    if (seleccion) formularioCambio.current?.focus();
  }, [seleccion]);

  function buscar(evento) {
    evento.preventDefault();
    setAviso(null);
    setConsulta({ busqueda: filtro.trim(), pagina: 1 });
  }

  function irAPagina(nuevaPagina) {
    setConsulta({ busqueda, pagina: nuevaPagina });
  }

  async function confirmarCambio(evento) {
    evento.preventDefault();
    if (!seleccion || procesando) return;

    const datosFormulario = new FormData(evento.currentTarget);
    const motivo = String(datosFormulario.get("motivo") ?? "").trim();
    const desactivar = seleccion.is_active;

    if (desactivar && (motivo.length < 5 || motivo.length > 1000)) {
      setAviso({ error: true, texto: "Escribe un motivo de 5 a 1000 caracteres." });
      return;
    }

    setProcesando(true);
    setAviso(null);

    try {
      const usuario = await ejecutarSolicitudAutenticada(
        (token) => cambiarEstadoUsuarioAdmin(token, seleccion.id, { desactivar, motivo }),
        { obtenerTokenValido, renovarToken },
      );

      setSeleccion(null);
      setConsulta((actual) => ({ ...actual }));
      setAviso({
        texto: usuario.is_active ? "Cuenta reactivada." : "Cuenta desactivada.",
      });
    } catch (error) {
      setAviso({
        error: true,
        texto: error.message || "No se pudo cambiar el estado de la cuenta.",
      });
    } finally {
      setProcesando(false);
    }
  }

  return (
    <main className="login-page inicio-sesion">
      <section className="login-container usuarios-panel">
        <h1>Usuarios</h1>
        <Link to="/admin-panel">Volver al panel de administración</Link>

        <form onSubmit={buscar}>
          <div className="form-field">
            <label htmlFor="buscar-usuario">Buscar por nombre o correo</label>
            <input
              id="buscar-usuario"
              type="search"
              value={filtro}
              disabled={Boolean(seleccion)}
              onChange={(evento) => setFiltro(evento.target.value)}
            />
          </div>
          <button type="submit" className="btn-primary" disabled={Boolean(seleccion)}>
            Buscar
          </button>
        </form>

        {seleccion && (
          <form ref={formularioCambio} tabIndex={-1} onSubmit={confirmarCambio} aria-label="Confirmar cambio de estado">
            <p>
              ¿Confirmas {seleccion.is_active ? "desactivar" : "reactivar"} la cuenta de{" "}
              <strong>{seleccion.nombre_mostrar}</strong>?
            </p>
            {seleccion.is_active && (
              <div className="form-field">
                <label htmlFor="motivo-desactivacion">Motivo de la desactivación</label>
                <textarea
                  id="motivo-desactivacion"
                  name="motivo"
                  minLength={5}
                  maxLength={1000}
                  required
                  disabled={procesando}
                />
              </div>
            )}
            <button type="submit" className="btn-primary" disabled={procesando}>
              {procesando ? "Procesando…" : seleccion.is_active ? "Confirmar desactivación" : "Confirmar reactivación"}
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={procesando}
              onClick={() => {
                setSeleccion(null);
                setAviso(null);
              }}
            >
              Cancelar
            </button>
          </form>
        )}

        {aviso && (
          <p
            role={aviso.error ? "alert" : "status"}
            className={aviso.error ? "perfil-alerta-error" : "perfil-alerta-estado"}
          >
            {aviso.texto}
          </p>
        )}

        {!respuesta && <p role="status">Cargando usuarios…</p>}

        {respuesta?.error && (
          <>
            <p role="alert">{respuesta.error}</p>
            <button type="button" onClick={() => irAPagina(pagina)}>
              Reintentar
            </button>
          </>
        )}

        {datos && (
          <>
            {datos.results.length === 0 ? (
              <p>No se encontraron usuarios.</p>
            ) : (
              <div
                className="usuarios-tabla-scroll"
                role="region"
                aria-label="Listado de usuarios"
                tabIndex={0}
              >
                <table className="usuarios-tabla" aria-label="Usuarios registrados">
                  <thead>
                    <tr>
                      <th scope="col">Nombre</th>
                      <th scope="col">Correo</th>
                      <th scope="col">Tipo de cuenta</th>
                      <th scope="col">Rol</th>
                      <th scope="col">Estado</th>
                      <th scope="col">Fecha de registro</th>
                      <th scope="col">Acciones</th>
                    </tr>
                  </thead>
                  <tbody>
                    {datos.results.map((usuario) => (
                      <tr key={usuario.id}>
                        <th scope="row">{usuario.nombre_mostrar}</th>
                        <td>{usuario.correo}</td>
                        <td>{tiposCuenta[usuario.tipo_cuenta] ?? usuario.tipo_cuenta}</td>
                        <td>{roles[usuario.rol] ?? usuario.rol}</td>
                        <td>{usuario.is_active ? "Activo" : "Inactivo"}</td>
                        <td>{new Date(usuario.fecha_registro).toLocaleDateString("es-CL")}</td>
                        <td>
                          {usuario.id === perfil?.id ? (
                            "Tu cuenta"
                          ) : (
                            <button
                              type="button"
                              className="btn-secondary"
                              disabled={Boolean(seleccion)}
                              aria-label={`${usuario.is_active ? "Desactivar" : "Reactivar"} a ${usuario.nombre_mostrar}`}
                              onClick={() => {
                                setAviso(null);
                                setSeleccion(usuario);
                              }}
                            >
                              {usuario.is_active ? "Desactivar" : "Reactivar"}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <p role="status">Página {datos.page} · {datos.count} usuarios</p>
            <button type="button" disabled={pagina === 1 || Boolean(seleccion)} onClick={() => irAPagina(pagina - 1)}>
              Anterior
            </button>
            <button
              type="button"
              disabled={pagina * datos.page_size >= datos.count || Boolean(seleccion)}
              onClick={() => irAPagina(pagina + 1)}
            >
              Siguiente
            </button>
          </>
        )}
      </section>
    </main>
  );
}