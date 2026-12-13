#!/usr/bin/env python3
"""Exportador por jugador para match.json de NitoMatch (formato nitomatch.match 0.8, fútbol).

Genera estadísticas, selección de jugadas, clips y resúmenes por jugador a partir del video de una cámara.
Con varias cámaras (match.sources con más de una), cada jugada sale de la cámara más cercana a la jugada.
Solo usa la biblioteca estándar de Python (y lente.py de este repo), más ffmpeg y ffprobe en PATH.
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
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import lente

FORMATO = "nitomatch.match"
VERSION_MAYOR_MENOR = "0.8"
DEPORTE = "football"
ANTES_S = 11.0
DESPUES_S = 7.0
SEPARACION_S = 7.0
PRIORIDAD = {"gol": 0, "asistencia": 1, "atajada": 2, "remate": 3, "recuperacion": 4}
CATEGORIA_POR_TIPO = {"save": "atajada", "shot": "remate", "interception": "recuperacion"}
ESTADISTICAS = [
    "time_seen_s", "distance_m", "top_speed_kmh", "sprints", "goals", "assists", "saves", "shots",
    "shots_on_target", "passes", "passes_completed", "interceptions",
]
ETIQUETAS = {
    "time_seen_s": "Tiempo visible (s)", "distance_m": "Distancia (m)", "top_speed_kmh": "Vel. máx. (km/h)",
    "sprints": "Sprints", "goals": "Goles", "assists": "Asistencias", "saves": "Atajadas", "shots": "Remates",
    "shots_on_target": "Remates al arco", "passes": "Pases", "passes_completed": "Pases completados",
    "interceptions": "Recuperaciones", "pct_pases": "% pases",
}
COLUMNAS_CSV = ["id", "nombre", "numero", "equipo", *ESTADISTICAS, "pct_pases", "jugadas", "cancha_estimada"]
CODIFICACION = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"]
PAR_PIXELES = "pad=ceil(iw/2)*2:ceil(ih/2)*2"
# Clips de varias cámaras en un mismo resumen: mismo timescale y audio para que el concat no falle.
NORMALIZACION = ["-video_track_timescale", "90000", "-ar", "48000", "-ac", "2"]
# Pista muda para los clips de una cámara sin audio cuando el resumen mezcla con otra que sí tiene.
SILENCIO = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]


class ErrorDatos(ValueError):
    """Error de datos de entrada o de salida, con mensaje para el usuario."""


# ---------- validación ----------

def _version_valida(version: object) -> bool:
    if isinstance(version, bool) or not isinstance(version, (str, int, float)):
        return False
    return re.fullmatch(r"0\.8(\.\d+)?", str(version)) is not None


def _ids_jugadores(doc: dict) -> list[str]:
    jugadores = doc.get("players")
    if not isinstance(jugadores, list):
        raise ErrorDatos("El campo 'players' falta o no es una lista.")
    ids = [p.get("id") if isinstance(p, dict) else None for p in jugadores]
    if any(not isinstance(i, str) or not i for i in ids):
        raise ErrorDatos("Hay jugadores sin 'id' de texto en 'players'.")
    repetidos = sorted({i for i in ids if ids.count(i) > 1})
    if repetidos:
        raise ErrorDatos(f"IDs de jugador repetidos en 'players': {repetidos}.")
    return ids


def _validar_documento(doc: object) -> None:
    if not isinstance(doc, dict):
        raise ErrorDatos("match.json no contiene un objeto JSON.")
    if doc.get("format") != FORMATO:
        raise ErrorDatos(f"Formato no soportado: {doc.get('format')!r} (se espera '{FORMATO}').")
    if not _version_valida(doc.get("version")):
        raise ErrorDatos(f"Versión no soportada: {doc.get('version')!r} (se espera {VERSION_MAYOR_MENOR}).")
    if doc.get("sport") != DEPORTE:
        raise ErrorDatos(f"Deporte no soportado: {doc.get('sport')!r} (se espera '{DEPORTE}').")
    if not isinstance(doc.get("events", []), list):
        raise ErrorDatos("El campo 'events' no es una lista.")
    _ids_jugadores(doc)


def validar(doc: object, camara: str) -> float:
    """Valida el documento y devuelve offset_s de la cámara."""
    offsets = validar_varias(doc)
    if len(offsets) != 1:
        raise ErrorDatos(f"match.sources tiene {len(offsets)} cámaras {list(offsets)}: pasá --video CAM=RUTA y "
                         "--calib CAM=RUTA por cada una.")
    if camara not in offsets:
        raise ErrorDatos(f"La cámara '{camara}' no coincide con match.sources ('{next(iter(offsets))}').")
    return offsets[camara]


def _offset_valido(fuente: dict, camara: str) -> float:
    offset = fuente.get("offset_s", 0.0)
    if not isinstance(offset, (int, float)) or isinstance(offset, bool) or not math.isfinite(offset):
        raise ErrorDatos(f"offset_s inválido en la cámara '{camara}': {offset!r}.")
    return float(offset)


def validar_varias(doc: object) -> dict[str, float]:
    """Valida el documento y devuelve {cámara: offset_s} en el orden de match.sources."""
    _validar_documento(doc)
    fuentes = (doc.get("match") or {}).get("sources")
    if not isinstance(fuentes, list) or not fuentes:
        raise ErrorDatos("match.sources está vacío: no se sabe a qué cámara corresponden los tiempos.")
    offsets: dict[str, float] = {}
    for fuente in fuentes:
        camara = fuente.get("camera") if isinstance(fuente, dict) else None
        if not isinstance(camara, str) or not camara:
            raise ErrorDatos(f"Hay una fuente sin 'camera' en match.sources: {fuente!r}.")
        if camara in offsets:
            raise ErrorDatos(f"La cámara '{camara}' aparece dos veces en match.sources.")
        offsets = {**offsets, camara: _offset_valido(fuente, camara)}
    return offsets


def _comprobar_camaras(esperadas: list[str], dadas: dict, que: str, opcion: str) -> None:
    faltan = [c for c in esperadas if c not in dadas]
    if faltan:
        raise ErrorDatos(f"Falta {que} de {', '.join(faltan)}: pasá {opcion} CAM=RUTA por cada cámara de "
                         f"match.sources ({', '.join(esperadas)}).")
    sobran = [c for c in dadas if c not in esperadas]
    if sobran:
        raise ErrorDatos(f"{opcion} trae {', '.join(sobran)}, que no está en match.sources "
                         f"({', '.join(esperadas)}).")


# ---------- elección de cámara ----------

def centros_camaras(modelos: dict[str, dict]) -> dict[str, tuple[float, float]]:
    """{cámara: (x, y)} del centro óptico C = -R^T t de cada calibración, en el plano de la cancha."""
    centros: dict[str, tuple[float, float]] = {}
    for camara, modelo in modelos.items():
        try:
            valido = lente.validar_modelo({"model": modelo})
        except lente.ErrorLente as error:
            raise ErrorDatos(f"Cámara '{camara}': {error}") from error
        centro = lente.centro_camara(valido["rotation"], valido["translation"])
        centros = {**centros, camara: (centro[0], centro[1])}
    return centros


def _posicion(evento: dict) -> tuple[float, float] | None:
    x, y = evento.get("x_m"), evento.get("y_m")
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (x, y)):
        return float(x), float(y)
    return None


def elegir_camara(evento: dict, centros: dict[str, tuple[float, float]]) -> str:
    """La cámara más cercana a la jugada en el plano (x, y). Sin posición o en empate: la primera de centros."""
    orden = list(centros)
    posicion = _posicion(evento)
    if posicion is None:
        return orden[0]
    return min(orden, key=lambda c: math.hypot(centros[c][0] - posicion[0], centros[c][1] - posicion[1]))


# ---------- candidatos y pendientes ----------

def _pendiente(evento: dict, t_video: float | None, motivo: str, jugador: object = None,
               rol: str | None = None) -> dict:
    return {"t": evento.get("t"), "t_video": t_video, "tipo": evento.get("type"),
            "jugador": evento.get("player") if rol is None else jugador, "rol": rol, "motivo": motivo,
            "reviewed": evento.get("reviewed") is True}


def _candidato(jugador: str, categoria: str, evento: dict, t_video: float) -> dict:
    return {"jugador": jugador, "categoria": categoria, "tipo": evento["type"], "t": float(evento["t"]),
            "t_video": t_video, "reviewed": evento.get("reviewed") is True}


def _actores(evento: dict) -> list[tuple[str, object, str]]:
    """(categoría, id referido, motivo si falta) de cada actor que genera highlight."""
    if evento.get("type") == "goal":
        actores = [("gol", evento.get("player"), "gol sin autor")]
        if evento.get("assist") is not None:
            actores.append(("asistencia", evento.get("assist"), "asistencia sin autor"))
        return actores
    categoria = CATEGORIA_POR_TIPO.get(evento.get("type"))
    return [(categoria, evento.get("player"), f"{categoria} sin jugador")] if categoria else []


def _clasificar(evento: dict, offset: float, duracion: float, ids: set[str]) -> tuple[list[dict], list[dict]]:
    actores = _actores(evento)
    if not actores:
        return [], []
    t = evento.get("t")
    if not isinstance(t, (int, float)) or isinstance(t, bool):
        return [], [_pendiente(evento, None, "evento sin tiempo válido")]
    t_video = round(float(t) - offset, 3)
    if evento.get("type") == "goal" and evento.get("own_goal"):
        return [], [_pendiente(evento, t_video, "gol en contra: no es highlight positivo, revisar")]
    if not 0.0 <= t_video <= duracion:
        return [], [_pendiente(evento, t_video, f"fuera del video (t_video={t_video} s, duración {duracion} s)")]
    candidatos, pendientes = [], []
    for categoria, actor, motivo in actores:
        if actor is None:
            pendientes.append(_pendiente(evento, t_video, motivo, None, categoria))
        elif actor not in ids:
            pendientes.append(_pendiente(evento, t_video, f"{categoria}: jugador inexistente en players: {actor}",
                                         actor, categoria))
        else:
            candidatos.append(_candidato(actor, categoria, evento, t_video))
    return candidatos, pendientes


def _seleccionar(candidatos: list[dict], top: int) -> list[dict]:
    ordenados = sorted(candidatos, key=lambda c: (PRIORIDAD[c["categoria"]], not c["reviewed"], c["t"]))
    elegidos: list[dict] = []
    for candidato in ordenados:
        if len(elegidos) >= top:
            break
        if all(abs(candidato["t"] - e["t"]) >= SEPARACION_S for e in elegidos):
            elegidos.append(candidato)
    return sorted(elegidos, key=lambda c: c["t"])


def _jugada(candidato: dict, numero: int, duracion: float) -> dict:
    t_video = candidato["t_video"]
    camara = {"camara": candidato["camara"]} if "camara" in candidato else {}
    return {
        "t": candidato["t"], "t_video": t_video, **camara, "categoria": candidato["categoria"],
        "tipo": candidato["tipo"],
        "reviewed": candidato["reviewed"],
        "inicio": round(max(0.0, t_video - ANTES_S), 3), "fin": round(min(duracion, t_video + DESPUES_S), 3),
        "archivo": f"{numero:02d}_{candidato['categoria']}_{int(t_video)}s.mp4",
    }


# ---------- estadísticas y fichas ----------

def _pct_pases(stats: dict) -> float | None:
    pases, completados = stats.get("passes"), stats.get("passes_completed")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (pases, completados)):
        return None
    if pases <= 0:
        return None
    return round(100.0 * completados / pases, 1)


def _estadisticas(jugador: dict) -> dict:
    stats = jugador.get("stats") if isinstance(jugador.get("stats"), dict) else {}
    extra = {k: v for k, v in stats.items() if k not in ESTADISTICAS}
    return {**{k: stats.get(k) for k in ESTADISTICAS}, **extra, "pct_pases": _pct_pases(stats)}


def _carpetas(ids: list[str]) -> dict[str, str]:
    usadas: set[str] = set()
    salida = {}
    for pid in ids:
        base = re.sub(r"[^A-Za-z0-9_-]+", "_", pid).strip("_") or "jugador"
        nombre, n = base, 2
        while nombre.lower() in usadas:
            nombre, n = f"{base}_{n}", n + 1
        usadas.add(nombre.lower())
        salida[pid] = nombre
    return salida


def _ficha(jugador: dict, carpeta: str, jugadas: list[dict], cancha_estimada: bool | None) -> dict:
    return {
        "id": jugador["id"], "nombre": jugador.get("name"), "numero": jugador.get("number"),
        "equipo": jugador.get("team"), "carpeta": carpeta, "cancha_estimada": cancha_estimada,
        "estadisticas": _estadisticas(jugador), "jugadas": jugadas,
        "resumen": "resumen.mp4" if jugadas else None,
    }


def _validar_top(top: int) -> None:
    if top < 1:
        raise ErrorDatos("--top debe ser 1 o más.")


def _cancha_estimada(doc: dict) -> bool | None:
    cancha = ((doc.get("match") or {}).get("pitch") or {}).get("size_estimated")
    return cancha if isinstance(cancha, bool) else None


def _fichas(doc: dict, candidatos: list[dict], top: int, duracion_de: Callable[[dict], float],
            cancha: bool | None) -> list[dict]:
    carpetas = _carpetas(_ids_jugadores(doc))
    jugadores = []
    for jugador in doc["players"]:
        propios = _seleccionar([c for c in candidatos if c["jugador"] == jugador["id"]], top)
        jugadas = [_jugada(c, n, duracion_de(c)) for n, c in enumerate(propios, start=1)]
        jugadores.append(_ficha(jugador, carpetas[jugador["id"]], jugadas, cancha))
    return jugadores


def _ordenar_pendientes(pendientes: list[dict]) -> list[dict]:
    return sorted(pendientes, key=lambda p: (p["t_video"] is None, p["t_video"] or 0.0))


def _ordenar_por_partido(pendientes: list[dict]) -> list[dict]:
    """Con varias cámaras cada t_video tiene su propio offset: se ordena por el tiempo del partido."""
    def clave(p: dict) -> tuple[bool, float]:
        t = p["t"]
        valido = isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t)
        return not valido, float(t) if valido else 0.0
    return sorted(pendientes, key=clave)


def preparar(doc: dict, duracion: float, camara: str = "cam1", top: int = 3) -> dict:
    """Selección de jugadas y estadísticas por jugador, sin tocar archivos."""
    offset = validar(doc, camara)
    _validar_top(top)
    ids = _ids_jugadores(doc)
    candidatos: list[dict] = []
    pendientes: list[dict] = []
    for evento in doc.get("events", []):
        if isinstance(evento, dict):
            nuevos, faltan = _clasificar(evento, offset, float(duracion), set(ids))
            candidatos += nuevos
            pendientes += faltan
    cancha = _cancha_estimada(doc)
    jugadores = _fichas(doc, candidatos, top, lambda _c: float(duracion), cancha)
    return {"camara": camara, "offset_s": offset, "duracion_s": float(duracion), "top": top,
            "cancha_estimada": cancha, "jugadores": jugadores, "pendientes": _ordenar_pendientes(pendientes)}


def preparar_varias(doc: dict, duraciones: dict[str, float], modelos: dict[str, dict], top: int = 3) -> dict:
    """Como preparar, con varias cámaras: cada jugada usa la cámara más cercana, con su offset y su duración."""
    offsets = validar_varias(doc)
    _comprobar_camaras(list(offsets), duraciones, "el video", "--video")
    _comprobar_camaras(list(offsets), modelos, "la calibración", "--calib")
    _validar_top(top)
    calculados = centros_camaras(modelos)
    centros = {c: calculados[c] for c in offsets}
    ids = set(_ids_jugadores(doc))
    candidatos: list[dict] = []
    pendientes: list[dict] = []
    for evento in doc.get("events", []):
        if isinstance(evento, dict):
            camara = elegir_camara(evento, centros)
            nuevos, faltan = _clasificar(evento, offsets[camara], float(duraciones[camara]), ids)
            candidatos += [{**c, "camara": camara} for c in nuevos]
            pendientes += [{**p, "camara": camara} for p in faltan]
    cancha = _cancha_estimada(doc)
    jugadores = _fichas(doc, candidatos, top, lambda c: float(duraciones[c["camara"]]), cancha)
    camaras = {c: {"offset_s": offsets[c], "duracion_s": float(duraciones[c]),
                   "centro_xy": [round(v, 3) for v in centros[c]]} for c in offsets}
    return {"camaras": camaras, "top": top, "cancha_estimada": cancha, "jugadores": jugadores,
            "pendientes": _ordenar_por_partido(pendientes)}


def sin_videos(resultado: dict) -> dict:
    """Copia del resultado sin referencias a MP4 (modo --solo-datos)."""
    jugadores = [{**j, "resumen": None, "jugadas": [{**x, "archivo": None} for x in j["jugadas"]]}
                 for j in resultado["jugadores"]]
    return {**resultado, "jugadores": jugadores}


# ---------- salidas de texto ----------

def json_texto(datos: object) -> str:
    return json.dumps(datos, ensure_ascii=False, indent=2) + "\n"


def _celda(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "true" if valor else "false"
    return str(valor)


def csv_estadisticas(resultado: dict) -> str:
    buffer = io.StringIO()
    escritor = csv.writer(buffer, lineterminator="\n")
    escritor.writerow(COLUMNAS_CSV)
    for j in resultado["jugadores"]:
        fila = [j["id"], j["nombre"], j["numero"], j["equipo"],
                *(j["estadisticas"][k] for k in [*ESTADISTICAS, "pct_pases"]), len(j["jugadas"]),
                resultado["cancha_estimada"]]
        escritor.writerow([_celda(v) for v in fila])
    return buffer.getvalue()


def _enlace(carpeta: str, archivo: str, texto: str) -> str:
    destino = html.escape(f"{quote(carpeta)}/{quote(archivo)}", quote=True)
    etiqueta = html.escape(texto)
    descarga = html.escape(f"Descargar {texto}", quote=True)
    return f'<a href="{destino}">{etiqueta}</a> · <a href="{destino}" download aria-label="{descarga}">Descargar</a>'


def _nombre_visible(j: dict) -> str:
    return j["nombre"] or j["id"]


def _tabla_estadisticas(resultado: dict) -> str:
    claves = [*ESTADISTICAS, "pct_pases"]
    cabecera = "".join(f"<th>{html.escape(ETIQUETAS[k])}</th>" for k in claves)
    filas = []
    for j in resultado["jugadores"]:
        celdas = "".join(f"<td>{html.escape(_celda(j['estadisticas'][k])) or 's/d'}</td>" for k in claves)
        enlace = f'<a href="#jugador-{quote(j["carpeta"])}">{html.escape(_nombre_visible(j))}</a>'
        filas.append(f"<tr><td>{enlace}</td><td>{html.escape(j['id'])}</td>"
                     f"<td>{html.escape(_celda(j['equipo']))}</td>{celdas}</tr>")
    return ('<div class="tabla" tabindex="0" role="region" aria-label="Estadísticas por jugador">'
            f"<table><thead><tr><th>Jugador</th><th>ID</th><th>Equipo</th>{cabecera}</tr></thead>"
            f"<tbody>{''.join(filas)}</tbody></table></div>")


def _lista_jugadas(j: dict, render: bool) -> str:
    items = []
    for x in j["jugadas"]:
        camara = f" · {x['camara']}" if "camara" in x else ""
        estado = "evento revisado" if x["reviewed"] else "sin verificar"
        texto = f"{x['categoria']}{camara} · {x['t_video']:.1f} s ({estado})"
        items.append(f"<li>{_enlace(j['carpeta'], x['archivo'], texto) if render else html.escape(texto)}</li>")
    resumen = f"<p>{_enlace(j['carpeta'], 'resumen.mp4', 'Resumen')}</p>" if render and j["jugadas"] else ""
    cuerpo = f"<ol>{''.join(items)}</ol>" if items else "<p>Sin jugadas destacadas.</p>"
    return (f'<section id="jugador-{html.escape(j["carpeta"], quote=True)}"><h3>{html.escape(_nombre_visible(j))} '
            f"({html.escape(j['id'])})</h3>{resumen}{cuerpo}</section>")


def _lista_pendientes(pendientes: list[dict]) -> str:
    if not pendientes:
        return "<p>Sin pendientes.</p>"
    items = "".join(f"<li>{html.escape(_celda(p['t_video']))} s · "
                    f"{html.escape(p['camara']) + ' · ' if p.get('camara') else ''}{html.escape(_celda(p['tipo']))}: "
                    f"{html.escape(p['motivo'])}{' (evento revisado)' if p.get('reviewed') else ''}</li>" for p in pendientes)
    return f"<ul>{items}</ul>"


def _texto_camaras(resultado: dict) -> str:
    if "camaras" in resultado:
        nombres = ", ".join(resultado["camaras"])
        return f"Cámaras {html.escape(nombres)} (cada jugada usa la más cercana a la jugada)"
    return f"Cámara {html.escape(resultado['camara'])}"


def html_indice(resultado: dict, render: bool) -> str:
    cancha = {True: "estimada (distancias y velocidades aproximadas)", False: "medida", None: "sin dato"}
    secciones = "".join(_lista_jugadas(j, render) for j in resultado["jugadores"])
    return (
        '<!doctype html><html lang="es-AR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Jugadores</title>'
        "<style>body{font-family:sans-serif;margin:clamp(1rem,4vw,2rem)}.tabla{overflow:auto}table{border-collapse:collapse}"
        "td,th{border:1px solid #ccc;padding:4px 8px;text-align:right}</style></head><body>"
        f"<h1>Estadísticas por jugador</h1><p>{_texto_camaras(resultado)}. "
        f"Cancha: {cancha[resultado['cancha_estimada']]}. Celdas vacías: dato no disponible.</p>"
        '<p><a href="estadisticas.csv" download>Descargar estadísticas (CSV)</a></p>'
        f"{_tabla_estadisticas(resultado)}<h2>Jugadas por jugador</h2>"
        "<p>La marca «evento revisado» se refiere a la jugada. El autor y la asistencia pueden ser inferidos.</p>"
        f"{secciones}"
        f"<h2>Jugadas pendientes</h2>{_lista_pendientes(resultado['pendientes'])}</body></html>\n"
    )


# ---------- ffmpeg ----------

def _ejecutar(args: list[str]) -> str:
    try:
        proceso = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except FileNotFoundError as error:
        raise ErrorDatos(f"No se encontró '{args[0]}' en PATH.") from error
    if proceso.returncode != 0:
        raise ErrorDatos(f"{args[0]} falló ({proceso.returncode}): {proceso.stderr.strip()[-800:]}")
    return proceso.stdout


def duracion_video(video: Path) -> float:
    if not video.is_file():
        raise ErrorDatos(f"No se encontró el video: {video}")
    salida = _ejecutar(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", str(video)])
    try:
        return float(salida.strip())
    except ValueError as error:
        raise ErrorDatos(f"ffprobe no informó la duración de {video}.") from error


def sondear_video(video: Path) -> dict:
    """{'resolucion': (ancho, alto), 'fps': '12/1', 'audio': bool} del primer stream de video."""
    salida = _ejecutar(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate",
                        "-of", "json", str(video)])
    try:
        streams = json.loads(salida)["streams"]
        imagen = next(s for s in streams if s.get("codec_type") == "video")
        resolucion = (int(imagen["width"]), int(imagen["height"]))
        fps = str(imagen["r_frame_rate"])
        if Fraction(fps) <= 0:
            raise ValueError(fps)
    except (ValueError, KeyError, TypeError, StopIteration, ZeroDivisionError) as error:
        raise ErrorDatos(f"ffprobe no informó resolución y fps de {video}.") from error
    return {"resolucion": resolucion, "fps": fps, "audio": any(s.get("codec_type") == "audio" for s in streams)}


def _ejecutar_ffmpeg(args: list[str], salida: Path) -> None:
    try:
        _ejecutar(args)
    except ErrorDatos:
        salida.unlink(missing_ok=True)
        raise


def cortar_clip(video: Path, inicio: float, fin: float, salida: Path, filtro: str = PAR_PIXELES,
                extra: tuple[str, ...] = (), silencio: bool = False) -> None:
    """silencio: agrega una pista muda (para un video sin audio que se concatena con otros que tienen)."""
    audio = [*SILENCIO, "-t", f"{fin - inicio:.3f}", "-map", "0:v:0", "-map", "1:a:0"] if silencio else \
        ["-t", f"{fin - inicio:.3f}", "-map", "0:v:0", "-map", "0:a:0?"]
    _ejecutar_ffmpeg(["ffmpeg", "-v", "error", "-n", "-ss", f"{inicio:.3f}", "-i", str(video), *audio,
                      "-vf", filtro, *CODIFICACION, *extra, str(salida)], salida)


def filtro_normalizado(ancho: int, alto: int) -> str:
    """Escala sin deformar y completa con bandas hasta ancho x alto (pares), con píxel cuadrado."""
    return (f"scale={ancho}:{alto}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"pad={ancho}:{alto}:(ow-iw)/2:(oh-ih)/2,setsar=1")


def _caja(resoluciones: set[tuple[int, int]]) -> tuple[int, int]:
    """La resolución común: el ancho y el alto máximos, redondeados a par."""
    ancho = max(r[0] for r in resoluciones)
    alto = max(r[1] for r in resoluciones)
    return ancho + ancho % 2, alto + alto % 2


def concatenar(clips: list[Path], salida: Path) -> None:
    if len(clips) == 1:
        with clips[0].open("rb") as clip, salida.open("xb") as resumen:
            shutil.copyfileobj(clip, resumen)
        return
    lista = salida.parent / "_lista_concat.txt"
    lista.write_text("".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
    try:
        _ejecutar_ffmpeg(["ffmpeg", "-v", "error", "-n", "-f", "concat", "-safe", "0", "-i", str(lista),
                          "-map", "0:v:0", "-map", "0:a:0?", *CODIFICACION, str(salida)], salida)
    finally:
        lista.unlink(missing_ok=True)


# ---------- exportación ----------

def _comprobar_destino(destino: Path) -> None:
    if destino.exists() and (not destino.is_dir() or any(destino.iterdir())):
        raise ErrorDatos(f"La carpeta de salida ya existe y no está vacía: {destino}. Usá una carpeta nueva.")


def _renderizar(video: Path, destino: Path, jugador: dict) -> int:
    carpeta = destino / jugador["carpeta"]
    clips = [carpeta / x["archivo"] for x in jugador["jugadas"]]
    for jugada, clip in zip(jugador["jugadas"], clips):
        cortar_clip(video, jugada["inicio"], jugada["fin"], clip)
    if clips:
        concatenar(clips, carpeta / "resumen.mp4")
    return len(clips)


def _renderizar_varias(videos: dict[str, Path], sondeos: dict[str, dict], destino: Path, jugador: dict) -> int:
    """Si las jugadas vienen de cámaras distintas, normaliza resolución, fps, timescale y audio para el concat."""
    carpeta = destino / jugador["carpeta"]
    clips = [carpeta / x["archivo"] for x in jugador["jugadas"]]
    camaras = {x["camara"] for x in jugador["jugadas"]}
    mezcla = len(camaras) > 1
    filtro, extra, con_audio = PAR_PIXELES, (), False
    if mezcla:
        fps = max((sondeos[c]["fps"] for c in sorted(camaras)), key=Fraction)
        filtro = f"{filtro_normalizado(*_caja({sondeos[c]['resolucion'] for c in camaras}))},fps={fps}"
        extra, con_audio = tuple(NORMALIZACION), any(sondeos[c]["audio"] for c in camaras)
    for jugada, clip in zip(jugador["jugadas"], clips):
        silencio = con_audio and not sondeos[jugada["camara"]]["audio"]
        cortar_clip(videos[jugada["camara"]], jugada["inicio"], jugada["fin"], clip, filtro, extra, silencio)
    if clips:
        concatenar(clips, carpeta / "resumen.mp4")
    return len(clips)


def _escribir(destino: Path, resultado: dict, render: bool, origen: dict,
              renderizar: Callable[[Path, dict], int]) -> dict:
    destino.mkdir(parents=True, exist_ok=True)
    for jugador in resultado["jugadores"]:
        (destino / jugador["carpeta"]).mkdir()
        (destino / jugador["carpeta"] / "ficha.json").write_text(json_texto(jugador), encoding="utf-8")
    clips = sum(renderizar(destino, j) for j in resultado["jugadores"]) if render else 0
    (destino / "seleccion.json").write_text(json_texto({**resultado, **origen}), encoding="utf-8")
    (destino / "estadisticas.csv").write_text(csv_estadisticas(resultado), encoding="utf-8")
    (destino / "index.html").write_text(html_indice(resultado, render), encoding="utf-8")
    return {"destino": str(destino), "jugadores": len(resultado["jugadores"]), "clips": clips,
            "pendientes": len(resultado["pendientes"])}


def exportar(doc: dict, video: Path, destino: Path, camara: str, top: int, render: bool) -> dict:
    """Escribe index.html, estadisticas.csv, seleccion.json, fichas y (si render) los MP4."""
    validar(doc, camara)
    video, destino = Path(video), Path(destino)
    _comprobar_destino(destino)
    resultado = preparar(doc, duracion_video(video), camara, top)
    if not render:
        resultado = sin_videos(resultado)
    return _escribir(destino, resultado, render, {"video": str(video)},
                     lambda carpeta, jugador: _renderizar(video, carpeta, jugador))


def leer_calibracion(ruta: Path, camara: str) -> dict:
    """El 'model' de una calibración de NitoMatch, validado con lente.validar_modelo."""
    try:
        return lente.validar_modelo(lente.leer_json(Path(ruta), f"la calibración de '{camara}'"))
    except lente.ErrorLente as error:
        raise ErrorDatos(f"Cámara '{camara}': {error}") from error
    except (OSError, UnicodeDecodeError) as error:
        raise ErrorDatos(f"Cámara '{camara}': no se pudo leer la calibración {ruta} ({error}).") from error


def exportar_varias(doc: dict, videos: dict[str, Path], calibs: dict[str, Path], destino: Path, top: int,
                    render: bool) -> dict:
    """Como exportar, con un video y una calibración por cámara de match.sources. Valida todo antes de escribir."""
    offsets = validar_varias(doc)
    _comprobar_camaras(list(offsets), videos, "el video", "--video")
    _comprobar_camaras(list(offsets), calibs, "la calibración", "--calib")
    destino = Path(destino)
    _comprobar_destino(destino)
    videos = {c: Path(videos[c]) for c in offsets}
    modelos = {c: leer_calibracion(calibs[c], c) for c in offsets}
    duraciones = {c: duracion_video(videos[c]) for c in offsets}
    sondeos = {c: sondear_video(videos[c]) for c in offsets} if render else {}
    resultado = preparar_varias(doc, duraciones, modelos, top)
    if not render:
        resultado = sin_videos(resultado)
    return _escribir(destino, resultado, render, {"videos": {c: str(v) for c, v in videos.items()}},
                     lambda carpeta, jugador: _renderizar_varias(videos, sondeos, carpeta, jugador))


def _leer_match(ruta: Path) -> dict:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ErrorDatos(f"No se encontró match.json: {ruta}") from error
    except json.JSONDecodeError as error:
        raise ErrorDatos(f"match.json no es JSON válido ({ruta}): {error}") from error


def _ruta_sola(valor: str) -> bool:
    """--video RUTA (forma de una cámara): sin '=' o un archivo que existe con '=' en el nombre."""
    return "=" not in valor or Path(valor).is_file()


def _por_camara(valores: list[str], opcion: str) -> dict[str, Path]:
    """['cam1=a.mp4', ...] -> {'cam1': Path('a.mp4')}; corta en el primer '='."""
    salida: dict[str, Path] = {}
    for valor in valores:
        camara, igual, ruta = valor.partition("=")
        if not igual or not camara or not ruta:
            raise ErrorDatos(f"{opcion} espera CAM=RUTA cuando se pasan varias cámaras o calibraciones: {valor!r}.")
        if camara in salida:
            raise ErrorDatos(f"La cámara '{camara}' aparece dos veces en {opcion}.")
        salida = {**salida, camara: Path(ruta)}
    return salida


def _exportar_cli(doc: dict, args: argparse.Namespace) -> dict:
    render = not args.solo_datos
    if len(args.video) == 1 and _ruta_sola(args.video[0]) and not args.calib:
        return exportar(doc, Path(args.video[0]), args.salida, args.camara or "cam1", args.top, render)
    videos = _por_camara(args.video, "--video")
    calibs = _por_camara(args.calib, "--calib")
    offsets = validar_varias(doc)
    if len(offsets) > 1:
        return exportar_varias(doc, videos, calibs, args.salida, args.top, render)
    camara = next(iter(offsets))
    _comprobar_camaras([camara], videos, "el video", "--video")
    if args.camara not in (None, camara):
        raise ErrorDatos(f"--camara {args.camara} no coincide con match.sources ('{camara}').")
    if calibs:
        _comprobar_camaras([camara], calibs, "la calibración", "--calib")
        leer_calibracion(calibs[camara], camara)
    return exportar(doc, videos[camara], args.salida, camara, args.top, render)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Estadísticas y highlights por jugador desde match.json.")
    parser.add_argument("--match", required=True, type=Path)
    parser.add_argument("--video", required=True, action="append", metavar="[CAM=]RUTA",
                        help="video de la cámara; con varias cámaras, CAM=RUTA una vez por cámara")
    parser.add_argument("--calib", action="append", default=[], metavar="CAM=RUTA",
                        help="calibración de NitoMatch (calib/camN.json), una por cámara si hay varias")
    parser.add_argument("--camara", default=None, help="cámara del video con una sola cámara (por defecto cam1)")
    parser.add_argument("--top", type=int, default=3)
    parser.add_argument("--solo-datos", action="store_true")
    parser.add_argument("--salida", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        resumen = _exportar_cli(_leer_match(args.match), args)
    except ErrorDatos as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    print(json_texto(resumen), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
