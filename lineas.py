"""Detecta líneas pintadas de la cancha para sumar a la calibración de NitoMatch (puntos de línea "x=?"/"y=?").

Uso con Python, NumPy y OpenCV instalados:
  python3 lineas.py CUADRO.jpg '{"banda cercana": [[x0,y0],[x1,y1]], ...}' [TOLERANCIA_PX]
Cada segmento es una guía aproximada (dos puntos sobre la línea, en píxeles del cuadro). Para cada uno se buscan
7 puntos blancos a lo largo de la guía, hasta TOLERANCIA_PX (10 por defecto) hacia cada lado.
Algoritmo: top-hat morfológico del canal V (HSV) con un elemento elíptico de 15×15 → píxeles más claros que su
entorno (> 22) y poco saturados (S < 70) = pintura blanca, aunque el césped esté iluminado de forma despareja.
Salida: JSON {nombre: [[x, y, n_pixeles_blancos], ...]}; descartar puntos con n bajo (< 8-15). Escribe además
CUADRO-tophat.png para revisar a ojo.
Las líneas curvas por el gran angular se pasan en tramos (dos o más segmentos por línea).
"""

import sys, json, cv2, numpy as np
from pathlib import Path

img = cv2.imread(sys.argv[1]); hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
v = hsv[...,2]; th = cv2.morphologyEx(v, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
white = ((th > 22) & (hsv[...,1] < 70)).astype(np.uint8)
ruta = Path(sys.argv[1])
cv2.imwrite(str(ruta.with_name(f"{ruta.stem}-tophat.png")), white * 255)
segs = json.loads(sys.argv[2]); TOL = float(sys.argv[3]) if len(sys.argv) > 3 else 10; out = {}
for name, (p0, p1) in segs.items():
    p0, p1 = np.array(p0, float), np.array(p1, float); d = p1 - p0; L = np.linalg.norm(d); u = d / L; n = np.array([-u[1], u[0]])
    pts = []
    for f in np.linspace(0.08, 0.92, 7):
        c = p0 + f * d; best = []
        for s in np.arange(-TOL, TOL + 0.5, 0.5):
            q = c + s * n; x, y = int(round(q[0])), int(round(q[1]))
            if 0 <= y < white.shape[0] and 0 <= x < white.shape[1] and white[y, x]: best.append(s)
        if best: q = c + np.mean(best) * n; pts.append([round(float(q[0]), 1), round(float(q[1]), 1), len(best)])
    out[name] = pts
print(json.dumps(out))
