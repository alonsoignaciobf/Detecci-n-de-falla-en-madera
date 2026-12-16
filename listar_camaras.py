"""
Muestra las cámaras conectadas, la resolución y fps REALES que entrega cada una,
y guarda una foto de cada una (camara_0.jpg, camara_1.jpg, ...) para saber cuál es cuál.

    python listar_camaras.py
    python listar_camaras.py --modos 1     # prueba resoluciones/fps/exposición en la cámara 1
"""
import argparse
import os
import time

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")  # oculta avisos de índices sin cámara
import cv2

from laser_core import abrir_fuente, cargar_config, info_camara

AQUI = os.path.dirname(os.path.abspath(__file__))


MODOS = [  # (ancho, alto, fps pedidos)
    (1920, 1080, 30), (1920, 1080, 60),
    (1280, 720, 30), (1280, 720, 60),
    (640, 480, 60), (640, 480, 120),
]
EXPOSICIONES = [None, -5, -6, -7, -8]


def medir(indice, cam, segundos=2.0):
    cap, _ = abrir_fuente(indice, cam)
    if not cap.isOpened():
        return None
    for _ in range(5):  # descartar las primeras imágenes
        cap.read()
    n, t0, frame = 0, time.perf_counter(), None
    while time.perf_counter() - t0 < segundos:
        ok, fr = cap.read()
        if ok:
            n += 1
            frame = fr
    fps = n / (time.perf_counter() - t0)
    w, h, _ = info_camara(cap)
    brillo = float(frame.mean()) if frame is not None else 0.0
    cap.release()
    return w, h, fps, brillo


def probar_modos(indice, cfg):
    print(f"Probando modos de la cámara {indice} (unos 2 s cada uno)...\n")
    print(f"{'pedido':>16} {'exposición':>11} | {'entrega':>10} {'fps reales':>10} {'brillo':>7}")
    resultados = []
    for w, h, fps in MODOS:
        for exp in EXPOSICIONES:
            cam = dict(cfg["camara"], ancho=w, alto=h, fps=fps, exposicion=exp)
            r = medir(indice, cam)
            if r is None:
                continue
            rw, rh, rfps, br = r
            print(f"{w}x{h}@{fps:<3} {('auto' if exp is None else exp):>11} | {rw}x{rh:<5} {rfps:10.1f} {br:7.0f}")
            resultados.append((rw, rh, rfps, exp, br))
    if resultados:
        print("\nBrillo: promedio de la imagen (0-255). Bajo ~25 la imagen está muy oscura.")
        print("Mejor fps por resolución entregada (con brillo aceptable):")
        mejores = {}
        for rw, rh, rfps, exp, br in resultados:
            if br < 25:
                continue
            k = (rw, rh)
            if k not in mejores or rfps > mejores[k][0]:
                mejores[k] = (rfps, exp)
        for (rw, rh), (rfps, exp) in sorted(mejores.items(), reverse=True):
            print(f"   {rw}x{rh}: {rfps:.1f} fps con exposición {'auto' if exp is None else exp}"
                  f"  -> tiempo cada {1000 / rfps:.0f} ms")
        print("\nPon la combinación elegida en config.json -> camara (ancho, alto, fps, exposicion)"
              " y vuelve a calibrar si cambias la resolución.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modos", type=int, default=None, help="probar modos en la cámara N")
    args = ap.parse_args()
    cfg = cargar_config(os.path.join(AQUI, "config.json"))
    if args.modos is not None:
        probar_modos(args.modos, cfg)
        return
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
