import copy
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jugadores  # noqa: E402


def jugador(pid: str, nombre: str | None = None, equipo: str = "A", **stats: object) -> dict:
    base = {k: None for k in ("distance_m", "top_speed_kmh", "time_seen_s", "sprints", "passes", "shots", "goals",
                              "assists", "interceptions", "saves", "passes_completed", "shots_on_target")}
    base.update(stats)
    return {"id": pid, "name": nombre, "number": None, "team": equipo, "track_ids": [], "stats": base}


def documento(eventos: list[dict], jugadores_: list[dict] | None = None, offset: float = 0.0,
              estimada: bool | None = True) -> dict:
    pitch = {"length_m": 30.0, "width_m": 16.0}
    if estimada is not None:
        pitch["size_estimated"] = estimada
    return {
        "format": "nitomatch.match",
        "version": "0.8",
        "sport": "football",
        "generator": {"name": "nitomatch", "version": "0.2.0"},
        "match": {"date": "2026-12-13", "pitch": pitch,
                  "sources": [{"camera": "cam1", "file": "cam1/tracks.csv", "offset_s": offset}]},
        "teams": [],
        "players": jugadores_ if jugadores_ is not None else [
            jugador("A1", "Alex"), jugador("A2", "Beto"), jugador("B1", "Caro", "B"), jugador("B2", None, "B")],
        "events": eventos,
    }


def jugadas_de(resultado: dict, pid: str) -> list[dict]:
    return next(j for j in resultado["jugadores"] if j["id"] == pid)["jugadas"]


class TestValidacion(unittest.TestCase):
    def test_fuentes_con_reloj_invalido(self) -> None:
        doc = documento([])
        fuente = doc["match"]["sources"][0]
        for valor in (None, False, "", float("inf"), float("nan")):
            fuente["offset_s"] = valor
            with self.subTest(valor=valor), self.assertRaises(jugadores.ErrorDatos):
                jugadores.validar(doc, "cam1")
            with self.assertRaises(jugadores.ErrorDatos):
                jugadores.validar_varias(doc)
        del fuente["offset_s"]
        self.assertEqual(jugadores.validar(doc, "cam1"), 0)

    def test_formato_invalido_rechazado(self) -> None:
        malos = [
            ("format", "nitofoot.match"), ("version", "0.9"), ("version", "1.0"), ("version", "0.7"),
            ("sport", "badminton"),
        ]
        for campo, valor in malos:
            doc = {**documento([]), campo: valor}
            with self.subTest(campo=campo, valor=valor), self.assertRaises(jugadores.ErrorDatos):
                jugadores.preparar(doc, 60.0)
        for version in ("0.8.foo", " 0.8 ", "0.80", None):
            with self.subTest(version=version), self.assertRaises(jugadores.ErrorDatos):
                jugadores.preparar({**documento([]), "version": version}, 60.0)
        for version in ("0.8", "0.8.1", 0.8):
            jugadores.preparar({**documento([]), "version": version}, 60.0)
        otra = documento([])
        with self.assertRaises(jugadores.ErrorDatos):
            jugadores.preparar(otra, 60.0, camara="cam2")
        dos = copy.deepcopy(otra)
        dos["match"]["sources"].append({"camera": "cam2", "file": "cam2/tracks.csv", "offset_s": 0})
        with self.assertRaises(jugadores.ErrorDatos):
            jugadores.preparar(dos, 60.0)
        repetido = documento([], [jugador("A1"), jugador("A1")])
        with self.assertRaises(jugadores.ErrorDatos):
            jugadores.preparar(repetido, 60.0)


