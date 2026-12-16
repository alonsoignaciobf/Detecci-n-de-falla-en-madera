"""
Búsqueda y ajuste automático de la cámara (sin abrir ventanas del driver).

- Elige la cámara de mayor resolución (la USB 1080p).
- Prueba qué forma de controlar la exposición acepta la cámara (DirectShow o
  Media Foundation) y la baja hasta que la línea láser no se vea "quemada".
- Si la cámara no deja cambiar la exposición, prueba con ganancia y brillo.
- Guarda todo en config.json para que monitor y calibración lo usen.

    python camara.py            # ajustar de nuevo
"""
import json
import os
import time

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
import cv2
import numpy as np

from laser_core import CONFIG_POR_DEFECTO, abrir_fuente, cargar_config, info_camara, mapa_laser

AQUI = os.path.dirname(os.path.abspath(__file__))
RUTA_CONFIG = os.path.join(AQUI, "config.json")
DIAG = os.path.join(AQUI, "diagnostico")


def _leer(cap, n=10):
    frame = None
    for _ in range(n):
        ok, f = cap.read()
        if ok:
            frame = f
    return frame


def _medir(cap, cfg, n=10):
    """Brillo medio, fracción quemada y estado de la línea láser."""
    frame = _leer(cap, n)
    if frame is None:
        return None
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    v = hsv[:, :, 2]
    T, m, _ = mapa_laser(frame, cfg)
    linea = m > 0
    zona = cv2.dilate(m, np.ones((3, 9), np.uint8)) > 0
    sat_linea = float((v[zona] >= 250).mean()) if zona.any() else 0.0
    return {
        "brillo": float(v.mean()),
        "quemado": float((v >= 250).mean()),
        "px_laser": int(linea.sum()),
        "sat_linea": sat_linea,
        "contraste": float(np.percentile(T[linea], 90)) if linea.sum() > 50 else 0.0,
        "frame": frame,
    }


def _fps(cap, segundos=1.0):
    n, t0 = 0, time.perf_counter()
    while time.perf_counter() - t0 < segundos:
        ok, _ = cap.read()
        n += ok
    return n / (time.perf_counter() - t0)


def guardar_config(cfg):
    # conserva solo las claves conocidas, en orden
    salida = {}
    for k in CONFIG_POR_DEFECTO:
        salida[k] = cfg.get(k, CONFIG_POR_DEFECTO[k])
    with open(RUTA_CONFIG, "w", encoding="utf-8") as f:
        json.dump(salida, f, indent=2, ensure_ascii=False)


def elegir_camara(cfg, log=print):
    """Devuelve el índice de la cámara de mayor resolución que entregue imagen."""
    mejor = None
    for i in range(5):
        try:
            cap, _ = abrir_fuente(i, dict(cfg["camara"], exposicion=None, ganancia=None, brillo=None))
            if not cap.isOpened():
                cap.release()
                continue
            f = _leer(cap, 3)
            if f is None:
                cap.release()
                continue
            w, h, _ = info_camara(cap)
            cap.release()
            log(f"  cámara {i}: {w}x{h}")
            if mejor is None or w * h > mejor[1]:
                mejor = (i, w * h)
        except Exception as e:
            log(f"  cámara {i}: error {e}")
    return None if mejor is None else mejor[0]


