import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../context/useAuth.js";

export default function RutaProtegida() {
  const { estaAutenticado } = useAuth();
  const ubicacion = useLocation();

  if (!estaAutenticado) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ desde: ubicacion.pathname + ubicacion.search }}
      />
    );
  }

  return <Outlet />;
}