class TestSeleccion(unittest.TestCase):
    def test_asistencia_compartida_y_arquero_que_recibe(self) -> None:
        doc = documento([
            {"t": 30.0, "type": "pass", "player": "A2", "team": "A", "to": "A1", "success": True},
            {"t": 31.0, "type": "goal", "player": "A1", "assist": "A2", "keeper": "B1", "team": "A"},
        ])
        antes = copy.deepcopy(doc)
        r = jugadores.preparar(doc, 120.0)
        self.assertEqual(doc, antes)
        self.assertEqual([(j["categoria"], j["t_video"]) for j in jugadas_de(r, "A1")], [("gol", 31.0)])
        self.assertEqual([(j["categoria"], j["t_video"]) for j in jugadas_de(r, "A2")], [("asistencia", 31.0)])
        self.assertEqual(jugadas_de(r, "B1"), [])
        self.assertEqual(r["pendientes"], [])
        clip = jugadas_de(r, "A1")[0]
        self.assertEqual((clip["inicio"], clip["fin"]), (20.0, 38.0))

    def test_gol_sin_autor_y_gol_en_contra_van_a_pendientes(self) -> None:
        doc = documento([
            {"t": 10.0, "type": "goal", "team": "A", "assist": "A2", "keeper": "B1", "reviewed": True},
            {"t": 40.0, "type": "goal", "player": "B2", "team": "A", "own_goal": True, "assist": "A1"},
            {"t": 70.0, "type": "save", "player": "X9", "team": "B"},
            {"t": 80.0, "type": "pass", "team": "A"},
        ])
        r = jugadores.preparar(doc, 120.0)
        motivos = {p["t"]: p["motivo"] for p in r["pendientes"]}
        self.assertEqual(sorted(motivos), [10.0, 40.0, 70.0])
        self.assertIn("sin autor", motivos[10.0])
        self.assertTrue(r["pendientes"][0]["reviewed"])
        self.assertIn("gol sin autor (evento revisado)", jugadores.html_indice(r, render=False))
        self.assertIn("en contra", motivos[40.0])
        self.assertIn("X9", motivos[70.0])
        self.assertEqual({(p["t"], p["jugador"], p["rol"]) for p in r["pendientes"]},
                         {(10.0, None, "gol"), (40.0, "B2", None), (70.0, "X9", "atajada")})
        asistencia = jugadores.preparar(documento([{"t": 5.0, "type": "goal", "player": "A1", "assist": "X9"}]), 60.0)
        self.assertEqual([(p["jugador"], p["rol"]) for p in asistencia["pendientes"]], [("X9", "asistencia")])
        self.assertEqual([j["categoria"] for j in jugadas_de(r, "A2")], ["asistencia"])
        self.assertEqual(jugadas_de(r, "A1"), [])
        self.assertEqual(jugadas_de(r, "B2"), [])

    def test_desfase_positivo_y_fuera_de_rango(self) -> None:
        doc = documento([
            {"t": 605.0, "type": "shot", "player": "A1", "team": "A"},
            {"t": 650.0, "type": "save", "player": "B1", "team": "B", "reviewed": True},
            {"t": 590.0, "type": "shot", "player": "A2", "team": "A"},
            {"t": 1000.0, "type": "interception", "player": "A2", "team": "A"},
        ], offset=600.0)
        r = jugadores.preparar(doc, 300.0)
        a1 = jugadas_de(r, "A1")[0]
        self.assertEqual((a1["t"], a1["t_video"], a1["inicio"], a1["fin"]), (605.0, 5.0, 0.0, 12.0))
        self.assertEqual(jugadas_de(r, "B1")[0]["t_video"], 50.0)
        self.assertTrue(jugadas_de(r, "B1")[0]["reviewed"])
        self.assertEqual(jugadas_de(r, "A2"), [])
        self.assertEqual(sorted(p["t"] for p in r["pendientes"]), [590.0, 1000.0])
        self.assertTrue(all("fuera" in p["motivo"] for p in r["pendientes"]))

    def test_clips_en_los_extremos(self) -> None:
        doc = documento([
            {"t": 0.0, "type": "shot", "player": "A1"},
            {"t": 59.5, "type": "shot", "player": "A2"},
            {"t": 60.0, "type": "interception", "player": "B1"},
        ])
        r = jugadores.preparar(doc, 60.0)
        self.assertEqual((jugadas_de(r, "A1")[0]["inicio"], jugadas_de(r, "A1")[0]["fin"]), (0.0, 7.0))
        self.assertEqual((jugadas_de(r, "A2")[0]["inicio"], jugadas_de(r, "A2")[0]["fin"]), (48.5, 60.0))
        self.assertEqual((jugadas_de(r, "B1")[0]["inicio"], jugadas_de(r, "B1")[0]["fin"]), (49.0, 60.0))

    def test_duplicados_prioridad_y_top(self) -> None:
        doc = documento([
            {"t": 100.0, "type": "shot", "player": "A1", "on_target": True},
            {"t": 101.0, "type": "goal", "player": "A1", "team": "A"},
            {"t": 105.0, "type": "interception", "player": "A1"},
            {"t": 108.0, "type": "interception", "player": "A1"},
            {"t": 20.0, "type": "shot", "player": "A1"},
            {"t": 24.0, "type": "shot", "player": "A1", "reviewed": True},
            {"t": 200.0, "type": "interception", "player": "A1"},
            {"t": 300.0, "type": "pass", "player": "A1", "success": True},
        ])
        r = jugadores.preparar(doc, 400.0, top=3)
        elegidas = [(j["categoria"], j["t"]) for j in jugadas_de(r, "A1")]
        self.assertEqual(elegidas, [("remate", 24.0), ("gol", 101.0), ("recuperacion", 108.0)])
        r1 = jugadores.preparar(doc, 400.0, top=1)
        self.assertEqual([(j["categoria"], j["t"]) for j in jugadas_de(r1, "A1")], [("gol", 101.0)])
        cascada = documento([{"t": 10.0, "type": "goal", "player": "A1"}, {"t": 15.0, "type": "save", "player": "A1"},
                             {"t": 20.0, "type": "shot", "player": "A1"}])
        elegidas = [(j["categoria"], j["t"]) for j in jugadas_de(jugadores.preparar(cascada, 60.0), "A1")]
        self.assertEqual(elegidas, [("gol", 10.0), ("remate", 20.0)])


