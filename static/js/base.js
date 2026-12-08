// static/js/base.js
console.log("¡JavaScript cargado!");

// Año actual en el pie de página
const anio = document.getElementById("anio");
if (anio) {
  anio.textContent = new Date().getFullYear();
}

// Marca como activo el enlace de la barra que corresponde a la página actual
document.querySelectorAll(".navbar .nav-link").forEach((enlace) => {
  if (enlace.getAttribute("href") === window.location.pathname) {
    enlace.classList.add("active");
    enlace.setAttribute("aria-current", "page");
  }
});
