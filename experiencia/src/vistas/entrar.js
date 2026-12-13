// El fotograma de portada corresponde a la huella del partido de Área 51.
const esArea51 = D.id === "e2a5e545369ed22e";
const nombreSede = esArea51 ? "Complejo Área 51" : "Partido cargado";
function filaPartido() {
  const ta = equipo(TA), tb = equipo(TB), sc = M.score || {};
  const mio = sc[MI_EQ], suyo = sc[RIVAL];
  const res = mio == null || suyo == null ? ["neutral", "Marcador pendiente"]
    : mio > suyo ? ["ok", "Ganaron"] : mio < suyo ? ["bad", "Perdieron"] : ["neutral", "Empataron"];
  const gol = DEST && DEST.type === "goal" && !DEST.own_goal && DEST.player === YO && DEST.parcial ? `${DEST.autoria === "manual" ? "Gol con autoría de ejemplo" : "Tu gol"} · ${DEST.parcial[TA]}–${DEST.parcial[TB]}` : "";

  const imagen = esArea51 ? "assets/partido-area51.jpg" : CLIPS.find(c => c.poster)?.poster;
  return `<a class="e-partido glass" href="#/jugador/destacados">
    ${imagen ? `<img class="e-partido__img" src="${esc(imagen)}" alt="" width="180" height="100">` : '<span class="e-partido__img" aria-hidden="true"></span>'}
    <span class="e-partido__txt">
      <span class="t-label">${esArea51 ? "Área 51 · Fútbol 6" : "Grabación del partido"}</span>
      <span class="t-h2">${esc(ta)} ${sc[TA] ?? "s/d"}–${sc[TB] ?? "s/d"} ${esc(tb)}</span>
    </span>
    <span class="e-partido__fin">
      <span class="badge e-res e-res--${res[0]}">${res[1]}</span>
      ${gol ? `<span class="t-label">${esc(gol)}</span>` : ""}
    </span>
    <span class="e-partido__ir" aria-hidden="true">→</span>
  </a>`;
}

const CODIGO = "482913", PASOS = ["e-celu", "e-codigo", "e-lista", "e-predio"];
const esPredio = () => /^#\/predio\/entrar/.test(location.hash);
let codigoTimers = [];
const ACCESO_DEMO = `tracer.acceso-jugador-demo.${D.id}`;
const accesoDemo = () => { try { return sessionStorage.getItem(ACCESO_DEMO) === "1"; } catch { return false; } };

function armarEntrar() {
  $("#e-celu").addEventListener("submit", e => { e.preventDefault(); entrarPaso(2); });
  $("#e-codigo").addEventListener("submit", e => {
    e.preventDefault();
    if ($$("#e-digitos .e-digito").map(d => d.value).join("") !== CODIGO) {
      T.toast("El código de prueba no coincide");
      $("#e-digitos .e-digito").focus();
      return;
    }
    try { sessionStorage.setItem(ACCESO_DEMO, "1"); } catch {}
    $("#toast").classList.remove("is-on");
    entrarPaso(3);
  });
  $("#e-reenviar").addEventListener("click", autocompletarCodigo);
  $("#e-cambiar").addEventListener("click", () => entrarPaso(1));
  $("#e-digitos").innerHTML = [...CODIGO].map((_, i) => `<input class="e-digito" inputmode="numeric" maxlength="1" aria-label="Dígito ${i + 1}">`).join("");
  // Escribir un dígito pasa a la casilla siguiente; borrar vuelve a la anterior.
  $("#e-digitos").addEventListener("input", e => { const n = e.target.nextElementSibling; if (e.target.value && n) n.focus(); });
  $("#e-digitos").addEventListener("keydown", e => { const p = e.target.previousElementSibling; if (e.key === "Backspace" && !e.target.value && p) p.focus(); });
  $("#e-predio").addEventListener("submit", e => { e.preventDefault(); location.hash = "#/predio/partidos"; });
  $("#e-olvido").addEventListener("click", () => T.toast("Recuperación de contraseña simulada"));
  $("#e-predio-ctx").textContent = `Acceso predios · ${nombreSede}`;
  $("#e-hola").textContent = `Hola, ${YO}`;
  $("#e-grupos").innerHTML = `<div class="e-grupo">
    <div class="e-grupo__head"><span class="t-h3">${nombreSede}</span><span class="t-micro">1 partido</span></div>
    ${filaPartido()}
  </div>`;
}
function pararCodigo() { codigoTimers.forEach(clearTimeout); codigoTimers = []; }
// Simula el autocompletar del código: un dígito cada 140 ms, y la cuenta para reenviar.
function autocompletarCodigo() {
  pararCodigo();
  const ds = $$("#e-digitos .e-digito"), rapido = matchMedia("(prefers-reduced-motion: reduce)").matches;
  ds.forEach(d => d.value = "");
  const tel = $("#e-tel").value.replace(/\D/g, "");
  const destino = tel ? ` para el número terminado en ${tel.slice(-4)}` : "";
  $("#e-codigo-a").textContent = `Simulación de WhatsApp${destino}. El código se completa en esta pantalla.`;
  ds.forEach((d, i) => codigoTimers.push(setTimeout(() => { d.value = CODIGO[i]; }, rapido ? 0 : 500 + i * 140)));
  let s = 30;
  const tic = () => {
    const reenviar = $("#e-reenviar");
    reenviar.disabled = s > 0;
    reenviar.textContent = s > 0 ? `Repetir en 0:${String(s).padStart(2, "0")}` : "Repetir código de prueba";
    if (s-- > 0) codigoTimers.push(setTimeout(tic, 1000));
  };
  tic();
}
function entrarPaso(n) {
  pararCodigo();
  const sede = location.hash === "#/predio/partidos";
  $("#e-lista h1").textContent = sede ? "Partidos del predio" : "Tus partidos con Tracer";
  $("#e-hola").textContent = sede ? nombreSede : `Hola, ${YO}`;
  PASOS.forEach((id, i) => { $("#" + id).hidden = i + 1 !== n; });
  if (n === 2) autocompletarCodigo();
  // Antes de verificar no hay sesión: el nombre aparece en la topbar recién en la lista de partidos.
  $("#top-ctx").textContent = n === 3 ? (sede ? nombreSede : YO) : "";
  const foco = { 1: "#e-tel", 2: "#e-codigo .btn--primary", 3: "#e-lista .e-partido", 4: "#e-predio .btn--primary" }[n];
  $(foco).focus();
}

VISTA.entrar = {
  armar: armarEntrar,
  // La misma vista sirve los dos ingresos: #/predio/entrar abre el del dueño.
  entrar: () => entrarPaso(esPredio() ? 4 : location.hash === "#/predio/partidos" || accesoDemo() ? 3 : 1),
  salir: pararCodigo,
  topbar: () => ({ ctx: "", end: "" }),
};
