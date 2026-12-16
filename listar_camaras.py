"""
Muestra las cámaras conectadas, la resolución y fps REALES que entrega cada una,
y guarda una foto de cada una (camara_0.jpg, camara_1.jpg, ...) para saber cuál es cuál.

    python listar_camaras.py
"""
import os
import time

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")  # oculta avisos de índices sin cámara
import cv2

from laser_core import abrir_fuente, cargar_config, info_camara

AQUI = os.path.dirname(os.path.abspath(__file__))


def main():
    cfg = cargar_config(os.path.join(AQUI, "config.json"))
    pedida = (cfg["camara"]["ancho"], cfg["camara"]["alto"])
    print(f"Pidiendo {pedida[0]}x{pedida[1]} a {cfg['camara']['fps']} fps en MJPG a cada cámara...\n")
    encontradas = 0
    for i in range(6):
        cap, _ = abrir_fuente(i, cfg["camara"])
        if not cap.isOpened():
            cap.release()
            continue
        ok, frame = cap.read()
        if not ok:
            cap.release()
            continue
        encontradas += 1
        # medir fps reales durante 2 segundos
        n, t0 = 0, time.perf_counter()
        while time.perf_counter() - t0 < 2.0:
            ok, fr = cap.read()
            if ok:
                n += 1
                frame = fr
        fps_real = n / (time.perf_counter() - t0)
        w, h, _ = info_camara(cap)
        ruta = os.path.join(AQUI, f"camara_{i}.jpg")
        cv2.imwrite(ruta, frame)
        marca = "  <-- 1080p OK" if (w, h) == (1920, 1080) else ""
        print(f"Cámara {i}: {w}x{h}, {fps_real:.1f} fps medidos, foto: camara_{i}.jpg{marca}")
        cap.release()
    if not encontradas:
        print("No se encontró ninguna cámara.")
    else:
        print("\nPon el número de tu cámara 1080p en config.json -> \"fuente\" (o usa --fuente N).")
        print("Si los fps medidos son bajos (15 o menos), fija la exposición en config.json (camara -> exposicion, ej. -6).")


if __name__ == "__main__":
    main()
