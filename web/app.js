// Lógica de la web: descarga noticias.json de R2 y dibuja las tarjetas.

// Una noticia se marca como NUEVO si tiene menos de estas horas
const HORAS_NUEVO = 6;

const estado = {
  todas: [],
  filtro: "todas",
  busqueda: "",
  visibles: CONFIG.POR_PAGINA,
  diasVideo: 15,
};

const $ = (id) => document.getElementById(id);

// Crea un elemento. Usa textContent, así el texto nunca se interpreta como HTML.
function crear(tag, clase, texto) {
  const el = document.createElement(tag);
  if (clase) el.className = clase;
  if (texto !== undefined) el.textContent = texto;
  return el;
}

function urlMedia(archivo) {
  return CONFIG.R2_URL + "/" + archivo;
}

function formatearFecha(iso) {
  const d = new Date(iso);
  if (isNaN(d)) return "";
  return d.toLocaleString("es-ES", {
    day: "2-digit", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

// ¿Es una noticia reciente?
function esNueva(iso) {
  const d = new Date(iso);
  if (isNaN(d)) return false;
  const horas = (Date.now() - d.getTime()) / 3600000;
  return horas < HORAS_NUEVO;
}

// Escribe texto y convierte los enlaces http(s) en enlaces pulsables
function textoConEnlaces(contenedor, texto) {
  const partes = texto.split(/(https?:\/\/[^\s<>"]+)/g);
  partes.forEach((trozo, i) => {
    if (i % 2 === 1) {
      const a = crear("a", "", trozo);
      a.href = trozo;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      contenedor.appendChild(a);
    } else {
      contenedor.appendChild(document.createTextNode(trozo));
    }
  });
}

function crearTexto(texto) {
  const p = crear("div", "texto");
  textoConEnlaces(p, texto);
  return p;
}

/* ---------- Visor de imágenes ---------- */

let visor = null;

function crearVisor() {
  const fondo = crear("div", "visor");
  fondo.hidden = true;

  const img = document.createElement("img");
  img.alt = "Imagen ampliada";

  const cerrar = crear("button", "visor-cerrar", "✕");
  cerrar.type = "button";
  cerrar.setAttribute("aria-label", "Cerrar");

  fondo.appendChild(img);
  fondo.appendChild(cerrar);
  // Tocar en cualquier sitio cierra el visor
  fondo.addEventListener("click", pedirCerrarVisor);
  document.body.appendChild(fondo);

  return { fondo, img };
}

function abrirVisor(url) {
  if (!visor) visor = crearVisor();
  visor.img.src = url;
  visor.fondo.hidden = false;
  document.body.classList.add("sin-scroll");
  // Así el botón "atrás" del móvil cierra el visor y no la página
  history.pushState({ visor: true }, "");
}

function ocultarVisor() {
  if (!visor) return;
  visor.fondo.hidden = true;
  visor.img.removeAttribute("src");
  document.body.classList.remove("sin-scroll");
}

function pedirCerrarVisor() {
  if (history.state && history.state.visor) {
    history.back(); // dispara "popstate", que oculta el visor
  } else {
    ocultarVisor();
  }
}

window.addEventListener("popstate", () => {
  if (visor && !visor.fondo.hidden) ocultarVisor();
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && visor && !visor.fondo.hidden) pedirCerrarVisor();
});

/* ---------- Compartir ---------- */

function urlWeb() {
  return location.origin + location.pathname;
}

async function compartir(n, boton) {
  let titulo = n.titulo_es || n.titulo || "";
  if (!titulo) {
    const t = (n.texto_es || n.texto || "").trim();
    titulo = t.length > 80 ? t.slice(0, 80) + "…" : t;
  }
  const url = urlWeb();

  // Menú de compartir del móvil
  if (navigator.share) {
    try {
      await navigator.share({ title: titulo || "Logicoma CODM", text: titulo, url: url });
    } catch (e) {
      // El usuario cerró el menú: no pasa nada
    }
    return;
  }

  // Si no existe, copiamos al portapapeles
  const texto = (titulo ? titulo + "\n" : "") + url;
  const original = boton.textContent;
  try {
    await navigator.clipboard.writeText(texto);
    boton.textContent = "¡Copiado!";
  } catch (e) {
    boton.textContent = "No se pudo copiar";
  }
  setTimeout(() => { boton.textContent = original; }, 1800);
}

/* ---------- Medios ---------- */

function crearMedio(m) {
  if (m.tipo === "photo" && m.archivo) {
    const a = crear("a", "medio");
    const url = urlMedia(m.archivo);
    a.href = url; // por si el visor no funciona, se abre en otra pestaña
    a.target = "_blank";
    a.rel = "noopener";
    a.addEventListener("click", (e) => {
      e.preventDefault();
      abrirVisor(url);
    });
    const img = document.createElement("img");
    img.loading = "lazy";
    img.alt = "Imagen de la noticia";
    img.src = url;
    a.appendChild(img);
    return a;
  }

  if (m.tipo === "video") {
    const caducado =
      m.expirado || !m.archivo || (m.expira && new Date(m.expira) < new Date());
    if (caducado) {
      return crear(
        "div", "medio-expirado",
        "🎞️ Video expirado (los videos se borran a los " + estado.diasVideo + " días)"
      );
    }
    const cont = crear("div", "medio");
    const v = document.createElement("video");
    v.controls = true;
    v.preload = "metadata";
    v.playsInline = true;
    v.src = urlMedia(m.archivo);
    cont.appendChild(v);
    if (m.expira) {
      const f = new Date(m.expira).toLocaleDateString("es-ES", { day: "2-digit", month: "short" });
      cont.appendChild(crear("div", "aviso-video", "Disponible hasta el " + f));
    }
    return cont;
  }
  return null;
}

/* ---------- Tarjetas ---------- */

function crearTarjeta(n) {
  const art = crear("article", "tarjeta");

  // Fecha + etiqueta NUEVO
  const fila = crear("div", "fecha");
  fila.appendChild(document.createTextNode(formatearFecha(n.fecha)));
  if (esNueva(n.fecha)) fila.appendChild(crear("span", "nuevo", "NUEVO"));
  art.appendChild(fila);

  const titulo = n.titulo_es || n.titulo;
  if (titulo) art.appendChild(crear("h2", "", titulo));

  (n.medios || []).forEach((m) => {
    const el = crearMedio(m);
    if (el) art.appendChild(el);
  });

  // Primero la traducción; si no hay, el original
  const principal = n.texto_es || n.texto;
  if (principal) art.appendChild(crearTexto(principal));

  // Original plegable (solo si hubo traducción)
  if (n.texto_es && (n.texto || n.titulo)) {
    const det = document.createElement("details");
    det.appendChild(crear("summary", "", "Ver original"));
    if (n.titulo_es && n.titulo) det.appendChild(crear("div", "titulo-original", n.titulo));
    if (n.texto) det.appendChild(crearTexto(n.texto));
    art.appendChild(det);
  }

  // Fila de acciones: enlace (si hay) + compartir
  const acciones = crear("div", "acciones");
  if (n.enlace) {
    const a = crear("a", "enlace", "🔗 Ver enlace");
    a.href = n.enlace;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    acciones.appendChild(a);
  }
  const btn = crear("button", "btn-compartir", "Compartir");
  btn.type = "button";
  btn.addEventListener("click", () => compartir(n, btn));
  acciones.appendChild(btn);
  art.appendChild(acciones);

  return art;
}

function filtradas() {
  const q = estado.busqueda.trim().toLowerCase();
  return estado.todas.filter((n) => {
    const medios = n.medios || [];
    if (estado.filtro === "video" && !medios.some((m) => m.tipo === "video")) return false;
    if (estado.filtro === "foto" && !medios.some((m) => m.tipo === "photo")) return false;
    if (q) {
      const t = [n.titulo, n.titulo_es, n.texto, n.texto_es].join(" ").toLowerCase();
      if (!t.includes(q)) return false;
    }
    return true;
  });
}

function dibujar() {
  const lista = $("lista");
  lista.textContent = "";
  const todas = filtradas();
  const mostrar = todas.slice(0, estado.visibles);

  mostrar.forEach((n) => lista.appendChild(crearTarjeta(n)));

  const msg = $("estado");
  if (todas.length === 0) {
    msg.hidden = false;
    msg.textContent = estado.todas.length === 0
      ? "Aún no hay noticias publicadas."
      : "No se encontraron noticias con ese filtro.";
  } else {
    msg.hidden = true;
  }

  $("mas").hidden = todas.length <= estado.visibles;
}

async function cargar() {
  try {
    const resp = await fetch(CONFIG.R2_URL + "/noticias.json?t=" + Date.now(), { cache: "no-store" });
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    const datos = await resp.json();
    estado.todas = datos.noticias || [];
    estado.diasVideo = datos.dias_video || 15;
    if (datos.actualizado) {
      $("actualizado").textContent = "Actualizado: " + formatearFecha(datos.actualizado);
    }
    dibujar();
  } catch (e) {
    const msg = $("estado");
    msg.hidden = false;
    msg.textContent = "No se pudieron cargar las noticias (" + e.message + "). Prueba de nuevo en un rato.";
  }
}

// Eventos
$("buscador").addEventListener("input", (e) => {
  estado.busqueda = e.target.value;
  estado.visibles = CONFIG.POR_PAGINA;
  dibujar();
});

document.querySelectorAll(".filtro").forEach((b) => {
  b.addEventListener("click", () => {
    document.querySelectorAll(".filtro").forEach((x) => x.classList.remove("activo"));
    b.classList.add("activo");
    estado.filtro = b.dataset.filtro;
    estado.visibles = CONFIG.POR_PAGINA;
    dibujar();
  });
});

$("mas").addEventListener("click", () => {
  estado.visibles += CONFIG.POR_PAGINA;
  dibujar();
});

cargar();
