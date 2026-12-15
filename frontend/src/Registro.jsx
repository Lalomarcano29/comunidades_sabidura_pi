import { fechaNacimientoISO } from "./utils/fechaNacimiento.js";
import { useRef, useState } from "react";
import { createUserWithEmailAndPassword } from "firebase/auth";
import { LONGITUD_MAXIMA_CONTRASENA, requisitosContrasena } from "./politicaContrasena.js";
import { auth } from "./firebase.js";
import { registrarPerfil } from "./api.js";
import marcaPersonas from "./assets/marca-personas.svg";
import marcaCentro from "./assets/marca-centro.svg";
export default function Registro({
  onVolver,
  tokenInicial = null,
  correoInicial = "",
}) {
  const [erroresRegistro, setErroresRegistro] = useState({});
  const [mensaje, setMensaje] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [usuarioPendiente, setUsuarioPendiente] = useState(null);
  const [completado, setCompletado] = useState(false);
  const [tipoCuenta, setTipoCuenta] = useState("persona");
  const [mostrarContrasena, setMostrarContrasena] = useState(false);
  const [mostrarRepeticion, setMostrarRepeticion] = useState(false);
  const avisoPrivacidadRef = useRef(null);

  function textoError(valor) {
    if (typeof valor === "string") return valor;
    if (!valor || typeof valor !== "object") return "";

    return Object.values(valor).map(textoError).filter(Boolean).join(" ");
  }

  function atributosError(campo) {
    return erroresRegistro[campo]
      ? { "aria-invalid": true, "aria-describedby": `error-${campo}` }
      : {};
  }

  function mostrarError(campo) {
    return erroresRegistro[campo] ? (
      <p id={`error-${campo}`} role="alert">
        {erroresRegistro[campo]}
      </p>
    ) : null;
  }
  async function handleRegistro(e) {
    e.preventDefault();
    setErroresRegistro({});
    setMensaje("");

    const datos = new FormData(e.currentTarget);
    if (!datos.has("acepta_privacidad")) {
      setMensaje("Debes aceptar el aviso de privacidad.");
      return;
    }
    const correo = datos.get("correo").trim();
    const telefono = String(datos.get("telefono") ?? "");
    const contrasena = String(datos.get("contrasena") ?? "");
    const repetirContrasena = String(datos.get("repetirContrasena") ?? "");
    const errores = {};

    if (telefono && !/^\+56\(9\) [0-9]{8}$/.test(telefono)) {
      errores.telefono = "Ingresa el teléfono con el formato +56(9) XXXXXXXX.";
    }

    if (!tokenInicial && !usuarioPendiente) {
      const repetirCorreo = String(datos.get("repetirCorreo") ?? "").trim();

      if (correo.toLowerCase() !== repetirCorreo.toLowerCase()) {
        errores.repetirCorreo = "Los correos electrónicos deben coincidir.";
      }

      const requisitos = requisitosContrasena(contrasena);

      if (requisitos.length) {
        errores.contrasena = `Requisitos pendientes de la contraseña: ${requisitos.join(", ")}.`;
      }
      if (contrasena !== repetirContrasena) {
        errores.repetirContrasena = "Las contraseñas deben coincidir.";
      }
    }

    if (Object.keys(errores).length) {
      setErroresRegistro(errores);
      return;
    }
    const hoy = new Date();
    let datosPerfil;

    if (tipoCuenta === "persona") {
      const nombres = datos.get("nombres").trim();
      const apellidos = datos.get("apellidos").trim();

      if (!nombres || !apellidos) {
        setMensaje("Completa tus nombres y apellidos.");
        return;
      }

      const fechaNacimiento = fechaNacimientoISO(
        datos.get("nacimientoDia"),
        datos.get("nacimientoMes"),
        datos.get("nacimientoAnio"),
      );
      if (!fechaNacimiento) {
        setErroresRegistro({ fechaNacimiento: "Ingresa una fecha de nacimiento válida." });
        return;
      }
      const [anio, mes, dia] = fechaNacimiento.split("-").map(Number);
      const mesActual = hoy.getMonth() + 1;
      const diaActual = hoy.getDate();
      const yaCumplioEsteAnio =
        mes < mesActual || (mes === mesActual && dia <= diaActual);
      const edad = hoy.getFullYear() - anio - (yaCumplioEsteAnio ? 0 : 1);

      if (edad < 18) {
        setMensaje("Debes tener al menos 18 años para registrarte.");
        return;
      }

      datosPerfil = {
        tipo_cuenta: "persona",
        nombre_mostrar: `${nombres} ${apellidos}`,
        datos_persona: {
          nombres,
          apellidos,
          fecha_nacimiento: fechaNacimiento,
        },
      };
    } else {
      const razonSocial = datos.get("razonSocial").trim();
      const nombreMostrar = datos.get("nombreMostrar").trim();
      const fechaCreacion = datos.get("fechaCreacion");

      if (!razonSocial || !nombreMostrar) {
        setMensaje("Completa la razón social y el nombre para mostrar.");
        return;
      }

      if (!fechaCreacion || new Date(`${fechaCreacion}T00:00:00`) > hoy) {
        setMensaje("Ingresa una fecha de creación válida que no sea futura.");
        return;
      }

      const rut = datos.get("rut").toUpperCase().replace(/[.\s]/g, "");
      const partesRut = rut.match(/^([1-9]\d{6,7})-?([\dK])$/);

      if (!partesRut) {
        setMensaje(
          "Ingresa el RUT de la organización con su dígito verificador.",
        );
        return;
      }

      const [, numero, dv] = partesRut;
      const suma = [...numero]
        .reverse()
        .reduce(
          (total, digito, indice) =>
            total + Number(digito) * (2 + (indice % 6)),
          0,
        );
      const resto = 11 - (suma % 11);
      const dvEsperado =
        resto === 11 ? "0" : resto === 10 ? "K" : String(resto);

      if (dv !== dvEsperado) {
        setMensaje("Revisa el dígito verificador del RUT.");
        return;
      }

      datosPerfil = {
        tipo_cuenta: tipoCuenta,
        nombre_mostrar: nombreMostrar,
        datos_entidad: {
          razon_social: razonSocial,
          fecha_creacion: fechaCreacion,
          rut: { numero: Number(numero), dv },
        },
      };
    }
    setEnviando(true);
    setMensaje("Creando tu cuenta…");

    let usuario = usuarioPendiente;
    let credencialRegistro = tokenInicial;

    try {
      if (!credencialRegistro) {
        if (!usuario) {
          const resultado = await createUserWithEmailAndPassword(
            auth,
            correo,
            contrasena,
          );
          usuario = resultado.user;
          setUsuarioPendiente(usuario);
        }
        credencialRegistro = usuario;
      }

      await registrarPerfil(credencialRegistro, {
        ...datosPerfil,
        correo,
        telefono,
        acepta_privacidad: true,
      });

      setCompletado(true);
      setMensaje(
        tipoCuenta === "persona"
          ? "Cuenta creada correctamente. Ya puedes iniciar sesión."
          : "Cuenta creada correctamente. Inicia sesión y sube los documentos de tu organización para solicitar autorización para publicar.",
      );
    } catch (error) {
      if (usuario) {
        const respuesta = error.datos ?? {};
        if (respuesta.reiniciar_alta) {
          setUsuarioPendiente(null);
        }
        const persona = respuesta.datos_persona;
        const entidad = respuesta.datos_entidad;

        const errores = {
          tipoCuenta: textoError(respuesta.tipo_cuenta),
          nombres: textoError(persona?.nombres),
          apellidos: textoError(persona?.apellidos),
          fechaNacimiento: textoError(persona?.fecha_nacimiento),
          rut: textoError(entidad?.rut),
          razonSocial: textoError(entidad?.razon_social),
          nombreMostrar:
            tipoCuenta !== "persona"
              ? textoError(respuesta.nombre_mostrar)
              : "",
          fechaCreacion: textoError(entidad?.fecha_creacion),
          telefono: textoError(respuesta.telefono),
          correo: textoError(respuesta.correo),
          acepta_privacidad: textoError(respuesta.acepta_privacidad),
        };

        const detalle = textoError([
          respuesta.detail,
          respuesta.non_field_errors,
          tipoCuenta === "persona" ? respuesta.nombre_mostrar : "",
          Array.isArray(persona) ? persona : persona?.non_field_errors,
          Array.isArray(entidad) ? entidad : entidad?.non_field_errors,
          typeof persona === "string" ? persona : "",
          typeof entidad === "string" ? entidad : "",
        ]);

        setErroresRegistro(errores);
        setMensaje(
          detalle ||
            (Object.values(errores).some(Boolean)
              ? "Revisa los campos indicados y vuelve a intentarlo."
              : `No pudimos guardar el perfil. ${error.message}`),
        );
      } else if (error.code === "auth/email-already-in-use") {
        setErroresRegistro({ correo: "Ese correo ya tiene una cuenta." });
        setMensaje("");
      } else {
        setMensaje(
          "No pudimos crear la cuenta. Revisa los datos e inténtalo otra vez.",
        );
      }
    } finally {
      setEnviando(false);
    }
  }

  return (
    <main className="login-page registro-pagina">
      <div className="login-container">
        <header className="inicio-sesion__marca">
          <span className="inicio-sesion__simbolo" aria-hidden="true">
            <img src={marcaPersonas} alt="" />
            <img src={marcaCentro} alt="" />
          </span>
          <span>Comunidades de Sabiduría</span>
        </header>

        <h1>Crear una cuenta</h1>
        <p className="registro-pagina__introduccion">
          Únete a la comunidad y participa en actividades, talleres y redes de
          apoyo.
        </p>

        <form onSubmit={handleRegistro}>
          <fieldset
            className="registro-tipos"
            disabled={enviando || Boolean(usuarioPendiente) || completado}
            {...atributosError("tipoCuenta")}
          >
            <legend>Tipo de cuenta</legend>
            {[
              ["persona", "Persona"],
              ["empresa", "Empresa"],
              ["institucion", "Institución"],
            ].map(([valor, etiqueta]) => (
              <label key={valor} className="registro-tipos__opcion">
                <input
                  type="radio"
                  name="tipoCuenta"
                  value={valor}
                  checked={tipoCuenta === valor}
                  onChange={() => setTipoCuenta(valor)}
                />
                {etiqueta}
              </label>
            ))}
          </fieldset>
          {mostrarError("tipoCuenta")}

          {tipoCuenta === "persona" ? (
            <>
              <div className="form-field">
                <label htmlFor="registro-nombres">Nombres</label>
                <input
                  id="registro-nombres"
                  name="nombres"
                  autoComplete="given-name"
                  required
                  {...atributosError("nombres")}
                />
                {mostrarError("nombres")}
              </div>

              <div className="form-field">
                <label htmlFor="registro-apellidos">Apellidos</label>
                <input
                  id="registro-apellidos"
                  name="apellidos"
                  autoComplete="family-name"
                  required
                  {...atributosError("apellidos")}
                />
                {mostrarError("apellidos")}
              </div>

              <div role="group" aria-labelledby="registro-nacimiento">
                <p id="registro-nacimiento">Fecha de nacimiento</p>
                {[
                  { parte: "Dia", etiqueta: "Día", ejemplo: "15", patron: "[0-9]{1,2}", largo: 2 },
                  { parte: "Mes", etiqueta: "Mes", ejemplo: "06", patron: "[0-9]{1,2}", largo: 2 },
                  { parte: "Anio", etiqueta: "Año", ejemplo: "1956", patron: "[0-9]{4}", largo: 4 },
                ].map(({ parte, etiqueta, ejemplo, patron, largo }) => (
                  <div key={parte} className="form-field">
                    <label htmlFor={`registro-nacimiento-${parte}`}>{etiqueta}</label>
                    <input
                      id={`registro-nacimiento-${parte}`}
                      name={`nacimiento${parte}`}
                      type="text"
                      inputMode="numeric"
                      pattern={patron}
                      maxLength={largo}
                      placeholder={ejemplo}
                      required
                      {...atributosError("fechaNacimiento")}
                    />
                  </div>
                ))}
                {mostrarError("fechaNacimiento")}
              </div>
            </>
          ) : (
            <>
              <div className="form-field">
                <label htmlFor="registro-rut">RUT de la organización</label>
                <input
                  id="registro-rut"
                  name="rut"
                  type="text"
                  required
                  {...atributosError("rut")}
                />
                {mostrarError("rut")}
              </div>

              <div className="form-field">
                <label htmlFor="registro-razon-social">Razón social</label>
                <input
                  id="registro-razon-social"
                  name="razonSocial"
                  autoComplete="organization"
                  required
                  {...atributosError("razonSocial")}
                />
                {mostrarError("razonSocial")}
              </div>

              <div className="form-field">
                <label htmlFor="registro-nombre-visible">
                  Nombre para mostrar
                </label>
                <input
                  id="registro-nombre-visible"
                  name="nombreMostrar"
                  required
                  {...atributosError("nombreMostrar")}
                />
                {mostrarError("nombreMostrar")}
              </div>

              <div className="form-field">
                <label htmlFor="registro-fecha-creacion">
                  Fecha de creación
                </label>
                <input
                  id="registro-fecha-creacion"
                  name="fechaCreacion"
                  type="date"
                  required
                  {...atributosError("fechaCreacion")}
                />
                {mostrarError("fechaCreacion")}
              </div>
            </>
          )}
          <div className="form-field">
            <label htmlFor="registro-telefono">Teléfono (opcional)</label>
            <input
              id="registro-telefono"
              name="telefono"
              type="tel"
              autoComplete="tel"
              maxLength={15}
              placeholder="+56(9) XXXXXXXX"
              {...atributosError("telefono")}
            />
            {mostrarError("telefono")}
          </div>
          <div className="form-field">
            <label htmlFor="registro-correo">Correo electrónico</label>
            <input
              id="registro-correo"
              name="correo"
              type="email"
              autoComplete="off"
              placeholder="nombre@correo.cl"
              defaultValue={tokenInicial ? correoInicial : ""}
              required
              {...atributosError("correo")}
            />
            {mostrarError("correo")}
          </div>

          {!tokenInicial && !usuarioPendiente && (
            <div className="form-field">
              <label htmlFor="registro-repetir-correo">
                Repetir correo electrónico
              </label>
              <input
                id="registro-repetir-correo"
                name="repetirCorreo"
                type="email"
                autoComplete="off"
                placeholder="nombre@correo.cl"
                required
                {...atributosError("repetirCorreo")}
              />
              {mostrarError("repetirCorreo")}
            </div>
          )}

          {!tokenInicial && !usuarioPendiente && (
            <>
              <div className="form-field">
                <label htmlFor="registro-clave">Contraseña</label>
                <div className="inicio-sesion__clave">
                  <input
                    id="registro-clave"
                    name="contrasena"
                    type={mostrarContrasena ? "text" : "password"}
                    autoComplete="new-password"
                    maxLength={LONGITUD_MAXIMA_CONTRASENA}
                    required
                    aria-describedby={
                      erroresRegistro.contrasena
                        ? "ayuda-contrasena error-contrasena"
                        : "ayuda-contrasena"
                    }
                    aria-invalid={Boolean(erroresRegistro.contrasena)}
                  />
                  <button
                    type="button"
                    aria-controls="registro-clave"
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
                <small id="ayuda-contrasena">
                  Usa entre 8 y 4096 caracteres e incluye una mayúscula, una
                  minúscula, un número y un carácter especial.
                </small>
                {mostrarError("contrasena")}
              </div>
              <div className="form-field">
                <label htmlFor="registro-repetir-clave">Repetir contraseña</label>
                <div className="inicio-sesion__clave">
                  <input
                    id="registro-repetir-clave"
                    name="repetirContrasena"
                    type={mostrarRepeticion ? "text" : "password"}
                    autoComplete="new-password"
                    maxLength={LONGITUD_MAXIMA_CONTRASENA}
                    required
                    {...atributosError("repetirContrasena")}
                  />
                  <button
                    type="button"
                    aria-controls="registro-repetir-clave"
                    aria-label={
                      mostrarRepeticion
                        ? "Ocultar confirmación de contraseña"
                        : "Mostrar confirmación de contraseña"
                    }
                    onClick={() => setMostrarRepeticion((visible) => !visible)}
                  >
                    {mostrarRepeticion ? "Ocultar" : "Mostrar"}
                  </button>
                </div>
                {mostrarError("repetirContrasena")}
              </div>
            </>
          )}

          <div className="form-field">
            <label htmlFor="registro-privacidad">
              <input
                id="registro-privacidad"
                name="acepta_privacidad"
                type="checkbox"
                required
                onInvalid={(e) =>
                  e.currentTarget.setCustomValidity(
                    "Debes aceptar el aviso de privacidad.",
                  )
                }
                onChange={(e) => e.currentTarget.setCustomValidity("")}
                {...atributosError("acepta_privacidad")}
              />
              Acepto el aviso de privacidad
            </label>
            {mostrarError("acepta_privacidad")}
            <button
              type="button"
              className="registro-pagina__enlace-aviso"
              aria-haspopup="dialog"
              onClick={() => avisoPrivacidadRef.current?.showModal()}
            >
              Leer el aviso de privacidad
            </button>
          </div>

          <button
            type="submit"
            className="btn-primary"
            disabled={enviando || completado}
          >
            {enviando
              ? "Guardando…"
              : usuarioPendiente && !completado
                ? "Reintentar registro"
                : "Crear mi cuenta"}
          </button>

          {mensaje && <p role="status">{mensaje}</p>}

          <button
            type="button"
            className="btn-secondary"
            onClick={onVolver}
            disabled={enviando}
          >
            Volver a iniciar sesión
          </button>
        </form>
        <dialog
          id="aviso-privacidad"
          ref={avisoPrivacidadRef}
          aria-labelledby="titulo-aviso"
        >
          <header className="registro-pagina__cabecera-aviso">
            <h2 id="titulo-aviso">Aviso de privacidad</h2>
            <button
              type="button"
              className="registro-pagina__cerrar-aviso"
              aria-label="Cerrar aviso de privacidad"
              onClick={() => avisoPrivacidadRef.current?.close()}
            >
              <span aria-hidden="true">×</span>
            </button>
          </header>
          <div className="registro-pagina__contenido-aviso">
            <p>
              Usamos los datos de registro para crear tu cuenta y gestionar tu
              acceso. Según el tipo de cuenta, pedimos datos personales o de tu
              organización. El teléfono es opcional.
            </p>
            <p>
              Si usas la búsqueda por cercanía, la ubicación del dispositivo se
              usa para calcular distancias y no se guarda. Los documentos que
              envían las organizaciones son privados y se usan para su revisión.
            </p>
            <p>Puedes solicitar que corrijamos o eliminemos tus datos.</p>
          </div>
        </dialog>
      </div>
    </main>
  );
}
