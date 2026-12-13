import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import lente  # noqa: E402

CSV_CRLF = (
    "time,player,name,team,x_m,y_m,cameras,z_m\r\n"
    "0.0,A1,,A,1.0,2.0,cam1,\r\n"
    "0.0,ball,,,5.0,5.0,cam1,0.0\r\n"
    "0.1,A1,,A,1.1,2.1,,\r\n"
    "0.1,ball,,,5.1,5.0,,1.25\r\n"
    "0.3,A1,,A,1.3,2.3,cam1,\r\n"
)

# Cámara de esta corrida (golazo/cam1): cuenta las alturas hacia abajo (C_z < 0).
MODELO_GOLAZO = {
    "width": 720, "height": 424, "focal": 1.761098538946111, "k1": -0.87, "k2": 0.50,
    "rotation": [[0.8492171634, -0.5274969863, -0.0240237147],
                 [0.1828206269, 0.2510317478, 0.9505575627],
                 [-0.4953855345, -0.8116218276, 0.3096177985]],
    "translation": [-6.5923412953, -5.4001075631, 44.9418223422],
}
CANCHA = {"largo": 26.39, "ancho": 19.21, "arco": 4.08}


def documento() -> dict:
    return {
        "format": "nitomatch.match", "version": "0.8", "sport": "football",
        "match": {"date": "2026-12-13", "pitch": {"length_m": 26.39, "width_m": 19.21, "goal_width_m": 4.08}},
        "teams": [{"id": "A", "name": "Pecheras", "goals": 0}, {"id": "B", "name": "Oscuros", "goals": 1}],
        "players": [{"id": "A1", "name": None, "team": "A"}, {"id": "B1", "name": "Camiseta blanca", "team": "B"}],
        "events": [{"t": 8.0, "type": "goal", "player": "B1", "team": "B", "x_m": 23.9, "y_m": 9.5,
                    "reviewed": True}],
    }


def corrida(carpeta: Path) -> tuple[Path, Path, Path]:
    run = carpeta / "run"
    run.mkdir()
    (run / "match.json").write_text(json.dumps(documento()), encoding="utf-8")
    (run / "positions.csv").write_bytes(CSV_CRLF.encode("utf-8"))
    calib = carpeta / "cam1.json"
    calib.write_text(json.dumps({"model": MODELO_GOLAZO}), encoding="utf-8")
    video = carpeta / "gol.mp4"
    video.write_bytes(b"no es un video real")
    return run, calib, video


def ejecutar(argv: list[str]) -> tuple[int, str]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        codigo = lente.main(argv)
    return codigo, err.getvalue()


class TestCuadros(unittest.TestCase):
    def test_crlf_huecos_y_rellenos(self):
        cuadros = lente.construir_cuadros(CSV_CRLF)
        self.assertEqual(cuadros[0]["A1"], [0.0, 1.0, 2.0, None, 0])
        self.assertEqual(cuadros[1]["A1"][4], 1, "cameras vacío = rellenado")
        self.assertNotIn(2, cuadros, "sin fila en t=0.2: queda ausente, no se interpola")
        self.assertEqual(cuadros[3]["A1"][1:3], [1.3, 2.3])
        self.assertNotIn("ball", cuadros[3])

    def test_altura_de_la_pelota(self):
        cuadros = lente.construir_cuadros(CSV_CRLF)
        self.assertEqual(cuadros[0]["ball"][3], 0.0)
        self.assertEqual(cuadros[1]["ball"][3:], [1.25, 1])

    def test_columnas_faltantes(self):
        with self.assertRaises(lente.ErrorLente):
            lente.construir_cuadros("time,player\r\n0.0,A1\r\n")

    def test_tiempo_no_finito_indica_la_fila(self):
        with self.assertRaisesRegex(lente.ErrorLente, "línea 2"):
            lente.construir_cuadros(CSV_CRLF.replace("0.0,A1", "inf,A1", 1))


