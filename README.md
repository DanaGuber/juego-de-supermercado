# 🛒 Manos al Carrito

Juego de supermercado controlado **solamente con la mano**, usando la webcam y
MediaPipe. La punta del índice es el cursor: apoyala sobre un producto de la
lista, arrastralo hasta el carrito y soltalo.

La cámara aparece de fondo, atenuada, así que se siente como un juego de
realidad aumentada sobre tu escritorio.

```
┌──────────────────────── GÓNDOLA ────────────────────────┐ ┌── CARRITO ──┐
│   🍎      🍌      🥛      🍞                            │ │             │
│  ─────────────────────────────────────────────          │ │   🛒        │
│   🧀      🥫      🍎      🧴                            │ │             │
└─────────────────────────────────────────────────────────┘ └─────────────┘
```

## Requisitos

- Windows, macOS o Linux con webcam (en Windows se probó con DirectShow).
- Python 3.10 o superior.
- ~350 MB de disco para dependencias y el modelo de MediaPipe.

El modelo `models/hand_landmarker.task` se descarga solo la primera vez que
abre la cámara. Si preferís bajarlo a mano:

```
https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
```

## Instalación

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -r requirements.txt
```

En macOS/Linux, el intérprete es `.venv/bin/python`.

## Jugar

```powershell
.\.venv\Scripts\python main.py
```

También podés usar `.\run.ps1`, que crea el entorno la primera vez y arranca el
juego.

### Mecánica

| Acción | Cómo |
| --- | --- |
| Mover el cursor | Punta del dedo índice |
| Agarrar un producto | Mantener el índice quieto sobre la tarjeta **3 segundos** (se llena un anillo) |
| Llevar el producto | Mover la mano con el producto “pegado” al cursor |
| Soltar en el carrito | Abrir la palma **0.22 s**, o quedarse quieto sobre la canasta **0.55 s** |
| Cancelar | Soltar la palma fuera del carrito, o perder la mano (el producto vuelve a la góndola) |

Una partida son **5 jugadas**. En cada una la lista de compra es distinta:
se sortean 4 productos del catálogo (uno de ellos x2) en orden aleatorio, y la
góndola se arma con lo justo para completarla más 3 distractores, todo mezclado.
Si entregás algo que no está en la lista, sumás un error y perdés puntos. El
puntaje de cada jugada combina aciertos, errores y un bonus por tiempo; al
terminar la quinta se muestra el resumen de la partida y el juego se acaba.

Entre jugadas (y al final) se sigue con la palma abierta ~1 s, `Espacio`/`Enter`
o clic.

### Teclado y mouse

| Tecla | Acción |
| --- | --- |
| `Espacio` / `Enter` | Empezar / pasar a la siguiente jugada / jugar de nuevo al final |
| `R` | Reiniciar la partida completa (vuelve a la jugada 1) |
| `P` | Pausa |
| `C` | Mostrar u ocultar la cámara de fondo |
| `H` | Mostrar u ocultar el esqueleto de la mano |
| `M` | Silenciar el sonido |
| `F` | Pantalla completa |
| `Esc` | Salir |

Si no hay cámara (o falla), el mouse funciona como cursor de respaldo y se
puede empezar con clic o `Espacio`.

## Opciones de línea de comandos

```powershell
python main.py --camera 1      # usar otra cámara
python main.py --no-camera     # jugar con el mouse
python main.py --demo          # autopiloto: la mano virtual completa la compra
python main.py --mute          # arrancar sin sonido
python main.py --fullscreen    # arrancar en pantalla completa
python main.py --csv-dir datos # cambiar la carpeta de los CSV
python main.py --sujeto 7      # empezar a numerar en sujeto_07.csv
python main.py --csv-hz 30     # máximo 30 filas/s (0 = todos los cuadros)
python main.py --no-csv        # no guardar el CSV de la partida
```

`--demo` sirve para ver la lógica completa sin cámara: agarra, arrastra, suelta
y juega las 5 jugadas solo (unos 2 minutos).

## Registro CSV de cada partida

Cada vez que se inicia o reinicia una partida se crea un archivo nuevo en
`registros/`: `sujeto_01.csv`, `sujeto_02.csv`, `sujeto_03.csv`, etc. El número
sigue la numeración existente, así que nunca se sobrescribe una sesión anterior.
Si se reinicia con `R` (o con la palma en la pantalla final), se abre el CSV del
sujeto siguiente.

Cada fila corresponde a un cuadro del juego (60 por segundo si no se usa
`--csv-hz`) e incluye:

- **Identificación y tiempo**: `sujeto`, `sesion`, `ronda`, `estado`,
  `t_sesion_s`, `t_ronda_s`, `cuadro`, `fecha_hora`, `fps`.
- **Eventos**: `eventos` marca `inicio_sesion`, `inicio_ronda`, `captura`,
  `suelta_correcta`, `suelta_incorrecta`, `suelta_duplicada`, `cancelacion`,
  `fin_ronda` y `fin_sesion`, con `pid`, posiciones y motivo cuando aplica.
- **Lista**: `lista` (pedido original), `lista_restante`, `restantes`,
  `recogidos`, `puntaje`, `errores`, `total_pedidos`.
- **Objetos**: para cada una de las 8 tarjetas, `item_XX_pid`, `en_lista`,
  `restantes`, `estado` (`shelf`/`lifted`/`to_shelf`/`to_cart`/`used`),
  `x_px`, `y_px`, `home_x_px`, `home_y_px` y `escala`.
- **Mano y controles**: `mano_presente`, `mano_abierta`, `dedos_extendidos`,
  `cursor_x_px/y_px`, objetivo normalizado y en píxeles, `dwell_frac`,
  `dwell_s`, `dwell_item`, `arrastrando`, `arrastre_s`, `suelta_frac`,
  `palma_s`, `en_zona_carrito`.
- **Landmarks**: los 21 puntos con `lm_XX_x/y/z/vis` normalizados y
  `lm_XX_px/py` en píxeles de pantalla, más `mano_promedio_*`, `palma_*` e
  `indice_punta_*`.

Cuando se juega con mouse o en `--demo` no hay landmarks reales y esas celdas
quedan vacías, pero el resto del registro (lista, objetos y eventos) se guarda
igual. Los CSV se ignoran en Git para no subir datos de participantes.

## Cómo se detecta la mano

`handcart/tracking.py` corre dos hilos:

1. **Captura**: lee la webcam a 1280×720 y la espeja (para que el cursor
   coincida con lo que ves en pantalla).
2. **Detección**: reduce el cuadro a 512×288, lo pasa al `HandLandmarker` de
   MediaPipe Tasks en modo VIDEO y publica una muestra con la punta del índice,
   los 21 puntos de la mano y cuánto está abierta.

La apertura de la mano se calcula contando dedos extendidos (ángulo del dedo
mayor a 150° y punta más lejos de la muñeca que la articulación), y se suaviza
para que no tiemble.

El cursor del juego, en cambio, se interpola suavemente en `handcart/game.py`,
así el temblor natural de la mano no arruina el “dwell” de 3 segundos.

## Estructura

```
main.py                  punto de entrada
handcart/
  app.py                 ventana, bucle principal, cámara, teclado, autopiloto
  game.py                estado, layout, dwell/arrastre/soltado, dibujo
  tracking.py            hilos de captura y detección MediaPipe
  ui.py                  paneles, textos, emojis, brillos, carrito
  audio.py               efectos de sonido generados por código
  config.py              paleta, tiempos, catálogo y generador de listas
  recorder.py            CSV por partida: eventos, objetos y landmarks
