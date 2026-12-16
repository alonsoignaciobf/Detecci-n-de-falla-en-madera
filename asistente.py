"""
Calibración guiada: todo se hace en la ventana del video, con instrucciones en
pantalla (mouse + teclado). Guarda calibracion.json.

    python asistente.py

Pasos:
  1. Zona de medición: ENTER acepta la sugerida, o arrastra con el mouse otra.
  2. Base (0 mm): clic donde la madera se apoya, sobre la línea. ENTER.
  3. Alturas: regla vertical apoyada en la base; clic en una marca, escribir los mm,
     ENTER. Repetir 2-3 veces. N para seguir.
  4. Referencia: madera recta y sana bajo el láser. ENTER.
ESC cancela.  En cualquier paso, BACKSPACE vuelve al paso anterior.
"""
import json
import os
import sys
import warnings

import cv2
import numpy as np

from laser_core import (MapaAltura, abrir_fuente, cargar_config, detectar_fila_base, extraer_linea,
                        info_camara, mapa_laser, mediana_movil)

AQUI = os.path.dirname(os.path.abspath(__file__))
VENTANA = "Calibracion guiada (ESC = cancelar)"
ENTER = (13, 10)
BACKSPACE = (8,)
TEXTO = {
    1: ["PASO 1 de 4 - ZONA DE MEDICION",
        "Pon la madera bajo el laser. El rectangulo verde es la zona que se va a medir.",
        "Debe cubrir la linea vertical desde un poco BAJO la base hasta un poco SOBRE la madera.",
        "Si no esta bien, ARRASTRA con el mouse para dibujar otro.   ENTER = aceptar"],
    2: ["PASO 2 de 4 - BASE (0 mm)",
        "Haz CLIC exactamente donde la madera se apoya en la mesa/eje, sobre la linea laser.",
        "Usa la lupa de la esquina para ser preciso. Puedes hacer clic de nuevo para corregir.",
        "ENTER = aceptar"],
    3: ["PASO 3 de 4 - ALTURAS CONOCIDAS",
        "Apoya una regla VERTICAL contra la madera, con el 0 en la base y donde cae el laser.",
        "Haz CLIC en una marca de la regla (ej. 20 mm), ESCRIBE los mm con el teclado y ENTER.",
        "Repite con 2 o 3 marcas a distintas alturas.  U = borrar ultimo   N = seguir"],
    4: ["PASO 4 de 4 - LINEA DE REFERENCIA",
        "Saca la regla. Deja la madera RECTA y SANA bajo el laser, sin moverla.",
        "ENTER = capturar (tarda 1 segundo)"],
    5: ["CALIBRACION GUARDADA", "", "ENTER = empezar a medir     ESC = salir"],
}


