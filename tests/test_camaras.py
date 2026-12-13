import contextlib
import copy
import io
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import jugadores  # noqa: E402

HAY_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
TOLERANCIA = 0.4
# Cámara mirando hacia abajo (z de la calibración hacia abajo, como golazo/cam1).
GIRO = [[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]]


def modelo(x: float, y: float, z: float = -6.0) -> dict:
    """Modelo de calibración con centro óptico C = (x, y, z): t = -R C."""
    centro = [x, y, z]
    traslacion = [-sum(GIRO[i][j] * centro[j] for j in range(3)) for i in range(3)]
    return {"width": 320, "height": 240, "focal": 1.5, "rotation": GIRO, "translation": traslacion}


def documento(eventos: list[dict], fuentes: list[tuple[str, float]] | None = None) -> dict:
    fuentes = fuentes if fuentes is not None else [("cam1", 0.0), ("cam2", 0.0)]
    stats = {"time_seen_s": 20.0, "passes": None, "passes_completed": None}
    return {
        "format": "nitomatch.match", "version": "0.8", "sport": "football",
        "match": {"date": "2026-12-13", "pitch": {"length_m": 30.0, "width_m": 16.0, "size_estimated": True},
                  "sources": [{"camera": c, "file": f"{c}/tracks.csv", "offset_s": o} for c, o in fuentes]},
        "players": [{"id": "A1", "name": "Martín", "team": "A", "stats": stats},
                    {"id": "A2", "name": "Beto", "team": "A", "stats": stats},
                    {"id": "B1", "name": None, "team": "B", "stats": stats}],
        "events": eventos,
    }


# cam1 detrás del arco izquierdo (x=0), cam2 detrás del derecho (x=30).
MODELOS = {"cam1": modelo(0.0, 8.0), "cam2": modelo(30.0, 8.0)}


def jugadas_de(resultado: dict, pid: str) -> list[dict]:
    return next(j for j in resultado["jugadores"] if j["id"] == pid)["jugadas"]


class TestEleccionCamara(unittest.TestCase):
    def setUp(self) -> None:
        self.centros = jugadores.centros_camaras(MODELOS)

    def test_centros_desde_la_calibracion(self) -> None:
        self.assertEqual(list(self.centros), ["cam1", "cam2"])
        for cam, esperado in (("cam1", (0.0, 8.0)), ("cam2", (30.0, 8.0))):
            for got, want in zip(self.centros[cam], esperado):
                self.assertAlmostEqual(got, want)

    def test_la_mas_cercana_en_el_plano(self) -> None:
        self.assertEqual(jugadores.elegir_camara({"x_m": 4.0, "y_m": 2.0}, self.centros), "cam1")
        self.assertEqual(jugadores.elegir_camara({"x_m": 26.0, "y_m": 15.0}, self.centros), "cam2")
        self.assertEqual(jugadores.elegir_camara({"x_m": 16.0, "y_m": 0.0}, self.centros), "cam2")

    def test_sin_posicion_usa_la_primera(self) -> None:
        for evento in ({}, {"x_m": 28.0}, {"x_m": None, "y_m": 8.0}, {"x_m": True, "y_m": 8.0},
                       {"x_m": "28", "y_m": 8.0}, {"x_m": math.nan, "y_m": 8.0}, {"x_m": math.inf, "y_m": 8.0}):
            with self.subTest(evento=evento):
                self.assertEqual(jugadores.elegir_camara(evento, self.centros), "cam1")
        invertidos = {"cam2": self.centros["cam2"], "cam1": self.centros["cam1"]}
        self.assertEqual(jugadores.elegir_camara({}, invertidos), "cam2")

    def test_empate_gana_la_primera_de_sources(self) -> None:
        self.assertEqual(jugadores.elegir_camara({"x_m": 15.0, "y_m": 3.0}, self.centros), "cam1")
        invertidos = {"cam2": self.centros["cam2"], "cam1": self.centros["cam1"]}
        self.assertEqual(jugadores.elegir_camara({"x_m": 15.0, "y_m": 3.0}, invertidos), "cam2")

    def test_orden_de_sources_y_no_de_las_calibraciones(self) -> None:
        doc = documento([
            {"t": 10.0, "type": "shot", "player": "A1"},
            {"t": 40.0, "type": "shot", "player": "A2", "x_m": 15.0, "y_m": 3.0},
        ], [("cam2", 0.0), ("cam1", 0.0)])
        r = jugadores.preparar_varias(doc, {"cam1": 100.0, "cam2": 100.0}, MODELOS)
        self.assertEqual(list(r["camaras"]), ["cam2", "cam1"])
        self.assertEqual([j["camara"] for j in jugadas_de(r, "A1")], ["cam2"])
        self.assertEqual([j["camara"] for j in jugadas_de(r, "A2")], ["cam2"])


