"""
Abre la ventana de ajustes del driver de la cámara (exposición, ganancia, brillo,
enfoque...) junto con el video en vivo, para ver el efecto de cada cambio.
Úsalo con calibrar.py y monitor.py cerrados. Los cambios quedan guardados en la
cámara mientras siga conectada.

    python ajustes_camara.py          # cámara de config.json
    python ajustes_camara.py 0        # otra cámara

En el video: izquierda la imagen, derecha lo que el programa reconoce como láser.
Objetivo: la línea debe verse VERDE y delgada (no blanca) y a la derecha debe
aparecer solo la línea, sin manchas.
Teclas: A = volver a abrir los ajustes,  Q o ESC = terminar.
"""
import os
import sys

import cv2
import numpy as np

from laser_core import abrir_fuente, cargar_config, mapa_laser

AQUI = os.path.dirname(os.path.abspath(__file__))
VENTANA = "Ajustes de camara (A = abrir ajustes, Q = salir)"


def main():
    cfg = cargar_config(os.path.join(AQUI, "config.json"))
    fuente = sys.argv[1] if len(sys.argv) > 1 else str(cfg.get("fuente", 0))
    cap, _ = abrir_fuente(fuente, cfg["camara"])
    if not cap.isOpened():
        print("No se pudo abrir la cámara", fuente)
        return
    ok, frame = cap.read()
    print(__doc__)
    cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL)
    abrir = True
    while True:
        ok, fr = cap.read()
        if ok:
            frame = fr
        if frame is None:
            continue
        I, mask, C = mapa_laser(frame, cfg)
        hsv_v = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)[:, :, 2]
        quemado = float((hsv_v >= 250).mean() * 100)
        vista_mask = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)
        vis = np.hstack([frame, vista_mask])
        s = 1600 / vis.shape[1]
        vis = cv2.resize(vis, None, fx=s, fy=s)
        txt = (f"brillo medio {frame.mean():.0f}   pixeles quemados {quemado:.1f}%   "
               f"pixeles de laser {100 * (mask > 0).mean():.2f}%")
        cv2.putText(vis, txt, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4)
        cv2.putText(vis, txt, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        cv2.imshow(VENTANA, vis)
        if abrir:
            abrir = False
            # en Windows la ventana de ajustes se abre aparte (puede quedar detrás: Alt+Tab)
            if not cap.set(cv2.CAP_PROP_SETTINGS, 1):
                print("Esta cámara no ofrece ventana de ajustes.")
        k = cv2.waitKey(15) & 0xFF
        if k in (ord("q"), ord("Q"), 27):
            break
        if k in (ord("a"), ord("A")):
            abrir = True
        if cv2.getWindowProperty(VENTANA, cv2.WND_PROP_VISIBLE) < 1:
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
