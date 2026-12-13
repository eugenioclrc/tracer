/* ---- Modal "Hablar con ventas": no envía nada. Valida que no haya campos vacíos, cierra y avisa. ---- */
let ventasVolver = null;
function abrirVentas() {
  const m = $("#ventas");
  ventasVolver = document.activeElement;
  $("#ventas-error").textContent = "";
  m.querySelectorAll("input").forEach(i => i.removeAttribute("aria-invalid"));
  m.hidden = false;
  m.querySelector("input").focus();
}
function cerrarVentas() {
  const m = $("#ventas"); if (m.hidden) return;
  m.hidden = true;
  if (ventasVolver && ventasVolver.isConnected) ventasVolver.focus();
}
function armarVentas() {
  const m = $("#ventas"), form = m.querySelector("form");
  m.addEventListener("click", e => { if (e.target === m || e.target.closest("[data-cerrar]")) cerrarVentas(); });
  document.addEventListener("keydown", e => {
    if (m.hidden) return;
    if (e.key === "Escape") { e.preventDefault(); cerrarVentas(); return; }
    if (e.key !== "Tab") return;   // el foco no sale del modal
    const foco = [...m.querySelectorAll("input, button")], pri = foco[0], ult = foco[foco.length - 1];
    if (e.shiftKey && document.activeElement === pri) { e.preventDefault(); ult.focus(); }
    else if (!e.shiftKey && document.activeElement === ult) { e.preventDefault(); pri.focus(); }
  });
  form.addEventListener("submit", e => {
    e.preventDefault();
    const vacio = [...form.querySelectorAll("input")].find(i => !i.value.trim());
    form.querySelectorAll("input").forEach(i => i.toggleAttribute("aria-invalid", !i.value.trim()));
    if (vacio) { $("#ventas-error").textContent = "Completá los cuatro datos así te podemos escribir."; vacio.focus(); return; }
    form.reset(); form.querySelectorAll("input").forEach(i => i.removeAttribute("aria-invalid"));
    cerrarVentas();
    T.toast("Consulta de demostración completada");
  });
}

function armarLanding() {
  $("#l-predio-ctx").textContent = "Lo que gana tu negocio · Área 51 · Ejemplo";
  $("#l-numeros").innerHTML = [
    ["+24", "pts", "de ocupación en las canchas con Tracer", "84 % contra 60 % en las otras"],
    ["$4,5 M", "", "extra por mes, por el video", "recargo de $6.000 en 751 turnos"],
    ["$2,0 M", "", "por mes en equipos que estaban por irse", "Tracer te avisa cuáles son y les manda su último partido"],
  ].map(([n, u, l, s]) => `<div class="l-numero"><span class="t-num-m">${n}${u ? `<span class="unidad">${u}</span>` : ""}</span><span class="t-h3">${l}</span><span class="t-label">${s}</span></div>`).join("");
  armarVentas();
  // [data-ir] baja a un fold; [data-ventas] abre el modal. Delegación en la topbar (ruta() la reescribe) y en la landing.
  const clic = e => {
    const v = e.target.closest("[data-ventas]");
    if (v) { e.preventDefault(); abrirVentas(); return; }
    const b = e.target.closest("[data-ir]"); if (!b) return;
    e.preventDefault(); $("#" + b.dataset.ir).scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };
  $("#top-end").addEventListener("click", clic);
  $("#v-landing").addEventListener("click", clic);
}

VISTA.landing = {
  armar: armarLanding,
  // La landing scrollea: se saca el modo fijo que ruta() pone en todas las vistas (las demás lo recuperan al entrar).
  entrar: () => document.body.classList.remove("is-fijo"),
  salir: cerrarVentas,
  topbar: () => ({ ctx: "", end: `<nav class="l-nav"><a class="btn btn--s l-nav__fantasma" href="#/predio/entrar">Acceso predios</a><button class="btn btn--s" data-ventas>Hablar con ventas</button></nav>` }),
};
