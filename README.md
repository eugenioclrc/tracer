# Tracer

Tracer convierte una grabación de fútbol amateur en jugadas que se pueden volver a ver desde la ficha de cada jugador. El video del partido y la reconstrucción de la cancha comparten el mismo reloj. Al elegir una acción podés ver qué pasó, consultar las estadísticas del turno y descargar el recorte. Un gol también se puede convertir en un video vertical con relato para compartir.

**[Abrir la demo de Tracer](https://eugenioclrc.github.io/tracer/experiencia/)** · [Destacados](https://eugenioclrc.github.io/tracer/experiencia/#/jugador/destacados) · [Insights](https://eugenioclrc.github.io/tracer/experiencia/#/jugador/insights) · [Gol del 2–0 en MP4](https://eugenioclrc.github.io/tracer/experiencia/clips/equipo-A-02-gol-135s.mp4)

## Cómo lo deberíamos probar

Para analizar tu propio archivo, seguí la sección [Cómo procesar un video](#cómo-procesar-un-video). La experiencia incluye un partido de fútbol 6 en Área 51. Ya está procesado. Podés recorrerla desde una computadora o un celular. El acceso de demostración usa datos precargados y el código se completa en el navegador.

1. **Abrí la [demo en GitHub Pages](https://eugenioclrc.github.io/tracer/experiencia/).** En la portada «Tu partido, jugada por jugada», elegí **Ver mis partidos**. Dejá el celular de prueba, tocá **Continuar**, verificá el código de demostración **482913** y abrí la tarjeta del partido de Área 51. Deberías ver el marcador **4–3** y un selector de jugador en la parte superior. En un celular, desplazate hacia abajo para ver la galería.
2. **Compará dos jugadores.** Elegí **A1**, tocá **Mis jugadas** y reproducí una recuperación. Cambiá a **B1**. La galería y las estadísticas cambian con el perfil. En **Del equipo** también aparecen goles cuyo autor individual quedó sin identificar.
3. **Revisá un gol en la cancha.** Entrá en **Insights**. En **Minuto a minuto**, elegí **Goles** y tocá la marca del **2–0** en **2:15**. El video se ubica unos segundos antes para que veas cómo se arma la jugada. El video empieza a reproducirse. Alterná **Cámara** y **Cenital**. Los puntos representan a los jugadores en el mismo instante de la grabación.
4. **Descargá una jugada.** Volvé a **Destacados**, seleccioná una tarjeta de la galería y tocá **Descargar**. Se guarda un archivo MP4 que podés reproducir fuera de Tracer. **Crear destacado** también permite elegir inicio y fin, ponerle un título y guardar un recorte en ese navegador.
5. **Descargá las estadísticas.** Volvé a **Insights**, seleccioná **B1** y abrí **Descargar reporte completo**. Elegí **Planilla** para obtener un CSV, o **Datos** para obtener un JSON. El reporte de B1 contiene **11 pases completos de 14 intentados**.
6. **Creá un highlight relatado.** Volvé a **Destacados**, entrá en **Del equipo** y abrí el **Gol · 2–0**. Tocá **Crear highlight relatado** y elegí relator: **Pollo Vignolo**, **Mariano Closs** o **Víctor Hugo Morales**. Vas a leer el relato y ver un video vertical listo para compartir en X o descargar.

Para probar el ingreso de un predio, abrí **Acceso predios** desde la portada y tocá **Ingresar** con los datos de prueba precargados (usuario `admin@area51`, contraseña `tracer-area51`). Vas a ver **Partidos del predio**. Abrí la tarjeta de Área 51 para ver el partido.

### Ejecutarlo en tu computadora

Necesitás Git y Ruby con WEBrick para servir el sitio. La demo y sus medios vienen en el repositorio. Las herramientas de análisis son opcionales.

```sh
git clone https://github.com/eugenioclrc/tracer.git
cd tracer
ruby -run -e httpd experiencia -b 127.0.0.1 -p 8000
```

Abrí [Tracer en localhost](http://127.0.0.1:8000/) y seguí los cinco pasos de arriba. Si Ruby indica que falta WEBrick, instalalo con `gem install webrick` y volvé a ejecutar el servidor. Dejá la terminal abierta mientras uses la demo. Para detenerla, presioná Ctrl+C.

## Qué representa cada dato

El ejemplo incluye 12 jugadores, 29 jugadas descargables y un video de 12:30, sin pista de audio. La actividad analizada llega a 11:50. Los siete goles del 4–3 fueron revisados en video. En esta grabación se publican como goles de equipo, porque la identidad de quien dio el último toque quedó sin confirmar.

Los identificadores A1–A6 y B1–B6 son los del seguimiento. El color y la posición pueden confundirse cuando dos jugadores se tapan. La distancia, la velocidad, los sprints y el mapa de calor se estiman a partir de la trayectoria y de la calibración de la cámara. El tiempo visible cuenta los intervalos en los que hubo trayectoria. Pases y recuperaciones son inferencias del motor. Una raya o un valor vacío indica que falta esa medición.

El highlight relatado es una demostración. Las voces de los relatores están generadas con IA y la pantalla lo aclara. Los tres videos del gol del 2–0 ya vienen armados, por eso el botón aparece solo en esa jugada.

## Cómo procesar un video

Usá un MP4 de cámara fija con el mayor campo de juego visible. Si ambos arcos entran en el plano, es más fácil revisar los goles. Si el video es largo, arrancá con dos minutos para revisar el encuadre y la calibración. El análisis corre en tu computadora.

Cloná este repositorio con `git clone https://github.com/eugenioclrc/tracer.git` y entrá con `cd tracer`. Desde allí instalá el motor una sola vez. En macOS o Linux necesitás Git, Bash, Python 3.12, FFmpeg con ffprobe y npm. Para Node.js usá la serie 24 a partir de 24.11 o la serie 22 a partir de 22.22. El instalador descarga las dependencias y los modelos.

```sh
git clone https://github.com/nitocode/nitomatch.git nitomatch
git -C nitomatch checkout --detach e1672544
bash nitomatch/setup.sh --torch=mps
bash nitomatch/football.sh doctor
```

El ejemplo de instalación usa una Mac con Apple Silicon. En una máquina sin GPU compatible usá `bash nitomatch/setup.sh --torch=cpu`. El primer uso descarga los pesos de detección. `doctor` muestra el dispositivo elegido.

Para marcar la cancha con el mouse necesitás una sesión de escritorio. Si OpenCV informa que carece de soporte gráfico al abrir la ventana, instalá la variante gráfica en el entorno del motor. El ejemplo de Área 51 usa puntos guardados y corre sin ventana.

```sh
nitomatch/backend/.venv/bin/python -m pip uninstall -y opencv-python-headless
nitomatch/backend/.venv/bin/python -m pip install --force-reinstall --no-deps opencv-python
```

### Procesar una grabación de una cámara

```sh
bash procesar.sh mi-video.mp4 mi-partido
```

`mi-partido` tiene que ser una carpeta nueva. El comando prepara una copia del video sin tocar el original y abre la calibración. En la ventana, marcá un punto en el video y su equivalente en el mapa. Distribuí las marcas por la cancha y usá esquinas, bases de los postes y puntos de líneas pintadas. Pulsá `f` para ver el ajuste. Si la proyección coincide con las líneas y los arcos visibles, guardá con `w`. El control queda en `mi-partido/calib/cam1.check.jpg`.

El ejemplo usa cinco jugadores por lado. Para fútbol 6, anteponé `TRACER_JUGADORES=6` al comando. Podés completar los colores de las pecheras y las medidas reales en `match.ejemplo.yaml` antes de empezar. El motor estima las dimensiones si no se las das.

Después de calibrar, el comando ejecuta la detección y el seguimiento, mide si se movió la cámara, asigna equipos, reúne los fragmentos de pistas en IDs de jugador y fusiona las posiciones en el reloj del partido. A partir de esas posiciones genera eventos, estadísticas, las fichas y la lente. El registro de eventos y las identidades quedan para revisión.

| Archivo | Qué vas a encontrar |
| --- | --- |
| `mi-partido/fichas/index.html` | Fichas por ID, estadísticas y recortes de las acciones detectadas |
| `mi-partido/lente/index.html` | Video y reconstrucción cenital sincronizados |
| `mi-partido/run/match.json` | Eventos y estadísticas exportados por NitoMatch |
| `mi-partido/run/positions.csv` | Posiciones que usa la lente |

Para abrir la lente con reproducción y búsqueda dentro del MP4, ejecutá `ruby -run -e httpd mi-partido/lente -b 127.0.0.1 -p 8001` y abrí [la vista local](http://127.0.0.1:8001/). Las fichas quedan en `mi-partido/fichas/index.html`.

### Repetir la prueba de dos minutos

El ejemplo incluye marcas para la cámara principal de Área 51 a 1280 × 720. Este comando prepara el tramo 4:00–6:00 del MP4 incluido y vuelve a ejecutar la detección desde los píxeles. Las marcas se aplican únicamente a ese encuadre.

```sh
TRACER_PUNTOS=area51-720p.puntos.yaml TRACER_JUGADORES=6 \
  bash procesar.sh experiencia/video.mp4 prueba-area51 --start 240 --duration 120 --height 720 --fps 12
```

En una Mac con Metal, el comando procesó **1.440 cuadros** en 89 s y generó **12 fichas**, seis recortes de recuperaciones y una lente con 1.200 instantes. La calibración tuvo 2,47 px de error sobre las marcas. En **A2** podés abrir la recuperación **0:32,6** del recorte, que corresponde a **4:32,6** del video incluido. Es una clasificación automática del motor.

### Dos cámaras

Prepará ambas fuentes del mismo partido y agregá una segunda cámara al mismo `match.yaml`, con su video y calibración propios. Calibrá y corré `detect`, `drift`, `teams`, `identify` y `name` para cada cámara, guardando las pistas en `run/cam1/tracks.csv` y `run/cam2/tracks.csv`. Los comandos del script muestran sus argumentos.

Antes de fusionar, calculá el desfase de las **copias preparadas** con el audio o un reloj que se vea en ambas. Si el motor no encuentra un desfase fiable, buscá un mismo momento visible en los dos cuadros. Registrá `offset_s: 0` para cam1 y, para cam2, los segundos que hay que sumar a su tiempo para obtener el tiempo de cam1.

```sh
bash nitomatch/football.sh sync --match mi-partido/match.yaml
```

Corré `fuse`, `events` y `stats` una vez, con las dos cámaras en ese archivo y la calibración de cam1 para `stats`. Para exportar fichas, pasá a `jugadores.py` un `--video camN=ruta` y un `--calib camN=ruta` por cámara. Para la lente, elegí una cámara como video principal.

### Volver a exportar una corrida existente

Con una corrida de fútbol de NitoMatch en formato `nitomatch.match` 0.8, podés generar tu propia ficha. Necesitás Python 3.10 o posterior y FFmpeg con ffprobe en el PATH. El video debe corresponder a la misma cámara y al mismo período de la corrida. Elegí una carpeta de salida nueva.

```sh
python3 jugadores.py --match mi-partido/match.json \
  --video mi-partido/cam1.mp4 --camara cam1 --top 3 --salida mis-highlights
```

Abrí `mis-highlights/index.html`. Cada jugador tiene su ficha, sus clips y un resumen. `estadisticas.csv` reúne los números de todos. Para dos cámaras, pasá un video y una calibración por cada identificador de cámara presente en el partido.

```sh
python3 jugadores.py --match mi-partido/match.json \
  --video cam1=mi-partido/cam1.mp4 --video cam2=mi-partido/cam2.mp4 \
  --calib cam1=mi-partido/calib/cam1.json --calib cam2=mi-partido/calib/cam2.json \
  --top 3 --salida mis-highlights-dos-camaras
```

Si la corrida incluye `positions.csv`, podés generar la vista sincronizada de video y cancha con una de las cámaras.

```sh
python3 lente.py --run mi-partido --calib mi-partido/calib/cam1.json \
  --video mi-partido/cam1.mp4 --salida mi-lente
ruby -run -e httpd mi-lente -b 127.0.0.1 -p 8001
```

Abrí [la Lente en localhost](http://127.0.0.1:8001/). El motor que produce las pistas, la fusión y el archivo de partido es [NitoMatch](https://github.com/nitocode/nitomatch). Tracer aporta la herramienta de ajuste de líneas de cancha, la selección y exportación de highlights por jugador y por cámara, y la interfaz para explorar y descargar cada jugada.
