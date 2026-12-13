"use strict";
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const leer = id => JSON.parse(document.getElementById(id).textContent);
const D = leer("datos"), CLIPS = leer("clips"), R = leer("reportes");
const VIDEO = "video.mp4";

/* ---------- formato ---------- */
const nf = (v, d = 0) => Number(v).toLocaleString("es-AR", { minimumFractionDigits: d, maximumFractionDigits: d });
const mmss = t => { t = Math.max(0, Math.floor(t)); return Math.floor(t / 60) + ":" + String(t % 60).padStart(2, "0"); };
const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const ord = n => n + "º";
const vistaAngosta = matchMedia("(max-width: 900px)");

/* Eventos y métricas derivadas */
function derivar(D) {
  const jug = D.jugadores || {}, team_of = {};
  for (const k in jug) team_of[k] = jug[k].equipo;
  const ids = Object.keys(team_of);
  const frames = D.cuadros || {};
  const keys = Object.keys(frames).sort((a, b) => parseFloat(a) - parseFloat(b));
  const dist = {}, vmax = {}, last = {}, pts = {};
  ids.forEach(id => { dist[id] = 0; vmax[id] = 0; pts[id] = []; });
  for (const k of keys) {
    const f = frames[k];
    for (const pid in f) {
      if (!(pid in team_of)) continue;
      const v = f[pid], t = v[0], x = v[1], y = v[2];
      pts[pid].push([t, x, y]);
      if (last[pid]) {
        const [t0, x0, y0] = last[pid], dt = t - t0;
        if (dt > 0 && dt <= 0.31) {
          const d = Math.hypot(x - x0, y - y0);
          if (d / dt < 9.5) dist[pid] += d;
        }
      }
      last[pid] = [t, x, y];
    }
  }
  for (const pid of ids) {
    const p = pts[pid];
    for (let i = 10; i < p.length; i++) {
      const [t0, x0, y0] = p[i - 10], [t1, x1, y1] = p[i];
      if (t1 - t0 >= 0.9 && t1 - t0 <= 1.2) {
        const s = Math.hypot(x1 - x0, y1 - y0) / (t1 - t0);
        if (s < 9.0) vmax[pid] = Math.max(vmax[pid], s);
      }
    }
  }
  const E = (D.eventos || []).map((e, i) => Object.assign({ i }, e)).sort((a, b) => a.t - b.t);
  const goals = E.filter(e => e.type === "goal"), shots = E.filter(e => e.type === "shot");
  const W = { pass: 1, interception: 1.5, shot: 4, save: 2, goal: 8 };
  const lastKey = keys.length ? parseFloat(keys[keys.length - 1]) : 0;
  const lastEv = E.length ? E[E.length - 1].t : 0;
  const mins = Math.max(1, Math.ceil(lastKey / 10 / 60) || Math.ceil((lastEv + 1) / 60) || 15);
  const raw = new Array(mins).fill(0);
  for (const e of E) {
    const m = Math.min(Math.floor(e.t / 60), mins - 1);
    if (e.type === "pass" && e.success === false) continue;
    raw[m] += (W[e.type] || 0) * (e.team === "A" ? 1 : -1);
  }
  const sm = raw.map((v, i) => (raw[Math.max(i - 1, 0)] + 2 * v + raw[Math.min(i + 1, mins - 1)]) / 4);
  const peak = Math.max(...sm.map(Math.abs)) || 1;
  const momentum = sm.map((v, i) => ({ min: i + 1, v: Math.round(v / peak * 1000) / 1000 }));
  const teams = Object.keys(D.equipos || { A: 1, B: 1 });
  const score = {}; teams.forEach(t => score[t] = goals.filter(g => g.team === t).length);
  // marcador parcial de cada gol
  const run = {}; teams.forEach(t => run[t] = 0);
  goals.forEach(g => { run[g.team] = (run[g.team] || 0) + 1; g.parcial = Object.assign({}, run); });
  const players = {};
  for (const pid of ids) {
    const mine = E.filter(e => e.player === pid);
    players[pid] = {
      id: pid, team: team_of[pid],
      goals: mine.filter(e => e.type === "goal" && !e.own_goal).length,
      shots: mine.filter(e => e.type === "shot").length,
      on_target: mine.filter(e => e.type === "shot" && e.on_target === true).length,
      saves: mine.filter(e => e.type === "save").length,
      passes_ok: mine.filter(e => e.type === "pass" && e.success).length,
      recoveries: mine.filter(e => e.type === "interception").length,
      distance_m: Math.round(dist[pid]),
      top_kmh: Math.round(vmax[pid] * 3.6 * 10) / 10,
    };
  }
  const dur = Math.max(mins * 60, Math.ceil(lastKey / 10), Math.ceil(lastEv));
  return { E, goals, shots, momentum, players, score, teams, dur, mins, ids };
}
const M = derivar(D);

/* ---------- nombres ---------- */
const equipo = t => `Equipo ${t}`;
const TA = M.teams[0] || "A", TB = M.teams[1] || "B";
const PERFIL_INICIAL = M.ids.find(i => D.jugadores[i].equipo === TA) || M.ids[0];
const jugadorURL = new URLSearchParams(location.search).get("jugador");
const YO = M.ids.includes(jugadorURL) ? jugadorURL : PERFIL_INICIAL;
const MI_EQ = YO ? (D.jugadores[YO] || {}).equipo || TA : TA;
const RIVAL = M.teams.find(t => t !== MI_EQ) || TB;
const VERBOS = { shot: "Remate", goal: "Gol", pass: "Pase", interception: "Recupero", save: "Atajada" };
function describir(e) {
  const quien = e.player || equipo(e.team);
  if (e.type === "goal") {
    const gol = e.own_goal ? (e.player ? "Gol en contra de " + quien : "Gol en contra") : e.player ? "Gol de " + e.player : "Gol del " + equipo(e.team);
    return gol + (e.parcial ? " · " + (e.parcial[TA] || 0) + "–" + (e.parcial[TB] || 0) : "");
  }
  if (e.type === "shot") return "Remate de " + quien + (e.on_target === true ? ", al arco" : e.on_target === false ? ", afuera" : "");
  if (e.type === "pass") return "Pase de " + quien + (e.success === false ? ", no llegó" : "");
  if (e.type === "interception") return "Recupero de " + quien;
  if (e.type === "save") return "Atajada de " + quien;
  return (VERBOS[e.type] || e.type) + " · " + quien;
}
// distancia al arco rival del remate que terminó en este gol
function distGol(g) {
  const L = D.cancha.largo, W = D.cancha.ancho;
  const s = M.shots.filter(s => s.player && s.player === g.player && s.t <= g.t && g.t - s.t <= 3).pop();
  const src = s || g;
  if (src.x_m == null || src.x_to_m == null && !s) return null;
  const gx = (src.x_to_m != null) ? (src.x_to_m > L / 2 ? L : 0) : (src.x_m > L / 2 ? L : 0);
  return Math.hypot(gx - src.x_m, W / 2 - src.y_m);
}
// jugada destacada: mi último gol > último gol de mi equipo > mi remate > último gol > primera jugada
const MIS_GOLES = M.goals.filter(g => g.player === YO && !g.own_goal);
const DEST = MIS_GOLES[MIS_GOLES.length - 1] || M.goals.filter(g => g.team === MI_EQ).pop() ||
             M.shots.filter(s => s.player === YO).pop() || M.goals[M.goals.length - 1] || M.E[0] || null;


/* Lente de cancha */
const L = D.cancha.largo, Wc = D.cancha.ancho, GW = D.cancha.arco, SG = (D.camara || {}).signo || 1;
const PRESETS = (D.camara || {}).presets || {};
const PELOTA = "ball", PIN_M = 1.8, ESTELA_TICKS = 20, VENTANA_S = 1.5, CERCA_S = 0.05, NEAR = 0.3;
const COL = { A: "#F2F2F2", B: "#8A93A6" }, COL_YO = "#FF3D9A", COL_PELOTA = "#FF8A2B";
const colorEquipo = eq => eq === TA ? COL.A : COL.B;
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const len = a => Math.sqrt(dot(a, a));
const unit = a => { const n = len(a) || 1; return mul(a, 1 / n); };
const lerp = (a, b, k) => add(a, mul(sub(b, a), k));
const aCal = p => [p[0], p[1], SG * p[2]];
function base(cam) {
  const ojo = aCal(cam.eye), f = unit(sub(aCal(cam.target), ojo));
  let abajo = mul(aCal(unit(cam.up)), -1);
  let der = cross(abajo, f);
  if (len(der) < 1e-6) der = cross([0, 1, 0], f);
  der = unit(der);
  return { ojo, der, abajo: cross(f, der), f };
}
function camaraEn(b, p) { const v = sub(aCal(p), b.ojo); return [dot(b.der, v), dot(b.abajo, v), dot(b.f, v)]; }
function aPantalla(c, vista) {
  let x = vista.fpx * c[0] / c[2], y = vista.fpx * c[1] / c[2];
  const { lente, pesoLente, escala } = vista;
  if (lente?.limite && pesoLente) {
    const ru = Math.hypot(x, y) / escala;
    if (ru >= lente.alcance) return null;
    if (ru > 0) {
      // Misma rama monótona del modelo de división que usa lente.py.
      const { k1, k2 } = lente;
      let lo = 0, hi = lente.limite;
      for (let i = 0; i < 32; i++) {
        const mid = (lo + hi) / 2, r2 = mid * mid;
        if (mid < ru * (1 + k1 * r2 + k2 * r2 * r2)) lo = mid;
        else hi = mid;
      }
      const factor = 1 + ((lo + hi) / (2 * ru) - 1) * pesoLente;
      x *= factor; y *= factor;
    }
  }
  return [(vista.cx ?? vista.w / 2) + x, (vista.cy ?? vista.h / 2) + y];
}
function proyectar(vista, p) { const c = camaraEn(vista.b, p); return c[2] > NEAR ? aPantalla(c, vista) : null; }
function hacerVista(cam, w, h, marco) {
  const lente = cam.lente, pesoLente = cam.pesoLente ?? (lente ? 1 : 0);
  const altoImagen = lente ? h + (Math.min(h, w / lente.aspecto) - h) * pesoLente : h;
  const v = { b: base(cam), w, h, fpx: (altoImagen / 2) / Math.tan(cam.fov * Math.PI / 360),
              lente, pesoLente, escala: altoImagen * (lente?.escala_por_alto ?? 1) };
  if (!marco || pesoLente) return v;
  // Encuadre: la cancha entera (piso y arcos) entra con margen y por encima de los controles de abajo.
  // Con la cámara puesta, escalar fpx y mover el centro es exacto; si algún punto queda detrás de la cámara, no se toca.
  let u0 = Infinity, u1 = -Infinity, v0 = Infinity, v1 = -Infinity;
  for (const p of ENCUADRE) {
    const c = camaraEn(v.b, p); if (c[2] <= NEAR) return v;
    const u = c[0] / c[2], q = c[1] / c[2];
    u0 = Math.min(u0, u); u1 = Math.max(u1, u); v0 = Math.min(v0, q); v1 = Math.max(v1, q);
  }
  const aw = w - 2 * marco.lado, ah = h - marco.arriba - marco.abajo;
  const f = Math.min(aw / (u1 - u0), ah / (v1 - v0));
  if (!(f > 0) || !isFinite(f)) return v;
  v.fpx = f;
  v.cx = marco.lado + (aw - f * (u1 - u0)) / 2 - f * u0;
  v.cy = marco.arriba + (ah - f * (v1 - v0)) / 2 - f * v0;
  return v;
}
function trazar(ctx, vista, pts) {
  ctx.beginPath();
  for (let i = 1; i < pts.length; i++) {
    let a = camaraEn(vista.b, pts[i - 1]), b = camaraEn(vista.b, pts[i]);
    if (a[2] <= NEAR && b[2] <= NEAR) continue;
    if (a[2] <= NEAR) a = lerp(a, b, (NEAR - a[2]) / (b[2] - a[2]));
    if (b[2] <= NEAR) b = lerp(b, a, (NEAR - b[2]) / (a[2] - b[2]));
    // Muestrear después del recorte: cada recta se curva con la lente activa.
    const pasos = vista.lente?.limite && vista.pesoLente ? Math.max(1, Math.ceil(len(sub(b, a)) / 0.5)) : 1;
    let previo = false;
    for (let j = 0; j <= pasos; j++) {
      const punto = aPantalla(j === 0 ? a : j === pasos ? b : lerp(a, b, j / pasos), vista);
      if (punto) {
        if (previo) ctx.lineTo(punto[0], punto[1]);
        else ctx.moveTo(punto[0], punto[1]);
      }
      previo = punto !== null;
    }
  }
  ctx.stroke();
}
function arcoPts(cx, cy, r, desde, hasta, n) {
  const pts = [];
  for (let i = 0; i <= n; i++) { const a = desde + (hasta - desde) * i / n; pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a), 0]); }
  return pts;
}
// Líneas de área aproximadas (F5): círculo r=3 m, semicírculos de área r=6 m.
const PISO = (() => { const m = Wc / 2; return [
  [[0, 0, 0], [L, 0, 0], [L, Wc, 0], [0, Wc, 0], [0, 0, 0]],
  [[L / 2, 0, 0], [L / 2, Wc, 0]],
  arcoPts(L / 2, m, 3, 0, 2 * Math.PI, 48),
  arcoPts(0, m, 6, -Math.PI / 2, Math.PI / 2, 32),
  arcoPts(L, m, 6, Math.PI / 2, 3 * Math.PI / 2, 32)]; })();
