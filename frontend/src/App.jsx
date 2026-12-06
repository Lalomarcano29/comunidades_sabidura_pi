import { useState } from "react";
import "./App.css";
import ilustracionComunitaria from "./assets/ilustracion-comunitaria.png";
import { signInWithEmailAndPassword } from "firebase/auth";
import { auth } from "./firebase.js";
import { obtenerMiPerfil } from "./api.js";
import Registro from "./Registro.jsx";
import Perfil from "./Perfil.jsx";
import marcaPersonas from "./assets/marca-personas.svg";
import marcaCentro from "./assets/marca-centro.svg";

function App() {
  const [correo, setCorreo] = useState("");
  const [contrasena, setContrasena] = useState("");
  const [mostrarContrasena, setMostrarContrasena] = useState(false);
  const [mensaje, setMensaje] = useState("");
  const [cargando, setCargando] = useState(false);
  const [mostrarRegistro, setMostrarRegistro] = useState(false);
  const [perfil, setPerfil] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();

    const email = correo.trim();
    if (!email || !contrasena) {
      setMensaje("Debes completar todos los campos.");
      return;
    }

    setMensaje("Iniciando sesión…");

    setCargando(true);
    try {
      const resultado = await signInWithEmailAndPassword(
        auth,
        email,
        contrasena,
      );
      setMensaje("Sesión iniciada. Consultando tu perfil…");

      try {
        const perfilRecibido = await obtenerMiPerfil(resultado.user);
        setPerfil(perfilRecibido);
      } catch (errorPerfil) {
        console.error("Consulta de perfil:", errorPerfil.message);
        setMensaje(
          "Firebase confirmó el acceso, pero no pudimos cargar el perfil.",
        );
      }
    } catch (error) {
      console.error("Inicio de sesión:", error.message);
      setMensaje(
        "No pudimos iniciar sesión. Revisa tus datos e inténtalo nuevamente.",
      );
    } finally {
      setCargando(false);
    }
  };
  if (perfil) {
    return <Perfil perfil={perfil} onPerfilActualizado={setPerfil} />;
  }
  if (mostrarRegistro) {
    return <Registro onVolver={() => setMostrarRegistro(false)} />;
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

        <h1>Inicio de sesión</h1>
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

        <h1>Iniciar sesión</h1>
        <p className="login-subtitle">Accede a tu comunidad.</p>

        <form onSubmit={handleSubmit}>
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



          {mensaje && (
            <p className="form-message" role="status">
              {mensaje}
            </p>
          )}

          <button type="submit" className="btn-primary" disabled={cargando}>
            {cargando ? "Iniciando sesión…" : "Iniciar sesión"}
          </button>

          <button
            type="button"
            className="btn-secondary"
            onClick={() => setMostrarRegistro(true)}
          >
            Crear una cuenta
          </button>
        </form>
      </div>
    </main>
  );
}

export default App;