def ajustar(cfg, fuente, log=print):
    """Prueba backends y controles; deja en cfg['camara'] la mejor combinación."""
    os.makedirs(DIAG, exist_ok=True)
    backends = ["dshow", "msmf"] if os.name == "nt" else ["auto"]
    candidatos = []
    for be in backends:
        cam = dict(cfg["camara"], backend=be, exposicion=None, metodo_exposicion=None, ganancia=None, brillo=None)
        try:
            cap, _ = abrir_fuente(fuente, cam)
        except Exception as e:
            log(f"  [{be}] no abre: {e}")
            continue
        if not cap.isOpened():
            log(f"  [{be}] no abre")
            continue
        base = _medir(cap, cfg, 15)
        if base is None:
            log(f"  [{be}] no entrega imagen")
            cap.release()
            continue
        w, h, _ = info_camara(cap)
        fps = _fps(cap)
        cv2.imwrite(os.path.join(DIAG, f"antes_{be}.jpg"), base["frame"])
        log(f"  [{be}] {w}x{h} {fps:.0f} fps, brillo {base['brillo']:.0f}, línea láser "
            f"{'visible' if base['px_laser'] > 200 else 'NO visible'}, núcleo quemado {100 * base['sat_linea']:.0f}%")
        cand = {"backend": be, "w": w, "h": h, "fps": fps, "metodo": None, "exp": None,
                "ganancia": None, "brillo": None, "res": base}

        # 1) ¿acepta control de exposición? (cada driver usa otra convención)
        metodo_ok = "no"
        for metodo in (None, 0.25, 0.0, 1.0):
            try:
                if metodo is not None:
                    cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, metodo)
                cap.set(cv2.CAP_PROP_EXPOSURE, -9)
            except Exception:
                continue
            m = _medir(cap, cfg, 12)
            if m and m["brillo"] < 0.8 * base["brillo"]:
                metodo_ok = metodo
                break
        if metodo_ok != "no":
            # 2) barrer exposición: la más clara en que la línea NO esté quemada
            mejor = None
            for e in range(-3, -13, -1):
                try:
                    if metodo_ok is not None:
                        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, metodo_ok)
                    cap.set(cv2.CAP_PROP_EXPOSURE, e)
                except Exception:
                    continue
                m = _medir(cap, cfg, 8)
                if m is None:
                    continue
                ok_linea = m["px_laser"] > 200
                log(f"     exposición {e}: brillo {m['brillo']:.0f}, quemado en línea {100 * m['sat_linea']:.0f}%, "
                    f"línea {'sí' if ok_linea else 'no'}")
                if ok_linea and m["sat_linea"] < 0.15:
                    mejor = (e, m)
                    break
                if mejor is None or m["sat_linea"] < mejor[1]["sat_linea"]:
                    mejor = (e, m) if ok_linea else mejor
            if mejor is not None:
                cand.update(metodo=metodo_ok, exp=mejor[0], res=mejor[1])
                log(f"  [{be}] exposición controlable: elegida {mejor[0]}")
        else:
            log(f"  [{be}] la cámara no deja cambiar la exposición; pruebo ganancia y brillo")
            for prop, nombre, valores in ((cv2.CAP_PROP_GAIN, "ganancia", (0,)),
                                          (cv2.CAP_PROP_BRIGHTNESS, "brillo", None)):
                try:
                    actual = cap.get(prop)
                    vals = valores if valores is not None else (actual - 40, actual - 80)
                    for v in vals:
                        cap.set(prop, v)
                        m = _medir(cap, cfg, 10)
                        if m and m["sat_linea"] < cand["res"]["sat_linea"] - 0.05 and m["px_laser"] > 200:
                            cand[nombre] = float(v)
                            cand["res"] = m
                            log(f"     {nombre} {v:.0f}: quemado en línea {100 * m['sat_linea']:.0f}% (mejor)")
                        else:
                            cap.set(prop, actual if cand[nombre] is None else cand[nombre])
                except Exception:
                    pass
        cv2.imwrite(os.path.join(DIAG, f"despues_{be}.jpg"), cand["res"]["frame"])
        cap.release()
        candidatos.append(cand)

    if not candidatos:
        return False

    def puntaje(c):
        r = c["res"]
        return ((c["w"] * c["h"] >= 1920 * 1080) * 4 + (c["fps"] >= 25) * 2 + (r["px_laser"] > 200) * 2
                - r["sat_linea"] * 3 + (c["exp"] is not None))

    c = max(candidatos, key=puntaje)
    cfg["camara"].update(backend=c["backend"], exposicion=c["exp"], metodo_exposicion=c["metodo"],
                         ganancia=c["ganancia"], brillo=c["brillo"])
    r = c["res"]
    # si no se vio el láser, el ajuste no es confiable: se repite la próxima vez
    cfg["camara_ajustada"] = bool(r["px_laser"] > 200)
    log(f"\nCámara elegida: {c['backend']} {c['w']}x{c['h']} {c['fps']:.0f} fps, exposición "
        f"{'auto' if c['exp'] is None else c['exp']}, núcleo de la línea quemado {100 * r['sat_linea']:.0f}%")
    if r["px_laser"] <= 200:
        log("AVISO: no se ve la línea láser. Enciéndelo y apúntalo a la madera; "
            "el ajuste de cámara se repetirá la próxima vez que inicies.")
    elif r["sat_linea"] > 0.3:
        log("AVISO: la línea sigue muy clara (blanca). El programa igual la mide, pero mejora si bajas "
            "la luz del lugar o pones un fondo oscuro detrás de la madera.")
    return True


def preparar(log=None, forzar=False):
    """Elige cámara y la ajusta si hace falta. Devuelve la config ya guardada.
    Todo lo que muestra queda también en diagnostico/ajuste_camara.log."""
    cfg = cargar_config(RUTA_CONFIG)
    if cfg.get("camara_ajustada") and not forzar:
        return cfg
    os.makedirs(DIAG, exist_ok=True)
    archivo = open(os.path.join(DIAG, "ajuste_camara.log"), "w", encoding="utf-8")

    def log(msg, _impr=log or print):
        _impr(msg)
        archivo.write(str(msg) + "\n")
        archivo.flush()

    log("Buscando cámaras...")
    actual = cfg.get("fuente", 0)
    idx = elegir_camara(cfg, log)
    if idx is None:
        raise RuntimeError("No se encontró ninguna cámara conectada.")
    if str(idx) != str(actual):
        log(f"Uso la cámara {idx} (la de mayor resolución).")
    cfg["fuente"] = idx
    log("Ajustando la cámara para la línea láser (unos 20-40 segundos, no muevas nada)...")
    try:
        ajustar(cfg, idx, log)
    finally:
        archivo.close()
    guardar_config(cfg)
    return cfg


if __name__ == "__main__":
    preparar(forzar=True)
    print("Listo. Ajustes guardados en config.json")