class TestVariasCamaras(unittest.TestCase):
    def test_offsets_y_duracion_de_cada_camara(self) -> None:
        doc = documento([
            {"t": 30.0, "type": "shot", "player": "A1", "x_m": 3.0, "y_m": 8.0},
            {"t": 60.0, "type": "shot", "player": "A1", "x_m": 27.0, "y_m": 8.0},
            {"t": 145.0, "type": "save", "player": "B1", "x_m": 29.0, "y_m": 8.0},
            {"t": 20.0, "type": "shot", "player": "A2", "x_m": 27.0, "y_m": 8.0},
            {"t": 170.0, "type": "interception", "player": "A2", "x_m": 2.0, "y_m": 8.0},
            {"t": 90.0, "type": "interception", "player": "A2"},
        ], [("cam1", 0.0), ("cam2", 50.0)])
        antes = copy.deepcopy(doc)
        r = jugadores.preparar_varias(doc, {"cam1": 100.0, "cam2": 100.0}, MODELOS)
        self.assertEqual(doc, antes)
        a1 = [(j["camara"], j["t"], j["t_video"], j["inicio"], j["fin"]) for j in jugadas_de(r, "A1")]
        self.assertEqual(a1, [("cam1", 30.0, 30.0, 19.0, 37.0), ("cam2", 60.0, 10.0, 0.0, 17.0)])
        b1 = jugadas_de(r, "B1")[0]
        self.assertEqual((b1["camara"], b1["t_video"], b1["inicio"], b1["fin"]), ("cam2", 95.0, 84.0, 100.0))
        self.assertEqual([(j["camara"], j["t_video"]) for j in jugadas_de(r, "A2")], [("cam1", 90.0)])
        pendientes = {p["t"]: p for p in r["pendientes"]}
        self.assertEqual(sorted(pendientes), [20.0, 170.0])
        self.assertEqual((pendientes[20.0]["camara"], pendientes[20.0]["t_video"]), ("cam2", -30.0))
        self.assertEqual((pendientes[170.0]["camara"], pendientes[170.0]["t_video"]), ("cam1", 170.0))
        self.assertTrue(all("fuera" in p["motivo"] for p in r["pendientes"]))
        self.assertEqual(r["camaras"]["cam2"]["offset_s"], 50.0)
        self.assertEqual(r["camaras"]["cam1"]["duracion_s"], 100.0)
        pagina = jugadores.html_indice(r, render=False)
        self.assertIn("cam2", pagina)
        self.assertIn("remate · cam2 · 10.0 s", pagina)

    def test_cada_jugada_se_recorta_contra_su_video(self) -> None:
        doc = documento([
            {"t": 30.0, "type": "shot", "player": "A1", "x_m": 3.0, "y_m": 8.0},
            {"t": 85.0, "type": "shot", "player": "A1", "x_m": 27.0, "y_m": 8.0},
            {"t": 110.0, "type": "shot", "player": "A2", "x_m": 27.0, "y_m": 8.0},
            {"t": 95.0, "type": "shot", "player": "A2", "x_m": 3.0, "y_m": 8.0},
        ], [("cam1", 0.0), ("cam2", 50.0)])
        r = jugadores.preparar_varias(doc, {"cam1": 100.0, "cam2": 40.0}, MODELOS)
        a1 = [(j["camara"], j["t_video"], j["inicio"], j["fin"]) for j in jugadas_de(r, "A1")]
        self.assertEqual(a1, [("cam1", 30.0, 19.0, 37.0), ("cam2", 35.0, 24.0, 40.0)])
        self.assertEqual([(j["camara"], j["t_video"], j["fin"]) for j in jugadas_de(r, "A2")],
                         [("cam1", 95.0, 100.0)])
        self.assertEqual([(p["camara"], p["t_video"]) for p in r["pendientes"]], [("cam2", 60.0)])
        self.assertIn("fuera del video", r["pendientes"][0]["motivo"])
        self.assertIn("duración 40.0 s", r["pendientes"][0]["motivo"])

    def test_pendientes_en_orden_del_partido(self) -> None:
        doc = documento([
            {"t": 100.0, "type": "goal", "player": None, "x_m": 28.0, "y_m": 8.0},
            {"t": "?", "type": "goal", "player": "A1"},
            {"t": 50.0, "type": "goal", "player": None, "x_m": 2.0, "y_m": 8.0},
        ], [("cam1", 0.0), ("cam2", 90.0)])
        r = jugadores.preparar_varias(doc, {"cam1": 200.0, "cam2": 200.0}, MODELOS)
        self.assertEqual([(p["t"], p["camara"], p["t_video"]) for p in r["pendientes"]],
                         [(50.0, "cam1", 50.0), (100.0, "cam2", 10.0), ("?", "cam1", None)])

    def test_separacion_entre_camaras_usa_el_tiempo_del_partido(self) -> None:
        doc = documento([
            {"t": 60.0, "type": "goal", "player": "A1", "x_m": 27.0, "y_m": 8.0},
            {"t": 63.0, "type": "shot", "player": "A1", "x_m": 3.0, "y_m": 8.0},
        ], [("cam1", 0.0), ("cam2", 50.0)])
        r = jugadores.preparar_varias(doc, {"cam1": 100.0, "cam2": 100.0}, MODELOS)
        self.assertEqual([(j["categoria"], j["camara"]) for j in jugadas_de(r, "A1")], [("gol", "cam2")])

    def test_camaras_que_faltan_o_sobran(self) -> None:
        doc = documento([])
        casos = [({"cam1": 60.0}, MODELOS), ({"cam1": 60.0, "cam2": 60.0}, {"cam1": MODELOS["cam1"]}),
                 ({"cam1": 60.0, "cam2": 60.0, "cam3": 60.0}, MODELOS),
                 ({"cam1": 60.0, "cam2": 60.0}, {**MODELOS, "cam3": MODELOS["cam1"]})]
        for duraciones, modelos in casos:
            with self.subTest(duraciones=list(duraciones), modelos=list(modelos)), \
                    self.assertRaises(jugadores.ErrorDatos):
                jugadores.preparar_varias(doc, duraciones, modelos)
        malo = {**MODELOS, "cam2": {"width": 1}}
        with self.assertRaises(jugadores.ErrorDatos) as ctx:
            jugadores.preparar_varias(doc, {"cam1": 60.0, "cam2": 60.0}, malo)
        self.assertIn("cam2", str(ctx.exception))
        offset_malo = documento([], [("cam1", 0.0), ("cam2", "x")])
        with self.assertRaises(jugadores.ErrorDatos):
            jugadores.preparar_varias(offset_malo, {"cam1": 60.0, "cam2": 60.0}, MODELOS)
        repetida = documento([], [("cam1", 0.0), ("cam1", 5.0)])
        with self.assertRaises(jugadores.ErrorDatos):
            jugadores.preparar_varias(repetida, {"cam1": 60.0}, {"cam1": MODELOS["cam1"]})


