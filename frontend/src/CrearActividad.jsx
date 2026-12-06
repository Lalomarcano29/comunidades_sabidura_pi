import { useEffect, useState } from "react";
import {
  crearActividad,
  obtenerTaxonomiasAgrupadas,
  subirPortadaActividad,
} from "./api.js";
import { useAuth } from "./context/AuthContext.jsx";
import IconoSilueta from "./components/IconoSilueta.jsx";

export default function CrearActividad({
  perfil,
  onVolver,
  onIrAInscritas,
  onIrAPerfil,
  onActividadCreada,
}) {
  const { obtenerTokenValido, renovarToken } = useAuth();

  const [categorias, setCategorias] = useState([]);
  const [nivelesEsfuerzo, setNivelesEsfuerzo] = useState([]);
  const [accesibilidades, setAccesibilidades] = useState([]);
  const [cargandoCatalogos, setCargandoCatalogos] = useState(true);

  const [titulo, setTitulo] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [modalidad, setModalidad] = useState("presencial");
  const [categoriaId, setCategoriaId] = useState("");
  const [nivelEsfuerzoId, setNivelEsfuerzoId] = useState("");
  const [accesibilidadIds, setAccesibilidadIds] = useState([]);

  const [inicio, setInicio] = useState("");
  const [fin, setFin] = useState("");
  const [cuposTotal, setCuposTotal] = useState("15");
  const [montoCosto, setMontoCosto] = useState("0");

  const [comuna, setComuna] = useState("");
  const [direccionPrivada, setDireccionPrivada] = useState("");
  const [longitud, setLongitud] = useState("-70.6483");
  const [latitud, setLatitud] = useState("-33.4569");
  const [archivoPortada, setArchivoPortada] = useState(null);

  const [enviando, setEnviando] = useState(false);
  const [mensaje, setMensaje] = useState("");
  const [esError, setEsError] = useState(false);

  const puedePublicarFlag = Boolean(perfil?.puede_publicar_actividades);
  const esOrganizacionSinAprobacion =
    ["empresa", "institucion"].includes(perfil?.tipo_cuenta) &&
    !puedePublicarFlag;

  useEffect(() => {
    let activo = true;

    async function cargarCatalogos() {
      setCargandoCatalogos(true);
      try {
        const agrupadas = await obtenerTaxonomiasAgrupadas();
        if (!activo) return;

        const cats = Array.isArray(agrupadas?.categoria)
          ? agrupadas.categoria
          : [];
        const esfuerzos = Array.isArray(agrupadas?.nivel_esfuerzo)
          ? agrupadas.nivel_esfuerzo
          : [];
        const accs = Array.isArray(agrupadas?.accesibilidad)
          ? agrupadas.accesibilidad
          : [];

        setCategorias(cats);
        setNivelesEsfuerzo(esfuerzos);
        setAccesibilidades(accs);

        if (cats.length > 0) setCategoriaId(String(cats[0].id));
        if (esfuerzos.length > 0) setNivelEsfuerzoId(String(esfuerzos[0].id));
      } catch (error) {
        if (!activo) return;
        setEsError(true);
        setMensaje(
          error.message || "No se pudieron cargar las taxonomías de actividad.",
        );
      } finally {
        if (activo) setCargandoCatalogos(false);
      }
    }

    cargarCatalogos();
    return () => {
      activo = false;
    };
  }, []);

  async function ejecutarConAuth(operacion) {
    let token = await obtenerTokenValido();
    if (!token) {
      throw new Error("Vuelve a iniciar sesión para continuar.");
    }

    try {
      return await operacion(token);
    } catch (error) {
      if (error?.status === 401) {
        const renovado = await renovarToken();
        if (renovado) {
          return await operacion(renovado);
        }
      }
      throw error;
    }
  }

  function alternarAccesibilidad(idStr) {
    setAccesibilidadIds((prev) =>
      prev.includes(idStr)
        ? prev.filter((item) => item !== idStr)
        : [...prev, idStr],
    );
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (enviando) return;

    setMensaje("");
    setEsError(false);

    if (!puedePublicarFlag) {
      setEsError(true);
      setMensaje(
        esOrganizacionSinAprobacion
          ? "Debes tener tus documentos aprobados para publicar."
          : "Tu cuenta aún no está habilitada para publicar actividades (requiere ser persona de 18+ años u organización verificada como publicador).",
      );
      return;
    }

    const tituloLimpio = titulo.trim();
    const descripcionLimpia = descripcion.trim();
    if (!tituloLimpio || !descripcionLimpia) {
      setEsError(true);
      setMensaje("Completa el título y la descripción de la actividad.");
      return;
    }

    if (!categoriaId || !nivelEsfuerzoId) {
      setEsError(true);
      setMensaje("Selecciona una categoría y un nivel de esfuerzo.");
      return;
    }

    const fechaInicio = new Date(inicio);
    const fechaFin = new Date(fin);
    if (
      !inicio ||
      !fin ||
      Number.isNaN(fechaInicio.getTime()) ||
      Number.isNaN(fechaFin.getTime())
    ) {
      setEsError(true);
      setMensaje("Ingresa una fecha y hora de inicio y término válidas.");
      return;
    }
    if (fechaInicio <= new Date()) {
      setEsError(true);
      setMensaje("La fecha y hora de inicio deben ser futuras.");
      return;
    }
    if (fechaFin <= fechaInicio) {
      setEsError(true);
      setMensaje("La hora de término debe ser posterior a la de inicio.");
      return;
    }

    const cuposNum = Number(cuposTotal);
    if (!Number.isInteger(cuposNum) || cuposNum < 1) {
      setEsError(true);
      setMensaje(
        "El total de cupos debe ser un número entero mayor o igual a 1.",
      );
      return;
    }

    const textoCosto = String(montoCosto ?? "").trim();
    const montoNum = Number(textoCosto);
    if (
      textoCosto === "" ||
      !Number.isFinite(montoNum) ||
      !Number.isInteger(montoNum) ||
      montoNum < 0
    ) {
      setEsError(true);
      setMensaje(
        "El costo debe ser un número entero mayor o igual a 0 (sin decimales).",
      );
      return;
    }

    const categoriaObj = categorias.find((c) => String(c.id) === categoriaId);
    const esfuerzoObj = nivelesEsfuerzo.find(
      (n) => String(n.id) === nivelEsfuerzoId,
    );
    const accesibilidadObjs = accesibilidades
      .filter((a) => accesibilidadIds.includes(String(a.id)))
      .map((a) => ({
        taxonomia_id: String(a.id),
        nombre: a.nombre,
      }));

    const payload = {
      titulo: tituloLimpio,
      descripcion: descripcionLimpia,
      modalidad,
      clasificacion: {
        categoria: {
          taxonomia_id: String(categoriaObj.id),
          nombre: categoriaObj.nombre,
        },
        nivel_esfuerzo: {
          taxonomia_id: String(esfuerzoObj.id),
          nombre: esfuerzoObj.nombre,
        },
        accesibilidad: accesibilidadObjs,
      },
      horario: {
        inicio: fechaInicio.toISOString(),
        fin: fechaFin.toISOString(),
      },
      cupos: {
        total: cuposNum,
      },
      costo: {
        monto: montoNum,
      },
    };

    if (modalidad === "presencial" || modalidad === "mixta") {
      const comunaLimpia = comuna.trim();
      const direccionLimpia = direccionPrivada.trim();
      const lngNum = Number(longitud);
      const latNum = Number(latitud);

      if (!comunaLimpia || !direccionLimpia) {
        setEsError(true);
        setMensaje(
          "Indica la comuna y la dirección para actividades presenciales o mixtas.",
        );
        return;
      }

      if (
        !Number.isFinite(lngNum) ||
        !Number.isFinite(latNum) ||
        lngNum < -180 ||
        lngNum > 180 ||
        latNum < -90 ||
        latNum > 90
      ) {
        setEsError(true);
        setMensaje("Ingresa coordenadas válidas ([longitud, latitud]).");
        return;
      }

      payload.ubicacion = {
        comuna: comunaLimpia,
        direccion_privada: direccionLimpia,
        geo_exacta: {
          coordinates: [lngNum, latNum],
        },
      };
    }

    if (archivoPortada && archivoPortada.size > 5 * 1024 * 1024) {
      setEsError(true);
      setMensaje("La imagen de portada no puede superar los 5 MB.");
      return;
    }

    setEnviando(true);
    try {
      let creada = await ejecutarConAuth((tk) => crearActividad(tk, payload));

      if (archivoPortada && creada?.id) {
        try {
          creada = await ejecutarConAuth((tk) =>
            subirPortadaActividad(tk, creada.id, archivoPortada),
          );
        } catch (errPortada) {
          setEsError(false);
          setMensaje(
            `La actividad se publicó, pero falló la subida de portada: ${errPortada.message || ""}`,
          );
        }
      }

      if (typeof onActividadCreada === "function") {
        onActividadCreada(creada);
      } else if (typeof onVolver === "function") {
        onVolver();
      }
    } catch (error) {
      setEsError(true);
      setMensaje(error.message || "No se pudo publicar la actividad.");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <main className="perfil-pagina">
      <div className="perfil-contenedor">
        <header className="perfil-cabecera">
          <div className="perfil-cabecera-top">
            <div>
              <h1>Publicar actividad</h1>
              <p>Comparte un taller o encuentro con la comunidad.</p>
            </div>
            <div className="perfil-cabecera-acciones">
              <button
                type="button"
                className="perfil-btn-mini"
                onClick={onVolver}
                disabled={enviando}
              >
                Volver
              </button>
            </div>
          </div>
        </header>

        {!puedePublicarFlag && (
          <p role="alert" className="perfil-alerta-error">
            {esOrganizacionSinAprobacion
              ? "Debes tener tus documentos aprobados para publicar."
              : "Tu perfil actual no cumple los requisitos para crear actividades (se requiere ser persona de 18+ años u organización verificada como publicador)."}
          </p>
        )}

        {mensaje && (
          <p
            role={esError ? "alert" : "status"}
            className={
              esError ? "perfil-alerta-error" : "perfil-alerta-estado"
            }
          >
            {mensaje}
          </p>
        )}

        <section className="perfil-tarjeta">
          <form onSubmit={handleSubmit} className="perfil-bloque-stack">
            <div className="form-field">
              <label htmlFor="act-titulo">Título de la actividad *</label>
              <input
                id="act-titulo"
                type="text"
                maxLength={150}
                placeholder="Ej.: Taller de huerto urbano"
                value={titulo}
                onChange={(e) => setTitulo(e.target.value)}
                required
                disabled={enviando || cargandoCatalogos}
              />
            </div>

            <div className="form-field">
              <label htmlFor="act-descripcion">Descripción *</label>
              <textarea
                id="act-descripcion"
                rows={4}
                className="textarea-perfil"
                placeholder="Cuéntanos de qué se trata, a quién está dirigida y qué se realizará…"
                value={descripcion}
                onChange={(e) => setDescripcion(e.target.value)}
                required
                disabled={enviando || cargandoCatalogos}
              />
            </div>

            <div className="form-field">
              <label htmlFor="act-modalidad">Modalidad *</label>
              <select
                id="act-modalidad"
                className="perfil-select"
                value={modalidad}
                onChange={(e) => setModalidad(e.target.value)}
                disabled={enviando}
              >
                <option value="presencial">Presencial</option>
                <option value="online">En línea</option>
                <option value="mixta">Mixta</option>
              </select>
            </div>

            <div className="form-field">
              <label htmlFor="act-categoria">Categoría *</label>
              <select
                id="act-categoria"
                className="perfil-select"
                value={categoriaId}
                onChange={(e) => setCategoriaId(e.target.value)}
                disabled={enviando || cargandoCatalogos}
                required
              >
                <option value="">
                  {cargandoCatalogos
                    ? "Cargando categorías…"
                    : "Selecciona una categoría"}
                </option>
                {categorias.map((cat) => (
                  <option key={cat.id} value={String(cat.id)}>
                    {cat.nombre}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-field">
              <label htmlFor="act-esfuerzo">Nivel de esfuerzo *</label>
              <select
                id="act-esfuerzo"
                className="perfil-select"
                value={nivelEsfuerzoId}
                onChange={(e) => setNivelEsfuerzoId(e.target.value)}
                disabled={enviando || cargandoCatalogos}
                required
              >
                <option value="">
                  {cargandoCatalogos
                    ? "Cargando niveles…"
                    : "Selecciona nivel de esfuerzo"}
                </option>
                {nivelesEsfuerzo.map((niv) => (
                  <option key={niv.id} value={String(niv.id)}>
                    {niv.nombre}
                  </option>
                ))}
              </select>
            </div>

            {accesibilidades.length > 0 && (
              <div className="form-field">
                <span className="info-label">Accesibilidad (opcional)</span>
                <div className="habilidades-lista">
                  {accesibilidades.map((acc) => {
                    const idStr = String(acc.id);
                    const marcada = accesibilidadIds.includes(idStr);
                    return (
                      <label
                        key={idStr}
                        className="habilidad-pill"
                        style={{ cursor: "pointer" }}
                      >
                        <input
                          type="checkbox"
                          checked={marcada}
                          onChange={() => alternarAccesibilidad(idStr)}
                          disabled={enviando}
                          style={{ width: "auto", minHeight: "auto" }}
                        />
                        <span>{acc.nombre}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="form-field">
              <label htmlFor="act-inicio">Fecha y hora de inicio *</label>
              <input
                id="act-inicio"
                type="datetime-local"
                value={inicio}
                onChange={(e) => setInicio(e.target.value)}
                required
                disabled={enviando}
              />
            </div>

            <div className="form-field">
              <label htmlFor="act-fin">Fecha y hora de término *</label>
              <input
                id="act-fin"
                type="datetime-local"
                value={fin}
                onChange={(e) => setFin(e.target.value)}
                required
                disabled={enviando}
              />
            </div>

            <div className="form-field">
              <label htmlFor="act-cupos">Total de cupos *</label>
              <input
                id="act-cupos"
                type="number"
                min="1"
                step="1"
                value={cuposTotal}
                onChange={(e) => setCuposTotal(e.target.value)}
                required
                disabled={enviando}
              />
            </div>

            <div className="form-field">
              <label htmlFor="act-costo">Costo en CLP (0 = gratuito)</label>
              <input
                id="act-costo"
                type="number"
                min="0"
                step="1"
                value={montoCosto}
                onChange={(e) => setMontoCosto(e.target.value)}
                disabled={enviando}
              />
            </div>

            {(modalidad === "presencial" || modalidad === "mixta") && (
              <>
                <div className="form-field">
                  <label htmlFor="act-comuna">Comuna *</label>
                  <input
                    id="act-comuna"
                    type="text"
                    placeholder="Ej.: Ñuñoa"
                    value={comuna}
                    onChange={(e) => setComuna(e.target.value)}
                    required
                    disabled={enviando}
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="act-direccion">Dirección *</label>
                  <input
                    id="act-direccion"
                    type="text"
                    placeholder="Ej.: Av. Irarrázaval 2434"
                    value={direccionPrivada}
                    onChange={(e) => setDireccionPrivada(e.target.value)}
                    required
                    disabled={enviando}
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="act-lng">Longitud (GPS) *</label>
                  <input
                    id="act-lng"
                    type="number"
                    step="any"
                    value={longitud}
                    onChange={(e) => setLongitud(e.target.value)}
                    required
                    disabled={enviando}
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="act-lat">Latitud (GPS) *</label>
                  <input
                    id="act-lat"
                    type="number"
                    step="any"
                    value={latitud}
                    onChange={(e) => setLatitud(e.target.value)}
                    required
                    disabled={enviando}
                  />
                </div>
              </>
            )}

            <div className="form-field">
              <label htmlFor="act-portada">
                Imagen de portada (opcional, máx. 5 MB)
              </label>
              <input
                id="act-portada"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                disabled={enviando}
                onChange={(e) =>
                  setArchivoPortada(e.currentTarget.files?.[0] || null)
                }
              />
            </div>

            <div className="form-acciones">
              <button
                type="button"
                className="btn-secondary"
                onClick={onVolver}
                disabled={enviando}
              >
                Cancelar
              </button>
              <button
                type="submit"
                className="btn-primary"
                disabled={enviando || cargandoCatalogos || !puedePublicarFlag}
              >
                {enviando ? "Publicando…" : "Publicar actividad"}
              </button>
            </div>
          </form>
        </section>
      </div>

      <nav className="app-bottom-nav" aria-label="Navegación principal">
        {typeof onVolver === "function" && (
          <button
            type="button"
            className="app-bottom-nav__btn"
            disabled={enviando}
            onClick={onVolver}
          >
            <IconoSilueta nombre="explorar" />
            <span>Explorar</span>
          </button>
        )}

        {typeof onIrAInscritas === "function" && (
          <button
            type="button"
            className="app-bottom-nav__btn"
            disabled={enviando}
            onClick={onIrAInscritas}
          >
            <IconoSilueta nombre="inscritas" />
            <span>Inscritas</span>
          </button>
        )}

        <button
          type="button"
          className="app-bottom-nav__btn app-bottom-nav__btn--activa"
          disabled={enviando}
        >
          <IconoSilueta nombre="publicar" />
          <span>Publicar</span>
        </button>

        {typeof onIrAPerfil === "function" && (
          <button
            type="button"
            className="app-bottom-nav__btn"
            disabled={enviando}
            onClick={onIrAPerfil}
          >
            <IconoSilueta nombre="perfil" />
            <span>Perfil</span>
          </button>
        )}
      </nav>
    </main>
  );
}