// Armero / Constructor de clases CODM — lee web/armas.json

const MAX_ACCESORIOS = 5;

const STATS_META = [
  { key: "dano", label: "Daño" },
  { key: "cadencia", label: "Cadencia" },
  { key: "precision", label: "Precisión" },
  { key: "movilidad", label: "Movilidad" },
  { key: "alcance", label: "Alcance" },
  { key: "control", label: "Control" },
];

const state = {
  categorias: [],
  todasArmas: [],
  categoriaActiva: "Todas",
  busqueda: "",
  armaSeleccionada: null,
  seleccionPorRanura: {}, // { "Boca de cañón": accesorioObj }
};

const $ = (id) => document.getElementById(id);

function crear(tag, clase, texto) {
  const el = document.createElement(tag);
  if (clase) el.className = clase;
  if (texto !== undefined) el.textContent = texto;
  return el;
}

function renderCategorias() {
  const cont = $("categorias-armero");
  cont.textContent = "";
  const nombres = ["Todas", ...state.categorias.map((c) => c.nombre)];
  nombres.forEach((nombre) => {
    const btn = crear("button", "filtro" + (state.categoriaActiva === nombre ? " activo" : ""), nombre);
    btn.type = "button";
    btn.addEventListener("click", () => {
      state.categoriaActiva = nombre;
      renderCategorias();
      renderArmas();
    });
    cont.appendChild(btn);
  });
}

function armasFiltradas() {
  const q = state.busqueda.trim().toLowerCase();
  return state.todasArmas.filter((a) => {
    if (state.categoriaActiva !== "Todas" && a.categoria !== state.categoriaActiva) return false;
    if (q && !a.nombre.toLowerCase().includes(q)) return false;
    return true;
  });
}

function renderArmas() {
  const cont = $("lista-armas");
  cont.textContent = "";
  const lista = armasFiltradas();
  $("contador-armas").textContent = lista.length + " armas";

  if (lista.length === 0) {
    cont.appendChild(crear("div", "estado", "No se encontraron armas."));
    return;
  }

  lista.forEach((arma) => {
    const activa = state.armaSeleccionada && state.armaSeleccionada.nombre === arma.nombre && state.armaSeleccionada.categoria === arma.categoria;
    const btn = crear("button", "arma-btn" + (activa ? " activa" : ""));
    btn.type = "button";
    btn.appendChild(crear("span", "", arma.nombre));
    const nAcc = arma.accesorios ? arma.accesorios.length : 0;
    btn.appendChild(crear("span", "arma-btn-meta", nAcc > 0 ? nAcc + " acc." : "Base"));
    btn.addEventListener("click", () => seleccionarArma(arma));
    cont.appendChild(btn);
  });
}

function seleccionarArma(arma) {
  state.armaSeleccionada = arma;
  state.seleccionPorRanura = {};
  renderArmas();
  renderConstructor();
}