const ENCUADRE_ = () => [[0, 0, 0], [L, 0, 0], [L, Wc, 0], [0, Wc, 0], [0, Wc / 2 - GW / 2, 2.4], [0, Wc / 2 + GW / 2, 2.4], [L, Wc / 2 - GW / 2, 2.4], [L, Wc / 2 + GW / 2, 2.4], [-1, Wc / 2, 0], [L + 1, Wc / 2, 0]];
const ARCOS = (() => { const lineas = [], m = Wc / 2, a = GW / 2, H = 2, P = 1;
  for (const [gx, s] of [[0, -1], [L, 1]]) {
    const y1 = m - a, y2 = m + a, bx = gx + s * P;
    lineas.push([[gx, y1, 0], [gx, y1, H], [gx, y2, H], [gx, y2, 0]]);
    lineas.push([[gx, y1, 0], [bx, y1, 0], [bx, y2, 0], [gx, y2, 0]]);
    lineas.push([[gx, y1, H], [bx, y1, 0]], [[gx, y2, H], [bx, y2, 0]]);
  } return lineas; })();
function muestra(pid, t) {
  const k = Math.round(t * 10); let mejor = null;
  for (const kk of [k - 1, k, k + 1]) {
    const s = ((D.cuadros || {})[kk] || {})[pid];
    if (s && Math.abs(s[0] - t) <= CERCA_S + 1e-9 && (!mejor || Math.abs(s[0] - t) < Math.abs(mejor[0] - t))) mejor = s;
  }
  return mejor;
}
function estela(pid, t) {
  const k = Math.round(t * 10), tramos = []; let actual = [];
  for (let kk = k - ESTELA_TICKS; kk <= k; kk++) {
    const s = ((D.cuadros || {})[kk] || {})[pid];
    if (s && s[0] <= t + CERCA_S) actual.push([s[1], s[2], 0]);
    else { if (actual.length > 1) tramos.push(actual); actual = []; }
  }
  if (actual.length > 1) tramos.push(actual);
  return tramos;
}
const circuloPiso = (x, y, r) => arcoPts(x, y, r, 0, 2 * Math.PI, 20);
function dibujarCancha(ctx, vista) {
  const esq = [[0, 0, 0], [L, 0, 0], [L, Wc, 0], [0, Wc, 0]].map(p => proyectar(vista, p));
  if (!(vista.lente?.limite && vista.pesoLente) && esq.every(Boolean)) {
    ctx.beginPath(); esq.forEach((p, i) => i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])); ctx.closePath();
    ctx.fillStyle = "rgba(40,52,110,.22)"; ctx.fill();
  }
  ctx.lineWidth = 1.1; ctx.strokeStyle = "rgba(200,210,235,.30)";
  PISO.forEach(p => trazar(ctx, vista, p));
  ctx.lineWidth = 1.6; ctx.strokeStyle = "rgba(244,245,247,.85)";
  ARCOS.forEach(p => trazar(ctx, vista, p));
}
function dibujarJugador(ctx, vista, pid, s) {
  const yo = pid === YO, eq = (D.jugadores[pid] || {}).equipo, col = yo ? COL_YO : colorEquipo(eq), relleno = s[4] === 1;
  const piso = [s[1], s[2], 0], cabeza = [s[1], s[2], PIN_M];
  const pc = proyectar(vista, cabeza), pp = proyectar(vista, piso), dist = camaraEn(vista.b, cabeza)[2];
  if (!pc) return;
  ctx.save();
  ctx.globalAlpha = relleno ? 0.45 : 1;
  ctx.strokeStyle = col; ctx.lineWidth = 1;
  if (relleno) ctx.setLineDash([3, 3]);
  ctx.globalAlpha *= .7; trazar(ctx, vista, circuloPiso(s[1], s[2], 0.5)); ctx.globalAlpha = relleno ? .45 : 1;
  ctx.setLineDash([]);
  if (pp) {
    const g = ctx.createLinearGradient(pc[0], pc[1], pp[0], pp[1]);
    g.addColorStop(0, col); g.addColorStop(1, "rgba(255,255,255,0)");
    ctx.strokeStyle = g; ctx.lineWidth = Math.max(2, Math.min(6, vista.fpx * 0.12 / dist)); ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(pc[0], pc[1]); ctx.lineTo(pp[0], pp[1]); ctx.stroke();
  }
  const r = Math.max(3, Math.min(10, vista.fpx * 0.2 / dist));
  ctx.shadowColor = col; ctx.shadowBlur = relleno ? 0 : (yo ? 22 : 10);
  ctx.beginPath(); ctx.arc(pc[0], pc[1], r, 0, 2 * Math.PI);
  if (relleno) { ctx.lineWidth = 1.5; ctx.strokeStyle = col; ctx.stroke(); } else { ctx.fillStyle = col; ctx.fill(); }
  ctx.shadowBlur = 0;
  ctx.restore();
  return { pid, x: pc[0], y: pc[1] - r - 6, yo, mx: s[1], my: s[2] };
}
// Rótulos de la lente: primero "yo" (en pastilla rosa), después del más cercano al más lejano; el que choca no se dibuja.
function dibujarRotulos(ctx, rotulos) {
  const puestos = [];
  const choca = b => puestos.some(a => b.x0 < a.x1 && b.x1 > a.x0 && b.y0 < a.y1 && b.y1 > a.y0);
  // Las cabezas de los jugadores también ocupan lugar: un nombre no se dibuja encima del pin de otro.
  const cabezas = rotulos.map(q => ({ x0: q.x - 7, x1: q.x + 7, y0: q.y + 3, y1: q.y + 18, pid: q.pid }));
  rotulos.sort((a, b) => (b.yo - a.yo) || (b.y - a.y));
  for (const q of rotulos) {
    ctx.font = (q.yo ? "600 " : "500 ") + "11.5px system-ui, sans-serif";
    const txt = q.pid, w = ctx.measureText(txt).width + (q.yo ? 14 : 4), h = q.yo ? 18 : 14;
    const caja = { x0: q.x - w / 2, x1: q.x + w / 2, y0: q.y - h + 3, y1: q.y + 4 };
    const aire = { x0: caja.x0 - 6, x1: caja.x1 + 6, y0: caja.y0 - 4, y1: caja.y1 + 4 }; // un nombre pegado a otro tampoco va
    if (!q.yo && (choca(aire) || cabezas.some(c => c.pid !== q.pid && aire.x0 < c.x1 && aire.x1 > c.x0 && aire.y0 < c.y1 && aire.y1 > c.y0))) continue;
    puestos.push(caja);
    ctx.textAlign = "center";
    if (q.yo) {
      ctx.fillStyle = COL_YO; ctx.beginPath(); ctx.roundRect(caja.x0, caja.y0, w, h, 9); ctx.fill();
      ctx.fillStyle = "#0A0C05"; ctx.fillText(txt, q.x, q.y);
    } else { ctx.fillStyle = "rgba(244,245,247,.8)"; ctx.fillText(txt, q.x, q.y - 1); }
  }
}
function dibujarPelota(ctx, vista, s) {
  const z = s[3] && s[3] > 0 ? s[3] : 0, relleno = s[4] === 1, p = [s[1], s[2], z], pc = proyectar(vista, p);
  if (!pc) return;
  ctx.save();
  ctx.fillStyle = "rgba(0,0,0,.6)"; ctx.beginPath();
  circuloPiso(s[1], s[2], 0.22).map(q => proyectar(vista, q)).filter(Boolean).forEach((q, i) => i ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]));
  ctx.fill();
  if (z > 0) { ctx.strokeStyle = "rgba(255,138,43,.6)"; ctx.lineWidth = 1; trazar(ctx, vista, [[s[1], s[2], 0], p]); }
  const r = Math.max(3, Math.min(8, vista.fpx * 0.15 / camaraEn(vista.b, p)[2]));
  ctx.shadowColor = COL_PELOTA; ctx.shadowBlur = relleno ? 0 : 14;
  ctx.beginPath(); ctx.arc(pc[0], pc[1], r, 0, 2 * Math.PI);
  ctx.globalAlpha = relleno ? 0.6 : 1;
  if (relleno) { ctx.strokeStyle = COL_PELOTA; ctx.lineWidth = 1.6; ctx.stroke(); } else { ctx.fillStyle = COL_PELOTA; ctx.fill(); }
  ctx.restore();
}
function dibujarEstelas(ctx, vista, t, ids) {
  ctx.save(); ctx.lineWidth = 1.5; ctx.globalAlpha = 0.28;
  for (const pid of ids) { ctx.strokeStyle = pid === YO ? COL_YO : colorEquipo((D.jugadores[pid] || {}).equipo); estela(pid, t).forEach(tr => trazar(ctx, vista, tr)); }
  ctx.restore();
}
let presetActivo = PRESETS.transmision ? "transmision" : PRESETS.real ? "real" : Object.keys(PRESETS)[0];
const copiar = c => ({ ...c, eye: c.eye.slice(), target: c.target.slice(), up: c.up.slice(), pesoLente: c.pesoLente ?? (c.lente ? 1 : 0) });
let cam = presetActivo ? copiar(PRESETS[presetActivo]) : { eye: [L / 2, Wc * 1.7, 12], target: [L / 2, Wc / 2, 0], up: [0, 0, 1], fov: 50 };
let transicion = null;
function camara() {
  if (!transicion) return cam;
  const k = Math.min(1, (performance.now() - transicion.t0) / 650), e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
  const { de, a } = transicion;
  cam = { eye: lerp(de.eye, a.eye, e), target: lerp(de.target, a.target, e), up: unit(lerp(de.up, a.up, e)),
          fov: de.fov + (a.fov - de.fov) * e, lente: a.lente ?? de.lente,
          pesoLente: de.pesoLente + (a.pesoLente - de.pesoLente) * e };
  if (k >= 1) { cam = copiar(a); transicion = null; }
  return cam;
}
function irA(n) {
  if (!PRESETS[n]) return;
  presetActivo = n;
  transicion = { de: copiar(camara()), a: copiar(PRESETS[n]), t0: performance.now() };
  document.querySelectorAll("#presets button").forEach(b => b.classList.toggle("is-on", b.dataset.p === n));
}
const CENTRO = [L / 2, Wc / 2, 0];
function girarZ(p, ang) { const c = Math.cos(ang), s = Math.sin(ang), d = sub(p, CENTRO); return [CENTRO[0] + c * d[0] - s * d[1], CENTRO[1] + s * d[0] + c * d[1], p[2]]; }
function orbitar(dx, dy) {
  transicion = null;
  const ang = -dx * 0.006;
  let eye = girarZ(cam.eye, ang); const target = girarZ(cam.target, ang);
  const up = [Math.cos(ang) * cam.up[0] - Math.sin(ang) * cam.up[1], Math.sin(ang) * cam.up[0] + Math.cos(ang) * cam.up[1], cam.up[2]];
  const o = sub(eye, target), r = len(o);
  const az = Math.hypot(o[0], o[1]) < 1e-3 ? Math.atan2(-up[1], -up[0]) : Math.atan2(o[1], o[0]);
  const el0 = Math.asin(Math.max(-1, Math.min(1, o[2] / r)));
  const elev = Math.max(0.05, Math.min(1.55, el0 + dy * 0.006));
  eye = add(target, [r * Math.cos(elev) * Math.cos(az), r * Math.cos(elev) * Math.sin(az), r * Math.sin(elev)]);
  cam = { ...cam, eye, target, up: elev > 1.4 ? unit([-Math.cos(az), -Math.sin(az), 0]) : [0, 0, 1] };
}
function zoom(delta) {
  transicion = null;
  const o = sub(cam.eye, cam.target), r = len(o), r2 = Math.max(4, Math.min(140, r * Math.exp(delta * 0.001)));
  cam = { ...cam, eye: add(cam.target, mul(o, r2 / r)) };
}
(function conectarLente() {
  const cv = $("#lente"); let arr = null;
  cv.addEventListener("pointerdown", e => { arr = [e.clientX, e.clientY]; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener("pointermove", e => { if (!arr) return; orbitar(e.clientX - arr[0], e.clientY - arr[1]); arr = [e.clientX, e.clientY]; });
  cv.addEventListener("pointerup", () => { arr = null; });
  cv.addEventListener("wheel", e => { e.preventDefault(); zoom(e.deltaY); }, { passive: false });
  cv.addEventListener("dblclick", () => irA(presetActivo));
  document.querySelectorAll("#presets button").forEach(b => {
    if (!PRESETS[b.dataset.p]) { b.remove(); return; }
    b.title = b.dataset.p === "real" ? "Vista según la calibración" : "Encuadre editorial";
    b.classList.toggle("is-on", b.dataset.p === presetActivo);
    b.addEventListener("click", () => irA(b.dataset.p));
  });
})();
const ENCUADRE = ENCUADRE_();
const MARCO_LENTE = { lado: 24, arriba: 28, abajo: 60 };
function dibujarLente(t) {
  const cv = $("#lente"), dpr = window.devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
  // TV y Cenital se encuadran solos (cancha entera sobre los controles); Cámara y Arco conservan su plano.
  const vista = hacerVista(camara(), w, h, presetActivo === "transmision" || presetActivo === "cenital" ? MARCO_LENTE : null);
  dibujarCancha(ctx, vista);
  const visibles = M.ids.map(pid => [pid, muestra(pid, t)]).filter(([, s]) => s)
    .sort((a, b) => camaraEn(vista.b, [b[1][1], b[1][2], 0])[2] - camaraEn(vista.b, [a[1][1], a[1][2], 0])[2]);
  dibujarEstelas(ctx, vista, t, visibles.map(([pid]) => pid));
  const rotulos = visibles.map(([pid, s]) => dibujarJugador(ctx, vista, pid, s)).filter(Boolean);
  const pelota = muestra(PELOTA, t);
  if (pelota) dibujarPelota(ctx, vista, pelota);
  // Se muestran los IDs del jugador seleccionado y los cercanos.
  const yo = rotulos.find(q => q.yo);
  dibujarRotulos(ctx, yo ? rotulos.filter(q => q.yo || Math.hypot(q.mx - yo.mx, q.my - yo.my) < RADIO_ROTULO) : rotulos);
}
const RADIO_ROTULO = 9;
function eventoCerca(t) {
  let mejor = null;
  for (const ev of M.E) {
    if (ev.t > t) break;
    if (t - ev.t <= VENTANA_S && (!mejor || ev.t > mejor.t)) mejor = ev;
  }
  return mejor;
}
let ultimoEv = null;

/* ================= Línea de tiempo + momentum ================= */
const FILTROS = [["todas", "Todas", () => true], ["goal", "Goles", e => e.type === "goal"], ["shot", "Remates", e => e.type === "shot"],
  ["save", "Atajadas", e => e.type === "save"], ["interception", "Recuperos", e => e.type === "interception"], ["pass", "Pases", e => e.type === "pass"]];
let filtroTL = "todas", tlEscala = null;
function armarFiltrosTL() {
  $("#tl-f").innerHTML = FILTROS.map(([k, n, f]) => { const c = M.E.filter(f).length; return c || k === "todas" ? `<button class="chip ${k === filtroTL ? "is-on" : ""}" data-k="${k}">${n} <b>${c}</b></button>` : ""; }).join("");
  $("#tl-f").querySelectorAll("button").forEach(b => b.onclick = () => { filtroTL = b.dataset.k; armarFiltrosTL(); dibujarTimeline(); });
}
function dibujarTimeline() {
  const svg = $("#tl-svg"), w = svg.clientWidth; if (!w) return;
  const H = Math.max(80, svg.clientHeight || 150), PADL = w < 500 ? 68 : 104, PADR = 12, AX = Math.round((H - 18) / 2), k = (AX - 4) / 64, dur = M.dur || 900;
  const x = t => PADL + (t / dur) * (w - PADL - PADR);
  tlEscala = x;
  const f = (FILTROS.find(q => q[0] === filtroTL) || FILTROS[0])[2];
  // momentum: A arriba, B abajo
  const mom = M.momentum, step = 60;
  let pa = `M${x(0)} ${AX}`, pb = `M${x(0)} ${AX}`;
  mom.forEach((m, i) => { const cx = x(i * step + step / 2); pa += ` L${cx.toFixed(1)} ${(AX - Math.max(0, m.v) * 44 * k).toFixed(1)}`; pb += ` L${cx.toFixed(1)} ${(AX - Math.min(0, m.v) * 44 * k).toFixed(1)}`; });
  pa += ` L${x(dur)} ${AX} Z`; pb += ` L${x(dur)} ${AX} Z`;
  let s = `<defs><linearGradient id="ga" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F2F2F2" stop-opacity=".22"/><stop offset="1" stop-color="#F2F2F2" stop-opacity="0"/></linearGradient>
    <linearGradient id="gb" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#8A93A6" stop-opacity=".28"/><stop offset="1" stop-color="#8A93A6" stop-opacity="0"/></linearGradient></defs>
    <path d="${pa}" fill="url(#ga)"/><path d="${pb}" fill="url(#gb)"/>
    <line x1="${x(0)}" x2="${x(dur)}" y1="${AX}" y2="${AX}" stroke="rgba(255,255,255,.18)"/>`;
  const desde = Math.min(inicioVideo, dur), fin = Math.max(0, Math.min(finVideo(), dur));
  const sinVideo = (a, b) => `<rect x="${x(a)}" y="${AX - 64 * k}" width="${x(b) - x(a)}" height="${128 * k}" fill="rgba(6,7,10,.55)"/>
    <text x="${(x(a) + x(b)) / 2}" y="${H - 2}" fill="#6E7480" font-size="13" text-anchor="middle" font-family="system-ui">sin video</text>`;
  if (desde > 0) s += sinVideo(0, desde);
  if (fin < dur) s += sinVideo(Math.max(desde, fin), dur);
  for (let m = 0; m <= dur / 60; m += 5) s += `<text x="${x(m * 60)}" y="${H - 2}" fill="#6E7480" font-size="13" text-anchor="${m ? "middle" : "start"}" font-family="system-ui">${m}'</text>`;
  // carriles: cada equipo con su nombre y su color, sobre el eje
  s += `<circle cx="6" cy="${AX - 15}" r="4" fill="#F2F2F2"/><text x="16" y="${AX - 10}" fill="#F4F5F7" font-size="13" font-weight="500" font-family="system-ui">${esc(corto(TA))}</text>
        <circle cx="6" cy="${AX + 17}" r="4" fill="#8A93A6"/><text x="16" y="${AX + 22}" fill="#A6ACB7" font-size="13" font-weight="500" font-family="system-ui">${esc(corto(TB))}</text>`;
  // eventos: los goles se dibujan al final, arriba de todo
  const orden = M.E.slice().sort((a, b) => (a.type === "goal") - (b.type === "goal"));
  // goles muy juntos del mismo lado: solo se rotula el último, para que los marcadores no se encimen
  const sinRotulo = new Set();
  M.teams.forEach(tm => { const gs = M.goals.filter(g => g.team === tm); gs.forEach((g, j) => { if (gs[j + 1] && x(gs[j + 1].t) - x(g.t) < 32) sinRotulo.add(g); }); });
  let marcadores = ""; // los rótulos de marcador van al final, encima de toda línea; ninguna línea llega a su fila
  for (const e of orden) {
    const up = e.team === TA ? -1 : 1, X = x(e.t).toFixed(1), yo = e.player === YO && !e.own_goal, dim = f(e) ? "" : " dim";
    const col = yo ? "#FF3D9A" : (e.team === TA ? "#F2F2F2" : "#8A93A6");
    let g = "";
    if (e.type === "goal") {
      const Y = AX + up * 46 * k, lab = e.parcial && !sinRotulo.has(e) ? (e.parcial[TA] || 0) + "–" + (e.parcial[TB] || 0) : "";
      g = `<line x1="${X}" x2="${X}" y1="${AX}" y2="${Y}" stroke="${col}" stroke-width="1.5"/><circle cx="${X}" cy="${Y}" r="6" fill="${col}" style="filter:drop-shadow(0 0 6px ${col})"/>
`;
      if (lab) { const ty = Y + up * 12 + (up > 0 ? 4 : 0), an = lab.length * 7 + 8;
        marcadores += `<g class="tl-marcador${dim}" pointer-events="none"><rect x="${(X - an / 2).toFixed(1)}" y="${ty - 11}" width="${an}" height="15" rx="4" fill="none"/><text x="${X}" y="${ty}" fill="#F4F5F7" font-size="11.5" font-weight="500" text-anchor="middle" font-family="system-ui">${lab}</text></g>`; }
    } else if (e.type === "shot") g = `<circle cx="${X}" cy="${AX + up * 28 * k}" r="5" fill="none" stroke="${col}" stroke-width="1.5"/>`;
    else if (e.type === "save") g = `<rect x="${X - 4}" y="${AX + up * 28 * k - 4}" width="8" height="8" transform="rotate(45 ${X} ${AX + up * 28 * k})" fill="none" stroke="${col}" stroke-width="1.4"/>`;
    else if (e.type === "interception") g = `<circle cx="${X}" cy="${AX + up * 17 * k}" r="2.6" fill="${col}"/>`;
    else g = `<line x1="${X}" x2="${X}" y1="${AX + up * 4}" y2="${AX + up * 10}" stroke="${col}" stroke-opacity="${e.success === false ? .35 : .75}" stroke-width="1.2"/>`;
    s += `<g class="ev${dim}${conVideo(e.t) ? "" : " fuera"}" data-i="${e.i}"><rect class="hit" x="${X - 5}" y="${up < 0 ? AX - 62 * k : AX}" width="10" height="${62 * k}" fill="transparent"/>${g}</g>`;
  }
  // el cabezal vive entre las dos filas de rótulos de marcador: nunca cruza un "2–0"
  const phA = AX - 46 * k - 2, phB = AX + 46 * k + 2;
  s += `<g id="tl-ph"><line x1="0" x2="0" y1="${phA}" y2="${phB}" stroke="#F4F5F7" stroke-width="1.5"/><circle cx="0" cy="${phA}" r="3" fill="#F4F5F7"/></g>` + marcadores;
  svg.setAttribute("viewBox", `0 0 ${w} ${H}`); svg.innerHTML = s;
  const porI = {}; M.E.forEach(e => porI[e.i] = e);
  svg.querySelectorAll(".ev").forEach(g => {
    const e = porI[g.dataset.i];
    g.addEventListener("click", ev => { ev.stopPropagation(); if (conVideo(e.t)) verJugada(e); });
  });
  // Hover: sobre una marca, qué fue; sobre la sombra, quién dominó ese minuto. Todo en el tooltip global.
  svg.onmousemove = ev => {
    const g = ev.target.closest && ev.target.closest(".ev");
    if (g && porI[g.dataset.i]) { T.tooltip.mostrarEn(g.getBoundingClientRect(), tipMarca(porI[g.dataset.i])); return; }
    const r = svg.getBoundingClientRect(), t = (ev.clientX - r.left - PADL) / (w - PADL - PADR) * dur;
    if (t < 0 || t > dur) { T.tooltip.esconder(); return; }
    T.tooltip.mostrarEn({ left: ev.clientX - 2, right: ev.clientX + 2, top: ev.clientY - 2, bottom: ev.clientY + 2, width: 4, height: 4 }, tipMinuto(t));
  };
  svg.onmouseleave = () => T.tooltip.esconder();
  svg.onclick = ev => { const r = svg.getBoundingClientRect(), px = ev.clientX - r.left; const t = (px - PADL) / (w - PADL - PADR) * dur; if (t >= 0 && t <= dur && conVideo(t)) { irAT(t); } };
}

const TIPO_TL = { goal: "Gol", shot: "Remate", save: "Atajada", interception: "Recupero", pass: "Pase" };
function tipMarca(e) {
  const tipo = e.type === "goal" && e.own_goal ? "Gol en contra"
    : e.type === "pass" && e.success === false ? "Pase que no llegó" : (TIPO_TL[e.type] || VERBOS[e.type] || e.type);
  const p = [tipo, mmss(e.t)];
  if (e.player) p.push(e.player);
  p.push(corto(e.team));
  if (e.type === "goal" && e.parcial) p.push((e.parcial[TA] || 0) + "–" + (e.parcial[TB] || 0));
  if (!conVideo(e.t)) p.push("sin video");
  return p.join(" · ");
}
function tipMinuto(t) {
  const i = Math.min(M.momentum.length - 1, Math.floor(t / 60)), m = M.momentum[i];
  if (!m) return "Minuto " + (i + 1);
  return "Minuto " + (i + 1) + " · " + (Math.abs(m.v) < .12 ? "parejo" : "dominó " + corto(m.v > 0 ? "A" : "B"));
}
function armarRefTimeline() {
  const el = $("#tl-ref"); if (!el) return;
  el.innerHTML = `<div class="tip-panel"><b class="tip-panel__tit">Cómo leer el partido</b>
    <span>Fila de arriba: ${esc(corto(TA))}. Fila de abajo: ${esc(corto(TB))}.</span>
    <span>La sombra gris marca quién dominó cada minuto: cuanto más alta, más presión de ese equipo.</span>
    <span><span class="ref ref--gol"></span>gol, con el marcador <span class="ref ref--remate"></span>remate <span class="ref ref--atajada"></span>atajada</span>
    <span><span class="ref ref--recupero"></span>recupero <span class="ref ref--pase"></span>pase</span>
    <span><span class="ref ref--yo"></span>en rosa, tus jugadas</span>
    <span>La línea vertical es el momento que estás viendo.</span></div>`;
}

/* ================= Cancha cenital (mapa de calor y remates) =================
   x a lo largo (0 → L, izquierda → derecha) e y a lo ancho (0 → W, arriba → abajo). Las referencias van en el
   dibujo: a qué arco ataca cada equipo, y "gol" / "remate" en la propia marca. */
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
function lienzo(cv) {
  const dpr = window.devicePixelRatio || 1, caja = cv.parentElement;
  // En las tarjetas compactas manda el alto disponible (cancha en su proporción); si no, el ancho.
  // P: margen interno para que líneas, arcos y marcas nunca queden cortados contra el borde del canvas.
  const porAlto = caja && caja.classList.contains("mini__graf"), P = porAlto ? 6 : 2;
  let w, h;
  if (porAlto) {
    // la cancha entra entera en su caja, en su proporción: manda el alto o el ancho, el que se acabe primero
    h = caja.clientHeight; const cw = caja.clientWidth; if (!h || !cw) return null;
    w = Math.round((h - 2 * P) * L / Wc + 2 * P);
    if (w > cw) { w = cw; h = Math.round((w - 2 * P) * Wc / L + 2 * P); }
    cv.style.width = w + "px";
  }
  else { w = cv.clientWidth; if (!w) return null; h = Math.round((w - 2 * P) * Wc / L + 2 * P); }
  cv.style.height = h + "px"; cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
  const ctx = cv.getContext("2d"); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const iw = w - 2 * P, ih = h - 2 * P;
  return { ctx, w, h, P, iw, ih, X: x => P + x / L * iw, Y: y => P + y / Wc * ih };
}
function lineasCancha(g, alfa = .28) {
  const { ctx, P, iw, ih, X, Y } = g, cx = P + iw / 2, cy = P + ih / 2;
  ctx.save(); ctx.strokeStyle = `rgba(200,210,235,${alfa})`; ctx.lineWidth = 1;
  ctx.strokeRect(P + .5, P + .5, iw - 1, ih - 1);
  ctx.beginPath(); ctx.moveTo(cx, P); ctx.lineTo(cx, P + ih); ctx.stroke();
  ctx.beginPath(); ctx.arc(cx, cy, iw * 3 / L, 0, 2 * Math.PI); ctx.stroke();
  ctx.beginPath(); ctx.arc(P, cy, iw * 6 / L, -Math.PI / 2, Math.PI / 2); ctx.stroke();
  ctx.beginPath(); ctx.arc(P + iw, cy, iw * 6 / L, Math.PI / 2, 3 * Math.PI / 2); ctx.stroke();
  ctx.strokeStyle = "rgba(244,245,247,.85)"; ctx.lineWidth = 2;
  const g0 = Y(Wc / 2 - GW / 2), g1 = Y(Wc / 2 + GW / 2);
  ctx.beginPath(); ctx.moveTo(P, g0); ctx.lineTo(P, g1); ctx.moveTo(P + iw, g0); ctx.lineTo(P + iw, g1); ctx.stroke();
  ctx.restore();
}
// A qué arco ataca cada equipo: el lado donde terminan sus remates y goles (x = 0 o x = L).
const ARCO_ATACA = (() => {
  const r = {};
  M.teams.forEach(t => {
    const xs = M.E.filter(e => e.team === t && (e.type === "goal" || e.type === "shot") && e.x_m != null).map(e => e.x_m);
    r[t] = xs.length ? (xs.reduce((a, b) => a + b, 0) / xs.length < L / 2 ? 0 : L) : null;
  });
  if (r[TA] != null && r[TB] == null) r[TB] = r[TA] ? 0 : L;
  if (r[TB] != null && r[TA] == null) r[TA] = r[TB] ? 0 : L;
  return r;
})();
// Sentido de ataque, como texto para la línea de referencias de la tarjeta (nunca dentro del dibujo).
const flechaAtaque = t => ARCO_ATACA[t] == null ? "" : ARCO_ATACA[t] === 0 ? "←" : "→";
const lineaAtaque = t => ARCO_ATACA[t] == null ? "" : `<span class="ref-linea">${t === MI_EQ ? "Tu equipo" : esc(corto(t))} ataca ${flechaAtaque(t)}</span>`;
let mapaHits = [];
// Mapa de remates mini: sin texto adentro. Lo tuyo en rosa, tu equipo en blanco, el rival en gris.
// Gol = punto lleno (r 4), remate = círculo hueco (r 3). El detalle va en el tooltip al pasar el mouse.
function dibujarMapa() {
  const g = lienzo($("#mapa")); if (!g) return;
  const { ctx, X, Y } = g;
  lineasCancha(g);
  const evs = M.E.filter(e => (e.type === "shot" || e.type === "goal") && e.x_m != null && e.y_m != null);
  const colorDe = ev => ev.player === YO && !ev.own_goal ? COL_YO : ev.team === MI_EQ ? "#F2F2F2" : "#8A93A6";
  mapaHits = [];
  // orden: rival, equipo, yo; y remates antes que goles (lo importante queda arriba)
  const peso = ev => (ev.player === YO && !ev.own_goal ? 4 : ev.team === MI_EQ ? 2 : 0) + (ev.type === "goal" ? 1 : 0);
  for (const ev of evs.slice().sort((a, b) => peso(a) - peso(b))) {
    // una marca que el motor ubicó fuera de la cancha se dibuja en el borde, nunca cortada por el canvas
    const col = colorDe(ev), x = X(Math.max(0, Math.min(L, ev.x_m))), y = Y(Math.max(0, Math.min(Wc, ev.y_m)));
    ctx.beginPath(); ctx.arc(x, y, ev.type === "goal" ? 4 : 3, 0, 2 * Math.PI);
    if (ev.type === "goal") { ctx.fillStyle = col; ctx.fill(); }
    else { ctx.fillStyle = "#0b0d16"; ctx.fill(); ctx.strokeStyle = col; ctx.lineWidth = 1.4; ctx.stroke(); }
    mapaHits.push([x, y, ev]);
  }
  const rem = evs.filter(e => e.type === "shot").length, gl = evs.filter(e => e.type === "goal").length;
  $("#m-pie").innerHTML = `<div class="tip-panel"><b class="tip-panel__tit">Remates y goles · ${gl + rem}</b>
    <span><span class="ref ref--gol"></span>gol <span class="ref ref--remate"></span>remate</span>
    <span><span class="ref ref--yo"></span>vos <span class="ref ref--eq"></span>tu equipo <span class="ref ref--rival"></span>rival</span>
    ${lineaAtaque(MI_EQ)}<span class="tip-panel__pista">Pasá sobre una marca para ver la jugada</span></div>`;
}
function hitMapa(ev) {
  const r = $("#mapa").getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
  let best = null, bd = 9; mapaHits.forEach(([hx, hy, e]) => { const d = Math.hypot(hx - x, hy - y); if (d < bd) { bd = d; best = e; } });
  return best;
}
// Sobre una marca: el detalle de esa jugada. Fuera de las marcas (en la tarjeta): el panel de referencias.
let enMarca = false;
$("#mapa").addEventListener("mousemove", ev => {
  const e = hitMapa(ev), cv = $("#mapa");
  cv.style.cursor = e && conVideo(e.t) ? "pointer" : "default";
  if (!e) { if (enMarca) { enMarca = false; T.tooltip.mostrar($("#mapa-card")); } return; }
  enMarca = true;
  T.tooltip.mostrarEn({ left: ev.clientX - 4, right: ev.clientX + 4, top: ev.clientY - 4, bottom: ev.clientY + 4, width: 8, height: 8 },
    `${mmss(e.t)} · ${describir(e)}${conVideo(e.t) ? " · tocá para verlo" : " · sin video"}`);
});
$("#mapa").addEventListener("mouseleave", ev => {
  if (!enMarca) return; enMarca = false;
  if ($("#mapa-card").contains(ev.relatedTarget)) T.tooltip.mostrar($("#mapa-card")); else T.tooltip.esconder();
});
$("#mapa").addEventListener("click", ev => { const e = hitMapa(ev); if (e && conVideo(e.t)) verJugada(e); });
// Mapa de calor real (match.json: share por celda de 1 m), suavizado, en la escala de energía (intensidad, no equipo).
function dibujarCalor() {
  const g = lienzo($("#calor")); if (!g) return;
  const { ctx, w, h } = g, hm = (((R.oficial || {}).jugadores || {})[YO] || {}).heatmap;
  if (!hm || !hm.length) { lineasCancha(g); $("#calor-txt").innerHTML = '<div class="tip-panel">Sin mapa de calor para este partido.</div>'; return; }
  const ny = hm.length, nx = hm[0].length, max = Math.max(...hm.flat()) || 1;
  const hex = n => { const v = css(n).replace("#", ""); return [0, 2, 4].map(i => parseInt(v.slice(i, i + 2), 16)); };
  const paradas = ["--e1", "--e2", "--e3", "--e4"].map(hex);
  const color = k => { const p = Math.min(2.999, k * 3), i = Math.floor(p), f = p - i, a = paradas[i], b = paradas[i + 1]; return a.map((c, j) => Math.round(c + (b[j] - c) * f)); };
  const off = document.createElement("canvas"); off.width = nx; off.height = ny;
  const o = off.getContext("2d"), img = o.createImageData(nx, ny);
  for (let y = 0; y < ny; y++) for (let x = 0; x < nx; x++) {
    const k = Math.sqrt(hm[y][x] / max), c = color(k), i = (y * nx + x) * 4;
    img.data.set([c[0], c[1], c[2], Math.round(Math.min(1, k * 1.25) * 235)], i);
  }
  o.putImageData(img, 0, 0);
  ctx.save(); ctx.beginPath(); ctx.rect(g.P, g.P, g.iw, g.ih); ctx.clip();
  ctx.imageSmoothingEnabled = true; ctx.filter = `blur(${Math.max(2, g.iw / nx * .9)}px)`;
  ctx.drawImage(off, g.P, g.P, g.X(nx) - g.P, g.Y(ny) - g.P);   // celdas de 1 m
  ctx.restore();
  lineasCancha(g, .22);
  // en qué mitad pasaste más tiempo (según el arco que ataca tu equipo)
  const ataca = ARCO_ATACA[MI_EQ];
  if (ataca != null) {
    let rival = 0, tot = 0;
    for (let y = 0; y < ny; y++) for (let x = 0; x < nx; x++) { const v = hm[y][x]; tot += v; if ((x + .5 < L / 2) === (ataca === 0)) rival += v; }
    const pct = tot ? Math.round(rival / tot * 100) : 0;
    $("#calor-txt").innerHTML = `<div class="tip-panel"><b class="tip-panel__tit">Tu mapa de calor</b>
      <span><b class="tab">${pct} %</b> de tu tiempo en campo rival</span>${lineaAtaque(MI_EQ)}
      <span class="ref-escala"><i></i>poco → mucho tiempo</span></div>`;
  }
}

/* ================= Registro de vistas =================
   Cada vista se registra como VISTA[nombre] = { armar(), entrar(query), salir(), topbar() → {ctx, end} }.
   Todas son opcionales. armar() corre una vez al arrancar, entrar() en cada visita. */
const VISTA = {};

function met(pid) {
  const o = R.oficial?.jugadores[pid], p = M.players[pid] || {};
  if (o) return { dist: o.distance_m, vmax: o.top_speed_kmh, sprints: o.sprints, alta: o.high_intensity_distance_m, pases: o.passes,
    pases_ok: o.passes_completed, pct: o.passes ? Math.round(o.passes_completed / o.passes * 100) : null, rec: o.interceptions,
    remates: o.shots, goles: p.goals, asist: o.assists, toques: o.touches, posesion: o.possession_s };
  const mios = M.E.filter(e => e.player === pid), pases = mios.filter(e => e.type === "pass").length;
  return { dist: p.distance_m, vmax: p.top_kmh, sprints: null, alta: null, pases, pases_ok: p.passes_ok,
    pct: pases ? Math.round(p.passes_ok / pases * 100) : null, rec: p.recoveries, remates: p.shots, goles: p.goals, toques: mios.length };
}
const MET = {}; M.ids.forEach(id => MET[id] = met(id));
const DE_MI_EQ = M.ids.filter(i => (D.jugadores[i] || {}).equipo === MI_EQ);
const corto = t => t;
const offset = Number.isFinite(D.camara?.offset_s) ? D.camara.offset_s : 0;
const relojPartido = tVideo => tVideo + offset;
const relojVideo = tPartido => tPartido - offset;
const inicioVideo = Math.max(0, offset);
const finVideo = () => {
  const pip = $("#pip");
  const dur = Number.isFinite(pip.duration) ? pip.duration : Infinity;
  return relojPartido(pip.error ? 0 : dur);
};
const conVideo = t => t >= inicioVideo && t < finVideo();

/* ================= Utilidades de interfaz ================= */
function toast(txt) {
  const t = $("#toast"); t.textContent = txt; t.classList.add("is-on");
  clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove("is-on"), 2400);
}
function bajar(nombre, tipo, txt) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([txt], { type: tipo })); a.download = nombre;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}
const aCSV = filas => filas.map(f => f.map(v => { v = v == null ? "" : String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }).join(",")).join("\n") + "\n";
function enlaceReporte(a, generar) {
  a.href = "#"; a.removeAttribute("download");
  a.onclick = e => { e.preventDefault(); const [n, t, txt] = generar(); bajar(n, t, txt); };
}
const ICONO_PLAY = '<svg viewBox="0 0 16 16"><path d="M3 1.5v13l11-6.5z"/></svg>';
const ICONO_PAUSA = '<svg viewBox="0 0 16 16"><path d="M3 1.5h3.5v13H3zM9.5 1.5H13v13H9.5z"/></svg>';
/* ---------- API compartida para todas las vistas: window.T ----------
   T.toast(msg)                                  → muestra un aviso abajo, 2,4 s.
   T.delta(valor, {unidad, tip, inverso, decimales, chico, fin, abajo}) → HTML de un .delta (▲/▼ + valor, con tooltip si hay tip).
     valor: diferencia contra la referencia (número). null/undefined/NaN → "" (sin comparación no hay delta).
     inverso: true si menos es mejor (p. ej. goles recibidos): baja en verde, sube en rojo.
     tip: texto del tooltip, siempre diciendo contra qué se compara ("vs. el promedio de tu equipo hoy").
     fin: tooltip alineado a la derecha; abajo: abre hacia abajo (en el header, para no quedar bajo la topbar).
   T.carrusel(el, {prev, next, pag}) → ver "Carrusel". */
