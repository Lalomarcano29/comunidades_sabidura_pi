import { useState } from "react";
import {
  EmailAuthProvider,
  reauthenticateWithCredential,
  updatePassword,
  validatePassword,
  verifyBeforeUpdateEmail,
} from "firebase/auth";
import { comprobarCorreoPerfil, ejecutarSolicitudAutenticada } from "../api.js";
import { useAuth } from "../context/useAuth.js";
import { LONGITUD_MAXIMA_CONTRASENA, requisitosContrasena } from "../politicaContrasena.js";
import { auth } from "../firebase.js";

const MENSAJES_FIREBASE = {
  "auth/invalid-credential": "La contraseña actual es incorrecta.",
  "auth/wrong-password": "La contraseña actual es incorrecta.",
  "auth/email-already-in-use": "Ese correo ya está asociado a otra cuenta.",
  "auth/too-many-requests": "Espera unos minutos antes de volver a intentarlo.",
  "auth/requires-recent-login": "Vuelve a iniciar sesión e inténtalo nuevamente.",
  "auth/network-request-failed": "No pudimos conectar. Inténtalo nuevamente.",
  "auth/weak-password": "La contraseña nueva no cumple los requisitos.",
};

function CampoClavePerfil({ id, name, etiqueta, autoComplete, maxLength }) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="inicio-sesion__clave credenciales-perfil__clave">
      <input
        id={id}
        name={name}
        type={visible ? "text" : "password"}
        autoComplete={autoComplete}
        maxLength={maxLength}
        required
      />
      <button
        type="button"
        className="btn-secondary"
        aria-controls={id}
        aria-label={`${visible ? "Ocultar" : "Mostrar"} ${etiqueta}`}
        onClick={() => setVisible((valor) => !valor)}
      >
        {visible ? "Ocultar" : "Mostrar"}
      </button>
    </div>
  );
}

