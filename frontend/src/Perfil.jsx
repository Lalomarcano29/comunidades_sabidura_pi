import { useState } from "react";
import {
  actualizarFotoPerfil,
  actualizarHabilidadesPerfil,
  actualizarMiPerfil,
  enviarDocumentosOrganizacion,
  obtenerCatalogoHabilidades,
  obtenerMiPerfil,
  ejecutarSolicitudAutenticada,
} from "./api.js";
import { useAuth } from "./context/useAuth.js";
import IconoSilueta from "./components/IconoSilueta.jsx";
import CredencialesPerfil from "./components/CredencialesPerfil.jsx";

function aTextoSeguro(valor, fallback = "") {
  if (typeof valor === "string") return valor;
  if (typeof valor === "number" || typeof valor === "boolean") {
    return String(valor);
  }
  if (Array.isArray(valor)) {
    return valor.map((v) => aTextoSeguro(v)).filter(Boolean).join(" ");
  }
  if (valor && typeof valor === "object") {
    return Object.values(valor)
      .map((v) => aTextoSeguro(v))
      .filter(Boolean)
      .join(" ");
  }
  return fallback;
}

function calcularFechaMaximaNacimiento() {
  const hoy = new Date();
  const anioLimite = hoy.getFullYear() - 18;
  const mesLimite = hoy.getMonth();
  const ultimoDia = new Date(anioLimite, mesLimite + 1, 0).getDate();
  const diaLimite = Math.min(hoy.getDate(), ultimoDia);

  return [
    anioLimite,
    String(mesLimite + 1).padStart(2, "0"),
    String(diaLimite).padStart(2, "0"),
  ].join("-");
}

function etiquetaTipoCuenta(tipoCuenta) {
  if (tipoCuenta === "persona") return "Participante de la comunidad";
  if (tipoCuenta === "empresa") return "Empresa";
  if (tipoCuenta === "institucion") return "Institución";
  return "Miembro de la comunidad";
}

function formatearFechaCorta(fechaIso) {
  if (!fechaIso || typeof fechaIso !== "string") return "No registrada";
  const partes = fechaIso.split("T")[0].split("-");
  if (partes.length !== 3) return fechaIso;
  return `${partes[2]}/${partes[1]}/${partes[0]}`;
}