function delta(valor, op = {}) {
  if (valor == null || Number.isNaN(Number(valor))) return "";
  const v = Number(valor), dec = op.decimales || 0, abs = nf(Math.abs(v), dec), cero = Number(abs.replace(/\./g, "").replace(",", ".")) === 0;
  const bueno = op.inverso ? v < 0 : v > 0, cls = cero ? "delta--igual" : bueno ? "delta--ok" : "delta--bad";
  const flecha = cero ? "=" : v > 0 ? "▲" : "▼";
  const txt = `${flecha} ${cero ? "" : abs}${!cero && op.unidad ? " " + op.unidad : ""}`.trim();
  const tip = op.tip ? ` tooltip${op.fin ? " tooltip--fin" : ""}${op.abajo ? " tooltip--abajo" : ""}" tabindex="0" data-tip="${esc(op.tip)}` : "";
  return `<span class="delta ${cls}${op.chico ? " delta--s" : ""}${op.inverso ? " delta--inverso" : ""}${tip}">${txt}</span>`;
}
window.T = { toast: msg => toast(msg), delta };

/* ---------- Tooltip global (portal) ----------
   Un solo nodo en body, position: fixed. Lee data-tip o el HTML del hijo .tooltip__box del disparador.
   Prefiere arriba (o abajo con .tooltip--abajo); si no entra, se da vuelta; a los costados se corre hasta entrar. */
