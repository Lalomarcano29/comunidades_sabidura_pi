
import ilustracionGenerica from "../assets/ilustracion-comunitaria.png";

// Importa las imágenes guardadas en la carpeta actividades.
const imagenes = import.meta.glob(
  "../assets/actividades/*.{png,jpg,jpeg,webp}",
  {
    eager: true,
    query: "?url",
    import: "default",
  }
);

// Permite comparar títulos aunque tengan tildes,
// mayúsculas o signos de puntuación diferentes.
function normalizarTitulo(texto = "") {
  return String(texto)
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .replace(/\s+/g, " ");
}

const imagenesPorTitulo = new Map();

for (const [ruta, url] of Object.entries(imagenes)) {
  const archivo = ruta.split("/").pop();

  const nombre = archivo.replace(/\.(png|jpe?g|webp)$/i, "");

  imagenesPorTitulo.set(normalizarTitulo(nombre), url);
}

// Obtiene la portada correspondiente a cada actividad.
export function obtenerImagenActividad(actividad) {
  const titulo = normalizarTitulo(actividad?.titulo);

  return (
    imagenesPorTitulo.get(titulo) ||
    actividad?.imagen_portada?.url ||
    ilustracionGenerica
  );
}
