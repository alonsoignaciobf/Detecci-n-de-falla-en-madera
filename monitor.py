"""
Monitor de defectos en madera con línea láser.

Analiza CADA imagen de la cámara (no solo una por segundo), registra el instante
exacto (segundos desde el inicio) en que aparece cada corte, sobresaliente,
hundimiento, escalón o curvatura de la línea láser, guarda una imagen cada
1 segundo y al terminar genera el informe PDF y los CSV.

Uso:
    python monitor.py                       # cámara de config.json ("fuente"), calibracion.json
    python monitor.py --fuente 1            # otra cámara USB
    python monitor.py --fuente video.mp4    # analizar un video grabado
    python monitor.py --fuente http://192.168.1.50:8080/video   # celular como cámara IP

Teclas en la ventana:  Q o ESC = terminar y generar informe,  ESPACIO = foto manual.
"""
import argparse
import json
import math
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import cv2
import numpy as np

from laser_core import (NOMBRES_TIPO, Analizador, Calibracion, SeguidorEventos, VerificadorEscena, abrir_fuente,
                        cargar_config, dibujar, info_camara)
from registro import (COLUMNAS_EVENTOS, COLUMNAS_MEDICIONES, COLUMNAS_PERFIL, COLUMNAS_SERIE,
                      EscritorCSV)

AQUI = os.path.dirname(os.path.abspath(__file__))
NOMBRE_VENTANA = "Monitor laser madera (Q = terminar)"


class LectorCamara(threading.Thread):
    """Lee la cámara en paralelo y sella cada imagen con perf_counter() al llegar."""

    def __init__(self, cap):
        super().__init__(daemon=True)
        self.cap = cap
        self.cond = threading.Condition()
        self.ultimo = None
        self.n = 0
        self.activo = True
        self.fallos = 0

    def run(self):
        while self.activo:
            ok, frame = self.cap.read()
            t = time.perf_counter()
            if not ok:
                self.fallos += 1
                if self.fallos > 300:
                    self.activo = False
                time.sleep(0.01)
                continue
            self.fallos = 0
            with self.cond:
                self.n += 1
                self.ultimo = (frame, t, self.n)
                self.cond.notify_all()
        with self.cond:
            self.cond.notify_all()

    def siguiente(self, n_visto, espera=3.0):
        with self.cond:
            fin = time.perf_counter() + espera
            while self.activo and (self.ultimo is None or self.ultimo[2] <= n_visto):
                resto = fin - time.perf_counter()
                if resto <= 0:
                    return None
                self.cond.wait(resto)
            if self.ultimo is None or self.ultimo[2] <= n_visto:
                return None
            return self.ultimo


def componer_evento(img, cal, margen=60):
    """Imagen completa + ampliación de la zona de medición, lado a lado."""
    x0, y0, w, h = cal.roi
    H, W = img.shape[:2]
    a, b = max(0, x0 - margen), min(W, x0 + w + margen)
    c, d = max(0, y0 - 10), min(H, y0 + h + 10)
    zoom = img[c:d, a:b]
    s = H / zoom.shape[0]
    zoom = cv2.resize(zoom, None, fx=s, fy=s, interpolation=cv2.INTER_LINEAR)
    sep = np.full((H, 6, 3), 255, np.uint8)
    return np.hstack([img, sep, zoom])