const tipPortal = (() => {
  const box = document.createElement("div");
  box.className = "tooltip-portal"; box.id = "tooltip"; box.setAttribute("role", "tooltip");
  let actual = null;
  const MARGEN = 8;
  function mostrar(el) {
    const hijo = el.querySelector(":scope > .tooltip__box");
    if (!el.dataset.tip && !hijo) return;
    actual = el;
    if (hijo) box.innerHTML = hijo.innerHTML; else box.textContent = el.dataset.tip;
    ubicar(el.getBoundingClientRect(), el.classList.contains("tooltip--abajo"));
    el.setAttribute("aria-describedby", "tooltip");
  }
  // Para gráficos: un rectángulo (p. ej. el punto bajo el mouse) y un texto.
  function mostrarEn(r, txt) { actual = null; box.textContent = txt; ubicar(r, false); }
  function ubicar(r, prefiereAbajo) {
    if (!box.isConnected) document.body.appendChild(box);
    box.style.transform = "translate(-9999px, 0)"; box.classList.add("is-on");
    const b = box.getBoundingClientRect();
    const sep = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--tip-sep")) || 8;
    const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
    const arriba = r.top - sep - b.height, abajo = r.bottom + sep;
    const cabeArriba = arriba >= MARGEN, cabeAbajo = abajo + b.height <= vh - MARGEN;
    let y = prefiereAbajo ? (cabeAbajo || !cabeArriba ? abajo : arriba) : (cabeArriba || !cabeAbajo ? arriba : abajo);
    y = Math.max(MARGEN, Math.min(vh - MARGEN - b.height, y));
    const x = Math.max(MARGEN, Math.min(vw - MARGEN - b.width, r.left + r.width / 2 - b.width / 2));
    box.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
  }
  function esconder() { box.classList.remove("is-on"); if (actual) actual.removeAttribute("aria-describedby"); actual = null; }
  document.addEventListener("mouseover", e => { const el = e.target.closest && e.target.closest(".tooltip"); if (el && el !== actual) mostrar(el); });
  document.addEventListener("mouseout", e => { if (actual && !(e.relatedTarget && actual.contains(e.relatedTarget))) esconder(); });
  document.addEventListener("focusin", e => { const el = e.target.closest && e.target.closest(".tooltip"); if (el) mostrar(el); });
  document.addEventListener("focusout", esconder);
  document.addEventListener("keydown", e => { if (e.key === "Escape") esconder(); });
  window.addEventListener("scroll", esconder, true);
  window.addEventListener("resize", esconder);
  window.addEventListener("hashchange", esconder);
  return { mostrar, mostrarEn, esconder };
})();
window.T.tooltip = tipPortal;
const ctxPartido = () => D.titulo;

