#!/usr/bin/env python3
"""Lente de cancha: versión fútbol del "Court lens" + "Shot chart" de CourtVision (escrito desde cero).

Lee una corrida de NitoMatch (match.json + positions.csv), la calibración de la cámara y el video, y genera
una carpeta con video.mp4 e index.html autocontenido (datos en JSON dentro del HTML, sin URLs externas).

Uso:
    python3 lente.py --run RUN --calib cam1.json --video gol.mp4 --salida carpeta_nueva

Solo biblioteca estándar.
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import math
import re
import shutil
import sys
from pathlib import Path

FORMATO = "nitomatch.match"
COLUMNAS = ("time", "player", "team", "x_m", "y_m", "cameras")
COLORES = {"A": "#f5c542", "B": "#8b7bff"}
NOTA = "Provisorio. Cada jugada indica si fue revisada. La revisión del evento por sí sola no confirma la identidad."
FOV_DEG = {"transmision": 52.0, "cenital": 48.0, "arco": 55.0}
MENOR_ESCAPADO = "\\" "u003c"  # '<' dentro del JSON incrustado, para que nunca cierre el <script>


class ErrorLente(ValueError):
    """Error de entrada con mensaje para el usuario (en castellano)."""


# ---------- lectura y validación ----------

def leer_json(ruta: Path, que: str) -> dict:
    try:
        doc = json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ErrorLente(f"No se encontró {que}: {ruta}") from error
    except json.JSONDecodeError as error:
        raise ErrorLente(f"{que} no es JSON válido ({ruta}): {error}") from error
    if not isinstance(doc, dict):
        raise ErrorLente(f"{que} debería ser un objeto JSON: {ruta}")
    return doc


def _numero(valor: object) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor)


def validar_match(doc: dict) -> dict:
    """Comprueba formato/versión/cancha y devuelve la cancha {largo, ancho, arco, estimada}."""
    if doc.get("format") != FORMATO:
        raise ErrorLente(f"match.json no es '{FORMATO}' (format={doc.get('format')!r}).")
    if not re.fullmatch(r"0\.8(\.\d+)?", str(doc.get("version"))):
        raise ErrorLente(f"Versión no soportada de match.json: {doc.get('version')!r} (se espera 0.8).")
    if doc.get("sport") not in (None, "football"):
        raise ErrorLente(f"match.json es de otro deporte: {doc.get('sport')!r}.")
    cancha = (doc.get("match") or {}).get("pitch") or {}
    medidas = [cancha.get(k) for k in ("length_m", "width_m", "goal_width_m")]
    if not all(_numero(m) and m > 0 for m in medidas):
        raise ErrorLente("match.pitch necesita length_m, width_m y goal_width_m positivos.")
    for campo in ("players", "teams", "events"):
        if not isinstance(doc.get(campo), list):
            raise ErrorLente(f"match.json: el campo '{campo}' falta o no es una lista.")
    return {"largo": medidas[0], "ancho": medidas[1], "arco": medidas[2],
            "estimada": bool(cancha.get("size_estimated"))}


def validar_modelo(calib: dict) -> dict:
    modelo = calib.get("model")
    if not isinstance(modelo, dict):
        raise ErrorLente("La calibración no tiene 'model'.")
    filas = modelo.get("rotation")
    ok_r = isinstance(filas, list) and len(filas) == 3 and all(
        isinstance(f, list) and len(f) == 3 and all(_numero(v) for v in f) for f in filas)
    tras = modelo.get("translation")
    ok_t = isinstance(tras, list) and len(tras) == 3 and all(_numero(v) for v in tras)
    ok_n = all(_numero(modelo.get(k)) and modelo.get(k) > 0 for k in ("width", "height", "focal"))
    if not (ok_r and ok_t and ok_n):
        raise ErrorLente("Calibración inválida: se esperan width, height, focal, rotation 3x3 y translation 3.")
    return modelo


# ---------- posiciones ----------

def _flotante(texto: str | None) -> float | None:
    texto = (texto or "").strip()
    if not texto:
        return None
    valor = float(texto)
    return valor if math.isfinite(valor) else None


def construir_cuadros(texto_csv: str) -> dict[int, dict[str, list]]:
    """positions.csv -> {tick (t*10 redondeado): {jugador: [t, x, y, z|None, relleno 0/1]}}.

    Solo lo que está en el CSV: un hueco (sin fila) queda ausente. 'cameras' vacío = posición rellenada por el
    motor (no medida). Acepta CRLF. Si dos filas caen en el mismo tick, queda la más cercana al tick.
    """
    lector = csv.DictReader(io.StringIO(texto_csv, newline=""))
    faltan = [c for c in COLUMNAS if c not in (lector.fieldnames or [])]
    if faltan:
        raise ErrorLente(f"positions.csv no tiene las columnas: {', '.join(faltan)}.")
    cuadros: dict[int, dict[str, list]] = {}
    for n, fila in enumerate(lector, start=2):
        try:
            t, x, y = float(fila["time"]), _flotante(fila["x_m"]), _flotante(fila["y_m"])
            z = _flotante(fila.get("z_m"))
        except (TypeError, ValueError) as error:
            raise ErrorLente(f"positions.csv, línea {n}: número inválido ({error}).") from error
        if not math.isfinite(t):
            raise ErrorLente(f"positions.csv, línea {n}: el tiempo debe ser finito.")
        if x is None or y is None or not fila["player"]:
            continue
        tick = round(t * 10)
        muestra = [round(t, 3), x, y, z, 0 if (fila["cameras"] or "").strip() else 1]
        cuadro = cuadros.setdefault(tick, {})
        previa = cuadro.get(fila["player"])
        if previa is None or abs(t - tick / 10) < abs(previa[0] - tick / 10):
            cuadro[fila["player"]] = muestra
    return cuadros


# ---------- cámara ----------

def centro_camara(rotacion: list[list[float]], traslacion: list[float]) -> list[float]:
    """C = -R^T t, en el marco de la cancha de la calibración (z con el signo que use la calibración)."""
    return [-sum(rotacion[j][i] * traslacion[j] for j in range(3)) for i in range(3)]


def signo_altura(centro: list[float]) -> float:
    """+1 si la calibración cuenta las alturas hacia arriba, -1 si hacia abajo (cámara con z < 0), como
    nitomatch/sports/football/ball.py::_up."""
    return -1.0 if centro[2] < 0 else 1.0


def _a_fisico(v: list[float], signo: float) -> list[float]:
    return [v[0], v[1], signo * v[2]]


def _divisor_lente(r2: float, k1: float, k2: float) -> float:
    return 1 + k1 * r2 + k2 * r2**2


def _lente_real(modelo: dict, escala: float) -> dict:
    k1, k2 = (modelo.get(k, 0) for k in ("k1", "k2"))
    if not all(_numero(k) for k in (k1, k2)):
        raise ErrorLente("Calibración inválida: k1 y k2 deben ser números finitos.")
    lente = {"aspecto": modelo["width"] / modelo["height"], "escala_por_alto": escala / modelo["height"],
             "k1": k1, "k2": k2}
    if k1 or k2:
        # Misma rama monótona y límite muestreado que lens.py de NitoMatch.
        limite = 3.0
        for i in range(1, 3001):
            r2 = (i / 1000) ** 2
            if 1 - k1 * r2 - 3 * k2 * r2**2 <= 0 or _divisor_lente(r2, k1, k2) <= 0:
                limite = i / 1000
                break
        alcance = 0.0
        for i in range(3000):
            radio = i * (limite / 3000)
            divisor = _divisor_lente(radio**2, k1, k2)
            if divisor > 0:
                alcance = max(alcance, radio / divisor)
        lente["limite"] = limite
        lente["alcance"] = alcance
    return lente


def preset_real(modelo: dict) -> dict:
    """Cámara virtual con la orientación y la lente calibradas."""
    rot, tras = modelo["rotation"], modelo["translation"]
    centro = centro_camara(rot, tras)
    signo = signo_altura(centro)
    adelante = rot[2]
    paso = -centro[2] / adelante[2] if abs(adelante[2]) > 1e-9 else 30.0
    paso = paso if paso > 0 else 30.0
    objetivo = [centro[i] + paso * adelante[i] for i in range(3)]
    arriba = [-v for v in rot[1]]
    escala = math.hypot(modelo["width"], modelo["height"]) / 2  # focal de nitomatch: / media diagonal
    fov = 2 * math.degrees(math.atan((modelo["height"] / 2) / (modelo["focal"] * escala)))
    return {"eye": _a_fisico(centro, signo), "target": _a_fisico(objetivo, signo),
            "up": _a_fisico(arriba, signo), "fov": fov, "lente": _lente_real(modelo, escala)}


def _rumbo(real: dict) -> list[float]:
    """Dirección horizontal hacia la que mira la cámara real, llevada al eje de la cancha más cercano."""
    dx = real["target"][0] - real["eye"][0]
    dy = real["target"][1] - real["eye"][1]
    return [math.copysign(1.0, dx), 0.0, 0.0] if abs(dx) > abs(dy) else [0.0, math.copysign(1.0, dy), 0.0]


def _unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(c * c for c in v))
    return [c / n for c in v]


def _cruz(a: list[float], b: list[float]) -> list[float]:
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def base_camara(cam: dict, signo: float) -> tuple[list[float], list[float], list[float], list[float]]:
    """Ojo y ejes (derecha, abajo, adelante) en el marco de la calibración, como look_at de nitomatch."""
    ojo = _a_fisico(cam["eye"], signo)
    adelante = _unit([o - e for o, e in zip(_a_fisico(cam["target"], signo), ojo)])
    abajo = [-c for c in _a_fisico(_unit(cam["up"]), signo)]
    derecha = _unit(_cruz(abajo, adelante))
    return ojo, derecha, _cruz(adelante, derecha), adelante


def proyectar(cam: dict, punto: list[float], ancho: float, alto: float, signo: float) -> tuple[float, float] | None:
    """Punto físico (x, y, altura) -> píxel. None fuera del dominio de proyección."""
    ojo, der, aba, ade = base_camara(cam, signo)
    v = [p - o for p, o in zip(_a_fisico(punto, signo), ojo)]
    z = sum(a * b for a, b in zip(ade, v))
    if z <= 1e-6:
        return None
    lente = cam.get("lente")
    alto_imagen = min(alto, ancho / lente["aspecto"]) if lente else alto
    focal = (alto_imagen / 2) / math.tan(math.radians(cam["fov"]) / 2)
    x = focal * sum(a * b for a, b in zip(der, v)) / z
    y = focal * sum(a * b for a, b in zip(aba, v)) / z
    if lente and "limite" in lente and (radio := math.hypot(x, y) / (alto_imagen * lente["escala_por_alto"])):
        if radio >= lente["alcance"]:
            return None
        k1, k2 = lente["k1"], lente["k2"]
        lo, hi = 0.0, lente["limite"]
        for _ in range(32):
            mid = (lo + hi) / 2
            if mid < radio * _divisor_lente(mid**2, k1, k2):
                lo = mid
            else:
                hi = mid
        factor = (lo + hi) / (2 * radio)
        x, y = x * factor, y * factor
    return ancho / 2 + x, alto / 2 + y


def arco_derecho(real: dict, cancha: dict, signo: float) -> float:
    """x del arco que se ve a la DERECHA en el video (0 o largo)."""
    medio = cancha["ancho"] / 2
    real = {**real, "lente": None}
    izq = proyectar(real, [0.0, medio, 0.0], 720, 424, signo)
    der = proyectar(real, [cancha["largo"], medio, 0.0], 720, 424, signo)
    if izq is None or der is None:
        return cancha["largo"]
    return cancha["largo"] if der[0] >= izq[0] else 0.0


def presets(modelo: dict, cancha: dict) -> dict:
    """Los cuatro presets de la lente, en coordenadas físicas (x, y, altura hacia arriba)."""
    signo = signo_altura(centro_camara(modelo["rotation"], modelo["translation"]))
    real = preset_real(modelo)
    rumbo = _rumbo(real)
    centro = [cancha["largo"] / 2, cancha["ancho"] / 2, 0.0]
    gx = arco_derecho(real, cancha, signo)
    afuera = 1.0 if gx > 0 else -1.0
    lado = max(cancha["largo"], cancha["ancho"]) * 0.85
    return {
        "signo": signo,
        "arco_derecho_x": gx,
        "presets": {
            "real": real,
            "transmision": {"eye": [centro[0] - rumbo[0] * lado, centro[1] - rumbo[1] * lado, lado * 0.55],
                            "target": centro, "up": [0.0, 0.0, 1.0], "fov": FOV_DEG["transmision"]},
            "cenital": {"eye": [centro[0], centro[1], max(cancha["largo"], cancha["ancho"]) * 1.25],
                        "target": centro, "up": rumbo, "fov": FOV_DEG["cenital"]},
            "arco": {"eye": [gx + afuera * 9.0, centro[1], 4.5],
                     "target": [centro[0] + afuera * 3.0, centro[1], 0.0],
                     "up": [0.0, 0.0, 1.0], "fov": FOV_DEG["arco"]},
        },
    }


# ---------- armado de la página ----------

def _nombres(doc: dict) -> dict:
    return {p["id"]: {"nombre": p.get("name") or p["id"], "equipo": p.get("team")}
            for p in doc["players"] if isinstance(p, dict) and isinstance(p.get("id"), str)}


def _equipos(doc: dict) -> dict:
    for t in doc["teams"]:
        if isinstance(t, dict) and (goles := t.get("goals")) is not None:
            if not _numero(goles) or goles < 0 or int(goles) != goles:
                raise ErrorLente(f"teams[].goals inválido para el equipo {t.get('id')!r}: {goles!r}.")
    return {t["id"]: {"nombre": t.get("name") or t["id"], "goles": t.get("goals"),
                      "color": COLORES.get(t["id"], "#cccccc")}
            for t in doc["teams"] if isinstance(t, dict) and isinstance(t.get("id"), str)}


def marcador(equipos: dict) -> str:
    """'Oscuros 1 – 0 Pecheras': primero el que hizo más goles (empate: orden de match.json)."""
    if any(e["goles"] is None for e in equipos.values()):
        return " · ".join(f"{e['nombre']} {e['goles'] if e['goles'] is not None else 's/d'}" for e in equipos.values())
    orden = sorted(equipos.values(), key=lambda e: -e["goles"])
    if len(orden) != 2:
        return " · ".join(f"{e['nombre']} {e['goles']}" for e in orden)
    return f"{orden[0]['nombre']} {orden[0]['goles']} – {orden[1]['goles']} {orden[1]['nombre']}"


def _eventos(doc: dict) -> list[dict]:
    campos = ("t", "type", "player", "team", "x_m", "y_m", "x_to_m", "y_to_m", "reviewed", "keeper",
              "on_target", "success")
    validos = [e for e in doc["events"] if isinstance(e, dict) and _numero(e.get("t")) and e.get("type")]
    return sorted(({**{k: e.get(k) for k in campos}, **{k: e[k] for k in ("assist", "own_goal") if k in e}}
                   for e in validos), key=lambda e: e["t"])


def armar_datos(doc: dict, cuadros: dict, modelo: dict, titulo: str) -> dict:
    cancha = validar_match(doc)
    equipos = _equipos(doc)
    return {
        "titulo": titulo,
        "marcador": marcador(equipos),
        "nota": NOTA,
        "cancha": cancha,
        "equipos": equipos,
        "jugadores": _nombres(doc),
        "eventos": _eventos(doc),
        "cuadros": {str(k): v for k, v in sorted(cuadros.items())},
        "camara": {**presets(modelo, cancha), "aspecto": modelo["width"] / modelo["height"],
                   "id": modelo.get("camera"), "offset_s": modelo.get("offset_s", 0)},
    }


def json_en_html(datos: dict) -> str:
    """JSON seguro para <script type="application/json"> (sin '</script>' ni '<!--')."""
    return json.dumps(datos, ensure_ascii=False, separators=(",", ":")).replace("<", MENOR_ESCAPADO)


def generar_html(datos: dict) -> str:
    return (PLANTILLA.replace("@@TITULO@@", html.escape(datos["titulo"]))
            .replace("@@DATOS@@", json_en_html(datos)))


def comprobar_destino(destino: Path) -> None:
    if destino.exists() and (not destino.is_dir() or any(destino.iterdir())):
        raise ErrorLente(f"La carpeta de salida ya existe y no está vacía: {destino}. Usá una carpeta nueva.")


def leer_entradas(run: Path, calib: Path, video: Path) -> tuple[dict, dict, dict]:
    if not run.is_dir():
        raise ErrorLente(f"No existe la carpeta de la corrida: {run}")
    if not video.is_file():
        raise ErrorLente(f"No se encontró el video: {video}")
    posiciones = run / "positions.csv"
    if not posiciones.is_file():
        raise ErrorLente(f"Falta positions.csv en la corrida: {posiciones}")
    doc = leer_json(run / "match.json", "match.json")
    validar_match(doc)
    calibracion = leer_json(calib, "la calibración")
    modelo = validar_modelo(calibracion)
    fuentes = doc["match"].get("sources", [])
    camara = calibracion.get("camera")
    if fuentes:
        if not isinstance(fuentes, list) or not all(isinstance(f, dict) and f.get("camera") for f in fuentes):
            raise ErrorLente("Cada fuente de match.sources necesita un identificador de cámara.")
        if camara is None and len(fuentes) == 1:
            camara = fuentes[0].get("camera")
        fuente = next((f for f in fuentes if f.get("camera") == camara), None)
        if fuente is None or not _numero(fuente.get("offset_s", 0)):
            raise ErrorLente("La cámara de la calibración necesita una fuente con offset_s válido en match.sources.")
        modelo = {**modelo, "offset_s": fuente.get("offset_s", 0)}
    modelo = {**modelo, "camera": camara}
    return doc, construir_cuadros(posiciones.read_text(encoding="utf-8-sig")), modelo


def generar(run: Path, calib: Path, video: Path, destino: Path) -> dict:
    """Valida todo antes de crear la carpeta; nunca pisa nada."""
    comprobar_destino(destino)
    doc, cuadros, modelo = leer_entradas(run, calib, video)
    fecha = (doc.get("match") or {}).get("date")
    datos = armar_datos(doc, cuadros, modelo, f"{run.name} · {fecha}" if fecha else run.name)
    pagina = generar_html(datos)
    destino.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(video, destino / "video.mp4")
    (destino / "index.html").write_text(pagina, encoding="utf-8")
    return {"destino": str(destino), "index": str(destino / "index.html"), "ticks": len(cuadros),
            "eventos": len(datos["eventos"]), "arco_derecho_x": datos["camara"]["arco_derecho_x"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lente de cancha 3D + mapa de remates desde una corrida NitoMatch.")
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--calib", required=True, type=Path)
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--salida", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        resumen = generar(args.run, args.calib, args.video, args.salida)
    except ErrorLente as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except UnicodeDecodeError as error:
        print(f"Error: un archivo de entrada no está en UTF-8 ({error}).", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"Error: no se pudo leer o escribir un archivo ({error}).", file=sys.stderr)
        return 2
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    return 0


PLANTILLA = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lente de cancha · @@TITULO@@</title>
<style>
:root { --bg:#0a0b0d; --panel:#111317; --borde:#23262d; --texto:#e6e7ea; --tenue:#8a8f99; --ambar:#f0b429;
        --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--texto); font:14px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width:1400px; margin:0 auto; padding:20px; display:grid; gap:16px; }
header h1 { margin:0; font-size:20px; font-weight:600; }
header .marcador { font-size:28px; font-weight:700; margin:4px 0; letter-spacing:.5px; }
.nota { border:1px solid #6b4e0f; background:#241a05; color:var(--ambar); border-radius:8px; padding:8px 12px; font-size:13px; }
.fila { display:grid; grid-template-columns: 1fr 1fr; gap:16px; }
@media (max-width: 980px) { .fila { grid-template-columns: 1fr; } }
.panel { background:var(--panel); border:1px solid var(--borde); border-radius:12px; padding:12px; min-width:0; }
.cab { display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:8px; flex-wrap:wrap; }
.cab h2 { margin:0; font-size:13px; font-weight:600; text-transform:uppercase; letter-spacing:1px; color:var(--tenue); }
.mono { font-family:var(--mono); font-size:11px; color:var(--tenue); }
video { width:100%; aspect-ratio: 720 / 424; background:#000; border-radius:8px; display:block; }
.lienzo { position:relative; width:100%; aspect-ratio: 720 / 424; border-radius:8px; overflow:hidden; background:#06070a; border:1px solid var(--borde); }
.lienzo canvas { width:100%; height:100%; display:block; cursor:grab; touch-action:none; }
.lienzo canvas:active { cursor:grabbing; }
.chip { position:absolute; left:50%; bottom:10px; transform:translateX(-50%); background:rgba(10,11,13,.85);
        border:1px solid var(--borde); border-radius:999px; padding:5px 14px; font-size:13px; white-space:nowrap; display:none; }
.chip b { font-family:var(--mono); font-size:10px; color:var(--tenue); margin-right:8px; border:1px solid var(--borde); border-radius:4px; padding:0 4px; }
.tabs { display:flex; gap:4px; flex-wrap:wrap; }
.tabs button { background:transparent; color:var(--tenue); border:1px solid var(--borde); border-radius:6px; padding:4px 10px; font:12px system-ui, sans-serif; cursor:pointer; }
.tabs button.activo { color:var(--texto); background:#1c1f26; border-color:#3a3f4a; }
.tabs button:focus-visible, .jugada:focus-visible { outline:2px solid var(--ambar); outline-offset:2px; }
.pie { display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; margin-top:8px; }
.ley span { margin-right:12px; white-space:nowrap; }
.ley i { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:5px; vertical-align:middle; }
#mapa { width:100%; display:block; border-radius:8px; background:#06070a; border:1px solid var(--borde); }
.jugadas { list-style:none; margin:0; padding:0; display:grid; gap:4px; }
.jugada { display:grid; grid-template-columns: 64px 10px 1fr auto; align-items:center; gap:10px; padding:8px 10px;
          border:1px solid var(--borde); border-radius:8px; cursor:pointer; background:transparent; color:inherit; font:inherit; text-align:left; width:100%; }
.jugada:hover { background:#171a20; }
.jugada .punto { width:10px; height:10px; border-radius:50%; }
.badge { font-family:var(--mono); font-size:10px; padding:2px 8px; border-radius:999px; border:1px solid; }
.badge.ok { color:#4ade80; border-color:#1f6b3a; background:#0b2416; }
.badge.no { color:#9aa0aa; border-color:#3a3f4a; background:#16181d; }
</style>
</head>
<body>
<main>
  <header>
    <div class="mono">LENTE DE CANCHA · <span id="titulo"></span></div>
    <div class="marcador" id="marcador"></div>
    <div class="nota" id="nota"></div>
  </header>

  <section class="fila">
    <div class="panel">
      <div class="cab"><h2>Video</h2><span class="mono" id="fuente"></span></div>
      <video id="video" src="video.mp4" controls preload="auto" playsinline></video>
      <p id="error-video" role="status" hidden>No se pudo reproducir el video. Revisá que video.mp4 esté junto a esta página.</p>
    </div>
    <div class="panel">
      <div class="cab">
        <h2>Lente de cancha</h2>
        <div class="tabs" id="presets" role="tablist">
          <button data-p="real" class="activo">Cámara real</button>
          <button data-p="transmision">Transmisión</button>
          <button data-p="cenital">Cenital</button>
          <button data-p="arco">Detrás del arco</button>
        </div>
      </div>
      <div class="lienzo"><canvas id="lente" aria-label="Vista 3D de la cancha sincronizada con el video"></canvas><div class="chip" id="chip"></div></div>
      <div class="pie">
        <div class="mono ley" id="leyenda"></div>
        <div class="mono" id="estado"></div>
      </div>
      <div class="mono" style="margin-top:4px">Arrastrar: girar · rueda: zoom · doble clic: volver al preset. Líneas de área aproximadas (F5), no medidas. Huecos = sin dato.</div>
    </div>
  </section>

  <section class="fila">
    <div class="panel">
      <div class="cab">
        <h2>Mapa de remates</h2>
        <div class="tabs" id="filtros">
          <button data-f="" class="activo">Ambos</button>
        </div>
      </div>
      <canvas id="mapa"></canvas>
      <div class="pie"><div class="mono" id="resumen"></div><div class="mono">○ remate · ● gol · flecha = hacia dónde fue</div></div>
    </div>
    <div class="panel">
      <div class="cab"><h2>Jugadas</h2><span class="mono">clic = ver desde 3 s antes</span></div>
      <ul class="jugadas" id="jugadas"></ul>
    </div>
  </section>
</main>

<script type="application/json" id="datos">@@DATOS@@</script>
<script>
"use strict";
const D = JSON.parse(document.getElementById("datos").textContent);
const el = id => document.getElementById(id);
const L = D.cancha.largo, W = D.cancha.ancho, GW = D.cancha.arco, SG = D.camara.signo;
const PRESETS = D.camara.presets;
const PELOTA = "ball", PIN_M = 1.8, ESTELA_TICKS = 20, VENTANA_S = 1.5, CERCA_S = 0.05, NEAR = 0.3;
const VERBOS = { shot: "remata", goal: "¡GOL!", pass: "pasa", interception: "recupera", save: "ataja" };
const COLOR_PELOTA = "#ff8a3d";

// ---------- vectores ----------
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const len = a => Math.sqrt(dot(a, a));
const unit = a => { const n = len(a) || 1; return mul(a, 1 / n); };
const lerp = (a, b, k) => add(a, mul(sub(b, a), k));
// Físico (x, y, altura hacia arriba) -> marco de la calibración (z con el signo que usa la calibración).
const aCal = p => [p[0], p[1], SG * p[2]];

// ---------- cámara virtual (x derecha, y abajo, z adelante; lente calibrada para la vista real) ----------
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
  return [vista.w / 2 + x, vista.h / 2 + y];
}
function proyectar(vista, p) { const c = camaraEn(vista.b, p); return c[2] > NEAR ? aPantalla(c, vista) : null; }
function hacerVista(cam, w, h) {
  const lente = cam.lente, pesoLente = cam.pesoLente ?? (lente ? 1 : 0);
  const altoImagen = lente ? h + (Math.min(h, w / lente.aspecto) - h) * pesoLente : h;
  return { b: base(cam), w, h, fpx: (altoImagen / 2) / Math.tan(cam.fov * Math.PI / 360),
           lente, pesoLente, escala: altoImagen * (lente?.escala_por_alto ?? 1) };
}

// Polilínea en 3D recortada contra el plano cercano.
function trazar(ctx, vista, pts) {
  ctx.beginPath();
  for (let i = 1; i < pts.length; i++) {
    let a = camaraEn(vista.b, pts[i - 1]), b = camaraEn(vista.b, pts[i]);
    if (a[2] <= NEAR && b[2] <= NEAR) continue;
    if (a[2] <= NEAR) a = lerp(a, b, (NEAR - a[2]) / (b[2] - a[2]));
    if (b[2] <= NEAR) b = lerp(b, a, (NEAR - b[2]) / (a[2] - b[2]));
    // Una recta de la cancha se curva por la lente; muestrearla después del recorte.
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

// ---------- geometría de la cancha ----------
// ponytail: approximate F5 markings, real lines not measured (círculo r=3 m, semicírculos de área r=6 m).
function arcoPts(cx, cy, r, desde, hasta, n) {
  const pts = [];
  for (let i = 0; i <= n; i++) { const a = desde + (hasta - desde) * i / n; pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a), 0]); }
  return pts;
}
function lineasPiso() {
  const m = W / 2;
  return [
    [[0, 0, 0], [L, 0, 0], [L, W, 0], [0, W, 0], [0, 0, 0]],
    [[L / 2, 0, 0], [L / 2, W, 0]],
    arcoPts(L / 2, m, 3, 0, 2 * Math.PI, 48),
    arcoPts(0, m, 6, -Math.PI / 2, Math.PI / 2, 32),
    arcoPts(L, m, 6, Math.PI / 2, 3 * Math.PI / 2, 32),
  ];
}
function arcos3d() {
  const lineas = [], m = W / 2, a = GW / 2, H = 2, P = 1;
  for (const [gx, s] of [[0, -1], [L, 1]]) {
    const y1 = m - a, y2 = m + a, bx = gx + s * P;
    lineas.push([[gx, y1, 0], [gx, y1, H], [gx, y2, H], [gx, y2, 0]]);
    lineas.push([[gx, y1, 0], [bx, y1, 0], [bx, y2, 0], [gx, y2, 0]]);
    lineas.push([[gx, y1, H], [bx, y1, 0]], [[gx, y2, H], [bx, y2, 0]]);
  }
  return lineas;
}
const PISO = lineasPiso(), ARCOS = arcos3d();

// ---------- datos por instante (nunca se inventa: muestra más cercana a <= 0.05 s, si no, oculto) ----------
function muestra(pid, t) {
  const k = Math.round(t * 10);
  let mejor = null;
  for (const kk of [k - 1, k, k + 1]) {
    const s = (D.cuadros[kk] || {})[pid];
    if (s && Math.abs(s[0] - t) <= CERCA_S + 1e-9 && (!mejor || Math.abs(s[0] - t) < Math.abs(mejor[0] - t))) mejor = s;
  }
  return mejor;
}
function estela(pid, t) {
  const k = Math.round(t * 10), tramos = [];
  let actual = [];
  for (let kk = k - ESTELA_TICKS; kk <= k; kk++) {
    const s = (D.cuadros[kk] || {})[pid];
    if (s && s[0] <= t + CERCA_S) actual.push([s[1], s[2], 0]);
    else { if (actual.length > 1) tramos.push(actual); actual = []; }
  }
  if (actual.length > 1) tramos.push(actual);
  return tramos;
}
const nombre = pid => (D.jugadores[pid] || {}).nombre || pid;
const colorEquipo = eq => (D.equipos[eq] || {}).color || "#cccccc";

// ---------- dibujo de la lente ----------
function circuloPiso(x, y, r) { return arcoPts(x, y, r, 0, 2 * Math.PI, 20); }

function dibujarCancha(ctx, vista) {
  ctx.lineWidth = 1.2; ctx.strokeStyle = "rgba(200,215,230,.45)";
  PISO.forEach(p => trazar(ctx, vista, p));
  ctx.lineWidth = 1.6; ctx.strokeStyle = "rgba(235,240,245,.8)";
  ARCOS.forEach(p => trazar(ctx, vista, p));
}

function dibujarJugador(ctx, vista, pid, s) {
  const eq = (D.jugadores[pid] || {}).equipo, col = colorEquipo(eq), relleno = s[4] === 1;
  const piso = [s[1], s[2], 0], cabeza = [s[1], s[2], PIN_M];
  const pc = proyectar(vista, cabeza), dist = camaraEn(vista.b, cabeza)[2];
  if (!pc) return;
  ctx.save();
  ctx.globalAlpha = relleno ? 0.45 : 1;
  ctx.strokeStyle = col; ctx.lineWidth = 1.2;
  if (relleno) ctx.setLineDash([3, 3]);
  trazar(ctx, vista, circuloPiso(s[1], s[2], 0.45));
  trazar(ctx, vista, [piso, cabeza]);
  ctx.setLineDash([]);
  const r = Math.max(3, Math.min(11, vista.fpx * 0.22 / dist));
  ctx.shadowColor = col; ctx.shadowBlur = relleno ? 0 : 14;
  ctx.beginPath(); ctx.arc(pc[0], pc[1], r, 0, 2 * Math.PI);
  if (relleno) { ctx.lineWidth = 1.5; ctx.stroke(); } else { ctx.fillStyle = col; ctx.fill(); }
  ctx.shadowBlur = 0;
  ctx.fillStyle = "#e6e7ea"; ctx.font = "11px ui-monospace, Menlo, monospace"; ctx.textAlign = "center";
  ctx.fillText(nombre(pid), pc[0], pc[1] - r - 5);
  ctx.restore();
}

function dibujarPelota(ctx, vista, s) {
  const z = s[3] && s[3] > 0 ? s[3] : 0, relleno = s[4] === 1;
  const p = [s[1], s[2], z], pc = proyectar(vista, p);
  if (!pc) return;
  ctx.save();
  ctx.fillStyle = "rgba(0,0,0,.65)"; ctx.strokeStyle = "rgba(0,0,0,.65)";
  ctx.beginPath();
  const sombra = circuloPiso(s[1], s[2], 0.22).map(q => proyectar(vista, q)).filter(Boolean);
  sombra.forEach((q, i) => i ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]));
  ctx.fill();
  if (z > 0) { ctx.strokeStyle = "rgba(255,138,61,.6)"; ctx.lineWidth = 1; trazar(ctx, vista, [[s[1], s[2], 0], p]); }
  const r = Math.max(3, Math.min(9, vista.fpx * 0.16 / camaraEn(vista.b, p)[2]));
  ctx.shadowColor = COLOR_PELOTA; ctx.shadowBlur = relleno ? 0 : 12;
  ctx.beginPath(); ctx.arc(pc[0], pc[1], r, 0, 2 * Math.PI);
  ctx.globalAlpha = relleno ? 0.6 : 1;
  if (relleno) { ctx.strokeStyle = COLOR_PELOTA; ctx.lineWidth = 1.6; ctx.stroke(); } else { ctx.fillStyle = COLOR_PELOTA; ctx.fill(); }
  ctx.restore();
}

function dibujarEstelas(ctx, vista, t, ids) {
  ctx.save(); ctx.lineWidth = 1.5; ctx.globalAlpha = 0.3;
  for (const pid of ids) {
    ctx.strokeStyle = colorEquipo((D.jugadores[pid] || {}).equipo);
    estela(pid, t).forEach(tramo => trazar(ctx, vista, tramo));
  }
  ctx.restore();
}

const IDS = Object.keys(D.jugadores);

function dibujarLente(t) {
  const cv = el("lente"), dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const vista = hacerVista(camara(), w, h);
  dibujarCancha(ctx, vista);
  const visibles = IDS.map(pid => [pid, muestra(pid, t)]).filter(([, s]) => s)
    .sort((a, b) => camaraEn(vista.b, [b[1][1], b[1][2], 0])[2] - camaraEn(vista.b, [a[1][1], a[1][2], 0])[2]);
  dibujarEstelas(ctx, vista, t, visibles.map(([pid]) => pid));
  visibles.forEach(([pid, s]) => dibujarJugador(ctx, vista, pid, s));
  const pelota = muestra(PELOTA, t);
  if (pelota) dibujarPelota(ctx, vista, pelota);
  return { jugadores: visibles.length, pelota: pelota ? (pelota[4] === 1 ? "rellenada" : "medida") : "sin dato" };
}

// ---------- cámara interactiva: presets, transición, órbita, zoom ----------
let presetActivo = "real";
let cam = copiar(PRESETS.real);
let transicion = null;
function copiar(c) {
  return { ...c, eye: c.eye.slice(), target: c.target.slice(), up: c.up.slice(),
           pesoLente: c.pesoLente ?? (c.lente ? 1 : 0) };
}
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
function irA(nombreP) {
  presetActivo = nombreP;
  transicion = { de: copiar(camara()), a: copiar(PRESETS[nombreP]), t0: performance.now() };
  document.querySelectorAll("#presets button").forEach(b => b.classList.toggle("activo", b.dataset.p === nombreP));
}
const CENTRO = [L / 2, W / 2, 0];
function girarZ(p, ang) {
  const c = Math.cos(ang), s = Math.sin(ang), d = sub(p, CENTRO);
  return [CENTRO[0] + c * d[0] - s * d[1], CENTRO[1] + s * d[0] + c * d[1], p[2]];
}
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
  // Casi cenital: "arriba" en pantalla = hacia el lado opuesto al ojo (continuo con [0,0,1] al bajar).
  cam = { ...cam, eye, target, up: elev > 1.4 ? unit([-Math.cos(az), -Math.sin(az), 0]) : [0, 0, 1] };
}
function zoom(delta) {
  transicion = null;
  const o = sub(cam.eye, cam.target), r = len(o), r2 = Math.max(4, Math.min(140, r * Math.exp(delta * 0.001)));
  cam = { ...cam, eye: add(cam.target, mul(o, r2 / r)) };
}
function conectarLente() {
  const cv = el("lente");
  let arr = null;
  cv.addEventListener("pointerdown", e => { arr = [e.clientX, e.clientY]; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener("pointermove", e => { if (!arr) return; orbitar(e.clientX - arr[0], e.clientY - arr[1]); arr = [e.clientX, e.clientY]; });
  cv.addEventListener("pointerup", () => { arr = null; });
  cv.addEventListener("wheel", e => { e.preventDefault(); zoom(e.deltaY); }, { passive: false });
  cv.addEventListener("dblclick", () => irA(presetActivo));
  document.querySelectorAll("#presets button").forEach(b => b.addEventListener("click", () => irA(b.dataset.p)));
}

// ---------- textos de jugadas ----------
function describir(ev) {
  const quien = ev.player ? nombre(ev.player) : ((D.equipos[ev.team] || {}).nombre || "");
  if (ev.type === "goal" && ev.own_goal) return (ev.reviewed ? "Gol en contra" : "Posible gol en contra") + " · " + quien;
  if (ev.type === "goal") return (ev.reviewed ? "¡GOL! " : "Posible gol · ") + quien;
  const verbo = VERBOS[ev.type] || ev.type;
  let extra = "";
  if (ev.type === "shot" && ev.on_target === true) extra = " al arco";
  if (ev.type === "pass" && ev.success === false) extra = " (no llega)";
  return quien + " " + verbo + extra;
}
function subtitulo(t) {
  let mejor = null;
  for (const ev of D.eventos) {
    if (ev.t > t) break;
    if (t - ev.t <= VENTANA_S && (!mejor || ev.t > mejor.t || ev.type === "goal")) mejor = ev;
  }
  return mejor ? (mejor.type === "goal" ? describir(mejor) : describir(mejor) + "…") : null;
}

// ---------- mapa de remates (cenital ortográfico, misma orientación que el video) ----------
let filtro = "";
function proyectorMapa(cv) {
  const b = base(PRESETS.cenital);
  const uv = p => { const c = aCal(p); return [dot(b.der, c), dot(b.abajo, c)]; };
  const esquinas = [[-1.5, -1, 0], [L + 1.5, -1, 0], [L + 1.5, W + 1, 0], [-1.5, W + 1, 0]].map(uv);
  const us = esquinas.map(q => q[0]), vs = esquinas.map(q => q[1]);
  const u0 = Math.min(...us), v0 = Math.min(...vs), du = Math.max(...us) - u0, dv = Math.max(...vs) - v0;
  const w = cv.clientWidth, h = w * dv / du, k = w / du;
  return { w, h, p: q => { const a = uv(q); return [(a[0] - u0) * k, (a[1] - v0) * k]; }, k };
}
function flecha(ctx, a, b) {
  const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
  ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]);
  ctx.moveTo(b[0], b[1]); ctx.lineTo(b[0] - 8 * Math.cos(ang - 0.4), b[1] - 8 * Math.sin(ang - 0.4));
  ctx.moveTo(b[0], b[1]); ctx.lineTo(b[0] - 8 * Math.cos(ang + 0.4), b[1] - 8 * Math.sin(ang + 0.4));
  ctx.stroke();
}
function trazar2d(ctx, m, pts) { ctx.beginPath(); pts.forEach((q, i) => { const s = m.p(q); i ? ctx.lineTo(s[0], s[1]) : ctx.moveTo(s[0], s[1]); }); ctx.stroke(); }
function dibujarMapa() {
  const cv = el("mapa"), dpr = window.devicePixelRatio || 1, m = proyectorMapa(cv);
  cv.style.height = m.h + "px"; cv.width = Math.round(m.w * dpr); cv.height = Math.round(m.h * dpr);
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.strokeStyle = "rgba(200,215,230,.4)"; ctx.lineWidth = 1;
  PISO.forEach(p => trazar2d(ctx, m, p));
  ctx.strokeStyle = "rgba(235,240,245,.8)"; ctx.lineWidth = 2;
  ARCOS.forEach(p => trazar2d(ctx, m, p.map(q => [q[0], q[1], 0])));
  const evs = D.eventos.filter(e => (e.type === "shot" || e.type === "goal") && (!filtro || e.team === filtro));
  for (const ev of evs) {
    if (ev.x_m == null || ev.y_m == null) continue;
    const col = colorEquipo(ev.team), a = m.p([ev.x_m, ev.y_m, 0]);
    ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1.5;
    if (ev.x_to_m != null && ev.y_to_m != null) flecha(ctx, a, m.p([ev.x_to_m, ev.y_to_m, 0]));
    ctx.beginPath(); ctx.arc(a[0], a[1], 6, 0, 2 * Math.PI);
    if (ev.type === "goal") { ctx.shadowColor = col; ctx.shadowBlur = 10; ctx.fill(); ctx.shadowBlur = 0; } else ctx.stroke();
  }
  const remates = evs.filter(e => e.type === "shot");
  el("resumen").textContent = "Remates " + remates.length + " · al arco " + remates.filter(e => e.on_target === true).length +
    " · goles " + evs.filter(e => e.type === "goal").length;
}
function conectarFiltros() {
  const cont = el("filtros");
  for (const id of Object.keys(D.equipos)) {
    const b = document.createElement("button"); b.dataset.f = id; b.textContent = D.equipos[id].nombre; cont.appendChild(b);
  }
  cont.querySelectorAll("button").forEach(b => b.addEventListener("click", () => {
    filtro = b.dataset.f; cont.querySelectorAll("button").forEach(x => x.classList.toggle("activo", x === b)); dibujarMapa();
  }));
}

// ---------- lista de jugadas ----------
function armarJugadas() {
  const ul = el("jugadas"), video = el("video");
  for (const ev of D.eventos) {
    const li = document.createElement("li"), b = document.createElement("button");
    b.className = "jugada";
    const t = document.createElement("span"); t.className = "mono"; t.textContent = ev.t.toFixed(1) + " s";
    const p = document.createElement("span"); p.className = "punto"; p.style.background = colorEquipo(ev.team);
    const d = document.createElement("span"); d.textContent = describir(ev);
    const g = document.createElement("span"); g.className = "badge " + (ev.reviewed ? "ok" : "no"); g.textContent = ev.reviewed ? "Revisada" : "Sin verificar";
    b.append(t, p, d, g);
    const tVideo = ev.t - D.camara.offset_s;
    const habilitar = () => { b.disabled = tVideo < 0 || tVideo >= video.duration; };
    habilitar(); video.addEventListener("loadedmetadata", habilitar, { once: true });
    b.addEventListener("click", () => { video.currentTime = Math.max(0, tVideo - 3); video.play().catch(() => {}); });
    li.appendChild(b); ul.appendChild(li);
  }
}

// ---------- arranque ----------
function encabezado() {
  el("titulo").textContent = D.titulo; el("marcador").textContent = D.marcador; el("nota").textContent = D.nota;
  el("fuente").textContent = D.camara.id || "Cámara del video";
  el("leyenda").innerHTML = "";
  for (const id of Object.keys(D.equipos)) {
    const s = document.createElement("span"), i = document.createElement("i");
    i.style.background = D.equipos[id].color; s.append(i, D.equipos[id].nombre); el("leyenda").appendChild(s);
  }
  const s = document.createElement("span"), i = document.createElement("i");
  i.style.background = COLOR_PELOTA; s.append(i, "Pelota (altura medida cuando existe)"); el("leyenda").appendChild(s);
}
function bucle() {
  const t = (el("video").currentTime || 0) + D.camara.offset_s;
  const info = dibujarLente(t);
  el("estado").textContent = "t " + t.toFixed(1) + " s · " + info.jugadores + " jugadores · pelota: " + info.pelota;
  const sub_ = subtitulo(t), chip = el("chip");
  if (sub_) { chip.innerHTML = "<b>cc</b>"; chip.appendChild(document.createTextNode(sub_)); chip.style.display = "block"; }
  else chip.style.display = "none";
  requestAnimationFrame(bucle);
}
window.LENTE = { D, PRESETS, hacerVista, proyectar, muestra, irA };
encabezado(); conectarLente(); conectarFiltros(); armarJugadas(); dibujarMapa();
const reproductor = el("video");
reproductor.addEventListener("error", () => { el("error-video").hidden = false; });
reproductor.addEventListener("canplay", () => { el("error-video").hidden = true; });
el("error-video").hidden = !reproductor.error;
window.addEventListener("resize", dibujarMapa);
requestAnimationFrame(bucle);
</script>
</body>
</html>
"""


if __name__ == "__main__":
    sys.exit(main())
