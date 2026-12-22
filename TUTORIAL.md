# Tutorial: cómo hacer funcionar el programa paso a paso

Esta guía es para alguien que **nunca ha usado GitHub ni Visual Studio Code**. Sigue
los pasos en orden y al final vas a tener el programa midiendo la madera y entregando
el informe en PDF.

---

## Qué necesitas

- Un computador con **Windows 10 u 11**.
- **Internet** la primera vez (para descargar el programa y lo que necesita).
- Una **cámara USB** (ideal 1080p). También sirve un celular usado como cámara del PC
  (ver más abajo).
- Un **láser de línea verde** (por ejemplo un nivel láser de cruz).
- La **madera** que vas a revisar y una **regla** o huincha para calibrar.

---

## Paso 1. Descargar el programa desde GitHub

GitHub es una página donde se guarda el código del programa. No necesitas una cuenta
para descargarlo.

1. Entra a <https://github.com/alonsoignaciobf/Detecci-n-de-falla-en-madera>
2. Haz clic en el botón verde **`<> Code`** (arriba a la derecha de la lista de archivos).
3. Elige **Download ZIP**. Se descarga un archivo comprimido.
4. Ve a tu carpeta **Descargas**, haz clic derecho sobre el archivo ZIP y elige
   **Extraer todo...** y luego **Extraer**.
5. Queda una carpeta llamada `Detecci-n-de-falla-en-madera-main`. Muévela al
   **Escritorio** (o donde quieras) y, si quieres, cámbiale el nombre, por ejemplo a
   `Deteccion de fallo en madera`.

> Importante: trabaja siempre con la carpeta **extraída**, no abriendo los archivos
> desde dentro del ZIP.

---

## Paso 2. Instalar Python

Python es el "motor" que hace funcionar el programa. Se instala una sola vez.

1. Entra a <https://www.python.org/downloads/> y haz clic en el botón amarillo
   **Download Python 3...**
2. Abre el archivo descargado.
3. **Muy importante:** abajo en la primera ventana marca la casilla
   **"Add python.exe to PATH"**.
4. Haz clic en **Install Now** y espera a que termine. Luego **Close**.

Para comprobar que quedó bien (opcional): presiona la tecla Windows, escribe `cmd`,
abre **Símbolo del sistema**, escribe `python --version` y presiona Enter. Debe
aparecer algo como `Python 3.12.x`.

---

## Paso 3 (opcional). Instalar Visual Studio Code

Visual Studio Code sirve para **ver y editar el código**. Para usar el programa **no es
necesario**: basta con hacer doble clic en los archivos `.bat` (Paso 5). Si de todos
modos quieres abrirlo ahí:

1. Descárgalo de <https://code.visualstudio.com/> e instálalo con las opciones por
   defecto.
2. Ábrelo y ve a **Archivo > Abrir carpeta...** y elige la carpeta del programa.
3. Si pregunta "¿Confía en los autores de los archivos de esta carpeta?", elige
   **Sí, confío en los autores**.
4. Si te ofrece instalar la extensión de **Python**, acepta (ayuda a leer el código).
5. Para hacer funcionar el programa desde ahí: menú **Terminal > Nueva terminal**, y en
   la parte de abajo escribe:

   ```
   python iniciar.py
   ```

   y presiona Enter. Es lo mismo que hacer doble clic en `INICIAR.bat`.

---

## Paso 4. Armar el montaje

1. Conecta la **cámara USB** al computador.
2. Enciende el **láser** y deja la **línea vertical** cruzando la madera de abajo hacia
   arriba.
3. Pon la cámara **fija** (en un trípode o soporte), mirando la línea **de lado**, con
   unos **30 a 45 grados** de ángulo respecto al láser. Así, cuando algo sobresale o se
   hunde, la línea se corre y el programa lo nota.
4. En la imagen, la línea debe verse **casi vertical**. No gires la cámara de lado.
5. Evita el sol directo y las luces que se prenden y apagan. La línea debe verse
   **verde**, no blanca.
6. Si usas también la línea **horizontal** del láser, déjala justo en la base (donde se
   apoya la madera) o apágala.

---

## Paso 5. Abrir el programa por primera vez

1. Entra a la carpeta del programa y haz **doble clic en `INICIAR.bat`**.
2. Si Windows muestra "Windows protegió su PC", haz clic en **Más información** y luego
   en **Ejecutar de todas formas**.