/* ================= Carrusel (compartido: T.carrusel) =================
   Scroll horizontal nativo (trackpad) + rueda vertical traducida a horizontal, de a una tarjeta, con scroll-snap.
   Flechas y "1 de N" sincronizados con el scroll. Devuelve { actualizar(), mostrar(nodo) }. */
function carrusel(el, op = {}) {
  const tarjeta = () => { const a = el.children[0], b = el.children[1]; return a ? (b ? b.offsetLeft - a.offsetLeft : a.offsetWidth) : el.clientWidth; };
  const actualizar = () => {
    const max = el.scrollWidth - el.clientWidth, fin = el.scrollLeft >= max - 2;
    const tot = Math.max(1, Math.ceil((el.scrollWidth - 2) / Math.max(1, el.clientWidth)));
    const act = fin ? tot : Math.min(tot, Math.floor(el.scrollLeft / Math.max(1, el.clientWidth) + 0.02) + 1);
    if (op.pag) op.pag.textContent = tot > 1 ? act + " de " + tot : "";
    if (op.prev) op.prev.disabled = el.scrollLeft <= 1;
    if (op.next) op.next.disabled = fin;
  };
  let acum = 0, quieto = null;
  el.addEventListener("scroll", () => requestAnimationFrame(actualizar), { passive: true });
  el.addEventListener("wheel", e => {
    if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;           // gesto horizontal: lo resuelve el scroll nativo
    if (el.scrollWidth <= el.clientWidth + 1) return;
    e.preventDefault();
    acum += e.deltaY; clearTimeout(quieto); quieto = setTimeout(() => acum = 0, 160);
    if (Math.abs(acum) >= 40) { el.scrollBy({ left: Math.sign(acum) * tarjeta(), behavior: "smooth" }); acum = 0; }
  }, { passive: false });
  if (op.prev) op.prev.onclick = () => el.scrollBy({ left: -el.clientWidth, behavior: "smooth" });
  if (op.next) op.next.onclick = () => el.scrollBy({ left: el.clientWidth, behavior: "smooth" });
  return {
    actualizar,
    mostrar(nodo) {
      if (!nodo) return;
      const izq = nodo.offsetLeft, der = izq + nodo.offsetWidth;
      if (izq < el.scrollLeft || der > el.scrollLeft + el.clientWidth) el.scrollTo({ left: izq, behavior: "auto" });
      actualizar();
    },
  };
}
window.T.carrusel = carrusel;

