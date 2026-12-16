"""
Calibración del sistema láser + cámara.  Ejecutar una vez después de montar
(y de nuevo si se mueve la cámara, el láser o el zoom/enfoque).

    python calibrar.py               # cámara de config.json ("fuente")
    python calibrar.py --fuente 1    # otra cámara

Pasos (teclas con la ventana de video seleccionada):
  R  Seleccionar la zona de medición (ROI) con el mouse: un rectángulo angosto que
     contenga la línea vertical, desde un poco bajo la línea base hasta sobre la pieza.
     ENTER para aceptar.
  B  Detectar automáticamente la línea base (línea láser horizontal = 0 mm).
     Si falla, presiona M y haz clic sobre la línea base.
  H  Agregar un punto de altura: pon un patrón de altura conocida (bloque, regla,
     calibrador) y haz clic donde la línea láser toca su borde superior; luego escribe
     la altura en mm en la consola.  Mínimo 1 punto además de la base; recomendado 3
     o más repartidos en toda la altura (por ejemplo 25, 75 y 150 mm).
  U  Borrar el último punto de altura.
  L  Capturar la línea de referencia con una pieza recta y sana bajo el láser
     (corrige la distorsión del lente). Muy recomendado.
  P  Calibrar profundidad (opcional): primero con la superficie limpia, presiona P;
     luego pon una lámina de espesor conocido (por ejemplo 3 mm) donde cae la línea,
     presiona P otra vez y escribe el espesor.  Así el informe da profundidad en mm
     y sabe hacia qué lado "sobresale".
  C  Abrir la ventana de ajustes de la cámara (Windows): exposición manual, ganancia,
     enfoque, etc. Lo que se ajuste ahí queda guardado en el driver de la cámara.
  V  Cambiar color del láser (verde / rojo).
  S  Guardar calibracion.json.
  Q  Salir.
"""
import argparse
import json
import os
import sys
import threading

import cv2
import numpy as np

from laser_core import (MapaAltura, abrir_fuente, cargar_config, detectar_fila_base, extraer_linea,
                        info_camara, mapa_laser, mediana_movil)

AQUI = os.path.dirname(os.path.abspath(__file__))
VENTANA = "Calibracion (R roi, B base, H altura, L referencia, P profundidad, S guardar, Q salir)"


class Estado:
    def __init__(self, cfg):
        self.cfg = cfg
        self.roi = None
        self.fila_base = None
        self.puntos = []
        self.ref = None
        self.k_prof = None
        self.signo = None
        self.prof_sin = None
        self.mouse = (0, 0)
        self.click = None
        self.modo = None

    def mapa(self):
        if self.fila_base is None or not self.puntos:
            return None
        try:
            return MapaAltura.ajustar([[self.fila_base, 0.0]] + self.puntos)
        except Exception:
            return None

    def a_dict(self, resolucion):
        return {
            "roi": list(map(int, self.roi)),
            "fila_base": float(self.fila_base),
            "puntos_altura": [[float(self.fila_base), 0.0]] + [[float(r), float(m)] for r, m in self.puntos],
            "linea_referencia": self.ref,
            "mm_por_px_profundidad": self.k_prof,
            "signo_sobresale": self.signo,
            "color_laser": self.cfg["color_laser"],
            "resolucion": list(resolucion),
        }


def linea_en_roi(frame, est):
    x0, y0, w, h = est.roi
    I, _, C = mapa_laser(frame[y0:y0 + h, x0:x0 + w], est.cfg)
    x, inten, _, val = extraer_linea(I, est.cfg, C)
    x = mediana_movil(x, int(est.cfg["suavizado_filas"]))
    return np.arange(h, dtype=np.float64) + y0, x + x0, I, C


def promedio_linea(cap, est, n=30):
    xs = []
    filas = None
    for _ in range(n):
        ok, fr = cap.read()
        if not ok:
            continue
        filas, x, _, _ = linea_en_roi(fr, est)
        xs.append(x)
    if not xs:
        return None, None
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            xm = np.nanmedian(np.vstack(xs), axis=0)
    return filas, xm