3. Se abre una **ventana negra**. La primera vez instala solo lo que le falta (OpenCV,
   NumPy y ReportLab). Puede tardar unos minutos y necesita internet. **No la cierres.**
4. Después busca la cámara y la ajusta sola para ver bien el láser.
5. Como todavía no hay calibración, se abre la **calibración guiada**.

---

## Paso 6. Calibrar (enseñarle al programa las medidas)

La calibración le dice al programa **dónde está la base (0 mm)** y **cuántos milímetros
mide cada parte de la imagen**. Las instrucciones también aparecen abajo en la misma
ventana. Hay 4 pasos:

**PASO 1 de 4 - Zona de medición**
Arrastra el mouse para dibujar el **rectángulo verde**. Debe cubrir la línea láser
**solo sobre la madera**: desde un poco bajo la base hasta un poco sobre la parte más
alta de la madera. No incluyas la parte de la línea que sigue por la pared o la mesa.
Presiona **ENTER**.

**PASO 2 de 4 - Base (0 mm)**
Haz **clic** justo donde la madera se apoya (en la mesa, cinta o eje), sobre la línea
láser. El cuadro de arriba a la derecha es una **lupa** que muestra ampliado lo que
está bajo el mouse, para que el clic sea preciso. Presiona **ENTER**.

**PASO 3 de 4 - Alturas conocidas**
Pon una **regla vertical** apoyada en la base, justo donde cae el láser. Haz **clic**
sobre una marca de la regla (por ejemplo 50 mm), **escribe el número** y presiona
**ENTER**. Repite con 2 o 3 marcas a distintas alturas (por ejemplo 50, 100 y 200 mm).
También puedes hacer clic en el borde de una pieza cuya altura conozcas.
Si te equivocas, la tecla **U** borra la última marca. Al terminar presiona **N**.

**PASO 4 de 4 - Línea de referencia**
Saca la regla y deja la madera **quieta**, sin manos a la vista. Presiona **ENTER**
(tarda un segundo). Luego **ENTER** otra vez para empezar a medir.

La calibración queda guardada en `calibracion.json`. **No hay que repetirla** mientras
no muevas la cámara ni el láser.

---

## Paso 7. Medir

Mientras mide, la pantalla muestra:

- **Arriba a la izquierda**: el tiempo desde que empezó, la altura de la pieza y el
  estado: `OK` en verde, o `DEFECTO: ...` en rojo.
- **Arriba a la derecha**: la lista de los últimos defectos con su segundo y su altura.
- **Recuadros de colores** sobre la madera: cada defecto encontrado, con su altura en mm.

Los tipos de defecto son:

| Nombre | Qué significa |
|---|---|
| **CORTE** | la línea láser desaparece (hoyo, grieta, nudo saltado) |
| **QUIEBRE** | la línea da un salto brusco hacia un lado o se debilita (quiebre fino, grieta, canto) |
| **DESVIO** | la línea se corre hacia un lado en un tramo corto (algo sobresale o se hunde) |
| **ESCALON** | la línea se corre en un tramo largo (una parte de la pieza está más adelante o más atrás) |
| **CURVATURA** | toda la línea se arquea (pieza curvada) |

Para **terminar**, haz clic en la ventana del video y presiona **Q**. El programa crea
el informe y abre el **PDF** solo.

> No cierres con la X de la ventana negra: si se cierra así, el PDF de esa medición se
> genera la próxima vez que abras `INICIAR.bat`, o con `VER_ULTIMO_INFORME.bat`.

---

## Paso 8. Ver los resultados

Cada medición queda en la carpeta `sesiones`, dentro de una carpeta con la fecha y la
hora, por ejemplo `sesiones\sesion_20261217_162600`. Adentro hay:

- **informe.pdf**: el informe con el resumen, los gráficos, la tabla de defectos y la
  foto de cada uno.
- **eventos.csv**: un defecto por fila, con su segundo de inicio y fin y su altura en
  mm. Se abre directo con **Excel**.
- **mediciones.csv** y **serie.csv**: los datos de cada segundo y de cada imagen.
- **imagenes**: una foto por segundo con lo detectado dibujado.
- **eventos**: la foto de cada defecto en su momento más marcado.

