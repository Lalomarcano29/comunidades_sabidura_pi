import { useState } from "react";
import {
  actualizarMiPerfil,
  actualizarFotoPerfil,
  actualizarHabilidadesPerfil,
  enviarDocumentosOrganizacion,
  obtenerCatalogoHabilidades,
} from "./api.js";

import { auth } from "./firebase.js";

export default function Perfil({ perfil, onPerfilActualizado }) {
  const [editando, setEditando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [mensaje, setMensaje] = useState("");
  const [errorFoto, setErrorFoto] = useState("");
  const [borradorHabilidades, setBorradorHabilidades] = useState(null);
  const [nuevaHabilidad, setNuevaHabilidad] = useState("");
  const [catalogoHabilidades, setCatalogoHabilidades] = useState([]);
  const [cargandoCatalogo, setCargandoCatalogo] = useState(false);

  const nombre = perfil.nombre_mostrar;
  const foto = perfil.foto_perfil?.url;
  const biografia = perfil.biografia?.trim() || "";
  const persona = perfil.datos_persona;
  const habilidades = perfil.habilidades_destacadas ?? [];
  const hoy = new Date();
  const anioLimite = hoy.getFullYear() - 18;
  const mesLimite = hoy.getMonth();
  const ultimoDiaDelMes = new Date(anioLimite, mesLimite + 1, 0).getDate();
  const diaLimite = Math.min(hoy.getDate(), ultimoDiaDelMes);
  const fechaMaximaNacimiento = [
    anioLimite,
    String(mesLimite + 1).padStart(2, "0"),
    String(diaLimite).padStart(2, "0"),
  ].join("-");

  async function guardarDatos(e) {
    e.preventDefault();
    if (guardando) return;

    const usuario = auth.currentUser;
    if (!usuario) {
      setMensaje("Vuelve a iniciar sesión para guardar los cambios.");
      return;
    }

    const datos = new FormData(e.currentTarget);
    const nombreMostrar = datos.get("nombre_mostrar").trim();

    if (!nombreMostrar) {
      setMensaje("Escribe un nombre para mostrar.");
      return;
    }

    const cambios = {
      nombre_mostrar: nombreMostrar,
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

    if (archivo.size > 5 * 1024 * 1024) {
      setErrorFoto("La fotografía no puede superar los 5 MB.");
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
  async function guardarDocumentos(e) {
    e.preventDefault();
    if (guardando) return;

    const usuario = auth.currentUser;
    if (!usuario) {
      setMensaje("Vuelve a iniciar sesión para enviar los documentos.");
      return;
    }

    const formulario = e.currentTarget;
    const datos = new FormData(formulario);
    setGuardando(true);
    setMensaje("");

    try {
      const { mensaje: confirmacion, ...perfilActualizado } =
        await enviarDocumentosOrganizacion(usuario, datos);

      onPerfilActualizado(perfilActualizado);
      formulario.reset();
      setMensaje(confirmacion || "Documentos enviados para revisión.");
    } catch (error) {
      setMensaje(`No se pudieron enviar los documentos. ${error.message}`);
    } finally {
      setGuardando(false);
    }
  }
  async function abrirEditorHabilidades() {
    if (cargandoCatalogo) return;

    setCargandoCatalogo(true);
    setMensaje("");

    try {
      const catalogo = await obtenerCatalogoHabilidades();
      setCatalogoHabilidades(catalogo);
      setBorradorHabilidades([...habilidades]);
      setNuevaHabilidad("");
    } catch (error) {
      setMensaje(error.message);
    } finally {
      setCargandoCatalogo(false);
    }
  }

  function agregarHabilidad() {
    const seleccionada = catalogoHabilidades.find(
      (habilidad) => habilidad.id === nuevaHabilidad,
    );
    if (!seleccionada) return;

    if (
      borradorHabilidades.some(
        (habilidad) => habilidad.taxonomia_id === seleccionada.id,
      )
    ) {
      setMensaje("Esa habilidad u oficio ya está en la lista.");
      return;
    }

    setBorradorHabilidades([
      ...borradorHabilidades,
      { taxonomia_id: seleccionada.id, nombre: seleccionada.nombre },
    ]);
    setNuevaHabilidad("");
    setMensaje("");
  }
  async function guardarHabilidades(e) {
    e.preventDefault();
    if (guardando) return;

    if (nuevaHabilidad) {
      setMensaje("Pulsa Agregar para incluir la habilidad seleccionada.");
      return;
    }

    const noDisponible = borradorHabilidades.find(
      (habilidad) =>
        !catalogoHabilidades.some(
          (opcion) => opcion.id === habilidad.taxonomia_id,
        ),
    );

    if (noDisponible) {
      setMensaje(
        `Quita "${noDisponible.nombre}" de tu lista antes de guardar. Si aparece en el catálogo, puedes volver a agregarla desde el selector.`,
      );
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
                aria-invalid={Boolean(errorFoto)}
                aria-describedby={errorFoto ? "error-foto" : undefined}
                onChange={(e) => {
                  const archivo = e.currentTarget.files?.[0];
                  if (archivo && archivo.size > 5 * 1024 * 1024) {
                    e.currentTarget.value = "";
                    setErrorFoto("La fotografía no puede superar los 5 MB.");
                    return;
                  }

                  setErrorFoto("");
                }}
              />
              {errorFoto && (
                <p id="error-foto" role="alert">
                  {errorFoto}
                </p>
              )}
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
                    max={fechaMaximaNacimiento}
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
                  <select
                    id="nueva-habilidad"
                    value={nuevaHabilidad}
                    onChange={(e) => setNuevaHabilidad(e.target.value)}
                    disabled={catalogoHabilidades.length === 0}
                  >
                    <option value="">
                      {catalogoHabilidades.length === 0
                        ? "No hay habilidades disponibles"
                        : "Selecciona una habilidad u oficio"}
                    </option>
                    {catalogoHabilidades.map(({ id, nombre }) => (
                      <option key={id} value={id}>
                        {nombre}
                      </option>
                    ))}
                  </select>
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

        {["empresa", "institucion"].includes(perfil.tipo_cuenta) && (
          <section aria-labelledby="titulo-documentos">
            <h3 id="titulo-documentos">Documentos de la organización</h3>
            <p>
              Adjunta los cuatro documentos para solicitar autorización para
              publicar.
            </p>

            <form onSubmit={guardarDocumentos}>
              <fieldset disabled={guardando}>
                <legend>Archivos obligatorios</legend>

                {[
                  ["erut", "e-RUT de la organización"],
                  [
                    "documento_representacion",
                    "Documento de representación legal",
                  ],
                  ["cedula_anverso", "Cédula del representante (frente)"],
                  ["cedula_reverso", "Cédula del representante (reverso)"],
                ].map(([campo, etiqueta]) => (
                  <div className="form-field" key={campo}>
                    <label htmlFor={`documento-${campo}`}>{etiqueta}</label>
                    <input
                      id={`documento-${campo}`}
                      name={campo}
                      type="file"
                      accept=".pdf,.jpg,.jpeg,.png,.webp"
                      required
                    />
                  </div>
                ))}

                <button type="submit" className="btn-primary">
                  {guardando ? "Enviando…" : "Enviar documentos"}
                </button>
              </fieldset>
            </form>
          </section>
        )}

        {mensaje && <p role="status">{mensaje}</p>}
      </div>
    </main>
  );
}