/* ================= Clips ================= */
const CAT = { gol: "Gol", asistencia: "Asistencia", atajada: "Atajada", remate: "Remate", recuperacion: "Recuperación", jugada: "Jugada", otra: "Otra" };
const parcialEn = t => { const g = M.goals.find(g => Math.abs(g.t - t) < 0.6); return g && g.parcial ? (g.parcial[TA] || 0) + "–" + (g.parcial[TB] || 0) : ""; };
const quienClip = c => c.jugador ? "de " + c.jugador : "del " + equipo(c.equipo);
function tituloClip(c) {
  if (c.recorte) return c.titulo || "Tu destacado";
  const p = c.categoria === "gol" ? parcialEn(c.t) : "";
  return (CAT[c.categoria] || c.categoria) + " " + quienClip(c) + (p ? ", el " + p : "");
}
const tituloCorto = c => { if (c.recorte) return c.titulo || "Tu destacado"; const p = c.categoria === "gol" ? parcialEn(c.t) : ""; return (CAT[c.categoria] || c.categoria) + (p ? " · " + p : ""); };
const metaClip = c => (c.recorte ? "Tu recorte" : c.jugador || equipo(c.equipo)) + " · " + mmss(c.t);
const durClip = c => Math.round(c.fin - c.inicio) + " s";

const CLAVE_RECORTES = `tracer.recortes.${D.id}.${YO}`;
const leerRecortes = () => { try { return JSON.parse(localStorage.getItem(CLAVE_RECORTES) || "[]"); } catch { return []; } };
const guardarRecortes = l => { try { localStorage.setItem(CLAVE_RECORTES, JSON.stringify(l)); } catch {} };
function clipDeRecorte(r) {
  return Object.assign({ jugador: YO, equipo: MI_EQ, tipo: "recorte", categoria: "jugada" }, r, {
    recorte: true, t: r.inicio,
    archivo: VIDEO + "#t=" + relojVideo(r.inicio).toFixed(3) + "," + relojVideo(r.fin).toFixed(3) });
}
let RECORTES = leerRecortes().map(clipDeRecorte);
const DEL_EQ = CLIPS.filter(c => c.equipo === MI_EQ);
const misClips = () => RECORTES.concat(CLIPS.filter(c => c.jugador === YO));
let galFiltro = misClips().length >= 6 || !DEL_EQ.length ? "mias" : "equipo", clipSel = null, carruselGal = null;
const listaGal = () => galFiltro === "mias" ? misClips() : DEL_EQ;
const idClip = c => c.id || c.archivo;

function tarjetaClip(c) {
  return `<button class="clip-card${c === clipSel ? " is-on" : ""}${c.jugador === YO ? " is-yo" : ""}" data-id="${esc(idClip(c))}">
    <span class="clip-card__thumb" style="background-image:url('${esc(c.miniatura || c.poster || "")}')">${c.recorte ? '<span class="badge badge--real recorte-badge">Tu recorte</span>' : ""}<span class="clip-card__dur">${durClip(c)}</span></span>
    <span class="clip-card__title">${esc(tituloCorto(c))}</span><span class="clip-card__meta">${esc(metaClip(c))}</span></button>`;
}
function armarGaleria() {
  const mias = misClips();
  $("#gal-f").innerHTML = [["mias", "Mis jugadas", mias.length], ["equipo", "Del equipo", DEL_EQ.length]]
    .map(([k, n, c]) => `<button class="chip ${k === galFiltro ? "is-on" : ""}" data-k="${k}">${n} <b>${c}</b></button>`).join("");
  $$("#gal-f button").forEach(b => b.onclick = () => { galFiltro = b.dataset.k; armarGaleria(); $("#gal").scrollTo({ left: 0 }); });
  const lista = listaGal();
  $("#gal").innerHTML = lista.length ? lista.map(tarjetaClip).join("") : `<span class="t-label galeria__vacia">Todavía no hay jugadas cortadas de este partido.</span>`;
  $$("#gal .clip-card").forEach(b => b.onclick = () => elegirClip(lista.find(c => idClip(c) === b.dataset.id), true));
  if (!carruselGal) carruselGal = carrusel($("#gal"), { prev: $("#gal-prev"), next: $("#gal-next"), pag: $("#gal-pag") });
  carruselGal.mostrar($("#gal .clip-card.is-on"));
  carruselGal.actualizar();
}

function elegirClip(c, reproducir) {
  if (!c) return;
  clipSel = c;
  const v = $("#vid");
  v.src = c.archivo; v.poster = c.miniatura || c.poster || "";
  $("#vid-tit").textContent = tituloClip(c);
  $("#vid-sub").textContent = (c.recorte ? "Tu recorte · " : "") + mmss(c.t) + " del partido · " + durClip(c);
  $("#vid-badge").innerHTML = c.recorte ? '<span class="badge badge--real">Tu recorte</span>'
    : c.categoria === "asistencia" ? `<span class="badge">${c.autoria === "motor" ? "Asistencia registrada" : "Asistencia inferida"}</span>`
    : c.revisada ? '<span class="badge badge--real">Jugada revisada</span>' : '<span class="badge">Sin verificar</span>';
  const a = $("#descargar");
  if (c.recorte) { a.href = "#"; a.removeAttribute("download"); a.onclick = e => { e.preventDefault(); grabarRecorte(c); }; }
  else { a.onclick = null; a.href = c.archivo; a.download = c.archivo.split("/").pop(); }
  if (galFiltro === "mias" && !misClips().includes(c) && DEL_EQ.includes(c)) galFiltro = "equipo";
  if (galFiltro === "equipo" && !DEL_EQ.includes(c) && misClips().includes(c)) galFiltro = "mias";
  armarGaleria();
  if (reproducir) v.play().catch(() => {});
}

/* ---------- Player: ratio real del video y ajuste al fold ---------- */
let ratioVid = 16 / 9;
function ajustarPlayer() {
  const top = $(".dest__top"), pl = $("#player");
  if (!top || !top.clientHeight || pl.hidden) return;
  pl.style.setProperty("--ratio", String(ratioVid));
  if (vistaAngosta.matches) { pl.style.removeProperty("width"); pl.style.removeProperty("height"); return; }
  const ladoMin = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--lado-min")) || 380;
  const gap = parseFloat(getComputedStyle(top).columnGap) || 24;
  const maxW = top.clientWidth - ladoMin - gap, H = top.clientHeight;
  let w = H * ratioVid, h = H;
  if (w > maxW) { w = maxW; h = w / ratioVid; }            // si no entra, se achica (nunca se recorta)
  pl.style.width = Math.floor(w) + "px"; pl.style.height = Math.floor(h) + "px";
}
(function conectarPlayer() {
  const v = $("#vid"), pl = $("#player"), btn = $("#vid-play");
  const alternar = () => v.paused ? v.play().catch(() => {}) : v.pause();
  btn.onclick = alternar; v.onclick = alternar;
  v.onerror = () => { $("#vid-sub").textContent = "No se pudo cargar este clip. Elegí otra jugada."; };
  v.onloadedmetadata = () => { if (v.videoWidth && v.videoHeight) ratioVid = v.videoWidth / v.videoHeight; ajustarPlayer(); };
  v.onplay = () => { pl.classList.add("is-playing"); btn.innerHTML = ICONO_PAUSA; btn.setAttribute("aria-label", "Pausar"); };
  v.onpause = () => { pl.classList.remove("is-playing"); btn.innerHTML = ICONO_PLAY; btn.setAttribute("aria-label", "Reproducir"); };
  v.ontimeupdate = () => {
    const c = clipSel || {}, dur = c.recorte ? c.fin - c.inicio : v.duration, t = c.recorte ? relojPartido(v.currentTime) - c.inicio : v.currentTime;
    $("#vid-bar").style.width = (dur ? Math.max(0, Math.min(1, t / dur)) * 100 : 0) + "%";
  };
  $("#compartir").onclick = async () => {
    if (!clipSel) return;
    const base = location.href.split("#")[0] + "#/jugador/destacados?";
    const url = clipSel.recorte
      ? base + new URLSearchParams({ desde: clipSel.inicio, hasta: clipSel.fin, titulo: clipSel.titulo || "" })
      : base + "clip=" + encodeURIComponent(clipSel.archivo);
    try { await navigator.clipboard.writeText(url); toast("Link copiado"); }
    catch { window.prompt("Copiá el link de la jugada", url); }
  };
  $("#recortar").onclick = abrirRecorte;
})();

