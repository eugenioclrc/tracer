/* ================= Highlight relatado =================
   Jugada → relator y relato → procesando → video vertical para compartir.
   Los datos salen de highlights/highlights.json. Hoy las versiones ya están armadas y el "procesando" es una demostración.
   Para generarlas a pedido alcanza con cambiar pedirHighlight(): recibe { clip, relator, relato, alAvanzar } y devuelve
   una promesa con { archivo, poster }. El resto de la pantalla no cambia. */
(function highlight() {
  const H = leer("highlights");
  if (!H || !(H.jugadas || []).length) return;
  const PASOS = ["Siguiendo la jugada", "Grabando el relato", "Editando el video", "Últimos retoques"];
  const pausa = ms => new Promise(r => setTimeout(r, ms));
  const jugadaDe = c => c && !c.recorte && H.jugadas.find(j => j.categoria === c.categoria && Math.abs(j.t - c.t) <= 1.5);

  async function pedirHighlight({ clip, relator, alAvanzar }) {
    for (let i = 0; i < PASOS.length; i++) { alAvanzar(i); await pausa(1100); }
    return jugadaDe(clip).versiones[relator];
  }

  let clip = null, relator = null, pedido = 0, foco = null;
  const modal = document.createElement("div");
  modal.className = "modal"; modal.id = "highlight"; modal.hidden = true;
  modal.setAttribute("role", "dialog"); modal.setAttribute("aria-modal", "true"); modal.setAttribute("aria-labelledby", "hl-tit");
  modal.innerHTML = '<div class="modal__caja glass hl" id="hl-caja" tabindex="-1"></div>';
  document.body.appendChild(modal);
  const caja = modal.firstElementChild;
  const nombre = id => (H.relatores.find(r => r.id === id) || {}).nombre || id;

  const boton = document.createElement("button");
  boton.className = "btn btn--white hl-abrir"; boton.id = "crear-highlight"; boton.textContent = "Crear highlight relatado"; boton.hidden = true;
  $("#player").appendChild(boton);
  window.T.alElegirClip = c => { boton.hidden = !jugadaDe(c); };

  function pintar(html) { caja.innerHTML = html; const x = $("#hl-cerrar"); if (x) x.onclick = cerrar; }
  const cabeza = (tit, sub) => `<div class="tile__head"><div><div class="t-h2" id="hl-tit">${esc(tit)}</div><div class="t-label">${esc(sub)}</div></div><button class="btn btn--s" id="hl-cerrar">Cerrar</button></div>`;
  const avisoIA = '<span class="t-micro hl__ia">Voces generadas con IA. Demostración con videos ya armados.</span>';

  function elegir() {
    const v = jugadaDe(clip).versiones;
    if (!v[relator]) relator = H.relatores.map(r => r.id).find(id => v[id]);
    pintar(cabeza("¿Quién relata tu jugada?", tituloClip(clip)) +
      `<div class="hl__relatores" role="radiogroup" aria-label="Relator">${H.relatores.map(r => `<button class="hl__relator${r.id === relator ? " is-on" : ""}" role="radio" aria-checked="${r.id === relator}" data-id="${esc(r.id)}"${v[r.id] ? "" : " disabled"}>
        <span class="t-h3">${esc(r.nombre)}</span><span class="t-micro">${v[r.id] ? esc(r.estilo) : "Próximamente"}</span></button>`).join("")}</div>
      <div class="hl__relato"><span class="t-label">El relato</span>${v[relator].relato.map(l => `<p class="${/GO+L/.test(l) ? "t-h2 hl__gol" : "t-body"}">${esc(l)}</p>`).join("")}</div>
      <div class="tile__foot modal__acciones">${avisoIA}<button class="btn btn--primary" id="hl-crear">Crear highlight</button></div>`);
    caja.querySelectorAll(".hl__relator").forEach(b => b.onclick = () => { relator = b.dataset.id; elegir(); caja.querySelector(".hl__relator.is-on").focus(); });
    $("#hl-crear").onclick = crear;
  }

  async function crear() {
    const n = ++pedido;
    pintar(cabeza("Estamos armando tu highlight", "Relata " + nombre(relator)) +
      `<ol class="hl__pasos" aria-live="polite">${PASOS.map(p => `<li class="hl__paso t-h3"><i></i>${p}</li>`).join("")}</ol>`);
    caja.focus();
    try {
      const listo = await pedirHighlight({ clip, relator, relato: jugadaDe(clip).versiones[relator].relato, alAvanzar: i => {
        if (n === pedido) caja.querySelectorAll(".hl__paso").forEach((li, k) => { li.classList.toggle("is-listo", k < i); li.classList.toggle("is-on", k === i); });
      } });
      if (n === pedido) mostrar(listo);
    } catch { if (n === pedido) { toast("No pudimos armar el highlight. Probá de nuevo."); elegir(); } }
  }

  function mostrar(v) {
    pintar(`<div class="hl__final"><video class="hl__video" id="hl-video" src="${esc(v.archivo)}" poster="${esc(v.poster || "")}" controls playsinline></video>
      <div class="hl__lado">${cabeza("¡Quedó listo!", "Relata " + nombre(relator))}
        <div class="hl__compartir">
          <button class="btn btn--primary" id="hl-ig">Compartir en Instagram</button>
          <button class="btn" id="hl-x">Compartir en X</button>
          <a class="btn" id="hl-bajar" href="${esc(v.archivo)}" download>Descargar video</a>
          <button class="btn" id="hl-otro">Probar otro relator</button>
        </div>
        <label class="campo"><span class="t-label">Texto para el posteo</span><textarea id="hl-texto" rows="4"></textarea></label>
      </div></div>`);
    $("#hl-texto").value = tituloClip(clip) + " ⚽🔥\nRelato con voz IA · Hecho con Tracer";
    $("#hl-video").play().catch(() => {});
    $("#hl-otro").onclick = elegir;
    $("#hl-ig").onclick = () => instagram(v.archivo);
    $("#hl-x").onclick = () => {
      const q = new URLSearchParams({ text: $("#hl-texto").value });
      if (location.protocol === "https:") q.set("url", location.href);
      window.open(H.compartir_x + "?" + q, "_blank", "noopener");
    };
  }

  // Una web no puede publicar en Instagram: en el celular se abre el menú de compartir con el video; si no, se descarga.
  async function instagram(archivo) {
    try {
      const b = await (await fetch(archivo)).blob(), f = new File([b], archivo.split("/").pop(), { type: "video/mp4" });
      if (matchMedia("(pointer: coarse)").matches && navigator.canShare && navigator.canShare({ files: [f] })) {
        await navigator.share({ files: [f], text: $("#hl-texto").value }); return;
      }
    } catch (e) { if (e.name === "AbortError") return; }
    $("#hl-bajar").click();
    try { await navigator.clipboard.writeText($("#hl-texto").value); toast("Video descargado y texto copiado: subilo como Reel"); }
    catch { toast("Video descargado: subilo como Reel"); }
  }

  function cerrar() { pedido++; modal.hidden = true; caja.innerHTML = ""; if (foco) foco.focus(); }
  boton.onclick = () => { clip = clipSel; foco = boton; $("#vid").pause(); modal.hidden = false; elegir(); caja.focus(); };
  modal.addEventListener("keydown", e => {
    if (e.key === "Escape") return cerrar();
    if (e.key !== "Tab") return;
    const f = [...caja.querySelectorAll("button:not(:disabled), a[href], textarea, video")];
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });
  window.addEventListener("hashchange", () => { if (!modal.hidden) cerrar(); });
})();
