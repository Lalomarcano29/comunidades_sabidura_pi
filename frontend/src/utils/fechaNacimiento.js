export function fechaNacimientoISO(dia, mes, anio) {
  if (!/^[0-9]{1,2}$/.test(dia) || !/^[0-9]{1,2}$/.test(mes) ||
      !/^[0-9]{4}$/.test(anio) || Number(anio) === 0) {
    return null;
  }

  const iso = `${anio}-${mes.padStart(2, "0")}-${dia.padStart(2, "0")}`;
  const fecha = new Date(`${iso}T00:00:00Z`);
  return Number.isFinite(fecha.getTime()) && fecha.toISOString().slice(0, 10) === iso
    ? iso
    : null;
}