/* ---------- Crear destacado: recorte de 5 a 60 s dentro de ±30 s del momento actual ---------- */
const RECORTE_MIN = 5, RECORTE_MAX = 60, RECORTE_VENTANA = 30;
let rec = null;
function abrirRecorte() {
  const v = $("#vid"), c = clipSel;
  const ahora = c && v.currentTime > 0 ? relojPartido(c.recorte ? v.currentTime : c.inicio + v.currentTime) : (c?.t ?? DEST?.t ?? inicioVideo);
  const a = Math.max(inicioVideo, ahora - RECORTE_VENTANA), b = Math.min(finVideo(), M.dur || Infinity, ahora + RECORTE_VENTANA);
  if (b - a < RECORTE_MIN) { toast("No hay suficiente video para recortar este momento"); return; }
  rec = { a, b, desde: Math.max(a, ahora - 8), hasta: Math.min(b, ahora + 4) };
  if (rec.hasta - rec.desde < RECORTE_MIN) {
    rec.hasta = Math.min(b, rec.desde + RECORTE_MIN);
    rec.desde = rec.hasta - RECORTE_MIN;
  }
  v.pause();
  const m = $("#recorte");
  $("#rc-titulo").value = c && !c.recorte ? tituloClip(c) : "Mi jugada";
  $("#rc-cat").value = c && CAT[c.categoria] && !c.recorte ? c.categoria : "jugada";
  ["#rc-desde", "#rc-hasta"].forEach(s => { const i = $(s); i.min = a; i.max = b; i.step = 0.1; });
  $("#rc-desde").value = rec.desde; $("#rc-hasta").value = rec.hasta;
  const pv = $("#rc-video"); pv.src = VIDEO; pv.currentTime = relojVideo(rec.desde);
  m.hidden = false; actualizarRecorte(); pv.play().catch(() => {});
  $("#rc-titulo").focus();
}
function actualizarRecorte(cual) {
  let d = Number($("#rc-desde").value), h = Number($("#rc-hasta").value);
  if (cual === "desde") { if (h - d < RECORTE_MIN) d = h - RECORTE_MIN; if (h - d > RECORTE_MAX) h = d + RECORTE_MAX; }
  else { if (h - d < RECORTE_MIN) h = d + RECORTE_MIN; if (h - d > RECORTE_MAX) d = h - RECORTE_MAX; }
  d = Math.max(rec.a, d); h = Math.min(rec.b, h);
  rec.desde = d; rec.hasta = h; $("#rc-desde").value = d; $("#rc-hasta").value = h;
  const pct = x => ((x - rec.a) / (rec.b - rec.a) * 100).toFixed(2) + "%";
  $("#rc-sel").style.left = pct(d); $("#rc-sel").style.width = `calc(${pct(h)} - ${pct(d)})`;
  $("#rc-dur").textContent = Math.round(h - d) + " s";
  $("#rc-rango").textContent = mmss(d) + " – " + mmss(h);
  const pv = $("#rc-video"); if (cual) pv.currentTime = relojVideo(cual === "hasta" ? Math.max(d, h - 2) : d);
}
function cerrarRecorte() { $("#recorte").hidden = true; $("#rc-video").pause(); }
(function conectarRecorte() {
  $("#rc-desde").oninput = () => actualizarRecorte("desde");
  $("#rc-hasta").oninput = () => actualizarRecorte("hasta");
  $("#rc-video").ontimeupdate = () => {
    const pv = $("#rc-video"), t = relojPartido(pv.currentTime);
    if (rec && (t >= rec.hasta || t < rec.desde - 0.5)) pv.currentTime = relojVideo(rec.desde);
  };
  $("#rc-cancelar").onclick = cerrarRecorte;
  $("#recorte").addEventListener("keydown", e => { if (e.key === "Escape") cerrarRecorte(); });
  $("#rc-guardar").onclick = () => {
    const r = { id: "r-" + Date.now().toString(36), titulo: $("#rc-titulo").value.trim() || "Mi jugada", categoria: $("#rc-cat").value,
                inicio: rec.desde, fin: rec.hasta, poster: (clipSel && (clipSel.miniatura || clipSel.poster)) || "",
                creado: new Date().toISOString() };
    const lista = leerRecortes(); lista.unshift(r); guardarRecortes(lista);
    RECORTES = lista.map(clipDeRecorte);
    cerrarRecorte(); galFiltro = "mias"; elegirClip(RECORTES[0], false);
    toast("Guardamos tu destacado en Mis jugadas");
  };
})();
// Descargar un recorte: se graba en el navegador (MediaRecorder) mientras se reproduce el tramo. Sale en .webm.
async function grabarRecorte(c) {
  const fuente = document.createElement("video");
  if (!fuente.captureStream || !window.MediaRecorder) { toast("Tu navegador no deja grabar el recorte"); return; }
  fuente.src = VIDEO; fuente.muted = true; fuente.playsInline = true;
  await new Promise(r => fuente.addEventListener("loadedmetadata", r, { once: true }));
  const desde = Math.max(0, relojVideo(c.inicio)), hasta = Math.min(fuente.duration, relojVideo(c.fin));
  if (!(hasta > desde)) { toast("El recorte quedó fuera de lo grabado"); return; }
  if (desde > 0) {
    await new Promise(r => {
      fuente.addEventListener("seeked", r, { once: true });
      fuente.currentTime = desde;
    });
  }
  const partes = [], grab = new MediaRecorder(fuente.captureStream(), { mimeType: "video/webm" });
  grab.ondataavailable = e => e.data.size && partes.push(e.data);
  const listo = new Promise(r => grab.onstop = r);
  toast(`Preparando tu destacado (${Math.round(c.fin - c.inicio)} s)…`);
  grab.start(); await fuente.play();
  await new Promise(r => { const f = () => fuente.currentTime >= hasta || fuente.ended ? r() : requestAnimationFrame(f); f(); });
  fuente.pause(); grab.stop(); await listo;
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(partes, { type: "video/webm" }));
  a.download = (c.titulo || "destacado").toLowerCase().replace(/[^a-z0-9áéíóúñ]+/gi, "-") + ".webm";
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  toast("Listo: se descargó tu destacado");
}

/* ================= Vista: destacados ================= */
const PREMIOS = [
  ["Goleador", "goles", v => v + (v === 1 ? " gol" : " goles")],
  ["Más recuperos", "rec", v => String(v)],
  ["Más kilómetros", "dist", v => nf(v / 1000, 2) + " km"],
  ["Más rápido", "vmax", v => nf(v, 1) + " km/h"],
];
function armarDestacados() {
  $("#d-ctx").textContent = ctxPartido();
  const a = M.score[TA] || 0, b = M.score[TB] || 0, gano = M.score[MI_EQ] > M.score[RIVAL];
  $("#d-score").innerHTML = `<span class="score__eq">${esc(equipo(TA))}</span><span class="t-num-s">${a}–${b}</span>
    <span class="score__eq score__eq--b">${esc(equipo(TB))}</span>${gano ? '<span class="badge badge--real">Ganaron</span>' : ""}`;
  const e = DEST;
  if (e) {
    const p = e.type === "goal" ? parcialEn(e.t) : "", mio = e.player === YO && !e.own_goal, d = e.type === "goal" && !e.own_goal ? distGol(e) : null;
    const txt = (mio && e.type === "goal" ? "Tu gol" : describir(e)) + (d ? ", a unos " + nf(d) + " m del arco" : "") + ".";
    $("#jugada").innerHTML = `<div class="tile__head"><span class="t-label">${mio ? "Tu jugada del partido" : "La jugada del partido"}</span><span class="t-label tab">${mmss(e.t)}</span></div>
      <div class="jugada__cuerpo"><span class="t-num glow">${p || mmss(e.t)}</span><div class="jugada__txt"><p>${esc(txt)}</p><span id="ver-slot"></span></div></div>`;
    const c = CLIPS.find(c => c.jugador === e.player && Math.abs(c.t - e.t) < 1) || CLIPS.find(c => Math.abs(c.t - e.t) < 1);
    if (c) { $("#ver-slot").innerHTML = '<button class="btn btn--white btn--s" id="ver-jugada">Ver la jugada</button>'; $("#ver-jugada").onclick = () => elegirClip(c, true); }
    if (!clipSel) elegirClip(c || misClips()[0] || DEL_EQ[0], false);
  } else if (!clipSel) elegirClip(misClips()[0] || DEL_EQ[0], false);
  if (!clipSel) armarGaleria();
  $("#player").hidden = $("#acciones").hidden = !(CLIPS.length || RECORTES.length);
  $("#premios").innerHTML = PREMIOS.map(([nombre, k, fmt]) => {
    const vals = M.ids.map(i => MET[i][k]).filter(v => v != null), max = Math.max(...vals);
    if (!vals.length || !(max > 0)) return "";
    const ganan = M.ids.filter(i => MET[i][k] === max), yo = ganan.includes(YO);
    const nombres = ganan.length <= 2 ? ganan.join(" y ") : ganan[0] + " y " + (ganan.length - 1) + " más";
    return `<div class="premio${yo ? " is-yo" : ""}"><span class="t-micro">${nombre} · ${fmt(max)}</span><span class="premio__nombre">${esc(nombres)}</span></div>`;
  }).join("");
}

