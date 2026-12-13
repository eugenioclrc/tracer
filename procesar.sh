#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 ]]; then
  echo 'Uso: bash procesar.sh VIDEO SALIDA [opciones de football prepare]' >&2
  exit 2
fi

raiz="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
motor="${NITOMATCH_DIR:-$raiz/nitomatch}"
python_motor="$motor/backend/.venv/bin/python"
video="$1"
salida="$2"
shift 2

jugadores="${TRACER_JUGADORES:-5}"
if [[ ! "$jugadores" =~ ^([5-9]|10|11)$ ]]; then
  echo 'TRACER_JUGADORES debe ser un número entre 5 y 11.' >&2
  exit 2
fi
if [[ ! -f "$video" || ! -x "$python_motor" ]]; then
  echo 'Verificá la ruta del video y la instalación de NitoMatch.' >&2
  exit 2
fi
if [[ -n "${TRACER_PUNTOS:-}" && ! -f "$TRACER_PUNTOS" ]]; then
  echo 'No se encontró el archivo de puntos de calibración.' >&2
  exit 2
fi
if ! mkdir -- "$salida"; then
  echo 'Usá una carpeta de salida nueva dentro de una carpeta existente.' >&2
  exit 2
fi

match="$salida/match.yaml"
preparado="$salida/preparado.mp4"
calibracion="$salida/calib/cam1.json"
corrida="$salida/run"
pistas="$corrida/cam1/tracks.csv"
sed "s/^  players_per_side: 5$/  players_per_side: $jugadores/" "$raiz/match.ejemplo.yaml" > "$match"

football() {
  bash "$motor/football.sh" "$@"
}

football prepare "$video" "$@" -o "$preparado"
if [[ -n "${TRACER_PUNTOS:-}" ]]; then
  football calibrate --match "$match" --camera cam1 --points "$TRACER_PUNTOS" --no-window
else
  football calibrate --match "$match" --camera cam1
fi
if [[ ! -s "$calibracion" ]]; then
  echo 'Guardá la calibración para poder detectar y proyectar posiciones.' >&2
  exit 1
fi
football detect "$preparado" -o "$pistas"
football drift "$pistas" --match "$match" --camera cam1
football teams "$pistas" --match "$match" --camera cam1
PYTHONPATH="$motor/backend" "$python_motor" "$raiz/identify_parche.py" identify "$pistas" --match "$match" --camera cam1
football name "$pistas" --match "$match" --camera cam1
football fuse "$corrida" --match "$match"
football events "$corrida" --match "$match"
football stats "$corrida/positions.csv" --calib "$calibracion" --match "$match" -o "$corrida/match.json"
python3 "$raiz/jugadores.py" --match "$corrida/match.json" --video "$preparado" --camara cam1 --top 3 --salida "$salida/fichas"
python3 "$raiz/lente.py" --run "$corrida" --calib "$calibracion" --video "$preparado" --salida "$salida/lente"