class TestCamara(unittest.TestCase):
    def test_centro_sintetico(self):
        # R = giro de 90° alrededor de z; t elegido para que C = (1, 2, 3).
        rot = [[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]
        centro = [1.0, 2.0, 3.0]
        tras = [-sum(rot[i][j] * centro[j] for j in range(3)) for i in range(3)]
        for got, want in zip(lente.centro_camara(rot, tras), centro):
            self.assertAlmostEqual(got, want)

    def test_camara_real_coincide_con_el_video(self):
        """Sin distorsión, el preset 'real' cae donde la calibración proyecta las esquinas (± pocos px)."""
        pre = lente.presets({**MODELO_GOLAZO, "k1": 0, "k2": 0}, CANCHA)
        real, signo = pre["presets"]["real"], pre["signo"]
        self.assertEqual(signo, -1.0)
        esperado = {(0, 0): (252.1, 123.6), (26.39, 0): (725.2, 198.7), (0, 19.21): (-59.3, 197.5),
                    (26.39, 19.21): (617.0, 404.0), (23.93, 9.55): (612.4, 251.8)}
        for (x, y), (u, v) in esperado.items():
            px = lente.proyectar(real, [x, y, 0.0], 720, 424, signo)
            self.assertAlmostEqual(px[0], u, delta=3)
            self.assertAlmostEqual(px[1], v, delta=3)

    def test_camara_real_con_distorsion_y_aspecto(self):
        pre = lente.presets(MODELO_GOLAZO, CANCHA)
        real, signo = pre["presets"]["real"], pre["signo"]
        # Píxeles de CameraModel.to_image de NitoMatch con la calibración de Golazo.
        esperado = {(13.195, 9.605, 0): (349.115, 198.161), (0, 0, 0): (260.490, 130.487),
                    (26.39, 19.21, 0): (555.611, 358.119), (26.39, 11.645, 2): (607.896, 223.387)}
        for punto, (u, v) in esperado.items():
            with self.subTest(punto=punto):
                px = lente.proyectar(real, list(punto), 720, 424, signo)
                self.assertAlmostEqual(px[0], u, delta=0.01)
                self.assertAlmostEqual(px[1], v, delta=0.01)
                px = lente.proyectar(real, list(punto), 360, 424, signo)
                self.assertAlmostEqual(px[0], u / 2, delta=0.01)
                self.assertAlmostEqual(px[1], 106 + v / 2, delta=0.01)
        self.assertIsNone(lente.proyectar(real, [100, 100, 0], 720, 424, signo))
        ojo, derecha, _, adelante = lente.base_camara(real, signo)
        fuera = [c + x * 100 + z for c, x, z in zip(ojo, derecha, adelante)]
        fuera[2] *= signo
        self.assertIsNone(lente.proyectar(real, fuera, 720, 424, signo))

    def test_arco_del_gol_a_la_derecha_en_todos_los_presets(self):
        pre = lente.presets(MODELO_GOLAZO, CANCHA)
        self.assertEqual(pre["arco_derecho_x"], 26.39)
        for nombre, cam in pre["presets"].items():
            if nombre == "arco":
                continue  # detrás del arco derecho: los arcos quedan uno delante del otro
            izq = lente.proyectar(cam, [0.0, 9.6, 0.0], 720, 424, pre["signo"])
            der = lente.proyectar(cam, [26.39, 9.6, 0.0], 720, 424, pre["signo"])
            self.assertGreater(der[0], izq[0], nombre)

    def test_detras_del_arco_derecho(self):
        pre = lente.presets(MODELO_GOLAZO, CANCHA)
        cam = pre["presets"]["arco"]
        cerca = lente.proyectar(cam, [26.39, 9.6, 0.0], 720, 424, pre["signo"])
        lejos = lente.proyectar(cam, [0.0, 9.6, 0.0], 720, 424, pre["signo"])
        self.assertGreater(cam["eye"][0], 26.39)
        self.assertGreater(cerca[1], lejos[1], "el arco derecho queda abajo (cerca)")


class TestCli(unittest.TestCase):
    def test_eventos_conservan_autogol_y_asistencia_de_la_corrida(self):
        doc = documento()
        doc["events"] = [{"t": 2, "type": "goal", "player": "B1", "team": "A", "own_goal": True},
                         {"t": 4, "type": "goal", "player": "A2", "team": "A", "assist": "A1"}]
        autogol, gol = lente.armar_datos(doc, {}, MODELO_GOLAZO, "Prueba")["eventos"]
        self.assertIs(autogol["own_goal"], True)
        self.assertEqual(gol["assist"], "A1")

    def test_desfase_del_video_se_lee_de_la_camara_calibrada(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, calib, video = corrida(Path(tmp))
            doc = documento()
            doc["match"]["sources"] = [{"camera": "cam1", "offset_s": 0}, {"camera": "cam2", "offset_s": 2.5}]
            (run / "match.json").write_text(json.dumps(doc))
            calib.write_text(json.dumps({"camera": "cam2", "model": MODELO_GOLAZO}))
            doc, cuadros, modelo = lente.leer_entradas(run, calib, video)
            camara = lente.armar_datos(doc, cuadros, modelo, "Prueba")["camara"]
            self.assertEqual((camara["id"], camara["offset_s"]), ("cam2", 2.5))
            calib.write_text(json.dumps({"camera": "otra", "model": MODELO_GOLAZO}))
            with self.assertRaises(lente.ErrorLente):
                lente.leer_entradas(run, calib, video)

    def test_marcador_incompleto_conserva_el_cero_conocido(self):
        doc = documento()
        doc["teams"][1]["goals"] = None
        doc["events"] = []
        datos = lente.armar_datos(doc, {}, MODELO_GOLAZO, "Prueba")
        self.assertIsNone(datos["equipos"]["B"]["goles"])
        self.assertEqual(datos["marcador"], "Pecheras 0 · Oscuros s/d")
        self.assertNotIn("el gol", datos["nota"])

    def test_rechaza_salida_no_vacia(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, calib, video = corrida(Path(tmp))
            salida = Path(tmp) / "out"
            salida.mkdir()
            (salida / "algo.txt").write_text("no tocar", encoding="utf-8")
            codigo, err = ejecutar(["--run", str(run), "--calib", str(calib), "--video", str(video),
                                    "--salida", str(salida)])
            self.assertEqual(codigo, 2)
            self.assertIn("no está vacía", err)
            self.assertEqual(sorted(p.name for p in salida.iterdir()), ["algo.txt"])

    def test_formato_invalido_no_crea_salida(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, calib, video = corrida(Path(tmp))
            (run / "match.json").write_text(json.dumps({**documento(), "version": "0.5"}), encoding="utf-8")
            salida = Path(tmp) / "out"
            codigo, err = ejecutar(["--run", str(run), "--calib", str(calib), "--video", str(video),
                                    "--salida", str(salida)])
            self.assertEqual(codigo, 2)
            self.assertIn("Versión no soportada", err)
            self.assertFalse(salida.exists())

    def test_html_autocontenido(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, calib, video = corrida(Path(tmp))
            salida = Path(tmp) / "out"
            codigo, _ = ejecutar(["--run", str(run), "--calib", str(calib), "--video", str(video),
                                  "--salida", str(salida)])
            self.assertEqual(codigo, 0)
            self.assertEqual((salida / "video.mp4").read_bytes(), video.read_bytes())
            pagina = (salida / "index.html").read_text(encoding="utf-8")
            self.assertNotRegex(pagina, r"https?://")
            bloque = re.search(r'<script type="application/json" id="datos">(.*?)</script>', pagina, re.S)
            self.assertIsNotNone(bloque)
            datos = json.loads(bloque.group(1))
            self.assertEqual(datos["marcador"], "Oscuros 1 – 0 Pecheras")
            self.assertEqual(datos["jugadores"]["A1"]["nombre"], "A1")
            self.assertIn("0", datos["cuadros"])
            self.assertNotIn("2", datos["cuadros"])
            self.assertIn("Provisorio", pagina)


if __name__ == "__main__":
    unittest.main()
