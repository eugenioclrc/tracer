import csv
import json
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
DURACION = 30
TOLERANCIA = 0.4


REQUERIDAS = ["time_seen_s", "distance_m", "top_speed_kmh", "sprints", "goals", "assists", "saves", "shots",
              "passes", "interceptions", "passes_completed", "shots_on_target", "pct_pases"]


def generar_video(destino: Path, con_audio: bool, tamano: str = "320x240", pix_fmt: str = "yuv420p") -> None:
    args = ["ffmpeg", "-v", "error", "-n", "-f", "lavfi", "-i", f"testsrc=size={tamano}:rate=25:duration={DURACION}"]
    if con_audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={DURACION}", "-c:a", "aac"]
    args += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", pix_fmt, "-shortest", str(destino)]
    subprocess.run(args, check=True)


def sondear(ruta: Path) -> dict:
    salida = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json",
         str(ruta)], check=True, capture_output=True, text=True).stdout
    datos = json.loads(salida)
    tipos = [s["codec_type"] for s in datos["streams"]]
    video = next(s for s in datos["streams"] if s["codec_type"] == "video")
    return {"duracion": float(datos["format"]["duration"]), "audio": "audio" in tipos,
            "tamano": (video["width"], video["height"])}


def documento(eventos: list[dict]) -> dict:
    stats = {"time_seen_s": 20.0, "passes": None, "passes_completed": None}
    return {
        "format": "nitomatch.match", "version": "0.8", "sport": "football",
        "match": {"date": "2026-12-13", "pitch": {"length_m": 30, "width_m": 16, "size_estimated": True},
                  "sources": [{"camera": "cam1", "file": "cam1/tracks.csv", "offset_s": 0.0}]},
        "players": [{"id": "A1", "name": "Martín", "team": "A", "stats": stats},
                    {"id": "A2", "name": "Beto", "team": "A", "stats": stats},
                    {"id": "B1", "name": None, "team": "B", "stats": stats}],
        "events": eventos,
    }


