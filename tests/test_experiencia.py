import json
from pathlib import Path
import runpy
import unittest

EXPERIENCIA = Path(__file__).resolve().parents[1] / "experiencia"
validar = runpy.run_path(str(EXPERIENCIA / "build.py"))["validar_match_de_lente"]


class TestDatosDelPartido(unittest.TestCase):
    def test_las_estadisticas_corresponden_a_la_jugada_filmada(self):
        datos = json.loads((EXPERIENCIA / "datos.json").read_text())
        match = json.loads((EXPERIENCIA / "match.json").read_text())
        validar(datos, match)
        match["events"][0]["t"] += 10
        with self.assertRaisesRegex(ValueError, "match.json no coincide"):
            validar(datos, match)
