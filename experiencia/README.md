# Experiencia Tracer

[Abrir la experiencia publicada](https://eugenioclrc.github.io/tracer/experiencia/) · [Destacados](https://eugenioclrc.github.io/tracer/experiencia/#/jugador/destacados) · [Insights](https://eugenioclrc.github.io/tracer/experiencia/#/jugador/insights)

En la portada, tocá **Ver mis partidos**, dejá el celular de prueba y tocá **Continuar**. Cuando se complete el código local **482913**, tocá **Verificar** y abrí el partido.

Elegí un jugador por su ID de seguimiento. **Destacados** permite ver las jugadas del jugador y de su equipo, crear un recorte, copiar su enlace y descargarlo. **Insights** sincroniza el video con la cancha y la línea de tiempo, muestra métricas del partido y exporta CSV o JSON.

El marcador cuenta los goles del equipo. Si un gol carece de una atribución individual, aparece en las jugadas del equipo. Las métricas físicas son estimaciones del seguimiento. Los recortes propios se guardan en el navegador para el partido y jugador seleccionados. La descarga de recortes propios requiere compatibilidad del navegador con MediaRecorder y la captura de video.

## Compilar y servir

En esta misma carpeta, colocá las siguientes entradas.

| Archivo | Contenido |
| --- | --- |
| `datos.json` | Objeto del bloque JSON `datos` del export de la Lente. Incluye `cancha`, `equipos`, `jugadores`, `eventos`, `cuadros` y los presets de `camara`. |
| `video.mp4` | Video del partido correspondiente al export. |
| `match.json` | Opcional. Estadísticas y mapas de calor del mismo partido, con los mismos IDs de seguimiento. |
| `clips/clips.json` | Opcional. Lista de clips. Cada clip indica `categoria`, `equipo`, `jugador` (o `null` para una jugada de equipo), `t` en el reloj del partido e `inicio` y `fin` en segundos del video fuente. `archivo` apunta a un MP4 dentro de `clips/`. `poster` puede apuntar a una miniatura local. |
| `highlights/highlights.json` | Opcional. Relatores y videos verticales ya armados. `t` y `categoria` los enganchan con un clip. Sin este archivo, el botón **Crear highlight relatado** no aparece. |

Ejecutá `python3 build.py` para generar `index.html`. Serví la carpeta con un servidor estático que acepte solicitudes HTTP Range y abrí `index.html`. El sitio funciona en la raíz o en un subdirectorio. Los MP4 y las miniaturas deben permanecer en sus rutas relativas al HTML.

La compilación no necesita dependencias de Python ni servicios externos. Los archivos de entrada y los medios se preparan por separado.
