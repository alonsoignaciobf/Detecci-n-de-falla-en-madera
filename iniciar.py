"""
Programa principal: un solo paso para medir.

    python iniciar.py                 # o doble clic en INICIAR.bat
    python iniciar.py --recalibrar    # repetir la calibración
    python iniciar.py --reajustar     # volver a buscar y ajustar la cámara

1. Instala lo que falte (opencv, numpy, reportlab).
2. La primera vez busca la cámara 1080p y la ajusta sola para la línea láser.
3. Si no hay calibración, abre la calibración guiada (instrucciones en pantalla).
4. Mide. Al presionar Q genera el informe PDF + CSV y abre el PDF.
Si algo falla, el detalle queda en errores.log.
"""
import argparse
import datetime
import os
import subprocess
import sys
import traceback

AQUI = os.path.dirname(os.path.abspath(__file__))
os.chdir(AQUI)
sys.path.insert(0, AQUI)
LOG = os.path.join(AQUI, "errores.log")


def asegurar_dependencias():
    faltan = []
    for mod, pkg in (("cv2", "opencv-python"), ("numpy", "numpy"), ("reportlab", "reportlab")):
        try:
            __import__(mod)
        except ImportError:
            faltan.append(pkg)
    if faltan:
        print("Instalando:", ", ".join(faltan), "(solo la primera vez)...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", *faltan])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--recalibrar", action="store_true")
    ap.add_argument("--reajustar", action="store_true")
    args = ap.parse_args()

    asegurar_dependencias()
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
    import camara
    import asistente
    import monitor

    print("=" * 60)
    print(" Detección de fallas en madera con láser")
    print("=" * 60)
    # informes que quedaron pendientes (programa cerrado sin presionar Q)
    try:
        import informe
        for c in informe.sesiones_sin_informe(os.path.join(AQUI, "sesiones")):
            print("Generando el informe pendiente de", os.path.basename(c), "...")
            informe.generar_pdf(c)
    except Exception:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"\n===== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} (informe pendiente) =====\n"
                    + traceback.format_exc())

    cfg = camara.preparar(forzar=args.reajustar)
    fuente = str(cfg.get("fuente", 0))
    ruta_cal = os.path.join(AQUI, "calibracion.json")

    necesita_cal = args.recalibrar or not os.path.isfile(ruta_cal)
    if not necesita_cal:
        import json
        from laser_core import abrir_fuente, info_camara
        with open(ruta_cal, "r", encoding="utf-8") as f:
            res = json.load(f).get("resolucion")
        cap, _ = abrir_fuente(fuente, cfg["camara"])
        fr = None
        for _ in range(15):  # unas imágenes para que la cámara ajuste la luz
            ok, f = cap.read()
            if ok:
                fr = f
        actual = (fr.shape[1], fr.shape[0]) if fr is not None else info_camara(cap)[:2]
        cap.release()
        from laser_core import Calibracion, camara_movida, comparar_escena
        cal = Calibracion.cargar(ruta_cal)
        if res and tuple(res) != tuple(actual):
            print(f"La calibración es de {res[0]}x{res[1]} y la cámara entrega {actual[0]}x{actual[1]}: "
                  "hay que calibrar de nuevo.")
            necesita_cal = True
        elif cal.escena is None:
            print("La calibración es de una versión anterior y no permite saber si la cámara se movió: "
                  "hay que calibrar de nuevo (solo esta vez).")
            necesita_cal = True
        elif fr is not None and camara_movida(cfg, comparar_escena(cal, fr)):
            dx, dy, resp = comparar_escena(cal, fr)
            print("La cámara (o lo que se ve detrás) cambió de posición desde la última calibración "
                  f"(desplazamiento {dx:+.0f}, {dy:+.0f} px; parecido {resp:.2f}): hay que calibrar de nuevo.")
            necesita_cal = True
        else:
            err = float(max(abs(cal.error_puntos_mm())))
            if err > 4.0:
                print(f"La calibración anterior tiene marcas que no calzan entre sí (error {err:.1f} mm): "
                      "hay que calibrar de nuevo.")
                necesita_cal = True
    if necesita_cal:
        print("\nCalibración guiada: sigue las instrucciones en la ventana del video.")
        if not asistente.ejecutar(cfg, fuente, ruta_cal):
            print("Calibración cancelada. Vuelve a ejecutar INICIAR.bat cuando quieras.")
            return

    print("\nMidiendo. En la ventana del video: Q = terminar y crear el informe.")
    sesion = monitor.main(["--fuente", fuente, "--abrir-pdf"])
    if sesion:
        print("\nResultados en:", sesion)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException:
        err = traceback.format_exc()
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"\n===== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} =====\n{err}")
        print("\n*** Ocurrió un error. El detalle quedó en errores.log ***\n")
        print(err)