/* ================= Vista: insights ================= */
function promEquipo(k) { const v = DE_MI_EQ.map(i => MET[i][k]).filter(x => x != null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; }
const METRICAS = [
  { k: "dist", lab: "Distancia", fmt: v => nf(v / 1000, 2), uni: "km", esc: v => v / 1000, dec: 2, est: true },
  { k: "vmax", lab: "Velocidad máxima", fmt: v => nf(v, 1), uni: "km/h", esc: v => v, dec: 1, est: true },
  { k: "alta", lab: "Alta intensidad", fmt: v => nf(v), uni: "m", esc: v => v, dec: 0, est: true },
  { k: "pct", lab: "Pases completos", fmt: v => nf(v), uni: "%", esc: v => v, dec: 0, udelta: "pts", ctx: m => m.pases != null ? `${m.pases_ok} de ${m.pases}` : "" },
  { k: "toques", lab: "Toques", fmt: v => nf(v), uni: "", esc: v => v, dec: 0, ctx: m => m.posesion != null ? `${nf(m.posesion)} s con la pelota` : "" },
];
function conclusion() {
  const m = MET[YO] || {}, km = m.dist != null ? nf(m.dist / 1000, 2) + " km" : null;
  if (MIS_GOLES.length === 1) return `Metiste el ${parcialEn(MIS_GOLES[0].t)}` + (km ? ` y recorriste ${km}.` : ".");
  if (MIS_GOLES.length > 1) return `Metiste ${MIS_GOLES.length} goles` + (km ? ` y recorriste ${km}.` : ".");
  return km ? `Recorriste ${km} y recuperaste ${m.rec} pelotas.` : `Recuperaste ${m.rec} pelotas.`;
}
function armarInsights() {
  $("#i-ctx").textContent = ctxPartido();
  $("#i-tit").textContent = conclusion();
  const m = MET[YO] || {}, oficial = !!(R.oficial && R.oficial.jugadores && R.oficial.jugadores[YO]);
  $("#metricas").innerHTML = METRICAS.map((d, i) => {
    const v = m[d.k];
    const prom = promEquipo(d.k);
    const uD = d.udelta != null ? d.udelta : d.uni, fin = i === METRICAS.length - 1;
    const vsEq = v != null && prom != null ? `<div class="met__d">${delta(d.esc(v) - d.esc(prom), { decimales: d.dec, unidad: uD, chico: true, fin,
      tip: `Contra el promedio de tu equipo hoy: ${d.fmt(prom)}${d.uni ? " " + d.uni : ""}` })}<span class="t-micro">vs tu equipo</span></div>` : "";
    const extra = d.est && i === 0 ? `<span class="badge tooltip" tabindex="0" data-tip="Distancia, velocidad e intensidad se estiman a partir del seguimiento de la cámara.${oficial ? "" : " Calculado en el navegador."}">Estimado</span>`
      : d.ctx ? `<span class="t-micro">${esc(d.ctx(m))}</span>` : "";
    return `<div class="glass met"><div class="met__head"><span class="metric__label">${d.lab}</span>${extra}</div>
      <span class="metric__value">${v != null ? d.fmt(v) : "—"}${d.uni ? `<span class="unidad">${d.uni}</span>` : ""}</span>${vsEq}</div>`;
  }).join("");
  armarEquipo();
  armarRefTimeline();
  const menu = $("#i-menu"), abrir = $("#i-descargar");
  abrir.onclick = e => { e.stopPropagation(); menu.hidden = !menu.hidden; abrir.setAttribute("aria-expanded", String(!menu.hidden)); };
  document.addEventListener("click", () => { menu.hidden = true; abrir.setAttribute("aria-expanded", "false"); });
  menu.addEventListener("keydown", e => { if (e.key === "Escape") { menu.hidden = true; abrir.focus(); } });
  const o = oficial ? R.oficial.jugadores[YO] : {};
  const fuente = oficial ? R.oficial.fuente : "Datos de la lente";
  const jugador = () => ({
    id: YO, equipo: MI_EQ, minutos_visible: o.time_seen_s != null ? Math.round(o.time_seen_s / 6) / 10 : null,
    distancia_m: m.dist, vel_max_kmh: m.vmax, sprints: m.sprints, dist_alta_intensidad_m: m.alta,
    pases: m.pases, pases_completos: m.pases_ok, pct_pases: m.pases ? Math.round(1000 * m.pases_ok / m.pases) / 10 : null,
    recuperos: m.rec, remates: m.remates,
    remates_al_arco: o.shots_on_target, goles: m.goles, asistencias: m.asist, atajadas: o.saves, toques: m.toques,
    posesion_s: m.posesion, clips: misClips().length, fuente,
  });
  enlaceReporte($("#i-csv"), () => {
    const fila = jugador();
    return [`jugador-${YO}.csv`, "text/csv", aCSV([Object.keys(fila), Object.values(fila)])];
  });
  enlaceReporte($("#i-json"), () => [`jugador-${YO}.json`, "application/json",
    JSON.stringify({ partido: D.titulo, jugador: jugador(), clips: misClips(),
      metodo: { fuente } }, null, 1)]);
}
function armarEquipo() {
  const O = (R.oficial || {}).equipos || {}, ea = O[TA] || {}, eb = O[TB] || {};
  const suma = (t, k) => M.ids.filter(i => (D.jugadores[i] || {}).equipo === t).reduce((s, i) => s + (MET[i][k] || 0), 0);
  const cuenta = (t, tipo) => M.E.filter(e => e.team === t && e.type === tipo).length;
  const pos = e => e.possession_share != null ? Math.round(e.possession_share * 100) : null;
  const filas = [
    ["Goles", M.score[TA] || 0, M.score[TB] || 0, "", 0],
    ["Posesión", pos(ea), pos(eb), " %", 0],
    ["Pases", ea.passes ?? cuenta(TA, "pass"), eb.passes ?? cuenta(TB, "pass"), "", 0],
    ["Remates", ea.shots ?? cuenta(TA, "shot"), eb.shots ?? cuenta(TB, "shot"), "", 0],
    ["Recuperos", suma(TA, "rec"), suma(TB, "rec"), "", 0],
    ["Kilómetros", suma(TA, "dist") / 1000, suma(TB, "dist") / 1000, "", 1],
  ].filter(f => f[1] != null && f[2] != null);
  // Cada fila: número | track con barra | rótulo | track con barra | número. El track se ve siempre (aunque sea 0),
  // así las filas quedan alineadas; los números tienen ancho fijo y cifras tabulares.
  $("#equipo").innerHTML = `<span class="mini__tit">El equipo</span>
    <div class="versus">
      <div class="versus__fila versus__fila--head"><span class="versus__eq versus__eq--a"><i></i>${esc(corto(TA))}</span><span></span><span class="versus__eq versus__eq--b">${esc(corto(TB))}<i></i></span></div>
      ${filas.map(([lab, va, vb, u, dec]) => {
        const max = Math.max(va, vb) || 1, pa = (va / max * 100).toFixed(1), pb = (vb / max * 100).toFixed(1);
        return `<div class="versus__fila">
          <span class="versus__num${va > vb ? " is-gana" : ""}">${nf(va, dec)}${u}</span><span class="versus__track versus__track--a"><i style="width:${pa}%"></i></span>
          <span class="versus__lab">${lab}</span>
          <span class="versus__track versus__track--b"><i style="width:${pb}%"></i></span><span class="versus__num versus__num--b${vb > va ? " is-gana" : ""}">${nf(vb, dec)}${u}</span></div>`;
      }).join("")}
    </div>`;
}
// Cámara y Lente con su proporción y el mismo alto: el ancho de sus columnas sale del alto real de la fila.
let ratioCam = 16 / 9;
function ajustarInsights() {
  const g = $(".ins__grilla"); if (!g || !g.clientHeight) return;
  const cs = getComputedStyle(g), gap = parseFloat(cs.rowGap) || 16;
  // fila de abajo: 236 px si entra; en pantallas bajas cede alto para que la fila media nunca baje de 196 (El equipo)
  const base = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--ins-fila-baja")) || 236;
  const baja = Math.max(180, Math.min(base, g.clientHeight - gap - 196));
  g.style.setProperty("--fila-baja", baja + "px");
  const h = g.clientHeight - baja - gap;
  g.style.setProperty("--cam-w", Math.floor(h * ratioCam) + "px");
  g.style.setProperty("--lens-w", Math.floor(h * 16 / 9) + "px");
  // Mapas en la fila de abajo: la cancha llena la tarjeta en su proporción (manda el alto de la fila);
  // tope para que el timeline conserve el 45 % del ancho.
  const CH = 62, CW = 34, P = 6, R = (L) / Wc;
  const porAlto = Math.round((baja - CH - 2 * P) * R + 2 * P + CW);
  const tope = Math.floor((g.clientWidth * 0.55 - 2 * gap) / 2);
  // mismo ancho que la columna de El equipo: los bordes de las dos filas quedan alineados (remates bajo El equipo,
  // calor termina donde termina la Lente)
  const colDer = g.clientWidth - Math.floor(h * ratioCam) - Math.floor(h * 16 / 9) - 2 * gap;
  g.style.setProperty("--mapa-w", Math.max(200, Math.min(porAlto, tope, colDer)) + "px");
}
let insightsListo = false;
function verInsights() {
  const pip = $("#pip");
  if (!insightsListo) {
    insightsListo = true;
    armarFiltrosTL();
    // Nunca un rectángulo negro: hasta que el video muestra su cuadro, el póster es el del clip más cercano al momento en que abre.
    const t0 = Math.max(inicioVideo, (DEST?.t ?? inicioVideo) - 3);
    const cercano = CLIPS.filter(c => c.poster && !c.recorte).sort((a, b) => Math.abs(a.t - t0) - Math.abs(b.t - t0))[0];
    if (cercano) pip.poster = cercano.poster;
    pip.preload = "auto";
    pip.src = VIDEO;
    pip.addEventListener("loadedmetadata", () => {
      pip.currentTime = conVideo(t0) ? relojVideo(t0) : Math.max(0, relojVideo(inicioVideo));
      dibujarTimeline(); dibujarMapa();
    }, { once: true });
    pip.addEventListener("error", () => { dibujarTimeline(); dibujarMapa(); toast("No se pudo cargar el video del partido"); });
    $("#lens-play").onclick = () => pip.paused ? pip.play().catch(() => {}) : pip.pause();
    pip.addEventListener("loadedmetadata", () => { if (pip.videoWidth && pip.videoHeight) { ratioCam = pip.videoWidth / pip.videoHeight; ajustarInsights(); requestAnimationFrame(() => { dibujarMapa(); dibujarCalor(); }); } });
    pip.onclick = () => $("#lens-play").click();
    const barra = $("#cam-barra"), saltar = x => {
      const r = barra.getBoundingClientRect();
      if (Number.isFinite(pip.duration) && r.width) pip.currentTime = Math.max(0, Math.min(1, (x - r.left) / r.width)) * pip.duration;
    };
    let arrastrando = false;
    barra.addEventListener("pointerdown", e => { arrastrando = true; barra.setPointerCapture(e.pointerId); saltar(e.clientX); });
    barra.addEventListener("pointermove", e => arrastrando && saltar(e.clientX));
    barra.addEventListener("pointerup", () => arrastrando = false);
    barra.addEventListener("pointercancel", () => arrastrando = false);
    barra.addEventListener("keydown", e => {
      if (Number.isFinite(pip.duration) && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
        e.preventDefault();
        pip.currentTime = Math.max(0, Math.min(pip.duration, pip.currentTime + (e.key === "ArrowRight" ? 5 : -5)));
      }
    });
    const play = $("#lens-play");
    pip.onplay = () => { play.innerHTML = ICONO_PAUSA; play.setAttribute("aria-label", "Pausar"); };
    pip.onpause = () => { play.innerHTML = ICONO_PLAY; play.setAttribute("aria-label", "Reproducir"); };
  }
  ajustarInsights();
  requestAnimationFrame(() => { dibujarTimeline(); dibujarMapa(); dibujarCalor(); });
}
function irAT(t) {
  if (!conVideo(t)) { toast("Ese momento quedó fuera de lo que grabó la cámara"); return false; }
  $("#pip").currentTime = relojVideo(t); return true;
}
function verJugada(e) {
  if (conVideo(e.t) && irAT(Math.max(inicioVideo, e.t - 3))) $("#pip").play().catch(() => {});
}
function bucle() {
  if ($("#v-insights").classList.contains("is-on")) {
    const tVideo = $("#pip").currentTime || 0, t = relojPartido(tVideo);
    dibujarLente(t);
    $("#lens-t").textContent = mmss(t);
    const dur = $("#pip").duration;
    if (dur) {
      $("#cam-prog").style.width = (tVideo / dur * 100).toFixed(2) + "%";
      const barra = $("#cam-barra");
      barra.setAttribute("aria-valuemax", Math.round(dur));
      barra.setAttribute("aria-valuenow", Math.round(tVideo));
      barra.setAttribute("aria-valuetext", mmss(t));
    }
    if (tlEscala) { const ph = $("#tl-ph"); if (ph) ph.setAttribute("transform", `translate(${tlEscala(Math.max(0, Math.min(M.dur, t))).toFixed(1)},0)`); }
    const ev = eventoCerca(t);
    if (ev !== ultimoEv) {
      ultimoEv = ev; const box = $("#lens-ev");
      box.classList.toggle("is-on", !!ev);
      if (ev) box.innerHTML = `<div class="t-micro">${mmss(ev.t)}</div><div class="t-label${ev.player === YO && !ev.own_goal ? " t-yo" : ""}">${esc(describir(ev))}</div>`;
    }
  }
  requestAnimationFrame(bucle);
}

/* ================= Ruteo ================= */
const RUTAS = { "": "landing", "jugador": "destacados", "jugador/destacados": "destacados", "jugador/insights": "insights" };
function ruta() {
  const h = location.hash.replace(/^#\/?/, ""), [camino, q] = h.split("?"), v = RUTAS[camino.replace(/\/$/, "")] || "landing";
  $$(".vista").forEach(s => s.classList.toggle("is-on", s.id === "v-" + v));
  document.body.classList.toggle("is-fijo", v !== "landing");
  const jugador = v === "destacados" || v === "insights";
  $("#tabs-jugador").hidden = !jugador;
  $$("#tabs-jugador a").forEach(a => a.classList.toggle("is-on", a.dataset.v === v));
  const tb = (VISTA[v] && VISTA[v].topbar) ? VISTA[v].topbar() : { ctx: "", end: "" };
  $("#top-ctx").textContent = tb.ctx || ""; $("#top-end").innerHTML = tb.end || "";
  const perfil = $("#perfil-jugador");
  if (perfil) perfil.onchange = () => {
    const url = new URL(location.href);
    if (perfil.value === PERFIL_INICIAL) url.searchParams.delete("jugador");
    else url.searchParams.set("jugador", perfil.value);
    url.hash = url.hash.split("?")[0];
    location.assign(url);
  };
  for (const [n, x] of Object.entries(VISTA)) if (n !== v && x.salir) x.salir();
  if (VISTA[v] && VISTA[v].entrar) VISTA[v].entrar(q || "");
  window.scrollTo(0, 0);
}

/* ================= Vistas de esta base ================= */
VISTA.destacados = {
  armar: armarDestacados,
  topbar: () => ({
    ctx: equipo(MI_EQ),
    end: M.ids.length > 1 ? `<span class="campo"><select id="perfil-jugador" aria-label="Elegir jugador">
      ${M.ids.map(id => `<option value="${esc(id)}"${id === YO ? " selected" : ""}>${esc(id)}</option>`).join("")}
    </select></span>` : esc(YO),
  }),
  entrar(q) {
    const u = new URLSearchParams(q), clip = u.get("clip"), c = clip && CLIPS.find(c => c.archivo === clip);
    if (c) elegirClip(c, false);
    else if (u.get("desde") && u.get("hasta")) {   // recorte compartido por link: se reproduce sin guardarlo
      const d = Number(u.get("desde")), h = Number(u.get("hasta"));
      if (conVideo(d) && Number.isFinite(h) && h <= finVideo() && h > d) elegirClip(clipDeRecorte({ id: "link", titulo: u.get("titulo") || "Destacado compartido", inicio: d, fin: h, poster: "" }), false);
    }
    requestAnimationFrame(() => { ajustarPlayer(); carruselGal && carruselGal.actualizar(); });
  },
  salir: () => $("#vid").pause(),
};
VISTA.insights = { armar: armarInsights, topbar: VISTA.destacados.topbar, entrar: verInsights, salir: () => $("#pip").pause() };

document.addEventListener("DOMContentLoaded", () => {
  const portada = CLIPS.find(c => c.categoria === "gol" && !c.jugador && c.poster);
  if (portada) $("#v-landing").style.setProperty("--inicio-poster", `url(${JSON.stringify(portada.poster)})`);
  Object.entries(VISTA).forEach(([n, x]) => { try { x.armar && x.armar(); } catch (e) { console.error("No se pudo armar la vista " + n, e); } });
  window.addEventListener("hashchange", ruta);
  window.addEventListener("resize", () => {
    if ($("#v-insights").classList.contains("is-on")) { ajustarInsights(); dibujarTimeline(); dibujarMapa(); dibujarCalor(); }
    if ($("#v-destacados").classList.contains("is-on")) { ajustarPlayer(); carruselGal && carruselGal.actualizar(); }
  });
  ruta();
  requestAnimationFrame(bucle);
});