class TestSalidas(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = documento([{"t": 12.0, "type": "save", "player": "B1"}], [
            jugador("A1", "<b>Ana & Co</b>", passes=10, passes_completed=7, goals=0, time_seen_s=250.5),
            jugador("A/2", None, passes=0, passes_completed=0, goals=None),
            jugador("B1", "Caro", "B", passes=None, passes_completed=3, saves=1),
            jugador("C<x>", None, "<i>B</i>"),
        ], estimada=None)

    def test_nulos_json_csv_y_pct(self) -> None:
        r = jugadores.preparar(self.doc, 60.0)
        por_id = {j["id"]: j for j in r["jugadores"]}
        self.assertEqual(por_id["A1"]["estadisticas"]["pct_pases"], 70.0)
        self.assertIsNone(por_id["A/2"]["estadisticas"]["pct_pases"])
        self.assertIsNone(por_id["B1"]["estadisticas"]["pct_pases"])
        self.assertEqual(por_id["A1"]["estadisticas"]["goals"], 0)
        self.assertIsNone(por_id["A/2"]["estadisticas"]["goals"])
        self.assertIsNone(r["cancha_estimada"])
        filas = list(csv.DictReader(io.StringIO(jugadores.csv_estadisticas(r))))
        fila = {f["id"]: f for f in filas}
        self.assertEqual(fila["A1"]["goals"], "0")
        self.assertEqual(fila["A/2"]["goals"], "")
        self.assertEqual(fila["A/2"]["pct_pases"], "")
        self.assertEqual(fila["A1"]["pct_pases"], "70.0")
        self.assertEqual(fila["B1"]["passes"], "")
        self.assertEqual(fila["A1"]["cancha_estimada"], "")
        ficha = json.loads(jugadores.json_texto(por_id["A/2"]))
        self.assertIsNone(ficha["estadisticas"]["goals"])
        self.assertEqual(ficha["jugadas"], [])

    def test_carpetas_seguras_html_escapado_y_solo_datos(self) -> None:
        r = jugadores.preparar(self.doc, 60.0)
        carpetas = [j["carpeta"] for j in r["jugadores"]]
        self.assertEqual(len(set(c.lower() for c in carpetas)), 4)
        self.assertTrue(all("/" not in c and c not in ("", ".", "..") for c in carpetas))
        pagina = jugadores.html_indice(r, render=False)
        self.assertIn("&lt;b&gt;Ana &amp; Co&lt;/b&gt;", pagina)
        self.assertNotIn("<b>Ana", pagina)
        self.assertIn("C&lt;x&gt;", pagina)
        self.assertNotIn("C<x>", pagina)
        self.assertNotIn("<i>B</i>", pagina)
        self.assertNotIn(".mp4", pagina)

    def test_estadisticas_faltantes_no_se_rellenan(self) -> None:
        doc = documento([], [{"id": "p1"}, {"id": "p2", "stats": None}, {"id": "p3", "stats": {"passes": 4}}])
        r = jugadores.preparar(doc, 60.0)
        for j in r["jugadores"]:
            esperados = {"passes": 4} if j["id"] == "p3" else {}
            stats = json.loads(jugadores.json_texto(j))["estadisticas"]
            for clave in [*jugadores.ESTADISTICAS, "pct_pases"]:
                with self.subTest(jugador=j["id"], clave=clave):
                    self.assertEqual(j["estadisticas"][clave], esperados.get(clave))
                    self.assertEqual(stats[clave], esperados.get(clave))
        for fila in csv.DictReader(io.StringIO(jugadores.csv_estadisticas(r))):
            esperados = {"passes": "4"} if fila["id"] == "p3" else {}
            for clave in [*jugadores.ESTADISTICAS, "pct_pases"]:
                self.assertEqual(fila[clave], esperados.get(clave, ""), (fila["id"], clave))

    def test_salida_existente_no_vacia_se_rechaza(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            destino = Path(tmp) / "salida"
            destino.mkdir()
            (destino / "previo.txt").write_text("x", encoding="utf-8")
            with self.assertRaises(jugadores.ErrorDatos) as ctx:
                jugadores.exportar(self.doc, Path(tmp) / "no-existe.mp4", destino, "cam1", 3, False)
            self.assertIn("no está vacía", str(ctx.exception))
            self.assertEqual([p.name for p in destino.iterdir()], ["previo.txt"])


if __name__ == "__main__":
    unittest.main()