def hora(inicio, t):
    return (inicio + timedelta(seconds=t)).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def f(v):
    try:
        v = float(v)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Monitor láser de defectos en madera")
    ap.add_argument("--fuente", default=None, help="número de cámara, URL o archivo de video (por defecto: 'fuente' de config.json)")
    ap.add_argument("--cal", default=os.path.join(AQUI, "calibracion.json"))
    ap.add_argument("--config", default=os.path.join(AQUI, "config.json"))
    ap.add_argument("--salida", default=os.path.join(AQUI, "sesiones"))
    ap.add_argument("--duracion", type=float, default=0, help="segundos a medir (0 = hasta presionar Q)")
    ap.add_argument("--sin-ventana", action="store_true", help="no mostrar video (más rápido)")
    ap.add_argument("--sin-pdf", action="store_true")
    ap.add_argument("--abrir-pdf", action="store_true", help="abrir el informe al terminar")
    args = ap.parse_args(argv)

    cfg = cargar_config(args.config)
    if args.fuente is None:
        args.fuente = str(cfg.get("fuente", 0))
    if not os.path.isfile(args.cal):
        print(f"No existe la calibración '{args.cal}'. Ejecuta primero: python calibrar.py")
        sys.exit(1)
    cal = Calibracion.cargar(args.cal)
    if cal.d.get("color_laser"):
        cfg["color_laser"] = cal.d["color_laser"]

    cap, es_archivo = abrir_fuente(args.fuente, cfg["camara"])
    if not cap.isOpened():
        print(f"No se pudo abrir la fuente '{args.fuente}'")
        sys.exit(1)
    fps_fuente = cap.get(cv2.CAP_PROP_FPS) or 30.0
    ancho, alto, _ = info_camara(cap)
    print(f"Imagen: {ancho}x{alto} a {fps_fuente:.0f} fps (declarados por la fuente)")
    res_cal = cal.d.get("resolucion")
    if res_cal and (ancho, alto) != tuple(res_cal):
        print(f"ERROR: la calibración se hizo a {res_cal[0]}x{res_cal[1]} y la cámara entrega {ancho}x{alto}.")
        print("Usa la misma resolución (config.json -> camara) o vuelve a calibrar con: python calibrar.py")
        sys.exit(1)

    sesion = os.path.join(args.salida, "sesion_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(os.path.join(sesion, "imagenes"), exist_ok=True)
    os.makedirs(os.path.join(sesion, "eventos"), exist_ok=True)
    xl = cfg["csv_excel_es"]
    w_ev = EscritorCSV(os.path.join(sesion, "eventos.csv"), COLUMNAS_EVENTOS, xl)
    w_se = EscritorCSV(os.path.join(sesion, "serie.csv"), COLUMNAS_SERIE, xl)
    w_me = EscritorCSV(os.path.join(sesion, "mediciones.csv"), COLUMNAS_MEDICIONES, xl)
    w_pe = EscritorCSV(os.path.join(sesion, "perfiles.csv"), COLUMNAS_PERFIL, xl) if cfg["guardar_perfil"] else None
    with open(os.path.join(sesion, "config_usada.json"), "w", encoding="utf-8") as fo:
        json.dump({"config": cfg, "calibracion": {k: v for k, v in cal.d.items() if k != "escena"}},
                  fo, indent=2, ensure_ascii=False)

    # las imágenes se guardan en segundo plano para no frenar el análisis
    escritor = ThreadPoolExecutor(max_workers=2)

    def guardar_img(ruta, img, calidad=90):
        escritor.submit(cv2.imwrite, os.path.join(sesion, ruta), img, [cv2.IMWRITE_JPEG_QUALITY, calidad])

    analizador = Analizador(cal, cfg)
    seguidor = SeguidorEventos(cfg)
    verificador = VerificadorEscena(cal, cfg)
    foto_ok = None  # estado de los eventos en la última revisión con la cámara en su lugar
    if cal.escena is None:
        print("Aviso: la calibración no tiene la imagen de la escena; no se podrá detectar si la cámara se mueve.")
    latencia = cfg["latencia_camara_ms"] / 1000.0
    intervalo = float(cfg["intervalo_imagen_s"])
    vel = float(cfg["velocidad_cinta_mm_s"] or 0)

    lector = None
    if not es_archivo:
        lector = LectorCamara(cap)
        lector.start()
        primero = lector.siguiente(0, espera=10)
        if primero is None:
            print("La cámara no entrega imágenes.")
            sys.exit(1)
    t0 = time.perf_counter()
    inicio = datetime.now()
    print(f"Sesión: {sesion}")
    print(f"Inicio t = 0 s: {inicio.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}")
    print("Q o ESC para terminar y generar el informe.")

    n_visto = 0
    frames = 0
    perdidas = 0
    t_prev = None
    periodos = []
    prox_img = 0.0
    eventos_escritos = []
    estado_pieza, cand_pieza, cand_n, cand_t = False, False, 0, 0.0
    ultimo_t = 0.0
    cuenta_tipo = {}
    ultimos = []  # textos de los últimos eventos, para la pantalla
    n_saturadas = 0
    n_inestables = 0
    n_movida = 0

    filas_cal = np.linspace(cal.roi[1], cal.roi[1] + cal.roi[3], 50)
    mmpf_cal = cal.mapa.mm_por_fila(filas_cal)

    def escribir_resumen(terminada):
        # se reescribe cada segundo: si el programa se cierra de golpe, el informe
        # igual se puede generar con lo medido hasta ese momento
        per = np.array(periodos) if periodos else np.array([np.nan])
        resumen = {
            "inicio": inicio.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
            "fin": hora(inicio, ultimo_t),
            "duracion_s": float(ultimo_t),
            "terminada": bool(terminada),
            "fuente": args.fuente,
            "frames": frames,
            "frames_perdidos": perdidas,
            "frames_saturados": n_saturadas,
            "frames_ajustando_luz": n_inestables,
            "frames_camara_movida": n_movida,
            "fps_medio": float(1.0 / np.nanmean(per)) if periodos else None,
            "periodo_medio_ms": float(1000 * np.nanmean(per)) if periodos else None,
            "periodo_max_ms": float(1000 * np.nanmax(per)) if periodos else None,
            "mm_por_px_min": float(mmpf_cal.min()), "mm_por_px_max": float(mmpf_cal.max()),
            "error_cal_mm": float(np.max(np.abs(cal.error_puntos_mm()))),
            "mm_por_px_profundidad": cal.k_prof,
            "tolerancia_desvio_px": cfg["tolerancia_desvio_px"],
            "tolerancia_curvatura_px": cfg["tolerancia_curvatura_px"],
            "quiebre_px": cfg.get("quiebre_px"),
            "hueco_min_mm": cfg["hueco_min_mm"],
            "eventos_por_tipo": cuenta_tipo,
        }
        with open(os.path.join(sesion, "resumen.json"), "w", encoding="utf-8") as fo:
            json.dump(resumen, fo, indent=2, ensure_ascii=False)
        return resumen

    def escribir_evento(e):
        p = e["pico"] or {}
        rel = ""
        if e.get("img") is not None:
            rel = f"eventos/evento_{e['id']:04d}_{e['tipo']}_t{e['t_pico']:.3f}s.jpg"
            guardar_img(rel, componer_evento(e["img"], cal), 92)
            if e.get("crudo") is not None:
                guardar_img(rel.replace(".jpg", "_crudo.jpg"), e["crudo"], 95)
        fila = {
            "id": e["id"], "tipo": e["tipo"], "descripcion": NOMBRES_TIPO.get(e["tipo"], ""),
            "t_inicio_s": float(e["t_inicio"]), "t_fin_s": float(e["t_fin"]),
            "duracion_s": float(e["t_fin"] - e["t_inicio"] + (np.median(periodos) if periodos else 0.0)),
            "t_pico_s": float(e["t_pico"]),
            "hora_inicio": hora(inicio, e["t_inicio"]), "hora_pico": hora(inicio, e["t_pico"]),
            "altura_ini_mm": f(e["mm_ini"]), "altura_fin_mm": f(e["mm_fin"]),
            "altura_pico_mm": f(p.get("mm_pico")),
            "largo_mm": f(max(e["mm_fin"] - e["mm_ini"], p.get("largo_mm", 0))),
            "desvio_px": f(p.get("desvio_px")), "desvio_mm": f(p.get("desvio_mm")),
            "profundidad_mm": f(p.get("prof_mm")), "direccion": p.get("direccion", ""),
            "continuidad_min_pct": f(100 * e["continuidad_min"]), "frames": e["frames"],
            "posicion_cinta_mm": f(vel * e["t_inicio"]) if vel else None, "imagen": rel,
        }
        w_ev.fila(fila)
        w_ev.vaciar()
        eventos_escritos.append(fila)
        cuenta_tipo[e["tipo"]] = cuenta_tipo.get(e["tipo"], 0) + 1
        ultimos.append(f"{fila['t_inicio_s']:8.3f} s  {e['tipo']:<10s} {e['mm_ini']:.0f}-{e['mm_fin']:.0f} mm")
        del ultimos[:-12]
        dm = fila["desvio_mm"]
        print(f"[{fila['t_inicio_s']:9.3f} s] EVENTO {e['id']}: {e['tipo']} altura "
              f"{e['mm_ini']:.1f}-{e['mm_fin']:.1f} mm" + (f"  desvío {dm:+.2f} mm" if dm is not None else ""))

    def evento_pieza(tipo, t):
        fila = {"id": seguidor.siguiente_id, "tipo": tipo, "descripcion": NOMBRES_TIPO[tipo],
                "t_inicio_s": float(t), "t_fin_s": float(t), "duracion_s": 0.0, "t_pico_s": float(t),
                "hora_inicio": hora(inicio, t), "hora_pico": hora(inicio, t), "frames": 1,
                "posicion_cinta_mm": f(vel * t) if vel else None}
        seguidor.siguiente_id += 1
        w_ev.fila(fila)
        w_ev.vaciar()
        eventos_escritos.append(fila)
        print(f"[{t:9.3f} s] {NOMBRES_TIPO[tipo].upper()}")

    ventana = not args.sin_ventana
    ult_vista = -1.0
    try:
        while True:
            if es_archivo:
                ok = cap.grab()
                if not ok:
                    break
                ok, frame = cap.retrieve()
                if not ok:
                    break
                n_frame = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
                t = (n_frame - 1) / fps_fuente
            else:
                dato = lector.siguiente(n_visto)
                if dato is None:
                    print("Se perdió la cámara.")
                    break
                frame, t_perf, n = dato
                if n_visto and n > n_visto + 1:
                    perdidas += n - n_visto - 1
                n_visto = n
                t = t_perf - t0 - latencia
                if t < 0:
                    continue
            frames += 1
            if t_prev is not None:
                periodos.append(t - t_prev)
            t_prev = t
            ultimo_t = t

            revisa = t >= verificador.proxima
            if verificador.revisar(t, frame):
                analizador.camara_movida = verificador.movida
                if verificador.movida:
                    # lo visto antes del movimiento vale; lo que se midió desde que se
                    # movió (mientras se confirmaba) no: se vuelve a la última revisión buena
                    if foto_ok is not None:
                        seguidor.volver_a(foto_ok)
                    t_mov = verificador.t_cambio if verificador.t_cambio is not None else t
                    for e in seguidor.cerrar_hasta(t_mov):
                        escribir_evento(e)
                    dx, dy, resp = verificador.ultimo
                    print(f"[{t:9.3f} s] LA CÁMARA SE MOVIÓ (desplazamiento {dx:+.0f}, {dy:+.0f} px). "
                          "No se mide hasta que vuelva a su lugar. Termina con Q y ejecuta RECALIBRAR.bat.")
                else:
                    print(f"[{t:9.3f} s] La cámara volvió a su posición: se sigue midiendo.")
            if revisa and verificador.cal.escena is not None:
                foto_ok = seguidor.foto() if (not verificador.movida and verificador.seguidas == 0) else foto_ok
            res = analizador.analizar(frame)
            if res.get("camara_movida"):
                n_movida += 1
            elif res.get("saturada"):
                n_saturadas += 1
            elif res.get("inestable"):
                n_inestables += 1

            # entrada / salida de pieza (5 imágenes seguidas para confirmar); una
            # imagen que no sirve (saturada) no cambia el estado
            if res["pieza"] is None:
                pass
            elif res["pieza"] != estado_pieza:
                if cand_pieza != res["pieza"] or cand_n == 0:
                    cand_pieza, cand_n, cand_t = res["pieza"], 0, t
                cand_n += 1
                if cand_n >= 5:
                    estado_pieza = cand_pieza
                    evento_pieza("ENTRA_PIEZA" if estado_pieza else "SALE_PIEZA", cand_t)
                    cand_n = 0
            else:
                cand_n = 0

            toca_img = t >= prox_img
            # la ventana se refresca a ~25 por segundo para no frenar el análisis a 60 fps
            mostrar = ventana and (t - ult_vista >= 0.04 or t < ult_vista)
            anot = None
            if res["anomalias"] or toca_img or mostrar:
                curso = [f"{e['t_inicio']:8.3f} s  {e['tipos'].most_common(1)[0][0]:<10s} "
                         f"{e['mm_ini']:.0f}-{e['mm_fin']:.0f} mm  (en curso)" for e in seguidor.en_curso()]
                anot = dibujar(frame, res, cal, t, eventos=ultimos + curso,
                               total_eventos=sum(cuenta_tipo.values()) + len(curso))

            for e in seguidor.actualizar(t, res, anot if res["anomalias"] else None,
                                         frame if res["anomalias"] else None):
                escribir_evento(e)

            tipos = ",".join(sorted({a["tipo"] for a in res["anomalias"]}))
            fila_s = {
                "frame": frames, "t_s": float(t), "pieza": res["pieza"],
                "altura_pieza_mm": f(res["altura_pieza_mm"]),
                "continuidad_pct": f(100 * res["continuidad"]) if res["pieza"] else None,
                "max_desvio_px": f(res["max_dev_px"]), "max_desvio_mm": f(res["max_dev_mm"]),
                "altura_max_desvio_mm": f(res["mm_max_dev"]), "curvatura_px": f(res["curvatura_px"]),
                "desplazamiento_px": f(res["desplazamiento_px"]), "desp_base_px": f(res["desp_base_px"]),
                "n_anomalias": len(res["anomalias"]), "tipos": tipos,
                "estado_imagen": ("camara_movida" if res.get("camara_movida") else "saturada" if res.get("saturada")
                                  else "ajustando_luz" if res.get("inestable") else "ok"),
            }
            w_se.fila(fila_s)

            if toca_img:
                nombre = f"imagenes/t_{t:010.3f}s.jpg"
                guardar_img(nombre, anot, 88)
                if cfg["guardar_crudo"] or frames == 1:
                    guardar_img(nombre.replace(".jpg", "_crudo.jpg"), frame, 95)
                fila_m = dict(fila_s)
                fila_m.update({"hora": hora(inicio, t), "imagen": nombre})
                w_me.fila(fila_m)
                w_me.vaciar()
                w_se.vaciar()
                escribir_resumen(False)
                if w_pe is not None and res["pieza"]:
                    aj = res["ajuste"]
                    mmpf = cal.mapa.mm_por_fila(res["filas"])
                    for i in range(len(res["filas"])):
                        dv = res["dev"][i]
                        w_pe.fila({
                            "t_s": float(t), "altura_mm": float(res["mm"][i]), "fila_px": float(res["filas"][i]),
                            "x_px": f(res["x"][i]), "ajuste_px": f(aj[i]) if aj is not None else None,
                            "desvio_px": f(dv), "desvio_mm": f(dv * mmpf[i]), "valida": bool(res["valida"][i]),
                        })
                    w_pe.vaciar()
                prox_img = (math.floor(t / intervalo + 1e-9) + 1) * intervalo

            if mostrar:
                ult_vista = t
                vis = anot
                if vis.shape[1] > 1280:
                    s = 1280 / vis.shape[1]
                    vis = cv2.resize(vis, None, fx=s, fy=s)
                cv2.imshow(NOMBRE_VENTANA, vis)
                k = cv2.waitKey(1) & 0xFF
                if k in (ord("q"), ord("Q"), 27):
                    break
                try:  # cerrar la ventana con la X también termina
                    if cv2.getWindowProperty(NOMBRE_VENTANA, cv2.WND_PROP_VISIBLE) < 1:
                        break
                except cv2.error:
                    break
                if k == 32:
                    nombre = f"imagenes/manual_t_{t:010.3f}s.jpg"
                    guardar_img(nombre, anot, 92)
                    print(f"[{t:9.3f} s] foto manual: {nombre}")
            if args.duracion and t >= args.duracion:
                break
    except KeyboardInterrupt:
        print("Interrumpido por el usuario.")
    except Exception:
        import traceback
        err = traceback.format_exc()
        print("ERROR durante la medición (se genera el informe con lo medido hasta ahora):\n" + err)
        with open(os.path.join(sesion, "error.log"), "w", encoding="utf-8") as fo:
            fo.write(err)
    finally:
        for e in seguidor.cerrar_todo():
            escribir_evento(e)
        if lector is not None:
            lector.activo = False
            lector.join(timeout=3)  # esperar que suelte la cámara antes de cerrarla
        cap.release()
        if ventana:
            cv2.destroyAllWindows()
        escritor.shutdown(wait=True)
        for w in (w_ev, w_se, w_me, w_pe):
            if w is not None:
                w.cerrar()

    resumen = escribir_resumen(True)
    print(f"\nImágenes analizadas: {frames}  (perdidas: {perdidas})  fps medio: {resumen['fps_medio'] or 0:.1f}")
    print(f"Eventos: {cuenta_tipo}")
    if not args.sin_pdf:
        import informe
        ruta = informe.generar_pdf(sesion)
        print(f"Informe PDF: {ruta}")
        if args.abrir_pdf and hasattr(os, "startfile"):
            try:
                os.startfile(ruta)
            except OSError:
                pass
    print(f"CSV: {os.path.join(sesion, 'eventos.csv')}")
    return sesion


if __name__ == "__main__":
    main()
