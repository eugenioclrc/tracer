# Tracer

Tracer convierte una grabación de fútbol amateur en jugadas que se pueden volver a ver desde la ficha de cada jugador. El video del partido y la reconstrucción de la cancha comparten el mismo reloj. Al elegir una acción podés ver qué pasó, consultar las estadísticas del turno y descargar el recorte.

Podés abrir directamente [el gol de equipo de 2:15 en MP4](experiencia/clips/equipo-A-02-gol-135s.mp4). Para recorrer el partido completo con su cancha, las estadísticas y los demás clips, seguí los pasos de abajo.

## Cómo lo deberíamos probar

La experiencia incluye un partido de fútbol 6 en Área 51. Ya está procesado. Se puede recorrer desde una computadora o un celular, sin cuenta, contraseña ni claves de API.

1. **Abrí el partido.** En la pantalla «Tu partido», elegí **Ver destacados**. Deberías ver el marcador **4–3** y un selector de jugador en la parte superior. En un celular, desplazate hacia abajo para ver la galería.
2. **Compará dos jugadores.** Elegí **A1**, tocá **Mis jugadas** y reproducí una recuperación. Cambiá a **B1**. La galería y las estadísticas cambian con el perfil. En **Del equipo** también aparecen goles cuyo autor individual quedó sin identificar.
3. **Revisá un gol en la cancha.** Entrá en **Insights**. En **Minuto a minuto**, elegí **Goles** y tocá la marca del **2–0** en **2:15**. El video se ubica unos segundos antes para que veas cómo se arma la jugada. Dale play y alterná **Cámara** y **Cenital**. Los puntos representan a los jugadores en el mismo instante de la grabación.
4. **Descargá una jugada.** Volvé a **Destacados**, seleccioná una tarjeta de la galería y tocá **Descargar**. Se guarda un archivo MP4 que podés reproducir fuera de Tracer. **Crear destacado** también permite elegir inicio y fin, ponerle un título y guardar un recorte en ese navegador.
5. **Descargá las estadísticas.** Volvé a **Insights**, seleccioná **B1** y abrí **Descargar reporte completo**. Elegí **Planilla** para obtener un CSV, o **Datos** para obtener un JSON. El reporte de B1 contiene **11 pases completos de 14 intentados**.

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

## Usar otra grabación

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
