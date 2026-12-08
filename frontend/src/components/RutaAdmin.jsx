import { Link, Outlet } from "react-router-dom";
import { useAuth } from "../context/useAuth.js";

export default function RutaAdmin() {
  const { perfil } = useAuth();

  if (perfil?.rol === "admin") {
    return <Outlet />;
  }

  return (
    <main className="login-page inicio-sesion">
      <section className="login-container" aria-labelledby="titulo-sin-acceso">
        <h1 id="titulo-sin-acceso">Acceso restringido</h1>
        <p className="login-subtitle">
          Esta sección está disponible para cuentas administradoras.
        </p>
        <Link to="/actividades">Volver al catálogo</Link>
      </section>
    </main>
  );
}