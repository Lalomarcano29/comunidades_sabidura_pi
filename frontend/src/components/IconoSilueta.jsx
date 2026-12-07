export default function IconoSilueta({ nombre, tamano = 20 }) {
  const propsComunes = {
    width: tamano,
    height: tamano,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2",
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": "true",
  };

  if (nombre === "explorar") {
    return (
      <svg {...propsComunes}>
        <circle cx="12" cy="12" r="9" />
        <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
      </svg>
    );
  }

  if (nombre === "inscritas") {
    return (
      <svg {...propsComunes}>
        <rect x="3" y="5" width="18" height="14" rx="2" />
        <path d="M9 5v14" />
        <path d="m13 10 2 2 3-3" />
      </svg>
    );
  }

  if (nombre === "publicar") {
    return (
      <svg {...propsComunes}>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 8v8" />
        <path d="M8 12h8" />
      </svg>
    );
  }

  if (nombre === "perfil") {
    return (
      <svg {...propsComunes}>
        <circle cx="12" cy="8" r="4" />
        <path d="M4 20a8 8 0 0 1 16 0" />
      </svg>
    );
  }

  if (nombre === "exito") {
    return (
      <svg {...propsComunes}>
        <circle cx="12" cy="12" r="9" />
        <path d="m8.5 12.5 2.5 2.5 4.5-5" />
      </svg>
    );
  }

  if (nombre === "alerta") {
    return (
      <svg {...propsComunes}>
        <path d="M12 9v4" />
        <path d="M12 17h.01" />
        <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z" />
      </svg>
    );
  }

  if (nombre === "info") {
    return (
      <svg {...propsComunes}>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 16v-4" />
        <path d="M12 8h.01" />
      </svg>
    );
  }

  if (nombre === "cerrar") {
    return (
      <svg {...propsComunes}>
        <path d="M18 6 6 18" />
        <path d="m6 6 12 12" />
      </svg>
    );
  }

  return (
    <svg {...propsComunes}>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 8v4l3 2" />
    </svg>
  );
}