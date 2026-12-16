# Detección de fallas en madera con línea láser

Programa en Python + OpenCV que mira una línea láser proyectada sobre la madera
mientras avanza por el eje o cinta, y registra **en qué segundo exacto** (desde que
se inicia el programa) y **a qué altura en mm sobre la base** aparece cada falla:

| Tipo | Qué ve el programa | Falla típica |
|---|---|---|
| `CORTE` | la línea láser desaparece en un tramo | grieta, quiebre, hueco, nudo saltado |
| `SOBRESALE` | la línea se desplaza hacia el lado de "sobresale" | nudo, protuberancia, astilla levantada |
| `HUNDIMIENTO` | la línea se desplaza hacia el otro lado | hendidura, quiebre hundido |
| `ESCALON` | desplazamiento largo o que llega al borde | desnivel, mal corte, pieza mal apoyada |
| `CURVATURA` | toda la línea se arquea | pieza curvada, torcida o combada |
| `MANCHA` | la línea sigue pero pierde mucho brillo | nudo oscuro, corteza, mancha |

Además registra cuándo **entra** y **sale** cada pieza.

Al terminar genera, en `sesiones/sesion_AAAAMMDD_HHMMSS/`:

- `informe.pdf`: datos de la sesión, resumen por tipo, gráficos en el tiempo, tabla de
  todos los eventos e imagen de cada falla (completa + ampliada).
- `eventos.csv`: un evento por fila (inicio, fin, duración, hora, altura desde/hasta, desvío en mm, etc.).
- `mediciones.csv`: una fila por segundo con el estado de la línea y la imagen de ese segundo.
- `serie.csv`: una fila por **cada imagen** analizada (para ver todo al detalle).
- `perfiles.csv`: el perfil completo de la línea (altura, posición y desvío) cada segundo.
- `imagenes/`: una imagen anotada **cada 1 segundo** (`t_000012.000s.jpg`).
- `eventos/`: la imagen de cada falla en su instante más marcado.

Los CSV usan `;` y coma decimal para abrirse directo en Excel en español
(se puede cambiar con `"csv_excel_es": false`).

---

## Uso rápido

1. Instalar Python 3.10+ desde python.org (marcar *Add Python to PATH*).
2. Conectar la cámara, encender el láser y poner la madera bajo la línea.
3. Doble clic en **`INICIAR.bat`**. El programa:
   - instala lo que falte,
   - la primera vez busca la cámara 1080p y la ajusta sola para ver bien la línea láser,
   - si no hay calibración, abre la **calibración guiada** con las instrucciones en la
     misma ventana (4 pasos, con el mouse y el teclado),
   - empieza a medir; con **Q** termina, genera el informe PDF + CSV y abre el PDF.
4. Para calibrar de nuevo (si se mueve la cámara o el láser): **`RECALIBRAR.bat`**.

Si algo falla, el detalle queda en `errores.log` y las fotos del ajuste de cámara en
`diagnostico/`.

## 1. Instalación manual (Windows)

1. Instalar Python 3.10 o más nuevo desde python.org (marcar *Add Python to PATH*).
2. Abrir esta carpeta en Visual Studio Code y, en la terminal:

   ```
   python -m pip install -r requirements.txt
   ```
   (o doble clic en `instalar.bat`).

3. Probar sin cámara, con un video simulado que trae defectos conocidos:

   ```
   python simular.py
   python monitor.py --fuente prueba/video_prueba.mp4 --cal prueba/calibracion_prueba.json
   ```
   (o `prueba_simulada.bat`). El informe debe mostrar 5 eventos: SOBRESALE a los 2,000 s
   (60–80 mm), CORTE a los 4,000 s (100–105 mm), ESCALON a los 6,000 s (0–40 mm),
   MANCHA a los 7,500 s (120–130 mm) y CURVATURA a los 8,500 s.

## 2. Montaje

```
            cámara (fija, 30–45° respecto al láser, desplazada hacia un lado)
               \
                \           línea vertical del láser sobre la cara de la madera
                 \                 |
   nivel láser ===>  ======[ madera ]======>  avance
   (a la altura de          |
    la cinta)      ---------+--------------  línea horizontal = base 0 mm (eje/cinta)
```

- **Láser**: el nivel de líneas proyecta la línea **vertical** sobre la cara de la madera,
  justo donde pasan los defectos, y la línea **horizontal** marca la base. Para que la
  línea horizontal quede exactamente en la base (0 mm), el nivel debe estar a la altura
  de la superficie del eje/cinta. Si no se puede, la base se marca a mano en la
  calibración (tecla `M` en vez de `B`). Si la línea horizontal cruza la madera más
  arriba, el programa ignora esas pocas filas (no las cuenta como corte).
  Montarlo en un soporte firme **separado** de la máquina: el péndulo autonivelante
  vibra con la máquina y eso mueve la línea. Distancia recomendada 0,4–1 m (la línea
  se engruesa con la distancia).