registros/
  sujeto_01.csv          datos de la primera partida (se crea solo)
tools/
  smoke.py               prueba de humo de la mecánica completa
  audit.py               auditoría de layout y de píxeles (sin ojos)
  shots.py               capturas del juego en docs/
models/
  hand_landmarker.task   modelo de MediaPipe (se descarga solo)
```

## Ajustar la dificultad

Todo lo interesante vive en `handcart/config.py`:

- `DWELL_SELECT`: segundos con el dedo apoyado para agarrar (3.0).
- `DROP_HOLD`: segundos quieto sobre el carrito para soltar (0.55).
- `PALM_HOLD`: segundos con la palma abierta para soltar (0.22).
- `OPEN_THRESHOLD`: cuán abierta debe estar la mano (0.72).
- `HAND_LOST_GRACE`: margen antes de cancelar si se pierde la mano (0.9).
- `ROUNDS`: jugadas por partida (5).
- `LIST_SIZE` / `DOUBLES`: productos distintos por lista (4) y cuántos piden 2 unidades (1).
- `SHELF_SLOTS`: tarjetas en la góndola (8); debe alcanzar para las unidades de la lista.

Las listas y la góndola se sortean con `roll_level()`; los productos y sus
emojis están en `CATALOG`. Se pueden agregar productos sin tocar el resto del código.

## Pruebas

```powershell
.\.venv\Scripts\python tools\smoke.py   # mecánica, listas, dibujo y CSV por partida
.\.venv\Scripts\python tools\audit.py   # layout en 3 resoluciones + auditoría de píxeles
.\.venv\Scripts\python tools\shots.py   # capturas en docs/
```

`smoke.py` también verifica el sorteo de listas, las 5 jugadas y que se creen
`sujeto_01.csv` / `sujeto_02.csv` con los 21 landmarks y los eventos. `audit.py`
y `smoke.py` corren sin ventana real (SDL dummy) y sin cámara.

## Problemas frecuentes

- **“cámara no disponible”**: otra aplicación la está usando. Cerrá Zoom/Teams/
  OBS o probá `--camera 1`.
- **El cursor va lento**: la detección corre en CPU. Cerrá otras apps pesadas;
  en `tracking.py` podés bajar `PROCESS_W`/`PROCESS_H` si hace falta.
- **No engancha el producto**: el dedo índice tiene que quedar dentro de la
  tarjeta y quieto; el anillo del cursor muestra el progreso.
- **Se suelta solo al agarrar**: es el margen `DRAG_GRACE`; abrí la palma
  después de ese instante.
- **Sin sonido**: `audio.py` se degrada solo si no hay dispositivo; probá `M`.

## Próximos pasos

- Más variantes de nivel (listas más largas, góndolas más grandes).
- Dificultad progresiva (menos tiempo, más distractores).
- Récords locales y modo contrarreloj.
- Calibración guiada de la mano al inicio.