def dibujar(frame, est):
    vis = frame.copy()
    H, W = vis.shape[:2]
    mapa = est.mapa()
    if est.roi:
        x0, y0, w, h = est.roi
        cv2.rectangle(vis, (x0, y0), (x0 + w, y0 + h), (0, 200, 0), 1)
        filas, x, _, _ = linea_en_roi(frame, est)
        for r, xv in zip(filas, x):
            if np.isfinite(xv):
                vis[int(r), int(round(xv))] = (255, 255, 0)
        if est.ref:
            for r, xv in zip(est.ref["filas"], est.ref["x"]):
                if xv is not None and np.isfinite(xv):
                    vis[int(r), min(W - 1, int(round(xv)) + 3)] = (255, 0, 255)
    if est.fila_base is not None:
        cv2.line(vis, (0, int(round(est.fila_base))), (W, int(round(est.fila_base))), (0, 255, 255), 1)
        cv2.putText(vis, "BASE 0 mm", (10, int(est.fila_base) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
    for r, m in est.puntos:
        cv2.circle(vis, (est.roi[0] - 10 if est.roi else 20, int(round(r))), 4, (0, 0, 255), -1)
        cv2.putText(vis, f"{m:g} mm", (est.roi[0] - 80 if est.roi else 30, int(r) + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 1)
    mx, my = est.mouse
    cv2.line(vis, (0, my), (W, my), (90, 90, 255), 1)
    txt = f"fila {my}"
    if mapa is not None:
        txt += f"  ->  {float(mapa.mm(my)):.2f} mm"
    lineas = [txt, f"modo: {est.modo or '-'}  puntos: {len(est.puntos)}  ref: {'si' if est.ref else 'no'}  "
                   f"prof: {('%.4f mm/px' % est.k_prof) if est.k_prof else 'no'}  laser: {est.cfg['color_laser']}"]
    for i, l in enumerate(lineas):
        cv2.putText(vis, l, (10, 22 + 20 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3)
        cv2.putText(vis, l, (10, 22 + 20 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
    # lupa x6 alrededor del mouse para hacer clic con precisión
    r = 20
    a, b = max(0, my - r), min(H, my + r)
    c, d = max(0, mx - r), min(W, mx + r)
    if b > a and d > c:
        lupa = cv2.resize(frame[a:b, c:d], None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST)
        lh, lw = lupa.shape[:2]
        cy, cx = (my - a) * 6 + 3, (mx - c) * 6 + 3
        cv2.line(lupa, (0, cy), (lw, cy), (0, 0, 255), 1)
        cv2.line(lupa, (cx, 0), (cx, lh), (0, 0, 255), 1)
        if lh < H and lw < W:
            vis[0:lh, W - lw:W] = lupa
            cv2.rectangle(vis, (W - lw, 0), (W - 1, lh), (255, 255, 255), 1)
    return vis


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fuente", default=None, help="número de cámara (por defecto: 'fuente' de config.json)")
    ap.add_argument("--config", default=os.path.join(AQUI, "config.json"))
    ap.add_argument("--salida", default=os.path.join(AQUI, "calibracion.json"))
    args = ap.parse_args()
    cfg = cargar_config(args.config)
    if args.fuente is None:
        args.fuente = str(cfg.get("fuente", 0))
    cap, _ = abrir_fuente(args.fuente, cfg["camara"])
    if not cap.isOpened():
        print("No se pudo abrir la cámara", args.fuente)
        sys.exit(1)
    w, h, fps = info_camara(cap)
    pedida = (cfg["camara"]["ancho"], cfg["camara"]["alto"])
    print(f"Cámara {args.fuente}: {w}x{h} a {fps:.0f} fps")
    if (w, h) != tuple(pedida):
        print(f"AVISO: se pidió {pedida[0]}x{pedida[1]} pero la cámara entrega {w}x{h}. "
              f"Revisa con 'python listar_camaras.py' que sea la cámara correcta.")
    est = Estado(cfg)
    if os.path.isfile(args.salida):
        with open(args.salida, "r", encoding="utf-8") as f:
            d = json.load(f)
        est.roi = d["roi"]
        est.fila_base = d["fila_base"]
        est.puntos = [p for p in d["puntos_altura"] if p[1] != 0.0]
        est.ref = d.get("linea_referencia")
        est.k_prof = d.get("mm_por_px_profundidad")
        est.signo = d.get("signo_sobresale")
        cfg["color_laser"] = d.get("color_laser", cfg["color_laser"])
        print(f"Calibración existente cargada de {args.salida}")
    print(__doc__)

    def raton(ev, x, y, flags, _):
        est.mouse = (x, y)
        if ev == cv2.EVENT_LBUTTONDOWN:
            est.click = (x, y)

    cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(VENTANA, raton)
    frame = None
    while True:
        ok, fr = cap.read()
        if ok:
            frame = fr
        if frame is None:
            continue
        cv2.imshow(VENTANA, dibujar(frame, est))
        k = cv2.waitKey(15) & 0xFF

        if est.click is not None:
            x, y = est.click
            est.click = None
            if est.modo == "altura":
                try:
                    mm = float(input(f"Altura en mm del punto en la fila {y}: ").replace(",", "."))
                    est.puntos.append([float(y), mm])
                    print(f"  punto agregado: fila {y} = {mm} mm")
                except ValueError:
                    print("  valor no válido, punto descartado")
                est.modo = None
            elif est.modo == "base":
                est.fila_base = float(y)
                print(f"Línea base fijada a mano en la fila {y}")
                est.modo = None

        if k in (ord("q"), ord("Q"), 27):
            break
        elif k in (ord("r"), ord("R")):
            r = cv2.selectROI("Selecciona la zona de medicion y presiona ENTER", frame, showCrosshair=True)
            cv2.destroyWindow("Selecciona la zona de medicion y presiona ENTER")
            if r[2] > 5 and r[3] > 20:
                est.roi = [int(v) for v in r]
                print("ROI:", est.roi)
        elif k in (ord("b"), ord("B")):
            if not est.roi:
                print("Primero selecciona la zona (R)")
                continue
            x0, y0, w, h = est.roi
            filas, x, I, C = linea_en_roi(frame, est)
            xl = np.nanmedian(x - x0) if np.isfinite(x).any() else None
            fb = detectar_fila_base(C, xl, h - 1 if est.fila_base is None else est.fila_base - y0, banda=h)
            if fb is None:
                print("No se encontró la línea base. Presiona M y haz clic sobre ella.")
            else:
                est.fila_base = fb + y0
                print(f"Línea base detectada en la fila {est.fila_base:.2f}")
        elif k in (ord("m"), ord("M")):
            est.modo = "base"
            print("Haz clic sobre la línea base (0 mm)")
        elif k in (ord("h"), ord("H")):
            est.modo = "altura"
            print("Haz clic donde la línea láser toca el borde superior del patrón")
        elif k in (ord("u"), ord("U")):
            if est.puntos:
                print("Borrado:", est.puntos.pop())
        elif k in (ord("c"), ord("C")):
            # la ventana de ajustes de Windows bloquea a quien la abre: se abre en otro hilo
            # para que el video siga funcionando
            threading.Thread(target=lambda: cap.set(cv2.CAP_PROP_SETTINGS, 1), daemon=True).start()
            print("Ventana de ajustes de la cámara abierta (si no la ves, búscala con Alt+Tab).")
        elif k in (ord("v"), ord("V")):
            cfg["color_laser"] = "rojo" if cfg["color_laser"] == "verde" else "verde"
            print("Color del láser:", cfg["color_laser"])
        elif k in (ord("l"), ord("L")):
            if not est.roi:
                print("Primero selecciona la zona (R)")
                continue
            print("Capturando línea de referencia (no muevas nada)...")
            filas, xm = promedio_linea(cap, est)
            if xm is None or np.isfinite(xm).sum() < 20:
                print("No se vio la línea láser. Revisa la exposición o el umbral_brillo.")
            else:
                ok = np.isfinite(xm)
                est.ref = {"filas": filas[ok].tolist(), "x": xm[ok].tolist()}
                print(f"Referencia guardada con {int(ok.sum())} filas")
        elif k in (ord("p"), ord("P")):
            if not est.roi:
                print("Primero selecciona la zona (R)")
                continue
            if est.prof_sin is None:
                print("Midiendo superficie limpia...")
                est.prof_sin = promedio_linea(cap, est)
                print("Ahora pon la lámina de espesor conocido bajo la línea y presiona P otra vez.")
            else:
                print("Midiendo con la lámina...")
                filas, x_con = promedio_linea(cap, est)
                _, x_sin = est.prof_sin
                est.prof_sin = None
                dif = x_con - x_sin
                ok = np.isfinite(dif) & (np.abs(dif) > 0.7)
                if ok.sum() < 5:
                    print("La línea no se movió lo suficiente. Usa una lámina más gruesa o más ángulo de cámara.")
                    continue
                dx = float(np.median(dif[ok]))
                try:
                    t = float(input("Espesor de la lámina en mm: ").replace(",", "."))
                except ValueError:
                    print("valor no válido")
                    continue
                est.k_prof = abs(t / dx)
                est.signo = 1 if dx > 0 else -1
                print(f"Profundidad: {est.k_prof:.4f} mm por píxel de desplazamiento "
                      f"(desplazamiento {dx:+.2f} px en {int(ok.sum())} filas). "
                      f"Sobresalir mueve la línea hacia la {'derecha' if dx > 0 else 'izquierda'}.")
        elif k in (ord("s"), ord("S")):
            if not est.roi or est.fila_base is None or not est.puntos:
                print("Falta: zona (R), base (B) y al menos un punto de altura (H).")
                continue
            d = est.a_dict((frame.shape[1], frame.shape[0]))
            mapa = MapaAltura.ajustar(d["puntos_altura"])
            p = np.asarray(d["puntos_altura"])
            err = mapa.mm(p[:, 0]) - p[:, 1]
            with open(args.salida, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=2)
            x0, y0, w, h = est.roi
            esc = mapa.mm_por_fila(np.array([y0, y0 + h]))
            print(f"\nGuardado {args.salida}")
            print(f"  escala vertical: {esc.min():.3f} a {esc.max():.3f} mm por píxel")
            print("  error en los puntos patrón (mm): " + ", ".join(f"{e:+.2f}" for e in err))
            if len(p) <= 2:
                print("  (con 2 puntos el error siempre es 0: agrega un tercer punto para verificar)")
            if not est.ref:
                print("  Recomendado: captura la línea de referencia con L.")
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
