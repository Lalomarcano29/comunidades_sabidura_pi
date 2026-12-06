import { useEffect, useState } from "react";
import "./App.css";
import ilustracionComunitaria from "./assets/ilustracion-comunitaria.png";
import marcaPersonas from "./assets/marca-personas.svg";
import marcaCentro from "./assets/marca-centro.svg";
import { obtenerMiPerfil, solicitarRecuperacionClave } from "./api.js";
import { signInWithEmailAndPassword } from "firebase/auth";
import { auth } from "./firebase.js";
import { useAuth } from "./context/AuthContext.jsx";
import Registro from "./Registro.jsx";
import Perfil from "./Perfil.jsx";
import Actividades from "./Actividades.jsx";
import CrearActividad from "./CrearActividad.jsx";

function App() {
  const {
    perfil,
    estaAutenticado,
    guardarSesion,
    actualizarPerfilLocal,
    cerrarSesion,
  } = useAuth();

  const [correo, setCorreo] = useState("");
  const [contrasena, setContrasena] = useState("");
  const [recordarme, setRecordarme] = useState(true);
  const [mostrarContrasena, setMostrarContrasena] = useState(false);
  const [mensaje, setMensaje] = useState("");
  const [esError, setEsError] = useState(false);
  const [cargando, setCargando] = useState(false);
  const [mostrarRegistro, setMostrarRegistro] = useState(false);
  const [tokenRegistroPendiente, setTokenRegistroPendiente] = useState(null);
  const [modoRecuperar, setModoRecuperar] = useState(false);
  const [vistaActiva, setVistaActiva] = useState(() => {
    const vistaGuardada = sessionStorage.getItem("cs_vista_activa");

    const vistasPermitidas = ["actividades", "perfil", "crear-actividad"];

    return vistasPermitidas.includes(vistaGuardada)
      ? vistaGuardada
      : "actividades";
  });

  useEffect(() => {
    sessionStorage.setItem("cs_vista_activa", vistaActiva);
  }, [vistaActiva]);
  const [abrirInscritasAlEntrar, setAbrirInscritasAlEntrar] = useState(false);
  const [avisoActividad, setAvisoActividad] = useState("");

  const handleSubmitLogin = async (e) => {
    e.preventDefault();
    setMensaje("");
    setEsError(false);

    const email = correo.trim();
    if (!email || !contrasena) {
      setEsError(true);
      setMensaje("Debes completar todos los campos.");
      return;
    }

    setCargando(true);
    setMensaje("Iniciando sesión…");

    try {
      const resultado = await signInWithEmailAndPassword(
        auth,
        email,
        contrasena,
      );

      const perfilUsuario = await obtenerMiPerfil(resultado.user);
      const idToken = await resultado.user.getIdToken();

      guardarSesion(
        {
          id_token: idToken,
          perfil: perfilUsuario,
          expires_in: 3600,
        },
        recordarme,
      );
      setContrasena("");
      setMensaje("");
      setAvisoActividad("");
      setAbrirInscritasAlEntrar(false);
      setVistaActiva("actividades");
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

  if (estaAutenticado && perfil) {
    if (vistaActiva === "perfil") {
      return (
        <Perfil
          perfil={perfil}
          onPerfilActualizado={actualizarPerfilLocal}
          onCerrarSesion={cerrarSesion}
          onIrAExplorar={() => {
            setAvisoActividad("");
            setAbrirInscritasAlEntrar(false);
            setVistaActiva("actividades");
          }}
          onIrAInscritas={() => {
            setAvisoActividad("");
            setAbrirInscritasAlEntrar(true);
            setVistaActiva("actividades");
          }}
          onIrACrear={() => {
            setAvisoActividad("");
            setVistaActiva("crear-actividad");
          }}
        />
      );
    }

    if (vistaActiva === "crear-actividad") {
      return (
        <CrearActividad
          perfil={perfil}
          onVolver={() => {
            setAbrirInscritasAlEntrar(false);
            setVistaActiva("actividades");
          }}
          onIrAInscritas={() => {
            setAvisoActividad("");
            setAbrirInscritasAlEntrar(true);
            setVistaActiva("actividades");
          }}
          onIrAPerfil={() => {
            setAvisoActividad("");
            setVistaActiva("perfil");
          }}
          onActividadCreada={(actividadCreada) => {
            setAbrirInscritasAlEntrar(false);
            setAvisoActividad(
              actividadCreada?.mensaje ||
                `La actividad «${actividadCreada?.titulo || "nueva"}» fue publicada correctamente.`,
            );
            setVistaActiva("actividades");
          }}
        />
      );
    }

    return (
      <Actividades
        perfil={perfil}
        avisoExterno={avisoActividad}
        abrirInscritasInicial={abrirInscritasAlEntrar}
        onCerrarSesion={cerrarSesion}
        onIrAPerfil={() => {
          setAvisoActividad("");
          setVistaActiva("perfil");
        }}
        onIrACrear={() => {
          setAvisoActividad("");
          setVistaActiva("crear-actividad");
        }}
      />
    );
  }

  if (mostrarRegistro) {
    return (
      <Registro
        tokenInicial={tokenRegistroPendiente}
        correoInicial={correo.trim()}
        onVolver={() => {
          setMostrarRegistro(false);
          setTokenRegistroPendiente(null);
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
                  onClick={() => {
                    setMensaje("");
                    setEsError(false);
                    setModoRecuperar(true);
                  }}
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
                {cargando ? "Iniciando sesión…" : "Iniciar sesión"}
              </button>

              {tokenRegistroPendiente && (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setMostrarRegistro(true)}
                >
                  Completar mi registro
                </button>
              )}

              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  setMensaje("");
                  setEsError(false);
                  setMostrarRegistro(true);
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
                onClick={() => {
                  setMensaje("");
                  setEsError(false);
                  setModoRecuperar(false);
                }}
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
