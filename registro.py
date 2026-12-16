"""
Escritura de CSV (compatibles con Excel en español: separador ';' y coma decimal)
y lectura de vuelta para regenerar el informe.
"""
import csv
import math
import os

COLUMNAS_EVENTOS = [
    "id", "tipo", "descripcion", "t_inicio_s", "t_fin_s", "duracion_s", "t_pico_s",
    "hora_inicio", "hora_pico", "altura_ini_mm", "altura_fin_mm", "altura_pico_mm",
    "largo_mm", "desvio_px", "desvio_mm", "profundidad_mm", "direccion",
    "continuidad_min_pct", "frames", "posicion_cinta_mm", "imagen",
]

COLUMNAS_SERIE = [
    "frame", "t_s", "pieza", "altura_pieza_mm", "continuidad_pct", "max_desvio_px",
    "max_desvio_mm", "altura_max_desvio_mm", "curvatura_px", "desplazamiento_px",
    "desp_base_px", "n_anomalias", "tipos", "estado_imagen",
]

COLUMNAS_MEDICIONES = ["t_s", "hora"] + COLUMNAS_SERIE[2:] + ["imagen"]

COLUMNAS_PERFIL = ["t_s", "altura_mm", "fila_px", "x_px", "ajuste_px", "desvio_px", "desvio_mm", "valida"]


class EscritorCSV:
    def __init__(self, ruta, columnas, excel_es=True):
        self.excel_es = excel_es
        self.columnas = columnas
        nuevo = not os.path.exists(ruta)
        self.f = open(ruta, "a", newline="", encoding="utf-8-sig")
        self.w = csv.writer(self.f, delimiter=";" if excel_es else ",")
        if nuevo:
            self.w.writerow(columnas)

    def _fmt(self, v):
        if v is None:
            return ""
        if isinstance(v, bool):
            return "1" if v else "0"
        if isinstance(v, float):
            if not math.isfinite(v):
                return ""
            s = f"{v:.3f}"
            return s.replace(".", ",") if self.excel_es else s
        return str(v)

    def fila(self, d):
        self.w.writerow([self._fmt(d.get(c)) for c in self.columnas])

    def filas(self, lista):
        for d in lista:
            self.fila(d)

    def vaciar(self):
        self.f.flush()

    def cerrar(self):
        self.f.close()


def leer_csv(ruta):
    """Lee un CSV escrito por EscritorCSV y convierte números."""
    if not os.path.exists(ruta):
        return []
    with open(ruta, "r", encoding="utf-8-sig", newline="") as f:
        muestra = f.readline()
        f.seek(0)
        delim = ";" if muestra.count(";") >= muestra.count(",") else ","
        out = []
        for d in csv.DictReader(f, delimiter=delim):
            fila = {}
            for k, v in d.items():
                if v is None or v == "":
                    fila[k] = None
                    continue
                vv = v.replace(",", ".") if delim == ";" else v
                try:
                    fila[k] = int(vv) if vv.lstrip("-").isdigit() else float(vv)
                except ValueError:
                    fila[k] = v
            out.append(fila)
        return out