function renderConstructor() {
  const arma = state.armaSeleccionada;
  if (!arma) {
    $("constructor-vacio").hidden = false;
    $("constructor-contenido").hidden = true;
    return;
  }

  $("constructor-vacio").hidden = true;
  $("constructor-contenido").hidden = false;
  $("arma-categoria").textContent = arma.categoria;
  $("arma-nombre").textContent = arma.nombre;

  const elegidos = Object.values(state.seleccionPorRanura);
  $("contador-ranuras").textContent = elegidos.length + " / " + MAX_ACCESORIOS + " accesorios";

  // Estadísticas con deltas acumulados
  const statsPanel = $("stats-panel");
  statsPanel.textContent = "";
  STATS_META.forEach(({ key, label }) => {
    const base = arma.stats ? arma.stats[key] : null;
    const delta = elegidos.reduce((sum, acc) => sum + (Number(acc.cambios?.[key]) || 0), 0);
    const esNumero = typeof base === "number";
    const total = esNumero ? Math.max(0, base + delta) : base;

    const row = crear("div", "stat-row");
    const top = crear("div", "stat-top");
    top.appendChild(crear("span", "", label));

    const valWrap = crear("span", "stat-val");
    valWrap.appendChild(document.createTextNode(total !== null && total !== undefined ? String(total) : "--"));
    if (delta !== 0) {
      const sign = delta > 0 ? "+" : "";
      valWrap.appendChild(crear("span", "stat-delta " + (delta > 0 ? "pos" : "neg"), sign + delta));
    }
    top.appendChild(valWrap);
    row.appendChild(top);

    const barBg = crear("div", "stat-bar-bg");
    const fill = crear("div", "stat-bar-fill");
    const pct = esNumero ? Math.min(100, Math.max(0, (total / 120) * 100)) : 0;
    fill.style.width = pct + "%";
    barBg.appendChild(fill);
    row.appendChild(barBg);
    statsPanel.appendChild(row);
  });

  // Resumen de ventajas y desventajas
  const ventajas = elegidos.flatMap((a) => a.ventajas || []);
  const desventajas = elegidos.flatMap((a) => a.desventajas || []);
  const resPanel = $("resumen-efectos");
  const ulV = $("lista-ventajas");
  const ulD = $("lista-desventajas");
  ulV.textContent = "";
  ulD.textContent = "";
  if (ventajas.length || desventajas.length) {
    resPanel.hidden = false;
    (ventajas.length ? ventajas : ["Ninguna"]).forEach((v) => ulV.appendChild(crear("li", "", v)));
    (desventajas.length ? desventajas : ["Ninguna"]).forEach((d) => ulD.appendChild(crear("li", "", d)));
  } else {
    resPanel.hidden = true;
  }

  // Agrupar accesorios por ranura
  const contAcc = $("contenedor-accesorios");
  contAcc.textContent = "";
  const accesorios = arma.accesorios || [];
  if (accesorios.length === 0) {
    contAcc.appendChild(
      crear(
        "div",
        "sin-accesorios",
        "Esta arma aún no tiene accesorios cargados en el Excel. Cuando los agregues y regeneres armas.json aparecerán aquí automáticamente."
      )
    );
    return;
  }

  const porRanura = {};
  accesorios.forEach((acc) => {
    if (!porRanura[acc.ranura]) porRanura[acc.ranura] = [];
    porRanura[acc.ranura].push(acc);
  });

  const limiteAlcanzado = elegidos.length >= MAX_ACCESORIOS;

  Object.entries(porRanura).forEach(([ranura, lista]) => {
    const grupo = crear("div", "ranura-grupo");
    grupo.appendChild(crear("div", "ranura-titulo", ranura));
    const opciones = crear("div", "ranura-opciones");
    const actual = state.seleccionPorRanura[ranura];

    lista.forEach((acc) => {
      const esActivo = actual && actual.nombre === acc.nombre;
      const btn = crear("button", "acc-btn" + (esActivo ? " activo" : ""), acc.nombre);
      btn.type = "button";
      btn.disabled = !esActivo && !actual && limiteAlcanzado;
      btn.addEventListener("click", () => {
        if (esActivo) {
          delete state.seleccionPorRanura[ranura];
        } else {
          state.seleccionPorRanura[ranura] = acc;
        }
        renderConstructor();
      });
      opciones.appendChild(btn);
    });

    grupo.appendChild(opciones);
    contAcc.appendChild(grupo);
  });
}

function copiarClase() {
  const arma = state.armaSeleccionada;
  if (!arma) return;
  const elegidos = Object.entries(state.seleccionPorRanura);
  const lineas = [`🔫 ${arma.nombre} (${arma.categoria})`];
  if (elegidos.length) {
    lineas.push("Accesorios:");
    elegidos.forEach(([ranura, acc]) => lineas.push(`• ${ranura}: ${acc.nombre}`));
  } else {
    lineas.push("Sin accesorios equipados");
  }
  const texto = lineas.join("\n");
  const btn = $("btn-copiar-clase");
  navigator.clipboard.writeText(texto).then(
    () => {
      btn.textContent = "¡Clase copiada!";
      setTimeout(() => { btn.textContent = "Copiar clase"; }, 1800);
    },
    () => {
      btn.textContent = "No se pudo copiar";
      setTimeout(() => { btn.textContent = "Copiar clase"; }, 1800);
    }
  );
}

async function cargarArmas() {
  try {
    const resp = await fetch("armas.json?t=" + Date.now(), { cache: "no-store" });
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    const datos = await resp.json();
    state.categorias = datos.categorias || [];
    state.todasArmas = state.categorias.flatMap((c) => c.armas || []);
    $("resumen-db").textContent =
      `Base actual: ${datos.total_armas || state.todasArmas.length} armas y ${datos.total_accesorios || 0} accesorios en ${state.categorias.length} categorías.`;
    renderCategorias();
    renderArmas();
    if (state.todasArmas.length > 0) seleccionarArma(state.todasArmas[0]);
  } catch (e) {
    $("lista-armas").textContent = "No se pudo cargar armas.json (" + e.message + ").";
  }
}

$("buscador-arma").addEventListener("input", (e) => {
  state.busqueda = e.target.value;
  renderArmas();
});
$("btn-copiar-clase").addEventListener("click", copiarClase);
$("btn-limpiar-clase").addEventListener("click", () => {
  state.seleccionPorRanura = {};
  renderConstructor();
});

cargarArmas();
