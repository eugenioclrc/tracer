import importlib.util
import json
import sys
from pathlib import Path
import subprocess
import tempfile
import unittest

RAIZ = Path(__file__).resolve().parent.parent
PYTHON = sys.executable


@unittest.skipUnless(importlib.util.find_spec("cv2") and importlib.util.find_spec("numpy"), "requiere OpenCV y NumPy")
class TestLineas(unittest.TestCase):
    def test_el_cuadro_png_se_conserva(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "cuadro.png"
            subprocess.run(
                [PYTHON, "-c",
                 "import cv2, numpy as np, sys; img = np.full((40, 40, 3), 42, np.uint8); "
                 "img[19:21] = 255; assert cv2.imwrite(sys.argv[1], img)", str(ruta)],
                check=True,
            )
            original = ruta.read_bytes()
            resultado = subprocess.run(
                [PYTHON, "-I", str(RAIZ / "lineas.py"), str(ruta),
                 '{"banda": [[4,20],[35,20]]}'],
                capture_output=True, text=True, check=True,
            )
            self.assertEqual(ruta.read_bytes(), original)
            self.assertTrue((ruta.parent / "cuadro-tophat.png").is_file())
            self.assertEqual(len(json.loads(resultado.stdout)["banda"]), 7)