def ejecutar(argv: list[str]) -> tuple[int, str]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        try:
            codigo = jugadores.main(argv)
        except SystemExit as salida:
            codigo = salida.code
    return codigo, err.getvalue()


class TestCLIVariasCamaras(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.match = self.tmp / "match.json"
        self.match.write_text(json.dumps(documento([])), encoding="utf-8")
        for cam in ("cam1", "cam2", "cam3"):
            (self.tmp / f"{cam}.mp4").write_bytes(b"no es un video real")
            (self.tmp / f"{cam}.json").write_text(json.dumps({"model": modelo(0.0, 8.0)}), encoding="utf-8")
        self.salida = self.tmp / "salida"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def argv(self, videos: list[str], calibs: list[str]) -> list[str]:
        args = ["--match", str(self.match), "--salida", str(self.salida), "--solo-datos"]
        for v in videos:
            args += ["--video", v]
        for c in calibs:
            args += ["--calib", c]
        return args

    def par(self, cam: str, ext: str) -> str:
        return f"{cam}={self.tmp / f'{cam}.{ext}'}"

    def test_falta_o_sobra_video_o_calibracion(self) -> None:
        v1, v2, v3 = (self.par(c, "mp4") for c in ("cam1", "cam2", "cam3"))
        c1, c2, c3 = (self.par(c, "json") for c in ("cam1", "cam2", "cam3"))
        casos = {
            "falta el video de cam2": ([v1], [c1, c2], "cam2"),
            "falta la calibración de cam2": ([v1, v2], [c1], "cam2"),
            "sin calibraciones": ([v1, v2], [], "--calib"),
            "sobra cam3 en videos": ([v1, v2, v3], [c1, c2], "cam3"),
            "sobra cam3 en calibraciones": ([v1, v2], [c1, c2, c3], "cam3"),
            "cámara repetida": ([v1, v1, v2], [c1, c2], "cam1"),
            "mezcla de formas": ([str(self.tmp / "cam1.mp4"), v2], [c1, c2], "CAM=RUTA"),
            "una sola ruta con dos cámaras": ([str(self.tmp / "cam1.mp4")], [], "CAM=RUTA"),
        }
        for nombre, (videos, calibs, texto) in casos.items():
            with self.subTest(nombre):
                codigo, err = ejecutar(self.argv(videos, calibs))
                self.assertEqual(codigo, 2, err)
                self.assertIn("Error:", err)
                self.assertIn(texto, err)
                self.assertNotIn("Traceback", err)
                self.assertFalse(self.salida.exists())

    def test_calibracion_invalida_es_error_claro(self) -> None:
        (self.tmp / "cam2.json").write_text("{roto", encoding="utf-8")
        codigo, err = ejecutar(self.argv([self.par("cam1", "mp4"), self.par("cam2", "mp4")],
                                         [self.par("cam1", "json"), self.par("cam2", "json")]))
        self.assertEqual(codigo, 2, err)
        self.assertIn("cam2", err)
        self.assertFalse(self.salida.exists())
        codigo, err = ejecutar(self.argv([self.par("cam1", "mp4"), self.par("cam2", "mp4")],
                                         [self.par("cam1", "json"), f"cam2={self.tmp / 'no-existe.json'}"]))
        self.assertEqual(codigo, 2, err)
        self.assertIn("no-existe.json", err)
        self.assertFalse(self.salida.exists())


def generar_video(destino: Path, tamano: str, duracion: int = 30, fps: int = 25, audio: bool = True) -> None:
    sonido = ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duracion}", "-c:a", "aac"] if audio else []
    subprocess.run(["ffmpeg", "-v", "error", "-n", "-f", "lavfi", "-i",
                    f"testsrc=size={tamano}:rate={fps}:duration={duracion}", *sonido,
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-shortest", str(destino)],
                   check=True)


def sondear(ruta: Path) -> dict:
    salida = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate",
         "-of", "json", str(ruta)], check=True, capture_output=True, text=True).stdout
    datos = json.loads(salida)
    video = next(s for s in datos["streams"] if s["codec_type"] == "video")
    audio = [s for s in datos["streams"] if s["codec_type"] == "audio"]
    return {"duracion": float(datos["format"]["duration"]), "tamano": (video["width"], video["height"]),
            "fps": video["r_frame_rate"], "audio": bool(audio)}


