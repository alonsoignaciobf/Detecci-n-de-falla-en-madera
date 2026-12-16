"""
Núcleo de medición por triangulación láser.

- Extrae la línea láser (verde o roja) fila por fila con precisión sub-píxel.
- Convierte filas de la imagen a altura en mm sobre la base (línea horizontal = 0 mm).
- Detecta en cada imagen: CORTE (línea interrumpida), SOBRESALE / HUNDIMIENTO
  (la línea se desplaza), ESCALON (desplazamiento largo), CURVATURA (la línea se
  curva) y MANCHA (la línea pierde brillo: nudo oscuro, corteza, etc.).
- Agrupa las detecciones de imágenes seguidas en EVENTOS con tiempo de inicio,
  fin y pico.

Todas las coordenadas de fila/columna que se guardan son de la imagen completa.
"""
import json
import os
import warnings
from collections import Counter, deque

import cv2
import numpy as np

# --------------------------------------------------------------------------
# Configuración
# --------------------------------------------------------------------------

CONFIG_POR_DEFECTO = {
    "fuente": 1,
    "color_laser": "verde",
    "umbral_contraste": 20,
    "saturacion_min": 40,
    "ancho_max_linea_px": 51,
    "ventana_centroide_px": 10,
    "suavizado_filas": 5,
    "altura_min_mm": 3.0,
    "fraccion_fila_horizontal": 0.35,
    "altura_max_mm": 200.0,
    "altura_pieza_mm": None,
    "hueco_max_tope_mm": 20.0,
    "salto_tope_px": 12,
    "altura_min_pieza_mm": 10.0,
    "grado_ajuste": 2,
    "tolerancia_desvio_px": 3.0,
    "tolerancia_desvio_mm": None,
    "filas_min_desvio": 4,
    "escalon_min_mm": 25.0,
    "hueco_min_mm": 1.5,
    "caida_intensidad": 0.55,
    "filas_min_intensidad": 6,
    "tolerancia_curvatura_px": 4.0,
    "tolerancia_curvatura_mm": None,
    "signo_sobresale": 1,
    "auto_anclar_base": True,
    "frames_cierre_evento": 3,
    "frames_min_evento": 2,
    "margen_union_mm": 5.0,
    "intervalo_imagen_s": 1.0,
    "guardar_perfil": True,
    "guardar_crudo": False,
    "velocidad_cinta_mm_s": 0,
    "latencia_camara_ms": 0,
    "csv_excel_es": True,
    "camara": {
        "ancho": 1920,
        "alto": 1080,
        "fps": 30,
        "mjpg": True,
        "buffer": 1,
        "backend": "dshow",
        "exposicion": None,
        "metodo_exposicion": None,
        "ganancia": None,
        "brillo": None,
        "autofoco": False,
        "enfoque": None,
    },
    "camara_ajustada": False,
}

NOMBRES_TIPO = {
    "CORTE": "Corte / interrupción de la línea",
    "SOBRESALE": "Sobresale (protuberancia, nudo)",
    "HUNDIMIENTO": "Hundimiento (hendidura, quiebre)",
    "ESCALON": "Escalón / desnivel",
    "CURVATURA": "Curvatura de la línea",
    "MANCHA": "Baja reflexión (nudo oscuro, mancha)",
    "ENTRA_PIEZA": "Entra pieza",
    "SALE_PIEZA": "Sale pieza",
}

COLORES_TIPO = {  # BGR para dibujar
    "CORTE": (0, 0, 255),
    "SOBRESALE": (0, 140, 255),
    "HUNDIMIENTO": (255, 0, 255),
    "ESCALON": (0, 255, 255),
    "CURVATURA": (255, 200, 0),
    "MANCHA": (200, 200, 200),
}


