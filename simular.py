"""
Genera un video de prueba con defectos conocidos (para probar el programa sin
la cinta real) y su calibración. Sirve para verificar tiempos y alturas.

    python simular.py                 # crea prueba/video_prueba.mp4, prueba/calibracion_prueba.json, prueba/verdad.json
    python monitor.py --fuente prueba/video_prueba.mp4 --cal prueba/calibracion_prueba.json

Defectos simulados (tiempo, altura sobre la base):
  - SOBRESALE  (nudo)            t 2,000-2,500 s, 60-80 mm, +7 px
  - CORTE      (grieta)          t 4,000-4,200 s, 100-105 mm
  - ESCALON    (desnivel bajo)   t 6,000-6,800 s, 3-40 mm, +6 px
  - QUIEBRE    (grieta fina)     t 7,500-7,800 s, 120-130 mm (la línea se debilita)
  - CURVATURA  (pieza curvada)   t 8,500-9,200 s, flecha 8 px
"""
import json
import os

import cv2
import numpy as np

W, H, FPS, DUR = 1280, 720, 30, 10.0
FILA_BASE = 620.0
PX_POR_MM = 3.0
ALTO_PIEZA = 150.0
X_LINEA = 640.0

DEFECTOS = [
    {"tipo": "SOBRESALE", "t": [2.0, 2.5], "mm": [60, 80], "px": 7.0},
    {"tipo": "CORTE", "t": [4.0, 4.2], "mm": [100, 105]},
    {"tipo": "ESCALON", "t": [6.0, 6.8], "mm": [0, 40], "px": 6.0},
    {"tipo": "QUIEBRE", "t": [7.5, 7.8], "mm": [120, 130], "factor": 0.35},
    {"tipo": "CURVATURA", "t": [8.5, 9.2], "flecha_px": 8.0},
]


def fila_de_mm(mm):
    return FILA_BASE - mm * PX_POR_MM


def main(carpeta="prueba"):
    os.makedirs(carpeta, exist_ok=True)
    rng = np.random.default_rng(1)
    vel_px = 120.0  # la madera avanza 120 px/s
    largo = int(W + vel_px * DUR + 10)
    # textura de madera
    yy, xx = np.mgrid[0:H, 0:largo].astype(np.float32)
    vetas = 0.5 + 0.5 * np.sin(yy * 0.35 + 3.0 * np.sin(xx * 0.004) + rng.normal(0, 0.2, (H, largo)).astype(np.float32))
    madera = np.zeros((H, largo, 3), np.float32)
    madera[..., 0] = 45 + 20 * vetas
    madera[..., 1] = 90 + 30 * vetas
    madera[..., 2] = 150 + 35 * vetas
    top = int(fila_de_mm(ALTO_PIEZA))
    vw = cv2.VideoWriter(os.path.join(carpeta, "video_prueba.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    filas = np.arange(H, dtype=np.float32)
    cols = np.arange(W, dtype=np.float32)
    laser = np.array([40, 255, 70], np.float32)
    n = int(DUR * FPS)
    for i in range(n):
        t = i / FPS
        img = np.full((H, W, 3), 18, np.float32)
        desp = int(vel_px * t)
        img[top:int(FILA_BASE) + 1] = madera[top:int(FILA_BASE) + 1, desp:desp + W]
        img[int(FILA_BASE) + 1:] = (90, 90, 90)  # cinta / eje
        # línea vertical: leve inclinación y curvatura de lente
        xl = X_LINEA + 0.02 * (filas - FILA_BASE) + 2e-5 * (filas - 400) ** 2
        brillo = np.ones(H, np.float32)
        visible = (filas >= top) & (filas <= FILA_BASE)
        for d in DEFECTOS:
            if not (d["t"][0] <= t < d["t"][1]):
                continue
            if d["tipo"] == "CURVATURA":
                f0, f1 = FILA_BASE, top
                u = (filas - f1) / (f0 - f1)
                xl = xl + d["flecha_px"] * 4 * u * (1 - u) * visible
                continue
            r_lo, r_hi = fila_de_mm(d["mm"][1]), fila_de_mm(d["mm"][0])
            zona = (filas >= r_lo) & (filas <= r_hi)
            if d["tipo"] == "SOBRESALE":
                u = (filas - r_lo) / (r_hi - r_lo)
                xl = xl + d["px"] * np.sin(np.pi * np.clip(u, 0, 1)) * zona
            elif d["tipo"] == "ESCALON":
                xl = xl + d["px"] * zona
            elif d["tipo"] == "CORTE":
                visible = visible & ~zona
            elif d["tipo"] == "QUIEBRE":
                brillo = np.where(zona, d["factor"], brillo)
        perfil = np.exp(-0.5 * ((cols[None, :] - xl[:, None]) / 1.8) ** 2) * (visible * brillo)[:, None]
        # línea base horizontal (sobre el eje)
        base = np.exp(-0.5 * ((filas - FILA_BASE) / 1.8) ** 2)[:, None] * np.ones((1, W), np.float32)
        a = np.clip(np.maximum(perfil * 0.95, base * 0.95), 0, 1)[..., None]
        img = img * (1 - a) + laser * a
        img += rng.normal(0, 3, img.shape)
        vw.write(np.clip(img, 0, 255).astype(np.uint8))
    vw.release()

    cal = {
        "roi": [560, int(fila_de_mm(165)), 180, int(FILA_BASE + 12 - fila_de_mm(165))],
        "fila_base": FILA_BASE,
        "puntos_altura": [[FILA_BASE, 0.0], [fila_de_mm(50), 50.0], [fila_de_mm(100), 100.0], [fila_de_mm(150), 150.0]],
        "linea_referencia": None,
        "mm_por_px_profundidad": None,
        "signo_sobresale": 1,
        "color_laser": "verde",
        "resolucion": [W, H],
    }
    with open(os.path.join(carpeta, "calibracion_prueba.json"), "w", encoding="utf-8") as f:
        json.dump(cal, f, indent=2)
    with open(os.path.join(carpeta, "verdad.json"), "w", encoding="utf-8") as f:
        json.dump({"fps": FPS, "defectos": DEFECTOS, "alto_pieza_mm": ALTO_PIEZA}, f, indent=2)
    print("Listo:", os.path.join(carpeta, "video_prueba.mp4"))


if __name__ == "__main__":
    main()
