"""Compila la experiencia en index.html con datos locales del partido."""
from collections import Counter
import hashlib
import json
import math
import re
from pathlib import Path, PurePosixPath

RAIZ = Path(__file__).resolve().parent
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MEDIO = re.compile(r"clips/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.(mp4|jpg|jpeg|png|webp)", re.I)
TIPOS = {"goal", "shot", "save", "pass", "interception"}
CATEGORIAS = {"gol", "asistencia", "remate", "atajada", "recuperacion", "jugada", "otra"}


def leer(nombre, defecto=None):
    ruta = RAIZ / nombre
    if defecto is not None and not ruta.exists():
        return defecto
    return json.loads(ruta.read_text(encoding="utf-8"))


def campos(objeto, nombres):
    return {k: objeto[k] for k in nombres.split() if k in objeto}


def numero(n):
    return not isinstance(n, bool) and isinstance(n, (int, float)) and math.isfinite(n)


def numeros(objeto, nombres):
    return {k: n for k, n in campos(objeto, nombres).items() if numero(n)}


def datos_publicos(d):
    equipos, jugadores = d["equipos"], d["jugadores"]
    if len(equipos) != 2 or not jugadores or not all(ID.fullmatch(i) for i in {*equipos, *jugadores}):
        raise ValueError("El partido requiere dos equipos y jugadores con IDs simples.")
    if any(p["equipo"] not in equipos for p in jugadores.values()):
        raise ValueError("Hay un jugador con un equipo desconocido.")
    cancha = campos(d["cancha"], "largo ancho arco estimada")
    if any(not numero(cancha.get(k)) or cancha[k] <= 0 for k in ("largo", "ancho", "arco")):
        raise ValueError("La cancha requiere largo, ancho y arco en metros.")
    ids = {*jugadores, "ball"}
    cuadros = {
        k: {pid: v[:5] for pid, v in cuadro.items() if pid in ids and len(v) >= 3
            and all(numero(n) for n in v[:3]) and all(n is None or numero(n) for n in v[3:5])}
        for k, cuadro in d["cuadros"].items() if k.isdigit()
    }
    eventos = []
    for origen in d["eventos"]:
        e = numeros(origen, "t x_m y_m x_to_m y_to_m")
        if "t" not in e or e["t"] < 0 or origen.get("team") not in equipos or origen.get("type") not in TIPOS:
            continue
        e.update(campos(origen, "type team"))
        e.update({k: v for k, v in campos(origen, "reviewed own_goal on_target success").items() if isinstance(v, bool)})
        pid = origen.get("player")
        e["player"] = pid if pid in jugadores and origen.get("autoria") != "manual" else None
        eventos.append(e)
    camara = numeros(d.get("camara", {}), "signo offset_s")
    camara["presets"] = {}
    for clave, crudo in d.get("camara", {}).get("presets", {}).items():
        if clave not in {"real", "transmision", "cenital", "arco"}:
            continue
        vista = {k: crudo[k] for k in ("eye", "target", "up") if len(crudo.get(k, [])) == 3 and all(numero(n) for n in crudo[k])}
        if len(vista) != 3 or not numero(crudo.get("fov")) or not 0 < crudo["fov"] < 180:
            continue
        vista["fov"] = crudo["fov"]
        lente = numeros(crudo.get("lente", {}), "aspecto escala_por_alto k1 k2 limite alcance")
        if clave == "real" and lente.get("aspecto", 0) > 0 and lente.get("escala_por_alto", 0) > 0:
            vista["lente"] = lente
        camara["presets"][clave] = vista
    huella = hashlib.sha256(json.dumps(cuadros, sort_keys=True).encode()).hexdigest()[:16]
    return {"id": huella, "titulo": "Partido", "cancha": cancha, "equipos": dict.fromkeys(equipos, {}),
            "jugadores": {i: {"equipo": p["equipo"]} for i, p in jugadores.items()},
            "eventos": eventos, "cuadros": cuadros, "camara": camara}


def validar_match_de_lente(datos: dict, match: dict) -> None:
    """Comprueba identidad de jugadores, equipos, cancha y eventos antes de combinar fuentes."""
    campos = ["t", "type", "team", "player"]
    campos += [k for k in ("assist", "own_goal") if any(k in e for e in datos["eventos"])]

    def eventos(lista: list[dict]) -> Counter:
        return Counter((*(e.get(k) for k in campos), e.get("reviewed") is True) for e in lista)

    cancha = match["match"]["pitch"]
    jugadores = {p["id"]: (p.get("name") or p["id"], p.get("team")) for p in match["players"]}
    jugadores_lente = {pid: (p.get("nombre") or pid, p.get("equipo")) for pid, p in datos["jugadores"].items()}
    equipos = {t["id"]: t.get("goals") for t in match["teams"]}
    equipos_lente = {tid: t.get("goles") for tid, t in datos["equipos"].items()}
    medidas = (("largo", "length_m"), ("ancho", "width_m"), ("arco", "goal_width_m"))
    fecha = re.search(r" · (\d{4}-\d{2}-\d{2})$", datos.get("titulo", ""))
    if (match.get("format") != "nitomatch.match" or match.get("sport") != "football"
            or (fecha and match["match"].get("date") != fecha[1])
            or jugadores != jugadores_lente or equipos != equipos_lente
            or any(abs(datos["cancha"][k] - cancha[v]) > 0.01 for k, v in medidas)
            or eventos(datos["eventos"]) != eventos(match["events"])):
        raise ValueError("match.json no coincide con los jugadores, marcador, cancha o eventos de la lente.")


