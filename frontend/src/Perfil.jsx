import { useState } from "react";
import {
  actualizarMiPerfil,
  actualizarFotoPerfil,
  actualizarHabilidadesPerfil,
} from "./api.js";
import { auth } from "./firebase.js";

export default function Perfil({ perfil, onPerfilActualizado }) {
  const [editando, setEditando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [mensaje, setMensaje] = useState("");
  const [borradorHabilidades, setBorradorHabilidades] = useState(null);
  const [nuevaHabilidad, setNuevaHabilidad] = useState("");

  const nombre = perfil.nombre_mostrar;
  const foto = perfil.foto_perfil?.url;
  const biografia = perfil.biografia?.trim() || "";
  const persona = perfil.datos_persona;
  const habilidades = perfil.habilidades_destacadas ?? [];

  async function guardarDatos(e) {
    e.preventDefault();
    if (guardando) return;

    const usuario = auth.currentUser;
    if (!usuario) {
      setMensaje("Vuelve a iniciar sesión para guardar los cambios.");
      return;
    }

    const datos = new FormData(e.currentTarget);
    const cambios = {
      nombre_mostrar: datos.get("nombre_mostrar").trim(),
      biografia: datos.get("biografia").trim(),
    };

    if (persona) {
      cambios.nombres = datos.get("nombres").trim();
      cambios.apellidos = datos.get("apellidos").trim();
      cambios.fecha_nacimiento = datos.get("fecha_nacimiento");
    }

    setGuardando(true);
    setMensaje("");

    try {
      const perfilActualizado = await actualizarMiPerfil(usuario, cambios);
      onPerfilActualizado(perfilActualizado);
      setEditando(false);
      setMensaje("Cambios guardados.");
    } catch (error) {
      setMensaje(`No se pudo guardar el perfil. ${error.message}`);
    } finally {
      setGuardando(false);
    }
  }

  async function guardarFoto(e) {
    e.preventDefault();
    if (guardando) return;

    const formulario = e.currentTarget;
    const archivo = new FormData(formulario).get("foto");
    const usuario = auth.currentUser;

    if (!usuario) {
      setMensaje("Vuelve a iniciar sesión para cambiar la fotografía.");
      return;
    }

    if (!archivo?.size) {
      setMensaje("Selecciona una imagen.");
      return;
    }

    setGuardando(true);
    setMensaje("");

    try {
      const perfilActualizado = await actualizarFotoPerfil(usuario, archivo);
      onPerfilActualizado(perfilActualizado);
      formulario.reset();
      setMensaje("Fotografía actualizada.");
    } catch (error) {
      setMensaje(`No se pudo actualizar la fotografía. ${error.message}`);
    } finally {
      setGuardando(false);
    }
  }
  function abrirEditorHabilidades() {
    setBorradorHabilidades([...habilidades]);
    setNuevaHabilidad("");
    setMensaje("");
  }

  function agregarHabilidad() {
    const nombre = nuevaHabilidad.trim();
    if (!nombre) return;

    const repetida = borradorHabilidades.some(
      (habilidad) =>
        habilidad.nombre.trim().toLowerCase() === nombre.toLowerCase(),
    );

    if (repetida) {
      setMensaje("Esa habilidad u oficio ya está en la lista.");
      return;
    }

    const bytes = crypto.getRandomValues(new Uint8Array(12));
    const taxonomia_id = Array.from(bytes, (byte) =>
      byte.toString(16).padStart(2, "0"),
    ).join("");

    setBorradorHabilidades([...borradorHabilidades, { taxonomia_id, nombre }]);
    setNuevaHabilidad("");
    setMensaje("");
  }

  async function guardarHabilidades(e) {
    e.preventDefault();
    if (guardando) return;

    if (nuevaHabilidad.trim()) {
      setMensaje("Pulsa Agregar para incluir el nombre que escribiste.");
      return;
    }

    const usuario = auth.currentUser;
    if (!usuario) {
      setMensaje("Vuelve a iniciar sesión para guardar las habilidades.");
      return;
    }

    setGuardando(true);
    setMensaje("");

    try {
      const perfilActualizado = await actualizarHabilidadesPerfil(
        usuario,
        borradorHabilidades,
      );
      onPerfilActualizado(perfilActualizado);
      setBorradorHabilidades(null);
      setMensaje("Habilidades y oficios guardados.");
    } catch (error) {
      setMensaje(`No se pudieron guardar los cambios. ${error.message}`);
    } finally {
      setGuardando(false);
    }
  }

  function abrirEditor() {
    setMensaje("");
    setEditando(true);
  }
  return (
    <main className="login-page">
      <div className="login-container">
        <h1>Mi perfil</h1>

        {foto ? (
          <img src={foto} alt={`Foto de perfil de ${nombre}`} width={112} />
        ) : (
          <p>Sin fotografía de perfil</p>
        )}

        <h2>{nombre}</h2>

        {!editando && (
          <form onSubmit={guardarFoto}>
            <div className="form-field">
              <label htmlFor="nueva-foto">Cambiar fotografía</label>
              <input
                id="nueva-foto"
                name="foto"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                required
                disabled={guardando}
              />
            </div>

            <button
              type="submit"
              className="btn-secondary"
              disabled={guardando}
            >
              {guardando ? "Guardando fotografía…" : "Guardar fotografía"}
            </button>
          </form>
        )}

        {editando ? (
          <form onSubmit={guardarDatos}>
            <div className="form-field">
              <label htmlFor="nombre-visible">Nombre visible</label>
              <input
                id="nombre-visible"
                name="nombre_mostrar"
                defaultValue={nombre}
                maxLength={100}
                required
              />
            </div>

            {persona && (
              <>
                <div className="form-field">
                  <label htmlFor="perfil-nombres">Nombres</label>
                  <input
                    id="perfil-nombres"
                    name="nombres"
                    defaultValue={persona.nombres}
                    maxLength={100}
                    required
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="perfil-apellidos">Apellidos</label>
                  <input
                    id="perfil-apellidos"
                    name="apellidos"
                    defaultValue={persona.apellidos}
                    maxLength={100}
                    required
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="perfil-nacimiento">Fecha de nacimiento</label>
                  <input
                    id="perfil-nacimiento"
                    name="fecha_nacimiento"
                    type="date"
                    defaultValue={persona.fecha_nacimiento}
                    required
                  />
                </div>
              </>
            )}

            <div className="form-field">
              <label htmlFor="biografia">Tu biografía</label>
              <textarea
                id="biografia"
                name="biografia"
                defaultValue={biografia}
                rows={4}
              />
            </div>

            <button type="submit" className="btn-primary" disabled={guardando}>
              {guardando ? "Guardando…" : "Guardar cambios"}
            </button>

            <button
              type="button"
              className="btn-secondary"
              disabled={guardando}
              onClick={() => setEditando(false)}
            >
              Cancelar
            </button>
          </form>
        ) : (
          <>
            <h3>Biografía</h3>
            <p>{biografia || "Aún no hay una biografía."}</p>

            <button
              type="button"
              className="btn-secondary"
              disabled={guardando}
              onClick={abrirEditor}
            >
              Editar perfil
            </button>
          </>
        )}
        <section
          className="perfil-habilidades"
          aria-labelledby="titulo-habilidades"
        >
          <h3 id="titulo-habilidades">Habilidades y oficios</h3>

          {borradorHabilidades === null ? (
            <>
              {habilidades.length > 0 ? (
                <ul>
                  {habilidades.map((habilidad) => (
                    <li key={habilidad.taxonomia_id}>{habilidad.nombre}</li>
                  ))}
                </ul>
              ) : (
                <p>Aún no hay habilidades u oficios registrados.</p>
              )}

              {persona && (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={abrirEditorHabilidades}
                  disabled={guardando}
                >
                  Editar habilidades y oficios
                </button>
              )}
            </>
          ) : (
            <form onSubmit={guardarHabilidades}>
              <fieldset disabled={guardando}>
                <legend>Editar habilidades y oficios</legend>

                {borradorHabilidades.length > 0 && (
                  <ul>
                    {borradorHabilidades.map((habilidad, indice) => (
                      <li key={habilidad.taxonomia_id}>
                        {habilidad.nombre}{" "}
                        <button
                          type="button"
                          aria-label={`Quitar ${habilidad.nombre}`}
                          onClick={() =>
                            setBorradorHabilidades(
                              borradorHabilidades.filter(
                                (_, i) => i !== indice,
                              ),
                            )
                          }
                        >
                          Quitar
                        </button>
                      </li>
                    ))}
                  </ul>
                )}

                <div className="form-field">
                  <label htmlFor="nueva-habilidad">Habilidad u oficio</label>
                  <input
                    id="nueva-habilidad"
                    value={nuevaHabilidad}
                    onChange={(e) => setNuevaHabilidad(e.target.value)}
                    maxLength={100}
                  />
                </div>

                <button
                  type="button"
                  onClick={agregarHabilidad}
                  disabled={!nuevaHabilidad.trim()}
                >
                  Agregar
                </button>

                <button type="submit" className="btn-primary">
                  {guardando ? "Guardando…" : "Guardar cambios"}
                </button>

                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setBorradorHabilidades(null);
                    setMensaje("");
                  }}
                >
                  Cancelar
                </button>
              </fieldset>
            </form>
          )}
        </section>

        {mensaje && <p role="status">{mensaje}</p>}
      </div>
    </main>
  );
}
