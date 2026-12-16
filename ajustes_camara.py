"""
Abre SOLO la ventana de ajustes del driver de la cámara (exposición, ganancia,
brillo, enfoque...). Úsalo con calibrar.py y monitor.py cerrados.
Los cambios quedan guardados en la cámara mientras siga conectada.

    python ajustes_camara.py          # cámara de config.json
    python ajustes_camara.py 0        # otra cámara

Cierra la ventana de ajustes (Aceptar) para terminar.
"""
import os
import sys

import cv2

from laser_core import abrir_fuente, cargar_config

AQUI = os.path.dirname(os.path.abspath(__file__))


def main():
    cfg = cargar_config(os.path.join(AQUI, "config.json"))
    fuente = sys.argv[1] if len(sys.argv) > 1 else str(cfg.get("fuente", 0))
    cap, _ = abrir_fuente(fuente, cfg["camara"])
    if not cap.isOpened():
        print("No se pudo abrir la cámara", fuente)
        return
    cap.read()
    print("Abriendo ajustes de la cámara", fuente, "(puede tardar unos segundos o quedar detrás: Alt+Tab)...")
    print("Sugerido: Exposición en MANUAL y bajarla hasta que la línea láser se vea verde y delgada.")
    if not cap.set(cv2.CAP_PROP_SETTINGS, 1):
        print("Esta cámara no ofrece ventana de ajustes.")
    cap.release()
    print("Listo.")


if __name__ == "__main__":
    main()