def _mezclar(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        if k.startswith("_"):
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _mezclar(out[k], v)
        else:
            out[k] = v
    return out


def cargar_config(ruta=None):
    cfg = dict(CONFIG_POR_DEFECTO)
    if ruta and os.path.isfile(ruta):
        with open(ruta, "r", encoding="utf-8") as f:
            cfg = _mezclar(cfg, json.load(f))
    return cfg


# --------------------------------------------------------------------------
# Calibración de altura: fila de imagen -> mm sobre la base
# --------------------------------------------------------------------------

class MapaAltura:
    """mm = (a*fila + b) / (c*fila + 1)  (proyectiva 1D; con 2 puntos c = 0)."""

    def __init__(self, a, b, c=0.0):
        self.a, self.b, self.c = float(a), float(b), float(c)

    @staticmethod
    def ajustar(puntos):
        p = np.asarray(puntos, dtype=np.float64)
        if len(p) < 2:
            raise ValueError("Se necesitan al menos 2 puntos (fila, mm)")
        r, m = p[:, 0], p[:, 1]
        if len(p) == 2:
            a = (m[1] - m[0]) / (r[1] - r[0])
            return MapaAltura(a, m[0] - a * r[0], 0.0)
        A = np.column_stack([r, np.ones_like(r), -r * m])
        sol, *_ = np.linalg.lstsq(A, m, rcond=None)
        return MapaAltura(*sol)

    def mm(self, fila):
        fila = np.asarray(fila, dtype=np.float64)
        return (self.a * fila + self.b) / (self.c * fila + 1.0)

    def fila(self, mm):
        mm = np.asarray(mm, dtype=np.float64)
        return (self.b - mm) / (mm * self.c - self.a)

    def mm_por_fila(self, fila):
        fila = np.asarray(fila, dtype=np.float64)
        return np.abs((self.a - self.c * self.b) / (self.c * fila + 1.0) ** 2)

    def a_lista(self):
        return [self.a, self.b, self.c]


class Calibracion:
    def __init__(self, d):
        self.d = d
        self.roi = [int(v) for v in d["roi"]]  # x, y, w, h
        self.fila_base = float(d["fila_base"])
        self.puntos = d["puntos_altura"]
        self.mapa = MapaAltura.ajustar(self.puntos)
        ref = d.get("linea_referencia")
        if ref and ref.get("filas"):
            self.ref_filas = np.asarray(ref["filas"], dtype=np.float64)
            self.ref_x = np.asarray(ref["x"], dtype=np.float64)
        else:
            self.ref_filas = self.ref_x = None
        self.k_prof = d.get("mm_por_px_profundidad")
        self.signo = d.get("signo_sobresale")

    @staticmethod
    def cargar(ruta):
        with open(ruta, "r", encoding="utf-8") as f:
            return Calibracion(json.load(f))

    def x_referencia(self, filas):
        if self.ref_filas is None:
            return None
        return np.interp(filas, self.ref_filas, self.ref_x, left=np.nan, right=np.nan)

    def error_puntos_mm(self):
        p = np.asarray(self.puntos, dtype=np.float64)
        return self.mapa.mm(p[:, 0]) - p[:, 1]


# --------------------------------------------------------------------------
# Extracción de la línea láser
# --------------------------------------------------------------------------

def mapa_laser(bgr, cfg):
    """Intensidad del láser como CONTRASTE LOCAL (canal del láser menos el fondo de
    la misma fila), solo en píxeles del color del láser o en su núcleo saturado.
    Así funciona aunque la imagen esté clara y la línea se vea blanca al centro.
    Devuelve (contraste, máscara, canal sin filtrar)."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    smin = int(cfg["saturacion_min"])
    if cfg["color_laser"] == "rojo":
        m = cv2.inRange(hsv, (0, smin, 40), (12, 255, 255)) | cv2.inRange(hsv, (165, smin, 40), (180, 255, 255))
        canal = bgr[:, :, 2]
    else:
        m = cv2.inRange(hsv, (30, smin, 40), (95, 255, 255))
        canal = bgr[:, :, 1]
    C = canal.astype(np.float32)
    ancho = int(cfg.get("ancho_max_linea_px", 51)) | 1
    fondo = cv2.morphologyEx(C, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (ancho, 1)))
    T = C - fondo
    # núcleo saturado (casi blanco): con la imagen sobreexpuesta el láser se ve blanco
    # y casi sin color; se acepta si destaca claramente sobre el fondo de su fila
    brillante = ((hsv[:, :, 2] >= 235) & (T > 15)).astype(np.uint8) * 255
    m = m | brillante
    T[m == 0] = 0.0
    return T, m, C


def extraer_linea(I, cfg, C=None):
    """Centro sub-píxel de la línea en cada fila (centroide sobre media altura).
    Devuelve x, contraste del láser sobre el fondo, ancho y validez."""
    H, W = I.shape
    w = int(cfg["ventana_centroide_px"])
    filas = np.arange(H)
    idx = I.argmax(axis=1)
    maxv = I[filas, idx]
    offs = np.arange(-w, w + 1)
    c = idx[:, None] + offs[None, :]
    dentro = (c >= 0) & (c < W)
    c = np.clip(c, 0, W - 1)
    v = I[filas[:, None], c] - 0.5 * maxv[:, None]
    v = np.clip(v, 0, None) * dentro
    s = v.sum(axis=1)
    x = (v * c).sum(axis=1) / np.maximum(s, 1e-6)
    ancho = (v > 0).sum(axis=1)
    valida = (maxv >= float(cfg.get("umbral_contraste", 20))) & (s > 0)
    x = x.astype(np.float64)
    x[~valida] = np.nan
    return x, maxv.astype(np.float64), ancho, valida


def mediana_movil(x, k):
    if k <= 1:
        return x.copy()
    pad = k // 2
    xp = np.pad(x, pad, constant_values=np.nan)
    win = np.lib.stride_tricks.sliding_window_view(xp, 2 * pad + 1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        m = np.nanmedian(win, axis=1)
    m[~np.isfinite(x)] = np.nan
    return m


def ajuste_ransac(r, x, grado, umbral, rng, iters=80):
    """Ajuste polinómico robusto x(r) (RANSAC vectorizado). Devuelve función o None."""
    ok = np.isfinite(x)
    rr, xx = r[ok], x[ok]
    n = len(rr)
    if n < grado + 5:
        return None
    rm, rs = rr.mean(), max(rr.std(), 1.0)
    u = (rr - rm) / rs
    k = grado + 1
    # muestras de k puntos distintos (iters x k)
    sel = np.argsort(rng.random((iters, n)), axis=1)[:, :k] if n <= 2000 else rng.integers(0, n, (iters, k))
    V = u[sel][:, :, None] ** np.arange(grado, -1, -1)[None, None, :]  # iters x k x k (Vandermonde)
    b = xx[sel]
    det = np.linalg.det(V)
    bueno = np.abs(det) > 1e-9
    if not bueno.any():
        return None
    coef = np.zeros((iters, k))
    coef[bueno] = np.linalg.solve(V[bueno], b[bueno][:, :, None])[:, :, 0]
    U = u[None, :] ** np.arange(grado, -1, -1)[:, None]  # k x n
    pred = coef @ U  # iters x n
    cnt = (np.abs(pred - xx[None, :]) < umbral).sum(axis=1)
    cnt[~bueno] = -1
    mejor = np.abs(pred[int(cnt.argmax())] - xx) < umbral
    if mejor.sum() < grado + 3:
        return None
    p = np.polyfit(u[mejor], xx[mejor], grado)
    inl = np.abs(np.polyval(p, u) - xx) < umbral * 1.5
    if inl.sum() >= grado + 3:
        p = np.polyfit(u[inl], xx[inl], grado)
    return lambda filas: np.polyval(p, (np.asarray(filas, dtype=np.float64) - rm) / rs)


def segmentos(m):
    m = np.asarray(m, dtype=bool)
    if not m.any():
        return []
    d = np.diff(np.concatenate([[0], m.astype(np.int8), [0]]))
    ini = np.where(d == 1)[0]
    fin = np.where(d == -1)[0] - 1
    return list(zip(ini.tolist(), fin.tolist()))


def unir_segmentos(segs, hueco):
    if not segs:
        return []
    out = [list(segs[0])]
    for a, b in segs[1:]:
        if a - out[-1][1] - 1 <= hueco:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [tuple(s) for s in out]


def detectar_fila_base(C, x_linea_local, fila_aprox_local, banda, excluir=12):
    """Fila (sub-píxel, local al ROI) de la línea láser horizontal, o None.
    Usa el canal del láser sin filtrar, promediado a lo ancho del ROI."""
    H, W = C.shape
    r0 = max(0, int(fila_aprox_local - banda))
    r1 = min(H, int(fila_aprox_local + banda + 1))
    if r1 - r0 < 5:
        return None
    zona = C[r0:r1]
    cols = np.ones(W, bool)
    if x_linea_local is not None and np.isfinite(x_linea_local):
        cols[max(0, int(x_linea_local - excluir)):min(W, int(x_linea_local + excluir + 1))] = False
    if cols.sum() < 10:
        return None
    perfil = zona[:, cols].mean(axis=1).astype(np.float64)
    fondo = np.percentile(perfil, 20)
    perfil = perfil - fondo
    if perfil.max() < 25:
        return None
    k = int(perfil.argmax())
    p = perfil - 0.5 * perfil[k]
    a = k
    while a > 0 and p[a - 1] > 0:
        a -= 1
    b = k
    while b < len(p) - 1 and p[b + 1] > 0:
        b += 1
    if b - a > 25:
        return None
    pp = np.clip(p[a:b + 1], 0, None)
    rr = np.arange(a, b + 1)
    return r0 + float((pp * rr).sum() / pp.sum())


# --------------------------------------------------------------------------
# Análisis de una imagen
# --------------------------------------------------------------------------

class Analizador:
    def __init__(self, cal, cfg):
        self.cal = cal
        self.cfg = cfg
        self.rng = np.random.default_rng(12345)
        self.tope_hist = deque(maxlen=15)
        sig = cal.signo if cal.signo in (1, -1) else cfg.get("signo_sobresale", 1)
        self.signo = 1 if sig >= 0 else -1
        self.ultimo_desplazamiento_base = 0.0

    def _tope(self, V, X, M):
        """Índice de la última fila de la pieza, subiendo desde la base. La pieza
        termina donde la línea se corta mucho (hueco grande) o salta de lado
        (la línea pasa a la pared o a otro objeto detrás)."""
        cfg = self.cfg
        iv = np.where(V)[0]
        salto = float(cfg.get("salto_tope_px", 12))
        dx = np.abs(np.diff(X[iv]))
        dm = np.diff(M[iv])
        cortes = np.where((dm > cfg["hueco_max_tope_mm"]) | (dx > salto))[0]
        for j in cortes:
            if dm[j] > cfg["hueco_max_tope_mm"]:
                return iv[j]
            # salto lateral: confirmar que se mantiene (no es un punto suelto)
            antes = X[iv[max(0, j - 4):j + 1]]
            despues = X[iv[j + 1:j + 6]]
            if len(despues) >= 3 and abs(np.median(despues) - np.median(antes)) > salto:
                return iv[j]
        return iv[-1]

    def analizar(self, frame):
        cfg, cal = self.cfg, self.cal
        x0, y0, w, h = cal.roi
        roi = frame[y0:y0 + h, x0:x0 + w]
        I, mask, C = mapa_laser(roi, cfg)
        x_loc, inten, ancho, valida = extraer_linea(I, cfg, C)
        # filas cruzadas por la línea láser HORIZONTAL (u otro reflejo ancho): no se miden
        # ni cuentan como corte
        ancha = (mask > 0).mean(axis=1) > float(cfg.get("fraccion_fila_horizontal", 0.35))
        if ancha.any():
            ancha = np.convolve(ancha.astype(np.float32), np.ones(7, np.float32), "same") > 0
            x_loc = x_loc.copy()
            x_loc[ancha] = np.nan
            valida = valida & ~ancha
        filas = np.arange(h, dtype=np.float64) + y0
        x = x_loc + x0

        # --- anclaje a la línea base (compensa vibración de cámara) ---
        desp_base = 0.0
        fila_base_actual = cal.fila_base
        if cfg.get("auto_anclar_base", True):
            xl = np.nanmedian(x_loc) if np.isfinite(x_loc).any() else None
            fb = detectar_fila_base(C, xl, cal.fila_base - y0, banda=25)
            if fb is not None:
                fila_base_actual = fb + y0
                desp_base = fila_base_actual - cal.fila_base
                self.ultimo_desplazamiento_base = desp_base
        mm = cal.mapa.mm(filas - desp_base)

        # --- rango de análisis: de altura_min a altura_max, ordenado de abajo hacia arriba ---
        sel = (mm >= cfg["altura_min_mm"]) & (mm <= cfg["altura_max_mm"])
        orden = np.argsort(mm[sel])
        idxs = np.where(sel)[0][orden]
        F = filas[idxs]
        M = mm[idxs]
        X = mediana_movil(x[idxs], int(cfg["suavizado_filas"]))
        V = np.isfinite(X)
        IN = inten[idxs]
        IG = ancha[idxs]
        mmpf = cal.mapa.mm_por_fila(F)

        res = {
            "pieza": False, "filas": F, "mm": M, "x": X, "valida": V, "ajuste": None,
            "dev": np.full_like(X, np.nan), "altura_pieza_mm": np.nan, "continuidad": 0.0,
            "curvatura_px": np.nan, "desplazamiento_px": np.nan, "anomalias": [],
            "fila_base": fila_base_actual, "desp_base_px": desp_base,
            "max_dev_px": np.nan, "max_dev_mm": np.nan, "mm_max_dev": np.nan,
            "rango": None,
        }
        if len(F) < 10 or not V.any():
            return res

        # --- tope de la pieza ---
        if cfg.get("altura_pieza_mm"):
            tope_mm = float(cfg["altura_pieza_mm"])
        else:
            tope_mm = M[self._tope(V, X, M)]
        largo_valido_mm = float(np.sum(V & (M <= tope_mm)) * np.median(mmpf))
        if largo_valido_mm < cfg["altura_min_pieza_mm"]:
            return res
        res["pieza"] = True
        res["altura_pieza_mm"] = float(tope_mm)
        if not cfg.get("altura_pieza_mm"):
            self.tope_hist.append(tope_mm)
            tope_mm = max(tope_mm, float(np.median(self.tope_hist)))
        # deja 1 mm de margen bajo el borde superior
        en_rango = M <= tope_mm - 1.0
        n = int(en_rango.sum())
        if n < 10:
            return res
        F, M, X, V, IN, mmpf, IG = F[:n], M[:n], X[:n], V[:n], IN[:n], mmpf[:n], IG[:n]
        res.update(filas=F, mm=M, x=X, valida=V)
        res["rango"] = (float(M[0]), float(M[-1]))
        res["continuidad"] = float(V.sum() / max(1, (~IG).sum()))

        # --- línea "sana" y desviaciones ---
        # La forma de la línea sobre una pieza recta (linea_referencia de la
        # calibración) absorbe la distorsión del lente. Sobre eso se ajusta una
        # recta robusta (posición e inclinación de la pieza). Si una parábola
        # explica la línea mucho mejor que la recta, la pieza está CURVADA y los
        # defectos locales se miden respecto a esa parábola.
        esc = float(np.median(mmpf))
        tol = float(cfg["tolerancia_desvio_px"])
        if cfg.get("tolerancia_desvio_mm"):
            tol = float(cfg["tolerancia_desvio_mm"]) / esc
        umbral = max(1.0, 0.5 * tol)
        xr = cal.x_referencia(F)
        usa_ref = xr is not None and np.isfinite(xr).sum() > 0.5 * len(F)
        forma = np.nan_to_num(xr - np.nanmedian(xr)) if usa_ref else np.zeros_like(X)
        Rr = X - forma
        lin = ajuste_ransac(F, Rr, 1, umbral, self.rng)
        cua = ajuste_ransac(F, Rr, 2, umbral, self.rng) if int(cfg["grado_ajuste"]) >= 2 else None
        ajuste = None
        curv = np.nan
        es_curva = False
        if lin is not None:
            ok = np.isfinite(Rr)
            n_ok = max(1, int(ok.sum()))
            lin_v = lin(F)
            in_lin = int((np.abs(Rr[ok] - lin_v[ok]) < umbral).sum())
            base_sel = lin_v
            if cua is not None:
                cua_v = cua(F)
                in_cua = int((np.abs(Rr[ok] - cua_v[ok]) < umbral).sum())
                # flecha de la parábola respecto a su cuerda
                fi, ff = F[0], F[-1]
                cuerda = cua_v[0] + (cua_v[-1] - cua_v[0]) * (F - fi) / (ff - fi)
                flecha = cua_v - cuerda
                ipc = int(np.argmax(np.abs(flecha)))
                curv = float(flecha[ipc])
                if in_cua >= 0.85 * n_ok and in_cua - in_lin >= 0.10 * n_ok:
                    es_curva = True
                    base_sel = cua_v
            ajuste = base_sel + forma
            res["dev"] = X - ajuste
            if usa_ref:
                res["desplazamiento_px"] = float(np.nanmedian(lin_v - (xr - forma)))
        res["ajuste"] = ajuste
        res["curvatura_px"] = curv
        dev = res["dev"]

        anom = []

        def nueva(tipo, i0, i1, ipico, valor_px=np.nan, sev=1.0, extra=None):
            a = {
                "tipo": tipo,
                "mm_ini": float(M[i0]), "mm_fin": float(M[i1]), "mm_pico": float(M[ipico]),
                "fila_ini": float(F[i0]), "fila_fin": float(F[i1]),
                "x_pico": float(ajuste[ipico]) if ajuste is not None else float(np.nanmedian(X)),
                "fila_pico": float(F[ipico]),
                "largo_mm": float(abs(M[i1] - M[i0]) + mmpf[ipico]),
                "desvio_px": float(valor_px),
                "desvio_mm": float(valor_px * mmpf[ipico]) if np.isfinite(valor_px) else np.nan,
                "prof_mm": float(abs(valor_px) * cal.k_prof) if (cal.k_prof and np.isfinite(valor_px)) else np.nan,
                "severidad": float(sev),
            }
            if extra:
                a.update(extra)
            anom.append(a)

        # CORTE: la línea desaparece
        min_hueco_filas = max(1, int(round(cfg["hueco_min_mm"] / np.median(mmpf))))
        for a, b in segmentos(~V & ~IG):
            if b - a + 1 >= min_hueco_filas:
                largo = (b - a + 1) * float(np.median(mmpf))
                nueva("CORTE", a, b, (a + b) // 2, np.nan, 1.0 + largo / cfg["hueco_min_mm"])

        # SOBRESALE / HUNDIMIENTO / ESCALON: la línea se desplaza
        if ajuste is not None:
            fuera = V & (np.abs(np.nan_to_num(dev)) > tol)
            segs = unir_segmentos(segmentos(fuera), 2)
            for a, b in segs:
                if b - a + 1 < int(cfg["filas_min_desvio"]):
                    continue
                d = dev[a:b + 1]
                ip = a + int(np.nanargmax(np.abs(d)))
                val = float(dev[ip])
                largo = abs(M[b] - M[a])
                toca = (a == 0) or (b == n - 1)
                if largo >= cfg["escalon_min_mm"] or (toca and largo >= 0.5 * cfg["escalon_min_mm"]):
                    tipo = "ESCALON"
                else:
                    tipo = "SOBRESALE" if val * self.signo > 0 else "HUNDIMIENTO"
                nueva(tipo, a, b, ip, val, abs(val) / tol,
                      {"direccion": "sobresale" if val * self.signo > 0 else "hundido"})

        # MANCHA: baja reflexión
        med_int = float(np.median(IN[V])) if V.any() else 0.0
        if med_int > 0:
            baja = V & (IN < cfg["caida_intensidad"] * med_int)
            for a, b in unir_segmentos(segmentos(baja), 2):
                if b - a + 1 >= int(cfg["filas_min_intensidad"]):
                    ip = a + int(np.argmin(IN[a:b + 1]))
                    ratio = IN[ip] / med_int
                    nueva("MANCHA", a, b, ip, np.nan,
                          (1 - ratio) / max(1e-3, 1 - cfg["caida_intensidad"]),
                          {"brillo_relativo": float(ratio)})

        # CURVATURA: la línea completa se arquea
        tolc = float(cfg["tolerancia_curvatura_px"])
        if cfg.get("tolerancia_curvatura_mm"):
            tolc = float(cfg["tolerancia_curvatura_mm"]) / esc
        if es_curva and np.isfinite(curv) and abs(curv) > tolc:
            nueva("CURVATURA", 0, n - 1, ipc, curv, abs(curv) / tolc,
                  {"direccion": "sobresale" if curv * self.signo > 0 else "hundido"})

        if ajuste is not None and np.isfinite(dev).any():
            ip = int(np.nanargmax(np.abs(dev)))
            res["max_dev_px"] = float(dev[ip])
            res["max_dev_mm"] = float(dev[ip] * mmpf[ip])
            res["mm_max_dev"] = float(M[ip])
        res["anomalias"] = anom
        return res


# --------------------------------------------------------------------------
# Agrupación en eventos
# --------------------------------------------------------------------------

LOCALES = {"CORTE", "SOBRESALE", "HUNDIMIENTO", "ESCALON", "MANCHA"}


class SeguidorEventos:
    def __init__(self, cfg):
        self.cfg = cfg
        self.abiertos = []
        self.siguiente_id = 1

    def _familia(self, tipo):
        return "local" if tipo in LOCALES else tipo

    def actualizar(self, t, res, frame_anotado=None, frame_crudo=None):
        """Devuelve la lista de eventos que se cierran en esta imagen."""
        margen = self.cfg["margen_union_mm"]
        usados = set()
        for a in res["anomalias"]:
            fam = self._familia(a["tipo"])
            ev = None
            for e in self.abiertos:
                if e["familia"] != fam:
                    continue
                if a["mm_ini"] <= e["mm_fin"] + margen and a["mm_fin"] >= e["mm_ini"] - margen:
                    ev = e
                    break
            if ev is None:
                ev = {
                    "familia": fam, "t_inicio": t, "t_fin": t, "t_pico": t, "frames": 0,
                    "mm_ini": a["mm_ini"], "mm_fin": a["mm_fin"], "sev_pico": -1,
                    "tipos": Counter(), "pico": None, "img": None, "crudo": None, "sin": 0,
                    "continuidad_min": res["continuidad"],
                }
                self.abiertos.append(ev)
            if id(ev) not in usados:
                ev["frames"] += 1
                usados.add(id(ev))
            ev["t_fin"] = t
            ev["sin"] = 0
            ev["mm_ini"] = min(ev["mm_ini"], a["mm_ini"])
            ev["mm_fin"] = max(ev["mm_fin"], a["mm_fin"])
            ev["tipos"][a["tipo"]] += a["severidad"]
            ev["continuidad_min"] = min(ev["continuidad_min"], res["continuidad"])
            if a["severidad"] > ev["sev_pico"]:
                ev["sev_pico"] = a["severidad"]
                ev["pico"] = dict(a)
                ev["t_pico"] = t
                if frame_anotado is not None:
                    ev["img"] = frame_anotado
                    ev["crudo"] = frame_crudo
        cerrados = []
        quedan = []
        for e in self.abiertos:
            if id(e) not in usados:
                e["sin"] += 1
            if e["sin"] >= self.cfg["frames_cierre_evento"]:
                cerrados.append(e)
            else:
                quedan.append(e)
        self.abiertos = quedan
        return [self._finalizar(e) for e in cerrados if e["frames"] >= self.cfg["frames_min_evento"]]

    def cerrar_todo(self):
        out = [self._finalizar(e) for e in self.abiertos if e["frames"] >= self.cfg["frames_min_evento"]]
        self.abiertos = []
        return out

    def _finalizar(self, e):
        tipo = e["tipos"].most_common(1)[0][0]
        e["tipo"] = tipo
        e["id"] = self.siguiente_id
        self.siguiente_id += 1
        return e


# --------------------------------------------------------------------------
# Dibujo
# --------------------------------------------------------------------------

def dibujar(frame, res, cal, t, info=""):
    img = frame.copy()
    x0, y0, w, h = cal.roi
    cv2.rectangle(img, (x0, y0), (x0 + w, y0 + h), (0, 200, 0), 1)
    fb = int(round(res.get("fila_base", cal.fila_base)))
    cv2.line(img, (x0, fb), (x0 + w, fb), (0, 255, 255), 1)
    cv2.putText(img, "BASE 0 mm", (x0 + w + 4, fb + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    # escala de alturas
    desp = res.get("desp_base_px", 0.0)
    for mmv in range(0, 1000, 25):
        r = float(cal.mapa.fila(mmv)) + desp
        if r < y0 or r > y0 + h:
            continue
        cv2.line(img, (x0 - 8, int(r)), (x0, int(r)), (255, 255, 255), 1)
        cv2.putText(img, f"{mmv}", (max(0, x0 - 42), int(r) + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
    F, X = res["filas"], res["x"]
    ok = np.isfinite(X)
    for r, xv in zip(F[ok], X[ok]):
        img[int(r), int(round(xv))] = (255, 255, 0)
    if res.get("ajuste") is not None:
        aj = res["ajuste"]
        pts = np.column_stack([aj, F]).astype(np.int32)
        cv2.polylines(img, [pts], False, (255, 120, 0), 1)
    for a in res["anomalias"]:
        col = COLORES_TIPO.get(a["tipo"], (0, 0, 255))
        r0, r1 = sorted([a["fila_ini"], a["fila_fin"]])
        xc = int(a["x_pico"])
        cv2.rectangle(img, (xc - 22, int(r0) - 2), (xc + 22, int(r1) + 2), col, 2)
        txt = f"{a['tipo']} {a['mm_ini']:.1f}-{a['mm_fin']:.1f}mm"
        if np.isfinite(a.get("desvio_px", np.nan)):
            txt += f" {a['desvio_px']:+.1f}px"
        cv2.putText(img, txt, (xc + 26, int(a["fila_pico"]) + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1)
    hud = f"t = {t:9.3f} s"
    if res["pieza"]:
        hud += f" | alto {res['altura_pieza_mm']:.1f} mm | continuidad {100 * res['continuidad']:.0f}%"
    else:
        hud += " | sin pieza"
    for i, line in enumerate([hud, info] if info else [hud]):
        cv2.putText(img, line, (10, 24 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3)
        cv2.putText(img, line, (10, 24 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
    return img


# --------------------------------------------------------------------------
# Cámara
# --------------------------------------------------------------------------

BACKENDS = {"dshow": getattr(cv2, "CAP_DSHOW", 700), "msmf": getattr(cv2, "CAP_MSMF", 1400), "auto": cv2.CAP_ANY}


def aplicar_ajustes(cap, cfg_cam):
    """Exposición, ganancia y brillo guardados por el ajuste automático."""
    try:
        if cfg_cam.get("exposicion") is not None:
            if cfg_cam.get("metodo_exposicion") is not None:
                cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, cfg_cam["metodo_exposicion"])
            cap.set(cv2.CAP_PROP_EXPOSURE, cfg_cam["exposicion"])
        if cfg_cam.get("ganancia") is not None:
            cap.set(cv2.CAP_PROP_GAIN, cfg_cam["ganancia"])
        if cfg_cam.get("brillo") is not None:
            cap.set(cv2.CAP_PROP_BRIGHTNESS, cfg_cam["brillo"])
    except Exception:
        pass


def abrir_fuente(fuente, cfg_cam):
    """Abre una cámara (número), una URL (cámara IP / celular) o un archivo de video."""
    if isinstance(fuente, str) and fuente.isdigit():
        fuente = int(fuente)
    es_archivo = isinstance(fuente, str) and os.path.isfile(fuente)
    if isinstance(fuente, int):
        backend = BACKENDS.get(cfg_cam.get("backend") or "dshow", cv2.CAP_ANY) if os.name == "nt" else cv2.CAP_ANY
        cap = cv2.VideoCapture(fuente, backend)
        try:
            if cfg_cam.get("mjpg", True):
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg_cam.get("ancho", 1920))
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg_cam.get("alto", 1080))
            cap.set(cv2.CAP_PROP_FPS, cfg_cam.get("fps", 30))
            cap.set(cv2.CAP_PROP_BUFFERSIZE, cfg_cam.get("buffer", 1))
            if not cfg_cam.get("autofoco", False):
                cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)
                if cfg_cam.get("enfoque") is not None:
                    cap.set(cv2.CAP_PROP_FOCUS, cfg_cam["enfoque"])
        except Exception:
            pass
        aplicar_ajustes(cap, cfg_cam)
    else:
        cap = cv2.VideoCapture(fuente)
    return cap, es_archivo


def info_camara(cap):
    """Resolución y fps que la cámara entregó realmente (pueden diferir de lo pedido)."""
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    return w, h, fps