- **Cámara**: fija, a 40–80 cm, mirando la línea con un ángulo de 30–45° respecto al
  plano del láser y **corrida hacia un lado** (si la cámara está justo detrás del láser
  no ve los relieves). Que la zona de medición ocupe lo más posible de la imagen.
- **Luz**: evitar sol directo o focos sobre la zona. Mejor ambiente algo oscuro.
- **Cámara USB 1080p**: el programa pide 1920×1080 a 30 fps en MJPG y desactiva el
  autofoco (si el foco cambia, cambia la escala en mm). Para saber qué número tiene tu
  cámara y si de verdad entrega 1080p:

  ```
  python listar_camaras.py
  ```
  Muestra cada cámara con su resolución y fps medidos y guarda una foto
  (`camara_0.jpg`, `camara_1.jpg`...) para reconocerla. Pon ese número en
  `config.json` → `"fuente"` (viene en 1) o usa `--fuente N` en `calibrar.py` y `monitor.py`. La calibración queda ligada a la
  resolución: si cambias de resolución o de cámara, hay que volver a calibrar. Si la línea se ve "quemada"
  (blanca) o la imagen sale borrosa por el movimiento, fijar exposición en
  `config.json` → `"camara": {"exposicion": -6}` (en Windows valores de -4 a -8; más
  negativo = más oscuro y menos borroso).
  Si la exposición de `config.json` no cambia nada (algunas cámaras lo ignoran), abre
  la ventana de ajustes del driver con `python ajustes_camara.py` (con los otros
  programas cerrados) o con la tecla `C` dentro de `calibrar.py`, y fija ahí la
  exposición en manual. Esa ventana a veces se abre detrás: búscala con Alt+Tab.
- También sirve un celular como cámara IP (app tipo *IP Webcam*):
  `--fuente http://IP_DEL_CELULAR:8080/video`.

## 3. Calibración (una vez, y cada vez que se mueva algo)

```
python calibrar.py
```

Con la ventana de video activa:

1. `R` – dibujar con el mouse la **zona de medición**: un rectángulo angosto que contenga
   la línea vertical, desde un poco **bajo** la línea base hasta un poco **sobre** la
   pieza más alta. ENTER.
2. `B` – detecta la **línea base** (0 mm). Si no la encuentra: `M` y clic sobre ella.
3. `H` – **puntos de altura**: poner un patrón de altura conocida (bloque rectificado,
   escuadra, regla apoyada en la base) bajo la línea, hacer clic donde la línea toca su
   borde superior (la lupa de la esquina ayuda) y escribir la altura en la consola.
   Recomendado **3 o más puntos** repartidos (ej. 25, 75 y 150 mm). Con 3 o más el
   programa corrige la perspectiva y muestra el error en cada punto.
4. `L` – con una **pieza recta y sana** bajo el láser, captura la **línea de referencia**
   (corrige la distorsión del lente y la inclinación del láser). Muy recomendado.
5. `P` (opcional) – **profundidad**: `P` con la superficie limpia, poner una lámina de
   espesor conocido (ej. 3 mm) donde cae la línea, `P` otra vez y escribir el espesor.
   Con esto el informe da la profundidad/altura del relieve en mm y sabe hacia qué
   lado es "sobresale".
6. `S` – guardar `calibracion.json`. `Q` – salir.

Al mover el mouse se ve la altura en mm de esa fila: sirve para comprobar con una regla.

## 4. Uso

```
python monitor.py                    # cámara indicada en config.json -> "fuente" (por defecto 1)
python monitor.py --fuente 0         # otra cámara USB
python monitor.py --duracion 600     # medir 10 minutos y terminar solo
python monitor.py --sin-ventana      # sin video en pantalla (un poco más rápido)
```

- El tiempo 0 es el momento en que arranca la medición (se imprime con fecha y hora).
- `ESPACIO` guarda una foto manual. `Q` o `ESC` termina y genera el PDF y los CSV.
- Para regenerar el PDF de una sesión: `python informe.py sesiones/sesion_...`.

## 5. Ajustes principales (`config.json`)