class Asistente:
    def __init__(self, cfg):
        self.cfg = cfg
        self.paso = 1
        self.roi = None
        self.arrastre = None
        self.fila_base = None
        self.base_sugerida = None
        self.puntos = []
        self.pendiente = None
        self.texto_num = ""
        self.ref = None
        self.mouse = (0, 0)
        self.aviso = ""
        self.resumen = []
        self.alto_img = None

    # ---------------- mouse ----------------
    def raton(self, ev, x, y, flags, _):
        if self.alto_img and y >= self.alto_img:  # clic sobre el panel de texto
            y = self.alto_img - 1
            if ev == cv2.EVENT_LBUTTONDOWN and self.paso != 1:
                return
        self.mouse = (x, y)
        if self.paso == 1:
            if ev == cv2.EVENT_LBUTTONDOWN:
                self.arrastre = [x, y, x, y]
            elif ev == cv2.EVENT_MOUSEMOVE and self.arrastre is not None:
                self.arrastre[2:] = [x, y]
            elif ev == cv2.EVENT_LBUTTONUP and self.arrastre is not None:
                x0, y0, x1, y1 = self.arrastre
                self.arrastre = None
                a, b = sorted((x0, x1))
                c, d = sorted((y0, y1))
                if b - a >= 10 and d - c >= 30:
                    self.roi = [a, c, b - a, d - c]
                    self.aviso = ""
                else:
                    self.aviso = "Rectangulo muy chico: arrastra de una esquina a la opuesta"
        elif ev == cv2.EVENT_LBUTTONDOWN:
            if self.paso == 2:
                self.fila_base = float(y)
            elif self.paso == 3:
                if self.fila_base is not None and y >= self.fila_base - 2:
                    self.aviso = "Ese punto esta en la base o debajo: haz clic MAS ARRIBA en la regla"
                else:
                    self.pendiente = float(y)
                    self.texto_num = ""
                    self.aviso = ""

    # ---------------- utilidades ----------------
    def linea(self, frame):
        x0, y0, w, h = self.roi
        T, _, C = mapa_laser(frame[y0:y0 + h, x0:x0 + w], self.cfg)
        x, _, _, _ = extraer_linea(T, self.cfg)
        x = mediana_movil(x, int(self.cfg["suavizado_filas"]))
        return np.arange(h, dtype=np.float64) + y0, x + x0, C

    def mapa(self):
        if self.fila_base is None or not self.puntos:
            return None
        try:
            return MapaAltura.ajustar([[self.fila_base, 0.0]] + self.puntos)
        except Exception:
            return None

    def sugerir_roi(self, frame):
        T, m, _ = mapa_laser(frame, self.cfg)
        H, W = m.shape
        mm = m > 0
        mm[mm.mean(axis=1) > 0.3] = False  # quita la línea horizontal
        col = cv2.blur(mm.sum(axis=0).astype(np.float32).reshape(1, -1), (15, 1)).ravel()
        if col.max() < 30:
            return None
        x = int(col.argmax())
        filas = np.where(mm[:, max(0, x - 20):x + 21].any(axis=1))[0]
        if len(filas) < 30:
            return None
        y0, y1 = int(np.percentile(filas, 2)), int(np.percentile(filas, 98))
        a, b = max(0, x - 100), min(W, x + 100)
        c, d = max(0, y0 - 20), min(H, y1 + 20)
        return [a, c, b - a, d - c]

    def capturar_referencia(self, cap, n=30):
        xs, filas = [], None
        for _ in range(n):
            ok, fr = cap.read()
            if not ok:
                continue
            filas, x, _ = self.linea(fr)
            xs.append(x)
        if not xs:
            return False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            xm = np.nanmedian(np.vstack(xs), axis=0)
        ok = np.isfinite(xm)
        if ok.sum() < 20:
            return False
        self.ref = {"filas": filas[ok].tolist(), "x": xm[ok].tolist()}
        return True

    # ---------------- dibujo ----------------
    def dibujar(self, frame):
        vis = frame.copy()
        H, W = vis.shape[:2]
        esc = max(1.0, W / 1280.0)
        grosor = max(1, int(round(esc)))
        if self.roi:
            x0, y0, w, h = self.roi
            cv2.rectangle(vis, (x0, y0), (x0 + w, y0 + h), (0, 255, 0), 2 * grosor)
            if self.paso >= 2:
                filas, x, _ = self.linea(frame)
                for r, xv in zip(filas, x):
                    if np.isfinite(xv):
                        cv2.circle(vis, (int(round(xv)), int(r)), 1, (255, 255, 0), -1)
        if self.arrastre:
            x0, y0, x1, y1 = self.arrastre
            cv2.rectangle(vis, (x0, y0), (x1, y1), (0, 200, 255), 2 * grosor)
        if self.paso == 2 and self.base_sugerida is not None and self.fila_base is None:
            cv2.line(vis, (0, int(self.base_sugerida)), (W, int(self.base_sugerida)), (0, 200, 255), grosor)
        if self.fila_base is not None:
            cv2.line(vis, (0, int(round(self.fila_base))), (W, int(round(self.fila_base))), (0, 255, 255), grosor)
            cv2.putText(vis, "BASE 0 mm", (10, int(self.fila_base) - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7 * esc, (0, 255, 255), grosor)
        for r, mmv in self.puntos:
            cv2.line(vis, (0, int(r)), (W, int(r)), (0, 0, 255), 1)
            cv2.putText(vis, f"{mmv:g} mm", (10, int(r) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.7 * esc, (0, 0, 255), grosor)
        if self.pendiente is not None:
            cv2.line(vis, (0, int(self.pendiente)), (W, int(self.pendiente)), (255, 0, 255), grosor)
        mx, my = self.mouse
        mapa = self.mapa()
        if self.paso in (2, 3, 4):
            cv2.line(vis, (0, my), (W, my), (120, 120, 255), 1)
            if mapa is not None:
                cv2.putText(vis, f"{float(mapa.mm(my)):.1f} mm", (mx + 15, my - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7 * esc, (120, 120, 255), grosor)
        # lupa
        r = 24
        a, b = max(0, my - r), min(H, my + r)
        c, d = max(0, mx - r), min(W, mx + r)
        if self.paso in (2, 3) and b > a and d > c:
            z = int(6 * esc)
            lupa = cv2.resize(frame[a:b, c:d], None, fx=z, fy=z, interpolation=cv2.INTER_NEAREST)
            lh, lw = lupa.shape[:2]
            cy, cx = (my - a) * z + z // 2, (mx - c) * z + z // 2
            cv2.line(lupa, (0, cy), (lw, cy), (0, 0, 255), 1)
            cv2.line(lupa, (cx, 0), (cx, lh), (0, 0, 255), 1)
            if lh < H and lw < W:
                vis[0:lh, W - lw:W] = lupa
                cv2.rectangle(vis, (W - lw, 0), (W - 1, lh), (255, 255, 255), 2)
        # panel de instrucciones abajo
        lineas = list(TEXTO[self.paso])
        if self.paso == 3:
            lineas.append(f"Puntos: {len(self.puntos)}" + ("  (recomendado 3)" if len(self.puntos) < 3 else "  OK"))
            if self.pendiente is not None:
                lineas.append(f">> Altura de la marca en mm: {self.texto_num}_   (ENTER para confirmar)")
        if self.paso == 5:
            lineas[1:2] = self.resumen
        if self.aviso:
            lineas.append("! " + self.aviso)
        # el panel va DEBAJO de la imagen (no tapa la base ni la madera)
        fs = 0.75 * esc
        alto_l = int(34 * esc)
        panel = np.zeros((alto_l * 7 + int(20 * esc), W, 3), np.uint8)
        for i, l in enumerate(lineas[:7]):
            color = (0, 255, 255) if i == 0 else ((0, 140, 255) if l.startswith("!") else (255, 255, 255))
            cv2.putText(panel, l, (int(15 * esc), i * alto_l + int(32 * esc)), cv2.FONT_HERSHEY_SIMPLEX,
                        fs, color, 2 if i == 0 else grosor)
        return np.vstack([vis, panel])

    # ---------------- teclado ----------------
    def tecla(self, k, frame, cap):
        """Devuelve 'salir', 'listo' o None."""
        if k == 27:
            return "salir"
        if self.paso == 3 and self.pendiente is not None:
            if k in ENTER:
                try:
                    v = float(self.texto_num.replace(",", "."))
                    if v <= 0:
                        raise ValueError
                    self.puntos.append([self.pendiente, v])
                    self.aviso = ""
                except ValueError:
                    self.aviso = "Escribe un numero mayor que 0 (ej. 20)"
                self.pendiente = None
                self.texto_num = ""
            elif k in BACKSPACE:
                self.texto_num = self.texto_num[:-1]
            elif chr(k) in "0123456789.," and len(self.texto_num) < 7:
                self.texto_num += chr(k)
            return None
        if k in BACKSPACE and self.paso > 1:
            self.paso -= 1
            self.aviso = ""
            return None
        if self.paso == 1 and k in ENTER:
            if self.roi is None:
                self.aviso = "Primero dibuja la zona arrastrando con el mouse"
            else:
                x0, y0, w, h = self.roi
                T, _, C = mapa_laser(frame[y0:y0 + h, x0:x0 + w], self.cfg)
                _, x, _ = self.linea(frame)
                xl = np.nanmedian(x - x0) if np.isfinite(x).any() else None
                fb = detectar_fila_base(C, xl, h * 0.85, banda=int(h * 0.15) + 5)
                self.base_sugerida = None if fb is None else fb + y0
                self.paso = 2
                self.aviso = ("Linea horizontal detectada (naranja): ENTER la usa como base, o haz clic en la base real"
                              if self.base_sugerida is not None else "")
        elif self.paso == 2 and k in ENTER:
            if self.fila_base is None and self.base_sugerida is not None:
                self.fila_base = self.base_sugerida
            if self.fila_base is None:
                self.aviso = "Haz clic en la base (donde la madera toca la mesa/eje)"
            else:
                self.paso = 3
                self.aviso = ""
        elif self.paso == 3:
            if k in (ord("u"), ord("U")) and self.puntos:
                self.puntos.pop()
            elif k in (ord("n"), ord("N")) or k in ENTER:
                if not self.puntos:
                    self.aviso = "Agrega al menos 1 punto de altura (mejor 3)"
                else:
                    self.paso = 4
                    self.aviso = ""
        elif self.paso == 4 and k in ENTER:
            self.aviso = "Capturando..."
            if self.capturar_referencia(cap):
                self.aviso = ""
                return "guardar"
            self.aviso = "No se ve la linea laser en la zona. Revisa el laser y la luz, y presiona ENTER otra vez"
        elif self.paso == 5 and k in ENTER:
            return "listo"
        return None

    def a_dict(self, resolucion):
        return {
            "roi": list(map(int, self.roi)),
            "fila_base": float(self.fila_base),
            "puntos_altura": [[float(self.fila_base), 0.0]] + [[float(r), float(m)] for r, m in self.puntos],
            "linea_referencia": self.ref,
            "mm_por_px_profundidad": None,
            "signo_sobresale": None,
            "color_laser": self.cfg["color_laser"],
            "resolucion": list(resolucion),
        }


def ejecutar(cfg, fuente, salida, cap=None):
    """Corre el asistente. Devuelve True si se guardó la calibración."""
    propio = cap is None
    if propio:
        cap, _ = abrir_fuente(fuente, cfg["camara"])
    if not cap.isOpened():
        print("No se pudo abrir la cámara", fuente)
        return False
    asis = Asistente(cfg)
    cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(VENTANA, 1280, 900)
    cv2.setMouseCallback(VENTANA, asis.raton)
    frame = None
    guardado = False
    intentos = 0
    while True:
        ok, fr = cap.read()
        if ok:
            frame = fr
            intentos = 0
        else:
            intentos += 1
            if intentos > 200:
                print("La cámara dejó de entregar imágenes.")
                break
        if frame is None:
            cv2.waitKey(10)
            continue
        if asis.paso == 1 and asis.roi is None and asis.arrastre is None:
            asis.roi = asis.sugerir_roi(frame)
        asis.alto_img = frame.shape[0]
        cv2.imshow(VENTANA, asis.dibujar(frame))
        k = cv2.waitKey(15)
        try:
            if cv2.getWindowProperty(VENTANA, cv2.WND_PROP_VISIBLE) < 1:
                break
        except cv2.error:
            break
        if k < 0:
            continue
        k &= 0xFF
        r = asis.tecla(k, frame, cap)
        if r == "salir":
            break
        if r == "guardar":
            d = asis.a_dict((frame.shape[1], frame.shape[0]))
            with open(salida, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=2)
            mapa = MapaAltura.ajustar(d["puntos_altura"])
            p = np.asarray(d["puntos_altura"])
            err = mapa.mm(p[:, 0]) - p[:, 1]
            x0, y0, w, h = asis.roi
            e = mapa.mm_por_fila(np.array([y0, y0 + h]))
            asis.resumen = [f"Escala: {e.min():.3f} a {e.max():.3f} mm por pixel",
                            "Error en las marcas: " + ", ".join(f"{v:+.2f}" for v in err) + " mm"
                            + ("" if len(p) > 2 else "  (con 1 marca no se puede verificar)")]
            print("Calibración guardada en", salida)
            for l in asis.resumen:
                print("  " + l)
            guardado = True
            asis.paso = 5
        if r == "listo":
            break
    if propio:
        cap.release()
    cv2.destroyWindow(VENTANA)
    cv2.waitKey(1)
    return guardado


if __name__ == "__main__":
    cfg = cargar_config(os.path.join(AQUI, "config.json"))
    fuente = sys.argv[1] if len(sys.argv) > 1 else str(cfg.get("fuente", 0))
    ok = ejecutar(cfg, fuente, os.path.join(AQUI, "calibracion.json"))
    sys.exit(0 if ok else 1)