@unittest.skipUnless(HAY_FFMPEG, "requiere ffmpeg y ffprobe en PATH")
class TestRenderVariasCamaras(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_resumen_con_camaras_de_distinta_resolucion(self) -> None:
        generar_video(self.tmp / "cam1.mp4", "320x240")
        generar_video(self.tmp / "cam2.mp4", "480x270", duracion=24)  # recorta contra SU duración
        for cam, m in MODELOS.items():
            (self.tmp / f"{cam}.json").write_text(json.dumps({"model": m}), encoding="utf-8")
        match = self.tmp / "match.json"
        match.write_text(json.dumps(documento([
            {"t": 12.0, "type": "shot", "player": "A1", "x_m": 3.0, "y_m": 8.0},
            {"t": 25.0, "type": "shot", "player": "A1", "x_m": 27.0, "y_m": 8.0},
            {"t": 10.0, "type": "save", "player": "B1", "x_m": 2.0, "y_m": 8.0},
        ], [("cam1", 0.0), ("cam2", 5.0)])), encoding="utf-8")
        salida = self.tmp / "salida"
        argv = [sys.executable, str(RAIZ / "jugadores.py"), "--match", str(match), "--salida", str(salida)]
        for cam in ("cam1", "cam2"):
            argv += ["--video", f"{cam}={self.tmp / f'{cam}.mp4'}", "--calib", f"{cam}={self.tmp / f'{cam}.json'}"]
        hecho = subprocess.run(argv, capture_output=True, text=True)
        self.assertEqual(hecho.returncode, 0, hecho.stderr)

        ficha = json.loads((salida / "A1" / "ficha.json").read_text(encoding="utf-8"))
        self.assertEqual([(x["camara"], x["t_video"]) for x in ficha["jugadas"]], [("cam1", 12.0), ("cam2", 20.0)])
        seleccion = json.loads((salida / "seleccion.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(seleccion["camaras"]["cam2"]["duracion_s"], 24.0, delta=0.1)
        self.assertEqual(ficha["jugadas"][1]["fin"], seleccion["camaras"]["cam2"]["duracion_s"])
        duraciones = [18.0, 15.0]
        for jugada, segundos in zip(ficha["jugadas"], duraciones):
            info = sondear(salida / "A1" / jugada["archivo"])
            self.assertEqual(info["tamano"], (480, 270))
            self.assertAlmostEqual(info["duracion"], segundos, delta=TOLERANCIA)
        resumen = salida / "A1" / "resumen.mp4"
        info = sondear(resumen)
        self.assertEqual(info["tamano"], (480, 270))
        self.assertTrue(info["audio"])
        self.assertAlmostEqual(info["duracion"], sum(duraciones), delta=3 * TOLERANCIA)
        decodificado = subprocess.run(["ffmpeg", "-v", "error", "-i", str(resumen), "-f", "null", "-"],
                                      capture_output=True, text=True)
        self.assertEqual((decodificado.returncode, decodificado.stderr.strip()), (0, ""))
        # Un jugador con clips de una sola cámara no se reescala.
        b1 = json.loads((salida / "B1" / "ficha.json").read_text(encoding="utf-8"))
        self.assertEqual(b1["jugadas"][0]["camara"], "cam1")
        self.assertEqual(sondear(salida / "B1" / "resumen.mp4")["tamano"], (320, 240))

        self.assertEqual(seleccion["videos"], {c: str(self.tmp / f"{c}.mp4") for c in ("cam1", "cam2")})
        self.assertEqual(jugadas_de(seleccion, "A1")[1]["camara"], "cam2")
        pagina = (salida / "index.html").read_text(encoding="utf-8")
        self.assertIn("remate · cam2 · 20.0 s", pagina)

    def test_resumen_con_camaras_de_distinto_fps_y_una_sin_audio(self) -> None:
        generar_video(self.tmp / "cam1.mp4", "320x240", fps=12, audio=False)
        generar_video(self.tmp / "cam2.mp4", "480x270", fps=25)
        for cam, m in MODELOS.items():
            (self.tmp / f"{cam}.json").write_text(json.dumps({"model": m}), encoding="utf-8")
        match = self.tmp / "match.json"
        match.write_text(json.dumps(documento([
            {"t": 12.0, "type": "shot", "player": "A1", "x_m": 3.0, "y_m": 8.0},
            {"t": 22.0, "type": "shot", "player": "A1", "x_m": 27.0, "y_m": 8.0},
            {"t": 15.0, "type": "save", "player": "B1", "x_m": 2.0, "y_m": 8.0},
        ], [("cam1", 0.0), ("cam2", 0.0)])), encoding="utf-8")
        salida = self.tmp / "salida"
        argv = [sys.executable, str(RAIZ / "jugadores.py"), "--match", str(match), "--salida", str(salida)]
        for cam in ("cam1", "cam2"):
            argv += ["--video", f"{cam}={self.tmp / f'{cam}.mp4'}", "--calib", f"{cam}={self.tmp / f'{cam}.json'}"]
        hecho = subprocess.run(argv, capture_output=True, text=True)
        self.assertEqual(hecho.returncode, 0, hecho.stderr)
        ficha = json.loads((salida / "A1" / "ficha.json").read_text(encoding="utf-8"))
        self.assertEqual([x["camara"] for x in ficha["jugadas"]], ["cam1", "cam2"])
        for jugada in ficha["jugadas"]:
            info = sondear(salida / "A1" / jugada["archivo"])
            self.assertEqual((info["fps"], info["audio"]), ("25/1", True))
        resumen = sondear(salida / "A1" / "resumen.mp4")
        self.assertEqual((resumen["fps"], resumen["audio"], resumen["tamano"]), ("25/1", True, (480, 270)))
        self.assertAlmostEqual(resumen["duracion"], 18.0 + 18.0, delta=3 * TOLERANCIA)
        # Un jugador con clips de una sola cámara sin audio queda como el original.
        b1 = sondear(salida / "B1" / "resumen.mp4")
        self.assertEqual((b1["fps"], b1["audio"], b1["tamano"]), ("12/1", False, (320, 240)))

    def test_una_camara_con_cam_igual_ruta_da_la_misma_salida(self) -> None:
        video = self.tmp / "partido.mp4"
        generar_video(video, "320x240")
        match = self.tmp / "match.json"
        match.write_text(json.dumps(documento([{"t": 12.0, "type": "shot", "player": "A1", "x_m": 3.0, "y_m": 8.0}],
                                              [("cam1", 0.0)])), encoding="utf-8")
        base = [sys.executable, str(RAIZ / "jugadores.py"), "--match", str(match), "--solo-datos"]
        viejo = subprocess.run(base + ["--video", str(video), "--salida", str(self.tmp / "a")],
                               capture_output=True, text=True)
        nuevo = subprocess.run(base + ["--video", f"cam1={video}", "--salida", str(self.tmp / "b")],
                               capture_output=True, text=True)
        self.assertEqual((viejo.returncode, nuevo.returncode), (0, 0), viejo.stderr + nuevo.stderr)
        archivos = sorted(p.relative_to(self.tmp / "a") for p in (self.tmp / "a").rglob("*") if p.is_file())
        self.assertEqual(archivos, sorted(p.relative_to(self.tmp / "b") for p in (self.tmp / "b").rglob("*")
                                          if p.is_file()))
        for archivo in archivos:
            with self.subTest(archivo=str(archivo)):
                self.assertEqual((self.tmp / "a" / archivo).read_bytes(), (self.tmp / "b" / archivo).read_bytes())


if __name__ == "__main__":
    unittest.main()
