// Lógica de la web: descarga noticias.json de R2 y dibuja las tarjetas.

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

function crearMedio(m) {
  if (m.tipo === "photo" && m.archivo) {
    const a = crear("a", "medio");
    a.href = urlMedia(m.archivo);
    a.target = "_blank";
    a.rel = "noopener";
    const img = document.createElement("img");
    img.loading = "lazy";
    img.alt = "Imagen de la noticia";
    img.src = urlMedia(m.archivo);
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

function crearTarjeta(n) {
  const art = crear("article", "tarjeta");

  art.appendChild(crear("div", "fecha", formatearFecha(n.fecha)));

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

  if (n.enlace) {
    const div = crear("div", "enlace");
    const a = crear("a", "", "🔗 Ver enlace");
    a.href = n.enlace;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    div.appendChild(a);
    art.appendChild(div);
  }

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
