import {
  Link,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import RutaProtegida from "./components/RutaProtegida.jsx";
import { useEffect, useState } from "react";
import "./App.css";
import ilustracionComunitaria from "./assets/ilustracion-comunitaria.png";
import marcaPersonas from "./assets/marca-personas.svg";
import marcaCentro from "./assets/marca-centro.svg";
import { iniciarSesionBackend, solicitarRecuperacionClave } from "./api.js";
import { useAuth } from "./context/useAuth.js";
import Registro from "./Registro.jsx";
import Perfil from "./Perfil.jsx";
import Actividades from "./Actividades.jsx";
import CrearActividad from "./CrearActividad.jsx";
import RutaAdmin from "./components/RutaAdmin.jsx";
import ChatActividad from "./ChatActividad.jsx";
import PanelReportes from "./components/PanelReportes.jsx";
import PanelDetalleReporte from "./components/PanelDetalleReporte.jsx";
import PanelPerfilReportado from "./components/PanelPerfilReportado.jsx";
import PanelDetalleOrganizacion from "./components/PanelDetalleOrganizacion.jsx";
import PanelOrganizaciones from "./components/PanelOrganizaciones.jsx";
import PanelTaxonomias from "./components/PanelTaxonomias.jsx";
import PanelUsuarios from "./components/PanelUsuarios.jsx";

function App() {
  const [correo, setCorreo] = useState("");
  const [tokenRegistroPendiente, setTokenRegistroPendiente] = useState(null);

  const pantallas = (
    <Pantallas
      correo={correo}
      setCorreo={setCorreo}
      tokenRegistroPendiente={tokenRegistroPendiente}
      setTokenRegistroPendiente={setTokenRegistroPendiente}
    />
  );
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/actividades" replace />} />
      <Route path="/login" element={pantallas} />
      <Route path="/registro" element={pantallas} />
      <Route path="/recuperar-clave" element={pantallas} />

      <Route element={<RutaProtegida />}>
        <Route path="/actividades" element={pantallas} />
        <Route path="/mis-inscripciones" element={pantallas} />
        <Route path="/perfil" element={pantallas} />
        <Route path="/actividades/nueva" element={pantallas} />
        <Route path="/actividades/:id" element={pantallas} />
        <Route path="/actividades/:id/chat" element={<ChatActividad />} />
      </Route>
      <Route path="*" element={<PaginaNoEncontrada />} />
      <Route element={<RutaAdmin />}>
        <Route path="/admin-panel/organizaciones" element={<PanelOrganizaciones />} />
        <Route path="/admin-panel/organizaciones/:id" element={<PanelDetalleOrganizacion />} />
        <Route path="/admin-panel/taxonomias" element={<PanelTaxonomias />} />
        <Route path="/admin-panel/usuarios" element={<PanelUsuarios />} />
        <Route path="/admin-panel/reportes" element={<PanelReportes />} />
        <Route path="/admin-panel/reportes/:reporteId" element={<PanelDetalleReporte />} />
        <Route
          path="/admin-panel/reportes/:reporteId/perfil/:usuarioId"
          element={<PanelPerfilReportado />}
        />
        <Route
          path="/admin-panel/*"
          element={
            <main className="login-page inicio-sesion">
              <section className="login-container">
                <h1>Panel de administración</h1>
                <nav aria-label="Opciones de administración" className="admin-panel-enlaces">
                  <Link to="/admin-panel/organizaciones">Organizaciones</Link>
                  <Link to="/admin-panel/reportes">Ver reportes</Link>
                  <Link to="/admin-panel/usuarios">Usuarios</Link>
                  <Link to="/admin-panel/taxonomias">Taxonomías</Link>
                  <Link to="/actividades">Volver al catálogo</Link>
                </nav>
              </section>
            </main>
          }
        />
      </Route>
    </Routes>
  );
}
function PaginaNoEncontrada() {
  const { estaAutenticado } = useAuth();

  return (
    <main className="login-page inicio-sesion">
      <section className="login-container" aria-labelledby="titulo-404">
        <h1 id="titulo-404">Página no encontrada</h1>
        <p className="login-subtitle">
          Revisa la dirección o vuelve a una pantalla de la aplicación.
        </p>
        <Link
          className="btn-secondary"
          to={estaAutenticado ? "/actividades" : "/login"}
        >
          {estaAutenticado ? "Volver al catálogo" : "Ir a iniciar sesión"}
        </Link>
      </section>
    </main>
  );
}