export default function CredencialesPerfil({ correoActual, onCerrarSesion }) {
  const { obtenerTokenValido, renovarToken } = useAuth();
  const [modo, setModo] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const [aviso, setAviso] = useState(null);
  const [cerrarTrasCambio, setCerrarTrasCambio] = useState(false);
  const cambiandoCorreo = modo === "correo";
  const nuevo = cambiandoCorreo ? "Nuevo correo electrónico" : "Nueva contraseña";
  const repetir = cambiandoCorreo ? "Repetir nuevo correo" : "Repetir nueva contraseña";

  function abrir(accion) {
    setAviso(null);
    setModo(accion);
  }

  async function guardar(evento) {
    evento.preventDefault();
    if (ocupado) return;

    const datos = new FormData(evento.currentTarget);
    const valor = String(datos.get("nuevo"));
    const confirmacion = String(datos.get("confirmacion"));
    const nuevoValor = cambiandoCorreo ? valor.trim().toLowerCase() : valor;
    const valorRepetido = cambiandoCorreo
      ? confirmacion.trim().toLowerCase()
      : confirmacion;
    if (nuevoValor !== valorRepetido) {
      setAviso({
        error: true,
        texto: cambiandoCorreo
          ? "Los correos electrónicos deben coincidir."
          : "Las contraseñas deben coincidir.",
      });
      return;
    }

    const usuario = auth.currentUser;
    if (!usuario?.email || usuario.email.toLowerCase() !== correoActual?.toLowerCase()) {
      setAviso({ error: true, texto: "Vuelve a iniciar sesión para verificar tu cuenta." });
      return;
    }

    setOcupado(true);
    setAviso(null);

    try {
      const credencial = EmailAuthProvider.credential(
        usuario.email,
        String(datos.get("contrasenaActual")),
      );
      await reauthenticateWithCredential(usuario, credencial);

      if (cambiandoCorreo) {
        await ejecutarSolicitudAutenticada(
          (token) => comprobarCorreoPerfil(token, nuevoValor),
          { obtenerTokenValido, renovarToken },
        );
        await verifyBeforeUpdateEmail(usuario, nuevoValor);
        setAviso({
          texto: "Enviamos un enlace al correo nuevo. Confírmalo y vuelve a iniciar sesión con esa dirección.",
        });
      } else {
        const politica = await validatePassword(auth, nuevoValor);
        if (requisitosContrasena(nuevoValor).length > 0 || !politica.isValid) {
          setAviso({
            error: true,
            texto: "Usa entre 8 y 4096 caracteres e incluye una mayúscula, una minúscula, un número y un carácter especial.",
          });
          return;
        }
        await updatePassword(usuario, nuevoValor);
        setAviso({ texto: "Contraseña actualizada. Vuelve a iniciar sesión con la nueva contraseña." });
        setCerrarTrasCambio(true);
      }
      setModo(null);
    } catch (error) {
      const errorCorreo = error.datos?.correo;
      setAviso({
        error: true,
        texto: MENSAJES_FIREBASE[error.code] ||
          (Array.isArray(errorCorreo) ? errorCorreo[0] : errorCorreo) ||
          "No pudimos actualizar los datos de acceso. Inténtalo nuevamente.",
      });
    } finally {
      setOcupado(false);
    }
  }

  return (
    <div className="perfil-bloque-stack">
      {aviso && (
        <p
          className={aviso.error ? "perfil-alerta-error" : "perfil-alerta-estado"}
          role={aviso.error ? "alert" : "status"}
        >
          {aviso.error ? "No se guardó el cambio. " : ""}
          {aviso.texto}
        </p>
      )}
      {cerrarTrasCambio ? (
        <button type="button" className="btn-secondary" onClick={onCerrarSesion}>
          Volver a iniciar sesión
        </button>
      ) : (
        <>
          <button type="button" className="btn-secondary" disabled={ocupado} onClick={() => abrir("correo")}>
            Cambiar correo
          </button>
          <button type="button" className="btn-secondary" disabled={ocupado} onClick={() => abrir("contrasena")}>
            Cambiar contraseña
          </button>
        </>
      )}
      {modo && (
        <form key={modo} className="perfil-bloque-stack" onSubmit={guardar}>
          <fieldset disabled={ocupado} className="perfil-fieldset-limpio">
            <div className="form-field">
              <label htmlFor="credencial-actual">Contraseña actual</label>
              <CampoClavePerfil
                id="credencial-actual"
                name="contrasenaActual"
                etiqueta="contraseña actual"
                autoComplete="current-password"
              />
            </div>
            <div className="form-field">
              <label htmlFor="credencial-nueva">{nuevo}</label>
              {cambiandoCorreo ? (
                <input id="credencial-nueva" name="nuevo" type="email" autoComplete="email" maxLength={254} required />
              ) : (
                <CampoClavePerfil
                  id="credencial-nueva"
                  name="nuevo"
                  etiqueta="nueva contraseña"
                  autoComplete="new-password"
                  maxLength={LONGITUD_MAXIMA_CONTRASENA}
                />
              )}
            </div>
            <div className="form-field">
              <label htmlFor="credencial-confirmacion">{repetir}</label>
              {cambiandoCorreo ? (
                <input id="credencial-confirmacion" name="confirmacion" type="email" autoComplete="off" maxLength={254} required />
              ) : (
                <CampoClavePerfil
                  id="credencial-confirmacion"
                  name="confirmacion"
                  etiqueta="confirmación de contraseña"
                  autoComplete="new-password"
                  maxLength={LONGITUD_MAXIMA_CONTRASENA}
                />
              )}
            </div>
            {!cambiandoCorreo && (
              <p>Usa al menos 8 caracteres e incluye una mayúscula, una minúscula, un número y un carácter especial.</p>
            )}
            <button className="btn-primary" type="submit">
              {ocupado ? "Procesando…" : cambiandoCorreo ? "Enviar verificación" : "Actualizar contraseña"}
            </button>
            <button className="btn-secondary" type="button" onClick={() => abrir(null)}>
              Cancelar
            </button>
          </fieldset>
        </form>
      )}

    </div>
  );
}