En el informe:
- **Altura (de X a Y mm)**: dónde empieza y dónde termina el defecto, medido desde la base.
- **Altura del pico**: el punto donde el defecto es más fuerte.
- **Largo afectado**: cuánto mide el defecto de alto (Y menos X).

---

## Para qué sirve cada archivo `.bat`

| Archivo | Para qué |
|---|---|
| **INICIAR.bat** | lo normal: abre el programa, calibra si hace falta y mide |
| **RECALIBRAR.bat** | calibrar desde cero (si moviste la cámara o el láser) |
| **VER_ULTIMO_INFORME.bat** | crear y abrir el PDF de la última medición |
| **prueba_simulada.bat** | probar el programa **sin cámara**, con un video de prueba que trae 5 defectos conocidos |
| **listar_camaras.bat** | ver qué cámaras encuentra el computador |
| **instalar.bat** | instalar a mano lo que necesita el programa (normalmente no hace falta) |

---

## Usar un celular como cámara

Se puede usar un **iPhone o Android** como cámara del computador con una app de webcam
que tenga programa para Windows (por ejemplo **Camo**, **iVCam** o **DroidCam**):

1. Instala la app en el celular y su programa en el computador.
2. Conéctalos por **cable USB** (es más estable que por WiFi).
3. Deja el celular **fijo** en un soporte y abre `INICIAR.bat`. La primera vez, el
   programa elige solo la cámara de mayor resolución.
4. Si ya lo habías usado con otra cámara, abre `config.json` con el Bloc de notas,
   cambia `"camara_ajustada": true` por `"camara_ajustada": false` y guarda. La próxima
   vez que abras `INICIAR.bat` buscará de nuevo la mejor cámara, la ajustará y te
   pedirá calibrar.

Si la app lo permite, fija la exposición (la luz) desde el celular.

---

## Problemas comunes

**"python no se reconoce como un comando"**
Python no quedó en el PATH. Desinstálalo e instálalo de nuevo marcando
**"Add python.exe to PATH"** (Paso 2).

**La ventana negra se abre y se cierra de inmediato**
Abre el archivo `errores.log` de la carpeta del programa: ahí queda escrito el error.
También puedes abrir el programa desde Visual Studio Code (Paso 3) para ver el mensaje.

**No encuentra la cámara o usa la cámara equivocada**
Abre `listar_camaras.bat` para ver los números de las cámaras. Luego abre
`config.json` con el Bloc de notas y cambia el número de `"fuente"` (por ejemplo
`"fuente": 1`). Guarda y vuelve a abrir `INICIAR.bat`.

**Dice "LA CAMARA SE MOVIO"**
La cámara quedó en otra posición que cuando se calibró. Déjala fija, termina con **Q** y
abre `RECALIBRAR.bat`.

**Dice "IMAGEN SATURADA" o "CAMARA AJUSTANDO LA LUZ"**
Hay demasiada luz o la luz cambió. Baja la luz, evita el sol directo y espera unos
segundos. Esas imágenes no se miden, para no inventar defectos.

**Marca defectos donde no hay nada**
Revisa que no haya manos ni objetos moviéndose frente a la cámara, que el rectángulo
verde esté **solo sobre la madera** y que la cámara no se haya movido. Si es necesario,
calibra de nuevo con `RECALIBRAR.bat`.

**Quiero bajar una versión nueva del programa**
Descarga el ZIP de nuevo (Paso 1). Antes de borrar la carpeta antigua, copia de ella
los archivos `config.json` (ajustes de tu cámara) y `calibracion.json` (tu calibración)
a la carpeta nueva, para no tener que configurar todo otra vez.

---

## Palabras que aparecen en esta guía

- **GitHub**: la página donde está guardado el programa.
- **Repositorio**: la "carpeta" del programa en GitHub.
- **ZIP**: archivo comprimido; hay que extraerlo antes de usarlo.
- **Terminal**: ventana donde se escriben órdenes de texto (la ventana negra).
- **Calibrar**: enseñarle al programa dónde está la base y cuántos mm mide cada parte de
  la imagen.
- **Base (0 mm)**: la superficie donde se apoya la madera; desde ahí se miden las alturas.

Para el detalle técnico (cómo funciona por dentro y todos los ajustes) revisa el
[README](README.md).
