import assert from "node:assert/strict";
import { test } from "node:test";
import { fechaNacimientoISO } from "./fechaNacimiento.js";

const casos = [
  ["completa el día y el mes con ceros", "1", "6", "1956", "1956-06-01"],
  ["acepta el 29 de febrero de un año bisiesto", "29", "2", "2000", "2000-02-29"],
  ["rechaza el 29 de febrero de un año no bisiesto", "29", "2", "1900", null],
  ["rechaza el 31 de abril", "31", "4", "1956", null],
  ["rechaza el día cero", "0", "6", "1956", null],
  ["rechaza el mes trece", "1", "13", "1956", null],
  ["rechaza un año de dos dígitos", "1", "6", "56", null],
  ["rechaza una fecha incompleta", "", "6", "1956", null],
];

for (const [nombre, dia, mes, anio, esperado] of casos) {
  test(nombre, () => {
    assert.equal(fechaNacimientoISO(dia, mes, anio), esperado);
  });
}