def stats_publicas(match, datos):
    if not match:
        return {}
    equipos = {t["id"]: numeros(t, "passes shots possession_share") for t in match["teams"] if t["id"] in datos["equipos"]}
    jugadores = {}
    for p in match["players"]:
        if p["id"] not in datos["jugadores"] or not p.get("stats"):
            continue
        stats = numeros(p["stats"], """distance_m top_speed_kmh time_seen_s sprints high_intensity_distance_m
                        passes shots assists interceptions saves passes_completed shots_on_target touches possession_s""")
        mapa = (p.get("heatmap") or {}).get("share")
        if mapa and all(isinstance(f, list) and len(f) == len(mapa[0]) and all(numero(n) and n >= 0 for n in f) for f in mapa):
            stats["heatmap"] = mapa
        jugadores[p["id"]] = stats
    return {"oficial": {"fuente": "Seguimiento del partido", "jugadores": jugadores, "equipos": equipos}}


def medio(nombre, video=False):
    if not isinstance(nombre, str) or not MEDIO.fullmatch(nombre):
        raise ValueError("Los medios de clips deben usar rutas relativas dentro de clips/.")
    ruta = PurePosixPath(nombre)
    if video != (ruta.suffix.lower() == ".mp4"):
        raise ValueError(f"Formato incorrecto para el medio de clip: {nombre}")
    if not (RAIZ / ruta).is_file():
        if video:
            raise ValueError(f"Falta el medio del clip: {nombre}")
        return None
    return nombre


def clips_publicos(manifiesto, datos):
    goles = [e for e in datos["eventos"] if e["type"] == "goal" and not e.get("own_goal")]
    salida = []
    for c in manifiesto:
        categoria, equipo, jugador = c["categoria"], c["equipo"], c.get("jugador")
        if c.get("autoria") == "manual" or categoria not in CATEGORIAS or equipo not in datos["equipos"]:
            continue
        tiempos = numeros(c, "t inicio fin")
        if len(tiempos) != 3 or not 0 <= tiempos["inicio"] < tiempos["fin"]:
            raise ValueError("Cada clip requiere t, inicio y fin en segundos.")
        if jugador is not None and jugador not in datos["jugadores"]:
            continue
        if categoria == "gol" and not any(e["team"] == equipo and e["player"] == jugador and abs(e["t"] - c["t"]) < 0.6 for e in goles):
            continue
        archivo = medio(c["archivo"], video=True)
        clip = {**tiempos, "id": Path(archivo).stem, "categoria": categoria, "equipo": equipo,
                "jugador": jugador, "archivo": archivo, "revisada": c.get("reviewed") is True or c.get("revisada") is True}
        if c.get("poster") and (poster := medio(c["poster"])):
            clip["poster"] = poster
        if categoria == "asistencia" and c.get("autoria") in {"motor", "inferida"}:
            clip["autoria"] = c["autoria"]
        salida.append(clip)
    return salida


def embebido(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")


def main():
    if not (RAIZ / "video.mp4").is_file():
        raise ValueError("Falta video.mp4.")
    origen = leer("datos.json")
    match = leer("match.json", {})
    if match:
        validar_match_de_lente(origen, match)
    datos = datos_publicos(origen)
    clips = clips_publicos(leer("clips/clips.json", []), datos)
    reportes = stats_publicas(match, datos)
    src = RAIZ / "src"
    partes = {
        "/*__CSS__*/": "\n".join((src / nombre).read_text(encoding="utf-8") for nombre in ("tokens.css", "components.css", "vistas.css", "portada.css", "vistas-highlight.css")),
        "/*__JS__*/": "\n".join((src / n).read_text(encoding="utf-8") for n in ("app.js", "vistas/landing.js", "vistas/entrar.js", "vistas/highlight.js")),
        "__LANDING__": (src / "vistas/landing.html").read_text(encoding="utf-8"),
        "__ENTRAR__": (src / "vistas/entrar.html").read_text(encoding="utf-8"),
        "__DATOS__": embebido(datos), "__REPORTES__": embebido(reportes), "__CLIPS__": embebido(clips),
        "__HIGHLIGHTS__": embebido(leer("highlights/highlights.json", {})),
    }
    plantilla = (src / "template.html").read_text(encoding="utf-8")
    html = re.sub("|".join(map(re.escape, partes)), lambda m: partes[m.group()], plantilla)
    (RAIZ / "index.html").write_text(html, encoding="utf-8")
    print(f"index.html · {len(datos['jugadores'])} jugadores · {len(clips)} clips")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError) as error:
        raise SystemExit(f"No se pudo compilar la experiencia. {error}") from None