function Pantallas({
  correo,
  setCorreo,
  tokenRegistroPendiente,
  setTokenRegistroPendiente,
}) {
  const ubicacion = useLocation();
  const navegar = useNavigate();
  const modoRecuperar = ubicacion.pathname === "/recuperar-clave";
  const esRegistro = ubicacion.pathname === "/registro";
  const destinoPendiente = ubicacion.state?.desde;
  const {
    perfil,
    estaAutenticado,
    avisoSesion,
    guardarSesion,
    actualizarPerfilLocal,
    cerrarSesion,
  } = useAuth();

  const [contrasena, setContrasena] = useState("");
  const [recordarme, setRecordarme] = useState(
    () => sessionStorage.getItem("cs_recordarme") !== "false",
  );
  const [mostrarContrasena, setMostrarContrasena] = useState(false);
  const [mensaje, setMensaje] = useState("");
  const [esError, setEsError] = useState(false);
  const mensajeLogin = mensaje || avisoSesion;
  const errorLogin = mensaje ? esError : Boolean(avisoSesion);
  const [cargando, setCargando] = useState(false);
  const [avisoActividad, setAvisoActividad] = useState("");

  useEffect(() => {
    sessionStorage.setItem("cs_recordarme", String(recordarme));
  }, [recordarme]);

  function irAPantallaPublica(ruta) {
    setMensaje("");
    setEsError(false);
    setContrasena("");
    navegar(ruta, { state: { desde: destinoPendiente } });
  }

  const handleSubmitLogin = async (e) => {
    e.preventDefault();
    setMensaje("");
    setEsError(false);
    setTokenRegistroPendiente(null);

    const email = correo.trim();
    if (!email || !contrasena) {
      setEsError(true);
      setMensaje("Debes completar todos los campos.");
      return;
    }

    setCargando(true);
    setMensaje("Iniciando sesión…");

    try {
      const sesion = await iniciarSesionBackend(email, contrasena);
      guardarSesion(sesion, recordarme);
      setContrasena("");
      setMensaje("");
      setAvisoActividad("");
    } catch (error) {
      setEsError(true);
      if (error.status === 403 && error.datos?.codigo === "perfil_incompleto") {
        setTokenRegistroPendiente(error.datos?.id_token || null);
        setMensaje(
          error.message ||
            "Tu registro está incompleto. Completa el registro para continuar.",
        );
      } else {
        setMensaje(
          error.message ||
            "No fue posible iniciar sesión. Verifica tus datos e inténtalo nuevamente.",
        );
      }
    } finally {
      setCargando(false);
    }
  };

  const handleRecuperar = async (e) => {
    e.preventDefault();
    setMensaje("");
    setEsError(false);

    const email = correo.trim();
    if (!email) {
      setEsError(true);
      setMensaje("Ingresa tu correo electrónico.");
      return;
    }

    setCargando(true);
    try {
      const resp = await solicitarRecuperacionClave(email);
      setMensaje(
        resp.detail ||
          "Si el correo está registrado, en breve recibirás instrucciones para restablecer tu contraseña.",
      );
    } catch (error) {
      setEsError(true);
      setMensaje(
        error.message ||
          "No fue posible procesar la solicitud de recuperación.",
      );
    } finally {
      setCargando(false);
    }
  };
  if (
    estaAutenticado &&
    (ubicacion.pathname === "/login" || esRegistro || modoRecuperar)
  ) {
    return <Navigate to={destinoPendiente || "/actividades"} replace />;
  }

  if (estaAutenticado && perfil) {
    const irA = (ruta) => {
      setAvisoActividad("");
      navegar(ruta);
    };

    if (ubicacion.pathname === "/perfil") {
      return (
        <Perfil
          perfil={perfil}
          onPerfilActualizado={actualizarPerfilLocal}
          onCerrarSesion={cerrarSesion}
          onIrAExplorar={() => irA("/actividades")}
          onIrAInscritas={() => irA("/mis-inscripciones")}
          onIrACrear={() => irA("/actividades/nueva")}
        />
      );
    }

    if (ubicacion.pathname === "/actividades/nueva") {
      return (
        <CrearActividad
          perfil={perfil}
          onVolver={() => irA("/actividades")}
          onIrAInscritas={() => irA("/mis-inscripciones")}
          onIrAPerfil={() => irA("/perfil")}
          onActividadCreada={(actividadCreada) => {
            setAvisoActividad(
              actividadCreada?.mensaje ||
                `La actividad «${actividadCreada?.titulo || "nueva"}» fue publicada correctamente.`,
            );
            navegar("/actividades");
          }}
        />
      );
    }

    return (
      <Actividades
        key={`${perfil.id || perfil.correo}:${ubicacion.pathname}`}
        perfil={perfil}
        avisoExterno={avisoActividad}
        abrirInscritasInicial={ubicacion.pathname === "/mis-inscripciones"}
        onCerrarSesion={cerrarSesion}
        onIrAPerfil={() => irA("/perfil")}
        onIrACrear={() => irA("/actividades/nueva")}
      />
    );
  }

  if (esRegistro) {
    return (
      <Registro
        tokenInicial={tokenRegistroPendiente}
        correoInicial={correo.trim()}
        onVolver={() => {
          setTokenRegistroPendiente(null);
          irAPantallaPublica("/login");
        }}
      />
    );
  }

  return (
    <main className="login-page inicio-sesion">
      <div className="login-container">
        <header className="inicio-sesion__marca">
          <span className="inicio-sesion__simbolo" aria-hidden="true">
            <img src={marcaPersonas} alt="" />
            <img src={marcaCentro} alt="" />
          </span>
          <span>Comunidades de Sabiduría</span>
        </header>

        <p className="login-subtitle">
          Conectando generaciones, compartiendo saberes y construyendo
          comunidad.
        </p>

        <img
          src={ilustracionComunitaria}
          alt=""
          width="300"
          height="124"
          className="inicio-sesion__ilustracion"
        />

        {!modoRecuperar ? (
          <>
            <h1>¡Bienvenido/a!</h1>
            <p className="login-subtitle">Inicia sesión en tu comunidad.</p>

            <form onSubmit={handleSubmitLogin}>
              <div className="form-field">
                <label htmlFor="correo">Correo electrónico</label>
                <input
                  id="correo"
                  type="email"
                  required
                  placeholder="nombre@correo.cl"
                  autoComplete="username"
                  value={correo}
                  onChange={(e) => setCorreo(e.target.value)}
                />
              </div>

              <div className="form-field">
                <label htmlFor="contrasena">Contraseña</label>
                <div className="inicio-sesion__clave">
                  <input
                    id="contrasena"
                    type={mostrarContrasena ? "text" : "password"}
                    required
                    placeholder="••••••••"
                    autoComplete="current-password"
                    value={contrasena}
                    onChange={(e) => setContrasena(e.target.value)}
                  />
                  <button
                    type="button"
                    aria-controls="contrasena"
                    aria-label={
                      mostrarContrasena
                        ? "Ocultar contraseña"
                        : "Mostrar contraseña"
                    }
                    onClick={() => setMostrarContrasena((visible) => !visible)}
                  >
                    {mostrarContrasena ? "Ocultar" : "Mostrar"}
                  </button>
                </div>
              </div>

              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "8px",
                  margin: "4px 0",
                }}
              >
                <label
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "8px",
                    fontSize: "14px",
                    cursor: "pointer",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={recordarme}
                    onChange={(e) => setRecordarme(e.target.checked)}
                    style={{ width: "auto", minHeight: "auto" }}
                  />
                  Recordarme
                </label>

                <button
                  type="button"
                  onClick={() => irAPantallaPublica("/recuperar-clave")}
                  style={{
                    width: "auto",
                    minHeight: "auto",
                    padding: "2px 4px",
                    border: 0,
                    background: "transparent",
                    textDecoration: "underline",
                    fontSize: "14px",
                    cursor: "pointer",
                  }}
                >
                  ¿Olvidaste tu contraseña?
                </button>
              </div>

              {mensajeLogin && (
                <p
                  className="form-message"
                  role={errorLogin ? "alert" : "status"}
                  style={errorLogin ? { color: "#8a2630" } : undefined}
                >
                  {mensajeLogin}
                </p>
              )}

              <button type="submit" className="btn-primary" disabled={cargando}>
                {cargando ? "Iniciando sesión…" : "Iniciar sesión"}
              </button>

              {tokenRegistroPendiente && (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => irAPantallaPublica("/registro")}
                >
                  Completar mi registro
                </button>
              )}

              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  setTokenRegistroPendiente(null);
                  irAPantallaPublica("/registro");
                }}
              >
                Crear una cuenta
              </button>
            </form>
          </>
        ) : (
          <>
            <h1>Recuperar contraseña</h1>
            <p className="login-subtitle">
              Ingresa tu correo electrónico y te enviaremos instrucciones para
              restablecer tu contraseña.
            </p>

            <form onSubmit={handleRecuperar}>
              <div className="form-field">
                <label htmlFor="correo-recuperar">Correo electrónico</label>
                <input
                  id="correo-recuperar"
                  type="email"
                  required
                  placeholder="nombre@correo.cl"
                  value={correo}
                  onChange={(e) => setCorreo(e.target.value)}
                />
              </div>

              {mensaje && (
                <p
                  className="form-message"
                  role={esError ? "alert" : "status"}
                  style={esError ? { color: "#8a2630" } : undefined}
                >
                  {mensaje}
                </p>
              )}

              <button type="submit" className="btn-primary" disabled={cargando}>
                {cargando ? "Enviando…" : "Enviar instrucciones"}
              </button>

              <button
                type="button"
                className="btn-secondary"
                disabled={cargando}
                onClick={() => irAPantallaPublica("/login")}
              >
                Volver a iniciar sesión
              </button>
            </form>
          </>
        )}
      </div>
    </main>
  );
}

export default App;
