export const LONGITUD_MAXIMA_CONTRASENA = 4096;

export function requisitosContrasena(contrasena) {
  const especiales = "^$*.[]{}()?\"!@#%&/\\,><':;|_~`-";
  const requisitos = [];

  if (contrasena.length < 8 || contrasena.length > LONGITUD_MAXIMA_CONTRASENA) {
    requisitos.push("entre 8 y 4096 caracteres");
  }
  if (!/[A-Z]/.test(contrasena)) requisitos.push("una mayúscula");
  if (!/[a-z]/.test(contrasena)) requisitos.push("una minúscula");
  if (!/[0-9]/.test(contrasena)) requisitos.push("un número");
  if (![...contrasena].some((caracter) => especiales.includes(caracter))) {
    requisitos.push("un carácter especial");
  }
  return requisitos;
}
