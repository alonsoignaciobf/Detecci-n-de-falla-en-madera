# Detección de fallas en madera con línea láser

Programa en Python + OpenCV que mira una línea láser proyectada sobre la madera
mientras avanza por el eje o cinta, y registra **en qué segundo exacto** (desde que
se inicia el programa) y **a qué altura en mm sobre la base** aparece cada falla:

| Tipo | Qué ve el programa | Falla típica |
|---|---|---|
| `CORTE` | la línea láser desaparece en un tramo | hoyo, grieta, quiebre, nudo saltado |
| `QUIEBRE` | la línea da un salto lateral brusco, o se debilita / se abre en pocos mm. Se marca aunque el salto ya estuviera en la pieza al calibrar | quiebre milimétrico, grieta fina, canto, hoyo, nudo oscuro |
| `DESVIO` | la línea se sale de su recta en un tramo corto, sin cortarse de golpe (sin calibrar el sentido) | nudo, protuberancia, hendidura |
| `SOBRESALE` / `HUNDIMIENTO` | igual que DESVIO, cuando se calibró hacia qué lado es "sobresale" (`calibrar.py`, tecla P) | nudo, astilla levantada / hendidura |
| `ESCALON` | desplazamiento largo o que llega al borde | desnivel, mal corte, pieza mal apoyada |
| `CURVATURA` | toda la línea se arquea | pieza curvada, torcida o combada |

Las imágenes con **demasiada luz** (saturadas) o tomadas mientras la cámara **ajusta la
luz** (se prendió una lámpara, cambió el sol) no se miden: se marcan en pantalla y se
cuentan en el informe, para no registrar fallas falsas.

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

> **¿Primera vez? ¿Nunca has usado GitHub ni Visual Studio Code?** Sigue el
> [tutorial paso a paso](TUTORIAL.md): desde descargar el programa hasta tener el
> informe en PDF, sin lenguaje técnico.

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
5. Para abrir el informe de la última medición: **`VER_ULTIMO_INFORME.bat`**. Si el
   programa se cerró sin presionar Q (se cerró la ventana negra o se apagó el PC), el
   informe de esa sesión se genera solo la próxima vez que se abre `INICIAR.bat`.

### Qué muestra la pantalla

- **Arriba a la izquierda**: tiempo desde el inicio, alto de la pieza, % de la línea que
  se ve completa y el **estado**: `OK` (verde), `DEFECTO: ...` (rojo), o un aviso si la
  imagen no sirve (demasiada luz / cámara ajustando la luz).
- **Arriba a la derecha**: los últimos eventos registrados (segundo, tipo y alturas).
  Los que siguen ocurriendo dicen `(en curso)`.
- **Rectángulo verde**: zona que se mide. Números a la izquierda: altura en mm sobre la
  base. Línea amarilla: base 0 mm.
- **Puntos celestes**: la línea láser detectada. **Línea azul**: la recta "sana" con la
  que se compara.
- **Recuadros de color**: cada falla en esa imagen, con su altura en mm.
- **Abajo**: `Q` termina y abre el informe PDF + CSV.

**Línea láser horizontal**: el cruce con la línea horizontal destella y deforma la
línea vertical, por eso esas filas no se miden. Conviene dejar la línea horizontal
justo en la base (sobre el eje) o apagarla; la base 0 mm se marca en la calibración.

**Si la cámara se mueve**: la calibración guarda una imagen de la escena. Al abrir
`INICIAR.bat` se compara con lo que ve la cámara y, si se movió, pide calibrar de nuevo.
Si se mueve durante la medición, la pantalla dice `LA CAMARA SE MOVIO` en rojo, no se
mide nada mientras tanto (para no inventar cortes donde no hay madera) y el informe
cuenta esas imágenes. Si vuelve a su lugar, sigue midiendo sola.

**Alto de la pieza**: la pieza termina donde la línea se corta mucho o donde se corre
de lado y sigue así hacia arriba (la línea que sigue por la pared u otro objeto detrás
no se mide). Un hoyo o un nudo, donde la línea vuelve a su lugar, sí se mide.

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
   QUIEBRE a los 7,500 s (120–130 mm) y CURVATURA a los 8,500 s.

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
- **Celular como cámara del PC (iPhone o Android)**: con una app de "webcam" que tenga
  programa para Windows (por ejemplo Camo, iVCam o DroidCam), conectada por USB, el
  celular aparece como una cámara más y el programa la usa igual (la primera vez elige
  la de mayor resolución; si ya estaba ajustado con otra cámara, poner
  `"camara_ajustada": false` en `config.json`). Conviene fijar la exposición desde la
  app y dejar el celular en un soporte fijo.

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
- Para regenerar el PDF de una sesión: `python informe.py sesiones/sesion_...` (sin carpeta: la última).