| Clave | Qué hace |
|---|---|
| `color_laser` | `verde` o `rojo` |
| `umbral_contraste` | cuánto debe destacar la línea sobre el fondo (0–255) para aceptarla. Subir si detecta reflejos |
| `tolerancia_desvio_px` / `tolerancia_desvio_mm` | desplazamiento mínimo para marcar SOBRESALE/HUNDIMIENTO/ESCALON (si se pone el valor en mm, manda ese) |
| `tolerancia_curvatura_px` / `_mm` | flecha mínima de la línea para marcar CURVATURA |
| `hueco_min_mm` | largo mínimo de línea perdida para marcar CORTE |
| `caida_intensidad` | bajo esta fracción del brillo normal se marca MANCHA |
| `escalon_min_mm` | desplazamientos más largos que esto se llaman ESCALON |
| `altura_min_mm` | se ignora lo que está bajo esta altura (el cruce con la línea base) |
| `fraccion_fila_horizontal` | filas donde el láser ocupa más de esta fracción del ancho se ignoran (línea horizontal) |
| `altura_pieza_mm` | altura fija de la pieza; `null` = la mide sola |
| `frames_min_evento` | imágenes seguidas necesarias para registrar un evento (filtra ruido) |
| `frames_cierre_evento` | imágenes sin la falla para darla por terminada |
| `intervalo_imagen_s` | cada cuánto guardar imagen (1,0 s) |
| `velocidad_cinta_mm_s` | si se conoce, el informe agrega la posición de la falla en la pieza |
| `latencia_camara_ms` | retraso fijo de la cámara a descontar (ver abajo) |

## 6. Precisión real y límites

**Altura (mm sobre la base).** La resolución es la escala vertical de la cámara: con
1920×1080 y una zona de ~150 mm de alto ocupando 675 píxeles son **~0,22 mm por píxel**
(a 1280×720 serían ~0,33 mm). Con buena calibración (3+ puntos con patrón preciso) el
error típico es de **±0,2 a 0,4 mm**. Acercar la cámara para que la pieza llene la
imagen lo mejora más. El informe muestra la escala y el error de
calibración de cada sesión.

**Relieve / profundidad.** La posición de la línea se calcula con precisión sub-píxel
(0,1–0,3 px), pero la línea de un nivel láser de obra es gruesa (2–3 mm a 1 m) y la
veta de la madera produce moteado, así que en la práctica el relieve se mide con
**±0,3 a 0,5 mm** a 30–45°. Por eso la tolerancia por defecto es 3 px (~1 mm).
Para décimas de milímetro haría falta un láser de línea fina enfocable (de medición,
no de nivelación) y una cámara industrial.

**Más fps.** Con `python listar_camaras.py --modos 1` el programa prueba la cámara en
1080p, 720p y 480p a 30/60/120 fps con distintas exposiciones y muestra los fps que
realmente entrega. La mayoría de las webcams USB 1080p llegan a 30 fps en 1080p; algunas
dan 60 fps en 720p. Más fps = mejor resolución de tiempo (60 fps = 17 ms) pero, si baja
la resolución, peor resolución de altura (720p ≈ 0,33 mm/px). El análisis toma ~5 ms por
imagen, así que alcanza para 60 fps; si el informe muestra "imágenes perdidas", usar
`--sin-ventana`.

**Tiempo.** Cada imagen se sella con el reloj de alta resolución del computador al
llegar, y se analizan **todas** las imágenes (no solo una por segundo). La resolución del
tiempo es el período entre imágenes: **33 ms a 30 fps** (una Logitech con poca luz y
exposición automática baja a 15 fps = 67 ms; fijar la exposición lo evita). Las webcams
tienen además un retraso fijo de ~50–150 ms entre la escena y la llegada de la imagen;
si se mide (por ejemplo filmando un cronómetro en pantalla) se descuenta con
`latencia_camara_ms`. El informe indica el período medio y máximo real de cada sesión.

**Otros.** El nivel láser no está hecho para medir: el péndulo puede oscilar con la
vibración y la línea no es perfectamente recta (la línea de referencia corrige lo fijo,
no lo que vibra). La distinción entre tipos (nudo, grieta, etc.) es por la forma de la
línea; un nudo oscuro puede salir como CORTE si absorbe todo el láser.

## Archivos

- `iniciar.py` / `INICIAR.bat` – programa principal (todo en un paso).
- `camara.py` – busca la cámara y la ajusta automáticamente.
- `asistente.py` – calibración guiada en pantalla.
- `laser_core.py` – extracción de la línea, calibración de altura, detección y eventos.
- `listar_camaras.py` – identifica las cámaras y su resolución real.
- `ajustes_camara.py` – abre los ajustes del driver de la cámara (exposición, etc.).
- `calibrar.py` – calibración avanzada por teclas (incluye profundidad con lámina).
- `monitor.py` – medición en vivo, registro y CSV.
- `informe.py` – informe PDF.
- `registro.py` – escritura y lectura de CSV.
- `simular.py` – video de prueba con defectos conocidos.
- `config.json` – parámetros.