@unittest.skipUnless(HAY_FFMPEG, "requiere ffmpeg y ffprobe en PATH")
class TestVideoReal(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_cli_con_audio_recorta_en_extremos_y_concatena(self) -> None:
        video = self.tmp / "partido.mp4"
        generar_video(video, con_audio=True)
        match = self.tmp / "match.json"
        match.write_text(json.dumps(documento([
            {"t": 3.0, "type": "shot", "player": "A1"},
            {"t": 15.0, "type": "goal", "player": "A1", "assist": "A2", "keeper": "B1", "reviewed": True},
            {"t": 28.0, "type": "interception", "player": "A1"},
        ])), encoding="utf-8")
        salida = self.tmp / "resultado"
        base = [sys.executable, str(RAIZ / "jugadores.py"), "--match", str(match), "--video", str(video),
                "--camara", "cam1", "--top", "3"]
        datos = subprocess.run(base + ["--solo-datos", "--salida", str(self.tmp / "datos")],
                               capture_output=True, text=True)
        self.assertEqual(datos.returncode, 0, datos.stderr)
        self.assertEqual(list((self.tmp / "datos").rglob("*.mp4")), [])
        self.verificar_solo_datos(self.tmp / "datos")
        hecho = subprocess.run(base + ["--salida", str(salida)], capture_output=True, text=True)
        self.assertEqual(hecho.returncode, 0, hecho.stderr)

        ficha = json.loads((salida / "A1" / "ficha.json").read_text(encoding="utf-8"))
        esperado = [10.0, 18.0, 13.0]
        for jugada, segundos in zip(ficha["jugadas"], esperado):
            info = sondear(salida / "A1" / jugada["archivo"])
            self.assertAlmostEqual(info["duracion"], segundos, delta=TOLERANCIA)
            self.assertTrue(info["audio"])
            self.assertEqual(info["tamano"], (320, 240))
        resumen = sondear(salida / "A1" / "resumen.mp4")
        self.assertAlmostEqual(resumen["duracion"], sum(esperado), delta=3 * TOLERANCIA)
        self.assertTrue(resumen["audio"])
        self.assertTrue((salida / "A2" / "resumen.mp4").exists())
        self.assertEqual((salida / "A2" / "resumen.mp4").read_bytes(),
                         (salida / "A2" / "01_asistencia_15s.mp4").read_bytes())
        self.assertFalse((salida / "B1" / "resumen.mp4").exists())
        self.assertTrue((salida / "B1" / "ficha.json").exists())
        pagina = (salida / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="A1/resumen.mp4"', pagina)
        self.assertIn('href="A1/resumen.mp4" download', pagina)
        self.assertIn('href="A1/02_gol_15s.mp4" download', pagina)
        self.assertIn('href="estadisticas.csv" download', pagina)
        self.assertIn("gol · 15.0 s (evento revisado)", pagina)
        self.assertIn("remate · 3.0 s (sin verificar)", pagina)
        self.assertIn("El autor y la asistencia pueden ser inferidos.", pagina)
        for nombre in ("estadisticas.csv", "seleccion.json"):
            self.assertTrue((salida / nombre).exists())
        repetido = subprocess.run(base + ["--salida", str(salida)], capture_output=True, text=True)
        self.assertNotEqual(repetido.returncode, 0)
        self.assertIn("no está vacía", repetido.stderr)

    def verificar_solo_datos(self, carpeta: Path) -> None:
        seleccion = json.loads((carpeta / "seleccion.json").read_text(encoding="utf-8"))
        self.assertTrue({"jugadores", "pendientes", "offset_s", "cancha_estimada"} <= set(seleccion))
        self.assertIs(seleccion["cancha_estimada"], True)
        ficha = json.loads((carpeta / "A1" / "ficha.json").read_text(encoding="utf-8"))
        self.assertIs(ficha["cancha_estimada"], True)
        self.assertEqual(len(ficha["jugadas"]), 3)
        for j in [ficha, *seleccion["jugadores"]]:
            self.assertIsNone(j["resumen"])
            self.assertTrue(all(x["archivo"] is None for x in j["jugadas"]))
        with (carpeta / "estadisticas.csv").open(encoding="utf-8", newline="") as f:
            filas = list(csv.DictReader(f))
        self.assertEqual(list(filas[0]), jugadores.COLUMNAS_CSV)
        self.assertTrue(set(REQUERIDAS) <= set(jugadores.COLUMNAS_CSV))
        fila = next(f for f in filas if f["id"] == "A1")
        self.assertEqual((fila["nombre"], fila["cancha_estimada"], fila["passes"]), ("Martín", "true", ""))
        pagina = (carpeta / "index.html").read_text(encoding="utf-8")
        self.assertIn("Martín", pagina)
        self.assertIn("Cancha: estimada", pagina)
        self.assertNotIn(".mp4", pagina)

    def test_dimensiones_impares_se_completan_sin_escalar(self) -> None:
        video = self.tmp / "impar.mp4"
        generar_video(video, con_audio=True, tamano="321x241", pix_fmt="yuv444p")
        doc = documento([{"t": 10.0, "type": "shot", "player": "A1"}])
        resultado = jugadores.exportar(doc, video, self.tmp / "salida", "cam1", 3, True)
        self.assertEqual(resultado["clips"], 1)
        carpeta = self.tmp / "salida" / "A1"
        self.assertEqual(sondear(carpeta / "01_remate_10s.mp4")["tamano"], (322, 242))
        self.assertEqual(sondear(carpeta / "resumen.mp4")["tamano"], (322, 242))
        self.assertTrue((self.tmp / "salida" / "index.html").exists())

    def test_video_sin_sonido(self) -> None:
        video = self.tmp / "mudo.mp4"
        generar_video(video, con_audio=False)
        doc = documento([{"t": 10.0, "type": "save", "player": "B1"}])
        resultado = jugadores.exportar(doc, video, self.tmp / "salida", "cam1", 3, True)
        carpeta = self.tmp / "salida" / "B1"
        ficha = json.loads((carpeta / "ficha.json").read_text(encoding="utf-8"))
        info = sondear(carpeta / ficha["jugadas"][0]["archivo"])
        self.assertAlmostEqual(info["duracion"], 17.0, delta=TOLERANCIA)
        self.assertFalse(info["audio"])
        self.assertFalse(sondear(carpeta / "resumen.mp4")["audio"])
        self.assertEqual(resultado["clips"], 1)


if __name__ == "__main__":
    unittest.main()