## 5. Ajustes principales (`config.json`)

| Clave | Qué hace |
|---|---|
| `color_laser` | `verde` o `rojo` |
| `umbral_contraste` | cuánto debe destacar la línea sobre el fondo (0–255) para aceptarla. Subir si detecta reflejos |
| `tolerancia_desvio_px` / `tolerancia_desvio_mm` | desplazamiento mínimo para marcar DESVIO/SOBRESALE/HUNDIMIENTO/ESCALON (si se pone el valor en mm, manda ese) |
| `quiebre_px` | salto lateral brusco mínimo (en pocos mm) para marcar QUIEBRE |
| `tolerancia_curvatura_px` / `_mm` | flecha mínima de la línea para marcar CURVATURA |
| `hueco_min_mm` | largo mínimo de línea perdida para marcar CORTE |
| `caida_intensidad` / `ensanche_max` | la línea con menos de esta fracción de su brillo normal, o más ancha que estas veces lo normal, se marca QUIEBRE |
| `escalon_min_mm` | desplazamientos más largos que esto se llaman ESCALON |
| `altura_min_mm` | se ignora lo que está bajo esta altura (el cruce con la línea base) |
| `altura_max_mm` | se ignora lo que está sobre esta altura; `null` = todo el rectángulo verde |
| `margen_linea_horizontal_px` / `factor_margen_horizontal` | filas que no se miden alrededor de la línea láser horizontal |
| `fraccion_saturada_max` | si más de esta fracción del fondo está blanca (saturada) la imagen no se mide |
| `cambio_brillo_max` | si el brillo cambia más que esto, la cámara está ajustando la luz y no se mide |
| `altura_pieza_mm` | altura fija de la pieza; `null` = la mide sola |
| `hueco_max_tope_mm` / `salto_tope_px` | la pieza termina en un corte más largo que esto, o donde la línea se corre de lado más que esto y sigue así (pared detrás) |
| `ancho_busqueda_horizontal_px` | a cuántos píxeles a cada lado de la línea vertical se busca la línea horizontal |
| `camara_movida_px` / `camara_movida_respuesta` / `camara_movida_respuesta_segura` | cuánto debe correrse (o dejar de parecerse) la escena para decir que la cámara se movió |
| `segundos_escena_distinta` | si la escena solo se parece poco (por ejemplo una pieza muy grande tapa el fondo), espera estos segundos antes de dejar de medir |
| `frames_min_evento` / `fraccion_min_evento` | imágenes necesarias (y fracción de su duración) para registrar un evento (filtra ruido) |
| `frames_cierre_evento` / `tiempo_cierre_evento_s` | imágenes y segundos sin la falla para darla por terminada (así un defecto que parpadea no se parte en muchos eventos) |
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

**Luz.** Esta cámara no deja fijar la exposición desde el programa: si cambia mucho la
luz de la sala, la imagen se satura y esas imágenes se descartan. Para medir bien,
mantener una luz pareja y no muy fuerte sobre la madera.

## Archivos

- `iniciar.py` / `INICIAR.bat` – programa principal (todo en un paso).
- `camara.py` – busca la cámara y la ajusta automáticamente.
- `asistente.py` – calibración guiada en pantalla.
- `laser_core.py` – extracción de la línea, calibración de altura, detección y eventos.
- `listar_camaras.py` – identifica las cámaras y su resolución real.
- `ajustes_camara.py` – abre los ajustes del driver de la cámara (exposición, etc.).
- `calibrar.py` – calibración avanzada por teclas (incluye profundidad con lámina).
- `monitor.py` – medición en vivo, registro y CSV.
- `informe.py` – informe PDF (`VER_ULTIMO_INFORME.bat` abre el de la última sesión).
- `registro.py` – escritura y lectura de CSV.
- `simular.py` – video de prueba con defectos conocidos.
- `config.json` – parámetros.