export default function Perfil({
  perfil,
  onPerfilActualizado,
  onCerrarSesion,
  onIrAExplorar,
  onIrAInscritas,
  onIrACrear,
}) {
  const { obtenerTokenValido, renovarToken } = useAuth();

  const [editando, setEditando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [mensaje, setMensaje] = useState("");
  const [esError, setEsError] = useState(false);
  const [errorFoto, setErrorFoto] = useState("");
  const [borradorHabilidades, setBorradorHabilidades] = useState([]);
  const [nuevaHabilidadId, setNuevaHabilidadId] = useState("");
  const [catalogoHabilidades, setCatalogoHabilidades] = useState([]);
  const [cargandoCatalogo, setCargandoCatalogo] = useState(false);

  const nombre = aTextoSeguro(perfil?.nombre_mostrar, "Usuario");
  const foto = aTextoSeguro(perfil?.foto_perfil?.url);
  const biografia = aTextoSeguro(perfil?.biografia).trim();
  const persona = perfil?.datos_persona || null;
  const entidad = perfil?.datos_entidad || null;
  const habilidades = Array.isArray(perfil?.habilidades_destacadas)
    ? perfil.habilidades_destacadas
    : [];
  const comuna =
    aTextoSeguro(perfil?.comuna).trim() ||
    aTextoSeguro(perfil?.ubicacion?.comuna).trim() ||
    aTextoSeguro(entidad?.comuna).trim();
  const fechaMaximaNacimiento = calcularFechaMaximaNacimiento();
  const puedePublicar = Boolean(perfil?.puede_publicar_actividades);

  const avatarFallback = `https://ui-avatars.com/api/?name=${encodeURIComponent(
    nombre,
  )}&background=e9f6d5&color=07532c&size=160`;

  function notificarEstado(texto, error = false) {
    setMensaje(aTextoSeguro(texto));
    setEsError(Boolean(error));
  }

  function ejecutarConAuth(operacion) {
  return ejecutarSolicitudAutenticada(operacion, {
    obtenerTokenValido,
    renovarToken,
  });
}

  async function refrescarPerfilSilencioso() {
    try {
      const actualizado = await ejecutarConAuth((tk) => obtenerMiPerfil(tk));
      if (actualizado) {
        onPerfilActualizado(actualizado);
      }
    } catch {
      // Mantiene el perfil ya retornado por la operación
    }
  }

  async function entrarModoEdicion() {
    if (guardando || cargandoCatalogo) return;

    notificarEstado("", false);
    setErrorFoto("");
    setBorradorHabilidades([...habilidades]);
    setNuevaHabilidadId("");
    setEditando(true);

    if (persona) {
      setCargandoCatalogo(true);
      try {
        const catalogo = await obtenerCatalogoHabilidades();
        setCatalogoHabilidades(Array.isArray(catalogo) ? catalogo : []);
      } catch (error) {
        notificarEstado(
          aTextoSeguro(
            error?.message,
            "No se pudo cargar el catálogo de habilidades.",
          ),
          true,
        );
      } finally {
        setCargandoCatalogo(false);
      }
    }
  }

  function agregarHabilidad() {
    if (!nuevaHabilidadId) return;

    const seleccionada = catalogoHabilidades.find(
      (item) => String(item.id) === String(nuevaHabilidadId),
    );
    if (!seleccionada) return;

    const yaExiste = borradorHabilidades.some(
      (item) => String(item.taxonomia_id) === String(seleccionada.id),
    );
    if (yaExiste) {
      notificarEstado("Esa habilidad u oficio ya está en la lista.", true);
      return;
    }

    setBorradorHabilidades([
      ...borradorHabilidades,
      { taxonomia_id: seleccionada.id, nombre: seleccionada.nombre },
    ]);
    setNuevaHabilidadId("");
    notificarEstado("", false);
  }

  function quitarHabilidad(indice) {
    setBorradorHabilidades(
      borradorHabilidades.filter((_, idx) => idx !== indice),
    );
    notificarEstado("", false);
  }

  async function guardarTodo(e) {
    e.preventDefault();
    if (guardando) return;

    if (persona && nuevaHabilidadId) {
      notificarEstado(
        "Pulsa Agregar para incluir la habilidad seleccionada antes de guardar.",
        true,
      );
      return;
    }

    const datos = new FormData(e.currentTarget);
    const nombreMostrar = String(datos.get("nombre_mostrar") || "").trim();
    if (!nombreMostrar) {
      notificarEstado("Escribe un nombre para mostrar.", true);
      return;
    }

    const cambios = {
      nombre_mostrar: nombreMostrar,
      biografia: String(datos.get("biografia") || "").trim(),
      comuna: String(datos.get("comuna") || "").trim(),
      telefono: String(datos.get("telefono") || "").trim(),
    };

    if (persona) {
      const nombres = String(datos.get("nombres") || "").trim();
      const apellidos = String(datos.get("apellidos") || "").trim();
      const fechaNacimiento = String(datos.get("fecha_nacimiento") || "");

      if (!nombres || !apellidos || !fechaNacimiento) {
        notificarEstado(
          "Completa nombres, apellidos y fecha de nacimiento.",
          true,
        );
        return;
      }

      if (fechaNacimiento > fechaMaximaNacimiento) {
        notificarEstado(
          "Debes tener al menos 18 años para registrar esta fecha de nacimiento.",
          true,
        );
        return;
      }

      cambios.nombres = nombres;
      cambios.apellidos = apellidos;
      cambios.fecha_nacimiento = fechaNacimiento;
    }

    if (entidad) {
      const razonSocial = String(datos.get("razon_social") || "").trim();
      if (!razonSocial) {
        notificarEstado("Completa la razón social de la organización.", true);
        return;
      }
      cambios.razon_social = razonSocial;
    }

    setGuardando(true);
    notificarEstado("", false);

    try {
      let perfilActualizado = await ejecutarConAuth((tk) =>
        actualizarMiPerfil(tk, cambios),
      );

      if (persona) {
        perfilActualizado = await ejecutarConAuth((tk) =>
          actualizarHabilidadesPerfil(tk, borradorHabilidades),
        );
      }

      onPerfilActualizado(perfilActualizado);
      await refrescarPerfilSilencioso();
      setEditando(false);
      notificarEstado("Cambios guardados correctamente.", false);
    } catch (error) {
      notificarEstado(
        `No se pudo guardar el perfil. ${aTextoSeguro(error?.message)}`.trim(),
        true,
      );
    } finally {
      setGuardando(false);
    }
  }

  async function guardarFoto(e) {
    const inputEl = e.currentTarget;
    const archivo = inputEl.files?.[0];
    if (!archivo) return;

    setErrorFoto("");
    notificarEstado("", false);

    if (archivo.size > 5 * 1024 * 1024) {
      inputEl.value = "";
      setErrorFoto("La fotografía no puede superar los 5 MB.");
      return;
    }

    setGuardando(true);
    notificarEstado("Actualizando fotografía…", false);

    try {
      const perfilActualizado = await ejecutarConAuth((tk) =>
        actualizarFotoPerfil(tk, archivo),
      );
      onPerfilActualizado(perfilActualizado);
      await refrescarPerfilSilencioso();
      inputEl.value = "";
      notificarEstado("Fotografía actualizada.", false);
    } catch (error) {
      setErrorFoto(
        aTextoSeguro(error?.message, "No se pudo actualizar la fotografía."),
      );
      notificarEstado("", false);
    } finally {
      setGuardando(false);
    }
  }

  async function guardarDocumentos(e) {
    e.preventDefault();
    if (guardando) return;

    const formulario = e.currentTarget;
    const datos = new FormData(formulario);

    setGuardando(true);
    notificarEstado("", false);

    try {
      const respuesta = await ejecutarConAuth((tk) =>
        enviarDocumentosOrganizacion(tk, datos),
      );
      const { mensaje: confirmacion, ...perfilActualizado } = respuesta || {};
      if (perfilActualizado && perfilActualizado.id) {
        onPerfilActualizado(perfilActualizado);
      }
      await refrescarPerfilSilencioso();
      formulario.reset();
      notificarEstado(
        aTextoSeguro(confirmacion, "Documentos enviados para revisión."),
        false,
      );
    } catch (error) {
      notificarEstado(
        `No se pudieron enviar los documentos. ${aTextoSeguro(error?.message)}`.trim(),
        true,
      );
    } finally {
      setGuardando(false);
    }
  }

  function renderBarraInferior() {
    return (
      <nav className="app-bottom-nav" aria-label="Navegación principal">
        {typeof onIrAExplorar === "function" && (
          <button
            type="button"
            className="app-bottom-nav__btn"
            disabled={guardando}
            onClick={onIrAExplorar}
          >
            <IconoSilueta nombre="explorar" />
            <span>Explorar</span>
          </button>
        )}

        {typeof onIrAInscritas === "function" && (
          <button
            type="button"
            className="app-bottom-nav__btn"
            disabled={guardando}
            onClick={onIrAInscritas}
          >
            <IconoSilueta nombre="inscritas" />
            <span>Inscritas</span>
          </button>
        )}

        {puedePublicar && typeof onIrACrear === "function" && (
          <button
            type="button"
            className="app-bottom-nav__btn"
            disabled={guardando}
            onClick={onIrACrear}
          >
            <IconoSilueta nombre="publicar" />
            <span>Publicar</span>
          </button>
        )}

        <button
          type="button"
          className="app-bottom-nav__btn app-bottom-nav__btn--activa"
          disabled={guardando}
        >
          <IconoSilueta nombre="perfil" />
          <span>Perfil</span>
        </button>
      </nav>
    );
  }

  const imagenActual = foto || avatarFallback;
  const textoMensaje = aTextoSeguro(mensaje);

  return (
    <main className="perfil-pagina">
      <div className="perfil-contenedor">
        <header className="perfil-cabecera">
          <div className="perfil-cabecera-top">
            <div>
              <h1>{editando ? "Editar Perfil" : "Mi Perfil"}</h1>
              <p>
                {editando
                  ? "Actualiza tu fotografía, datos, habilidades y biografía."
                  : "Gestiona tu información y cómo se muestra en la comunidad."}
              </p>
            </div>
            <div className="perfil-cabecera-acciones">
              {typeof onCerrarSesion === "function" && (
                <button
                  type="button"
                  className="perfil-btn-mini perfil-btn-salir"
                  onClick={onCerrarSesion}
                  disabled={guardando}
                >
                  Cerrar sesión
                </button>
              )}
            </div>
          </div>
        </header>

        {textoMensaje && (
          <p
            role={esError ? "alert" : "status"}
            className={
              esError ? "perfil-alerta-error" : "perfil-alerta-estado"
            }
          >
            {textoMensaje}
          </p>
        )}

        {!editando ? (
          <>
            <section className="perfil-tarjeta tarjeta-resumen">
              <img
                src={imagenActual}
                alt={`Foto de perfil de ${nombre}`}
                className="perfil-avatar"
              />
              <div className="perfil-info-basica">
                <h2>{nombre}</h2>
                <span className="badge-rol">
                  {etiquetaTipoCuenta(perfil?.tipo_cuenta)}
                </span>
                {comuna && <p className="perfil-ubicacion">{comuna}</p>}
              </div>
              <button
                type="button"
                className="btn-editar-perfil"
                onClick={entrarModoEdicion}
                disabled={guardando || cargandoCatalogo}
              >
                {cargandoCatalogo ? "Cargando…" : "Editar perfil"}
              </button>
            </section>

            <section className="perfil-tarjeta">
              <h3 className="tarjeta-titulo">Información pública</h3>
              <p className="tarjeta-subtitulo">
                Esta información puede ser vista por otras personas de la
                comunidad.
              </p>

              <div className="info-row">
                <p className="info-label">Nombre visible</p>
                <p className="info-valor">{nombre}</p>
              </div>
              {persona && (
                <div className="info-row">
                  <p className="info-label">Nombre legal</p>
                  <p className="info-valor">
                    {`${aTextoSeguro(persona.nombres)} ${aTextoSeguro(persona.apellidos)}`.trim()}
                  </p>
                </div>
              )}
              {entidad && (
                <div className="info-row">
                  <p className="info-label">Razón social</p>
                  <p className="info-valor">
                    {aTextoSeguro(entidad.razon_social)}
                  </p>
                </div>
              )}
              <div className="info-row">
                <p className="info-label">Comuna</p>
                <p className="info-valor">{comuna || "No indicada"}</p>
              </div>
              <div className="info-row">
                <p className="info-label">Biografía</p>
                <p className="info-valor">
                  {biografia || "Aún no has escrito una biografía."}
                </p>
              </div>
            </section>

            {persona && (
              <section
                className="perfil-tarjeta"
                aria-labelledby="titulo-habilidades"
              >
                <h3 id="titulo-habilidades" className="tarjeta-titulo">
                  Habilidades y oficios
                </h3>
                <p className="tarjeta-subtitulo">
                  Registradas en tu perfil para compartir con la comunidad.
                </p>

                {habilidades.length > 0 ? (
                  <ul className="habilidades-lista">
                    {habilidades.map((habilidad, idx) => (
                      <li
                        key={habilidad.taxonomia_id || idx}
                        className="habilidad-pill"
                      >
                        {aTextoSeguro(habilidad.nombre)}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="tarjeta-subtitulo">
                    Aún no has registrado tus habilidades u oficios. Compártelos
                    para dar a conocer tu experiencia y aportar como mentor/a a
                    la comunidad.
                  </p>
                )}
              </section>
            )}

            <section className="perfil-tarjeta">
              <h3 className="tarjeta-titulo">Información privada</h3>
              <p className="tarjeta-subtitulo">Solo visible para ti.</p>

              {persona && (
                <div className="info-row">
                  <p className="info-label">Fecha de nacimiento</p>
                  <p className="info-valor">
                    {formatearFechaCorta(persona.fecha_nacimiento)}
                  </p>
                </div>
              )}
              {entidad?.rut && (
                <div className="info-row">
                  <p className="info-label">RUT organización</p>
                  <p className="info-valor">{aTextoSeguro(entidad.rut)}</p>
                </div>
              )}
              <div className="info-row">
                <p className="info-label">Correo electrónico</p>
                <p className="info-valor">
                  {aTextoSeguro(perfil?.correo, "No disponible")}
                </p>
              </div>
              <div className="info-row">
                <p className="info-label">Teléfono</p>
                <p className="info-valor">
                  {aTextoSeguro(perfil?.telefono, "No registrado")}
                </p>
              </div>

              <CredencialesPerfil
                correoActual={perfil?.correo}
                onCerrarSesion={onCerrarSesion}
              />

              <div className="aviso-privacidad-caja">
                <span>
                  Tu información personal se utiliza solo para gestionar tu
                  perfil y no se comparte con terceros.
                </span>
              </div>
            </section>

            {["empresa", "institucion"].includes(perfil?.tipo_cuenta) && (
              <section
                className="perfil-tarjeta"
                aria-labelledby="titulo-documentos"
              >
                <h3 id="titulo-documentos" className="tarjeta-titulo">
                  Documentos de la organización
                </h3>
                <p className="tarjeta-subtitulo">
                  Adjunta los cuatro documentos para solicitar autorización para
                  publicar.
                </p>

                <form
                  onSubmit={guardarDocumentos}
                  className="perfil-bloque-stack"
                >
                  <fieldset
                    disabled={guardando}
                    className="perfil-fieldset-limpio"
                  >
                    <legend className="perfil-legend">
                      Archivos obligatorios
                    </legend>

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
          </>
        ) : (
          <form onSubmit={guardarTodo} className="perfil-contenedor">
            <section className="perfil-tarjeta foto-edicion">
              <img
                src={imagenActual}
                alt="Tu fotografía actual"
                className="perfil-avatar perfil-avatar--grande"
              />
              <div className="foto-edicion-acciones">
                <label htmlFor="nueva-foto" className="perfil-btn-archivo">
                  Cambiar fotografía
                  <input
                    id="nueva-foto"
                    name="foto"
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    style={{ display: "none" }}
                    disabled={guardando}
                    aria-invalid={Boolean(errorFoto)}
                    aria-describedby={errorFoto ? "error-foto" : undefined}
                    onChange={guardarFoto}
                  />
                </label>
                {errorFoto && (
                  <p id="error-foto" role="alert" className="perfil-alerta-error">
                    {aTextoSeguro(errorFoto)}
                  </p>
                )}
              </div>
            </section>

            <section className="perfil-tarjeta">
              <h3 className="tarjeta-titulo">Datos personales</h3>
              <div className="perfil-bloque-stack">
                <div className="form-field">
                  <label htmlFor="nombre-visible">Nombre visible</label>
                  <input
                    id="nombre-visible"
                    name="nombre_mostrar"
                    defaultValue={nombre}
                    maxLength={100}
                    required
                    disabled={guardando}
                  />
                </div>

                {persona && (
                  <>
                    <div className="form-field">
                      <label htmlFor="perfil-nombres">Nombres</label>
                      <input
                        id="perfil-nombres"
                        name="nombres"
                        defaultValue={aTextoSeguro(persona.nombres)}
                        maxLength={100}
                        required
                        disabled={guardando}
                      />
                    </div>

                    <div className="form-field">
                      <label htmlFor="perfil-apellidos">Apellidos</label>
                      <input
                        id="perfil-apellidos"
                        name="apellidos"
                        defaultValue={aTextoSeguro(persona.apellidos)}
                        maxLength={100}
                        required
                        disabled={guardando}
                      />
                    </div>
                  </>
                )}

                {entidad && (
                  <div className="form-field">
                    <label htmlFor="perfil-razon-social">Razón social</label>
                    <input
                      id="perfil-razon-social"
                      name="razon_social"
                      defaultValue={aTextoSeguro(entidad.razon_social)}
                      maxLength={200}
                      required
                      disabled={guardando}
                    />
                  </div>
                )}

                <div className="form-field">
                  <label htmlFor="perfil-comuna">Comuna (opcional)</label>
                  <input
                    id="perfil-comuna"
                    name="comuna"
                    defaultValue={comuna}
                    maxLength={100}
                    disabled={guardando}
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="perfil-telefono">Teléfono</label>
                  <input
                    id="perfil-telefono"
                    name="telefono"
                    type="tel"
                    defaultValue={aTextoSeguro(perfil?.telefono)}
                    maxLength={20}
                    placeholder="+56912345678"
                    disabled={guardando}
                  />
                </div>
              </div>
            </section>

            {persona && (
              <section className="perfil-tarjeta">
                <h3 className="tarjeta-titulo">Datos sensibles (privados)</h3>
                <p className="tarjeta-subtitulo">
                  Tus datos sensibles son privados y se usan solo para
                  validación.
                </p>
                <div className="form-field">
                  <label htmlFor="perfil-nacimiento">Fecha de nacimiento</label>
                  <input
                    id="perfil-nacimiento"
                    name="fecha_nacimiento"
                    type="date"
                    max={fechaMaximaNacimiento}
                    defaultValue={aTextoSeguro(persona.fecha_nacimiento)}
                    required
                    disabled={guardando}
                  />
                </div>
                <div className="aviso-privacidad-caja">
                  <span>
                    Solo tú y el sistema pueden ver tus datos sensibles.
                  </span>
                </div>
              </section>
            )}

            {persona && (
              <section
                className="perfil-tarjeta"
                aria-labelledby="titulo-editar-habilidades"
              >
                <h3 id="titulo-editar-habilidades" className="tarjeta-titulo">
                  Habilidades y oficios
                </h3>
                <p className="tarjeta-subtitulo">
                  Agrega o quita habilidades; se guardarán al confirmar los
                  cambios del perfil.
                </p>

                <div className="perfil-bloque-stack">
                  {borradorHabilidades.length > 0 ? (
                    <ul className="habilidades-lista">
                      {borradorHabilidades.map((habilidad, indice) => (
                        <li
                          key={`${habilidad.taxonomia_id}-${indice}`}
                          className="habilidad-pill"
                        >
                          <span>{aTextoSeguro(habilidad.nombre)}</span>
                          <button
                            type="button"
                            className="habilidad-quitar"
                            aria-label={`Quitar ${aTextoSeguro(habilidad.nombre)}`}
                            onClick={() => quitarHabilidad(indice)}
                            disabled={guardando}
                          >
                            ×
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="tarjeta-subtitulo">
                      No hay habilidades seleccionadas.
                    </p>
                  )}

                  <div className="form-field">
                    <label htmlFor="nueva-habilidad">Habilidad u oficio</label>
                    <select
                      id="nueva-habilidad"
                      className="perfil-select"
                      value={nuevaHabilidadId}
                      onChange={(e) => setNuevaHabilidadId(e.target.value)}
                      disabled={guardando || catalogoHabilidades.length === 0}
                    >
                      <option value="">
                        {cargandoCatalogo
                          ? "Cargando catálogo…"
                          : catalogoHabilidades.length === 0
                            ? "No hay habilidades disponibles"
                            : "Selecciona una habilidad u oficio"}
                      </option>
                      {catalogoHabilidades.map(
                        ({ id, nombre: nombreItem }) => (
                          <option key={id} value={id}>
                            {aTextoSeguro(nombreItem)}
                          </option>
                        ),
                      )}
                    </select>
                  </div>

                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={agregarHabilidad}
                    disabled={guardando || !nuevaHabilidadId}
                  >
                    Agregar habilidad
                  </button>
                </div>
              </section>
            )}

            <section className="perfil-tarjeta">
              <h3 className="tarjeta-titulo">Biografía</h3>
              <div className="form-field">
                <label htmlFor="biografia">Acerca de ti</label>
                <textarea
                  id="biografia"
                  name="biografia"
                  defaultValue={biografia}
                  placeholder="Me gusta aprender, compartir experiencias y participar en actividades de mi barrio."
                  rows={4}
                  maxLength={300}
                  className="textarea-perfil"
                  disabled={guardando}
                />
              </div>
            </section>

            <div className="form-acciones">
              <button
                type="button"
                className="btn-secondary"
                disabled={guardando}
                onClick={() => {
                  setErrorFoto("");
                  setNuevaHabilidadId("");
                  notificarEstado("", false);
                  setEditando(false);
                }}
              >
                Cancelar
              </button>
              <button type="submit" className="btn-primary" disabled={guardando}>
                {guardando ? "Guardando…" : "Guardar cambios"}
              </button>
            </div>
          </form>
        )}
      </div>
      {renderBarraInferior()}
    </main>
  );
}