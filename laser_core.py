"""
Núcleo de medición por triangulación láser.

- Extrae la línea láser (verde o roja) fila por fila con precisión sub-píxel.
- Convierte filas de la imagen a altura en mm sobre la base (línea horizontal = 0 mm).
- Detecta en cada imagen: CORTE (línea interrumpida), SOBRESALE / HUNDIMIENTO
  (la línea se desplaza), ESCALON (desplazamiento largo), CURVATURA (la línea se
  curva) y QUIEBRE (la línea se debilita en pocos mm: quiebre o grieta fina,
  nudo oscuro).
- Las imágenes saturadas (luz excesiva) se marcan y no se usan para medir.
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

VERSION_CONFIG = 3

CONFIG_POR_DEFECTO = {
    "version_config": VERSION_CONFIG,
    "fuente": 1,
    "color_laser": "verde",
    "umbral_contraste": 20,
    "saturacion_min": 40,
    "ancho_max_linea_px": 151,
    "ventana_busqueda_px": 80,
    "suavizado_filas": 5,
    "altura_min_mm": 3.0,
    "brillo_relativo_min": 0.25,
    "fraccion_fila_horizontal": 0.5,
    "ancho_busqueda_horizontal_px": 150,
    "margen_linea_horizontal_px": 4,
    "factor_margen_horizontal": 1.0,
    "fraccion_saturada_max": 0.25,
    "cambio_brillo_max": 6,
    "frames_estabilidad": 8,
    "altura_max_mm": None,
    "altura_pieza_mm": None,
    "hueco_max_tope_mm": 20.0,
    "salto_tope_px": 30,
    "altura_min_pieza_mm": 10.0,
    "grado_ajuste": 2,
    "tolerancia_desvio_px": 5.0,
    "tolerancia_desvio_mm": None,
    "filas_min_desvio": 5,
    "quiebre_px": 4.0,
    "umbral_ajuste_px": 1.5,
    "filas_quiebre": 5,
    "escalon_min_mm": 25.0,
    "hueco_min_mm": 1.5,
    "caida_intensidad": 0.6,
    "ensanche_max": 2.5,
    "filas_entorno": 151,
    "filas_min_intensidad": 6,
    "tolerancia_curvatura_px": 4.0,
    "tolerancia_curvatura_mm": None,
    "signo_sobresale": 1,
    "auto_anclar_base": True,
    "frames_cierre_evento": 3,
    "tiempo_cierre_evento_s": 1.0,
    "frames_min_evento": 3,
    "fraccion_min_evento": 0.6,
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
    "camara_movida_px": 8.0,
    "camara_movida_respuesta": 0.05,
    "camara_movida_respuesta_segura": 0.02,
    "segundos_escena_distinta": 5.0,
}

NOMBRES_TIPO = {
    "CORTE": "Corte (la línea se interrumpe)",
    "QUIEBRE": "Quiebre (la línea se quiebra o debilita)",
    "SOBRESALE": "Sobresale (protuberancia, nudo)",
    "HUNDIMIENTO": "Hundimiento (hendidura)",
    "DESVIO": "Desvío (la línea se sale de su recta)",
    "ESCALON": "Escalón / desnivel",
    "CURVATURA": "Curvatura de la línea",
    "MANCHA": "Quiebre (la línea se quiebra o debilita)",
    "ENTRA_PIEZA": "Entra pieza",
    "SALE_PIEZA": "Sale pieza",
}

COLORES_TIPO = {  # BGR para dibujar
    "CORTE": (0, 0, 255),
    "SOBRESALE": (0, 140, 255),
    "HUNDIMIENTO": (255, 0, 255),
    "DESVIO": (0, 140, 255),
    "ESCALON": (0, 255, 255),
    "CURVATURA": (255, 200, 0),
    "QUIEBRE": (60, 60, 255),
    "MANCHA": (60, 60, 255),
}

# valores que cambiaron de sentido o eran demasiado restrictivos en la versión 1
MIGRACION_V2 = {
    "altura_max_mm": None,           # antes 200 mm: dejaba fuera la parte alta de la pieza
    "salto_tope_px": 0,              # antes 12: cortaba la pieza en el cruce de tablas
    "fraccion_fila_horizontal": 0.5,  # ahora se mide con otro criterio
    "ancho_max_linea_px": 151,       # antes 51: con mucha luz la línea se ve más ancha
    "tolerancia_desvio_px": 5.0,     # antes 3: daba falsas alarmas con luz cambiante
    "filas_min_desvio": 5,
    "caida_intensidad": 0.6,
    "frames_min_evento": 3,
    "quiebre_px": 4.0,
}
MIGRACION_V3 = {
    "salto_tope_px": 30,             # ahora: la línea pasa a la pared detrás de la pieza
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
            leido = json.load(f)
        v = int(leido.get("version_config", 1) or 1)
        if v < 2:
            leido.update(MIGRACION_V2)
        if v < 3:
            leido.update(MIGRACION_V3)
        leido["version_config"] = VERSION_CONFIG
        cfg = _mezclar(cfg, leido)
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
        self._forma = self._ajustar_forma()
        self.escena = decodificar_escena(d.get("escena"))

    def _ajustar_forma(self, ventana=61):
        """Forma de la línea de referencia SIN sus detalles cortos: se queda con la
        distorsión del lente y la forma general de la pieza (tablas inclinadas,
        reflejos fijos), pero no "aprende" un hoyo o un quiebre de menos de
        ~'ventana' filas que hubiera en la pieza usada para calibrar."""
        if self.ref_filas is None or len(self.ref_filas) < 20:
            return None
        r, x = self.ref_filas, self.ref_x
        ok = np.isfinite(x)
        if ok.sum() < 20:
            return None
        ok &= np.abs(x - np.median(x[ok])) < 40
        r, x = r[ok], x[ok]
        filas = np.arange(int(np.floor(r.min())), int(np.ceil(r.max())) + 1, dtype=np.float64)
        xi = np.interp(filas, r, x)
        k = min(int(ventana) | 1, (len(filas) // 2) * 2 - 1)
        if k >= 3:
            pad = k // 2
            xp = np.pad(xi, pad, mode="edge")
            xi = np.median(np.lib.stride_tricks.sliding_window_view(xp, k), axis=1)
            k2 = min(9, k)
            xi = np.convolve(np.pad(xi, k2 // 2, mode="edge"), np.ones(k2) / k2, "valid")
        lo, hi = filas[0], filas[-1]
        return lambda f: np.interp(np.clip(np.asarray(f, dtype=np.float64), lo, hi), filas, xi)

    @staticmethod
    def cargar(ruta):
        with open(ruta, "r", encoding="utf-8") as f:
            return Calibracion(json.load(f))

    def x_referencia(self, filas):
        if self._forma is None:
            return None
        return self._forma(filas)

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
    ancho = int(cfg.get("ancho_max_linea_px", 151)) | 1
    fondo = cv2.morphologyEx(C, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (ancho, 1)))
    T = C - fondo
    # núcleo saturado (casi blanco): con la imagen sobreexpuesta el láser se ve blanco
    # y casi sin color; se acepta si destaca claramente sobre el fondo de su fila
    brillante = ((C >= 250) & (T > 15)).astype(np.uint8) * 255
    m = m | brillante
    T[m == 0] = 0.0
    return T, m, C


def extraer_linea(I, cfg, C=None, guia=None):
    """Centro sub-píxel de la línea en cada fila: centroide del tramo continuo que
    supera la mitad del máximo (sirve igual para una línea fina o para una línea
    saturada y ancha por exceso de luz). Devuelve x, contraste del láser sobre el
    fondo, ancho y validez. Con 'guia' (x esperada por fila) solo se busca a
    'ventana_busqueda_px' de ella; sin guía, a esa distancia de la posición típica."""
    H, W = I.shape
    win = int(cfg.get("ventana_busqueda_px", 80) or 0)
    if win > 0 and W > 2 * win + 1:
        if guia is None:
            fuerte = I.max(axis=1) >= float(cfg.get("umbral_contraste", 20))
            if fuerte.sum() >= 10:
                guia = np.full(H, float(np.median(I[fuerte].argmax(axis=1))))
        if guia is not None:
            cc = np.arange(W)[None, :]
            g = np.asarray(guia, dtype=np.float64)[:, None]
            I = np.where(np.abs(cc - g) <= win, I, 0)
    filas = np.arange(H)
    cols = np.arange(W)
    idx = I.argmax(axis=1)
    maxv = I[filas, idx].astype(np.float64)
    mitad = (0.5 * maxv)[:, None]
    arriba = I > mitad
    izq = np.maximum.accumulate(np.where(arriba, -1, cols[None, :]), axis=1)
    der = np.minimum.accumulate(np.where(arriba, W, cols[None, :])[:, ::-1], axis=1)[:, ::-1]
    a = izq[filas, idx] + 1
    b = der[filas, idx] - 1
    v = np.clip(I - mitad, 0, None)
    cero = np.zeros((H, 1))
    c0 = np.concatenate([cero, np.cumsum(v, axis=1)], axis=1)
    c1 = np.concatenate([cero, np.cumsum(v * cols[None, :], axis=1)], axis=1)
    bb = np.maximum(b + 1, a)
    s = c0[filas, bb] - c0[filas, a]
    x = (c1[filas, bb] - c1[filas, a]) / np.maximum(s, 1e-6)
    ancho = np.maximum(b - a + 1, 0)
    umbral = float(cfg.get("umbral_contraste", 20))
    valida = (maxv >= umbral) & (s > 0) & (ancho <= int(cfg.get("ancho_max_linea_px", 151)))
    # una fila con brillo muy inferior al resto de la línea es ruido (borde de un
    # hoyo, reflejo), no la línea: cuenta como línea interrumpida
    rel = float(cfg.get("brillo_relativo_min", 0.25) or 0)
    if rel > 0 and valida.sum() >= 10:
        valida &= maxv >= rel * float(np.median(maxv[valida]))
    x = x.astype(np.float64)
    x[~valida] = np.nan
    return x, maxv, ancho, valida


def filas_linea_horizontal(roi, C, x_linea, cfg):
    """Filas por donde cruza la línea láser HORIZONTAL. Es una franja más clara que
    las filas de arriba y de abajo en casi todo el ancho y, además, es del color del
    láser o está saturada. Así no se confunde con el canto claro de una tabla, que
    también es una franja horizontal clara pero del color de la madera."""
    H, W = C.shape
    cols = np.ones(W, bool)
    if x_linea is not None and np.isfinite(x_linea):
        # la línea horizontal cruza la pieza junto a la línea vertical: se mira una
        # franja a cada lado (así un rectángulo ancho no la hace pasar por "corta")
        cc = np.abs(np.arange(W) - float(x_linea))
        cols = (cc > 25) & (cc <= float(cfg.get("ancho_busqueda_horizontal_px", 150)))
    if cols.sum() < 10:
        cols[:] = True
    Cv = C - cv2.morphologyEx(C, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 31)))
    cresta = Cv[:, cols] > 25
    frac = cresta.mean(axis=1)
    es = frac >= float(cfg.get("fraccion_fila_horizontal", 0.5))
    if es.any():
        # color y saturación solo en las filas candidatas (rápido)
        filas_c = np.where(es)[0]
        b = roi[filas_c][:, cols].astype(np.int16)
        cr = cresta[filas_c]
        dom = (b[:, :, 2] - b[:, :, 1]) if cfg["color_laser"] == "rojo" else (b[:, :, 1] - b[:, :, 2])
        # saturada de verdad (casi 255): el canto claro de una tabla llega a ~240
        # pero no a 250, y no tiene el color del láser
        sat = np.maximum(np.maximum(b[:, :, 0], b[:, :, 1]), b[:, :, 2]) >= 250
        n = np.maximum(cr.sum(axis=1), 1)
        dom_m = (dom * cr).sum(axis=1) / n
        sat_f = (sat & cr).sum(axis=1) / n
        es[filas_c] = (sat_f >= 0.3) | (dom_m >= 12)
    # alrededor de la franja el brillo (destello) deforma la línea vertical: se deja
    # un margen proporcional al grosor de la franja (una línea gruesa destella más)
    out = es.copy()
    m_min = int(cfg.get("margen_linea_horizontal_px", 4))
    fm = float(cfg.get("factor_margen_horizontal", 1.0))
    for a, b in segmentos(es):
        m = max(m_min, int(round(fm * (b - a + 1))))
        out[max(0, a - m):min(H, b + m + 1)] = True
    return out


def fraccion_saturada(roi, x_linea):
    """Fracción del fondo (sin la línea) que está saturada (casi blanca)."""
    W = roi.shape[1]
    cols = np.ones(W, bool)
    if x_linea is not None and np.isfinite(x_linea):
        cols[max(0, int(x_linea) - 30):min(W, int(x_linea) + 31)] = False
    if cols.sum() < 10:
        cols[:] = True
    b = roi[::3, cols][::1, ::3]  # muestra de 1 de cada 9 píxeles: basta para una fracción
    v = np.maximum(np.maximum(b[:, :, 0], b[:, :, 1]), b[:, :, 2])
    return float((v >= 235).mean())


def _mediana_filas(win):
    """Mediana de cada fila ignorando NaN (más rápida que np.nanmedian)."""
    if win.shape[0] == 0:
        return np.zeros(0)
    srt = np.sort(win, axis=1)  # los NaN quedan al final
    c = np.isfinite(win).sum(axis=1)
    k = win.shape[1]
    lo = np.clip((c - 1) // 2, 0, k - 1)[:, None]
    hi = np.clip(c // 2, 0, k - 1)[:, None]
    m = 0.5 * (np.take_along_axis(srt, lo, 1) + np.take_along_axis(srt, hi, 1))[:, 0]
    m[c == 0] = np.nan
    return m


def mediana_movil(x, k):
    if k <= 1:
        return x.copy()
    pad = k // 2
    xp = np.pad(np.asarray(x, dtype=np.float64), pad, constant_values=np.nan)
    m = _mediana_filas(np.lib.stride_tricks.sliding_window_view(xp, 2 * pad + 1))
    m[~np.isfinite(x)] = np.nan
    return m


def mediana_local(x, k, paso=8):
    """Mediana móvil (ignorando NaN) de ventana k, calculada cada 'paso' filas e
    interpolada: mucho más rápida que mediana_movil para ventanas grandes. A
    diferencia de mediana_movil, devuelve valor también donde x es NaN."""
    n = len(x)
    if n == 0:
        return x.copy()
    k = max(1, int(k)) | 1
    pad = k // 2
    xp = np.pad(np.asarray(x, dtype=np.float64), pad, constant_values=np.nan)
    centros = np.arange(0, n, max(1, int(paso)))
    if centros[-1] != n - 1:
        centros = np.append(centros, n - 1)
    m = _mediana_filas(np.lib.stride_tricks.sliding_window_view(xp, k)[centros])
    ok = np.isfinite(m)
    if not ok.any():
        return np.full(n, np.nan)
    return np.interp(np.arange(n), centros[ok], m[ok])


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

# --------------------------------------------------------------------------
# Escena de la calibración: para darse cuenta si la cámara se movió
# --------------------------------------------------------------------------

TAM_ESCENA = (480, 270)


def escena_de(frame):
    """Imagen chica en gris de la escena (se guarda en la calibración)."""
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    return cv2.resize(g, TAM_ESCENA, interpolation=cv2.INTER_AREA)


def codificar_escena(frame):
    import base64
    ok, buf = cv2.imencode(".png", escena_de(frame))
    return {"ancho": int(frame.shape[1]), "alto": int(frame.shape[0]),
            "png_base64": base64.b64encode(buf.tobytes()).decode("ascii")}


def decodificar_escena(d):
    if not d or not d.get("png_base64"):
        return None
    import base64
    try:
        buf = np.frombuffer(base64.b64decode(d["png_base64"]), np.uint8)
        g = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    except Exception:
        return None
    if g is None:
        return None
    return {"img": g, "ancho": int(d.get("ancho", 0)), "alto": int(d.get("alto", 0))}


def _preparar_escena(g, roi_chico):
    g = g.astype(np.float32)
    g = g - cv2.GaussianBlur(g, (0, 0), 8)  # sin la iluminación general
    if roi_chico is not None:
        # la zona donde pasa la madera cambia siempre: no se usa para comparar
        x, y, w, h = roi_chico
        g[max(0, y):max(0, y + h), max(0, x):max(0, x + w)] = 0.0
    return g / (float(g.std()) + 1e-6)


def comparar_escena(cal, frame):
    """Desplazamiento (dx, dy en píxeles de la imagen completa) y parecido (0 a 1)
    entre la escena de la calibración y esta imagen. None si no hay escena guardada."""
    esc = cal.escena
    if esc is None:
        return None
    H, W = frame.shape[:2]
    fx, fy = TAM_ESCENA[0] / float(W), TAM_ESCENA[1] / float(H)
    x0, y0, w, h = cal.roi
    m = 10
    roi_chico = (int(x0 * fx) - m, int(y0 * fy) - m, int(w * fx) + 2 * m, int(h * fy) + 2 * m)
    a = _preparar_escena(esc["img"], roi_chico)
    b = _preparar_escena(escena_de(frame), roi_chico)
    ventana = cv2.createHanningWindow(TAM_ESCENA, cv2.CV_32F)
    (dx, dy), resp = cv2.phaseCorrelate(a, b, ventana)
    return dx / fx, dy / fy, float(resp)


def camara_movida(cfg, r):
    """True si la comparación de escena indica que la cámara se movió."""
    if r is None:
        return False
    dx, dy, resp = r
    return (resp < float(cfg.get("camara_movida_respuesta", 0.05))
            or float(np.hypot(dx, dy)) > float(cfg.get("camara_movida_px", 8.0)))


def desplazamiento_seguro(cfg, r):
    """True si la cámara se movió sin duda: la escena calza pero corrida, o no se
    parece en nada. Si solo se parece poco, puede ser una pieza grande tapando el
    fondo, y conviene esperar un poco antes de dejar de medir."""
    if r is None:
        return False
    dx, dy, resp = r
    if resp < float(cfg.get("camara_movida_respuesta_segura", 0.02)):
        return True  # no se parece en nada: la cámara apunta a otro lado
    return (resp >= float(cfg.get("camara_movida_respuesta", 0.05))
            and float(np.hypot(dx, dy)) > float(cfg.get("camara_movida_px", 8.0)))


class VerificadorEscena:
    """Revisa cada cierto tiempo si la cámara se movió desde la calibración. Cambia
    de estado después de 2 revisiones seguidas que lo confirman (1 s). Si la escena
    solo dejó de parecerse, sin un corrimiento claro (por ejemplo una pieza muy
    grande tapa casi todo el fondo), espera 'segundos_escena_distinta' antes de
    dejar de medir."""

    def __init__(self, cal, cfg, intervalo_s=0.5):
        self.cal, self.cfg = cal, cfg
        self.intervalo = intervalo_s
        self.proxima = -1e9
        self.movida = False
        self.seguidas = 0
        self.ultimo = None
        self.t_cambio = None

    def revisar(self, t, frame):
        """Devuelve True si cambió el estado (se movió o volvió a su lugar)."""
        if self.cal.escena is None or t < self.proxima:
            return False
        self.proxima = t + self.intervalo
        self.ultimo = comparar_escena(self.cal, frame)
        if camara_movida(self.cfg, self.ultimo) != self.movida:
            if self.seguidas == 0:
                # el cambio ocurrió entre la revisión anterior y esta
                self.t_cambio = t - self.intervalo
            self.seguidas += 1
            necesarias = 2
            if not self.movida and not desplazamiento_seguro(self.cfg, self.ultimo):
                seg = float(self.cfg.get("segundos_escena_distinta", 5.0))
                necesarias = max(2, int(round(seg / self.intervalo)))
            if self.seguidas >= necesarias:
                self.movida = not self.movida
                self.seguidas = 0
                return True
        else:
            self.seguidas = 0
        return False


class Analizador:
    def __init__(self, cal, cfg):
        self.cal = cal
        self.cfg = cfg
        self.rng = np.random.default_rng(12345)
        self.tope_hist = deque(maxlen=15)
        # sin calibrar el sentido (con una laina) no se sabe si un desvío de la línea
        # es algo que sobresale o que se hunde: se informa como DESVIO
        self.signo_conocido = cal.signo in (1, -1)
        sig = cal.signo if self.signo_conocido else cfg.get("signo_sobresale", 1)
        self.signo = 1 if sig >= 0 else -1
        self.ultimo_desplazamiento_base = 0.0
        self.brillos = deque(maxlen=int(cfg.get("frames_estabilidad", 8)))
        self.camara_movida = False  # lo fija el monitor con VerificadorEscena

    def _direccion(self, val):
        if not self.signo_conocido:
            return "derecha" if val > 0 else "izquierda"
        return "sobresale" if val * self.signo > 0 else "hundido"

    def _tope(self, V, X, M):
        """Índice de la última fila de la pieza, subiendo desde la base. La pieza
        termina donde la línea se corta mucho (hueco grande) o donde la línea se va
        de lado y SIGUE así hasta arriba (pasó a la pared u otro objeto detrás).
        Un desvío que vuelve a su lugar (hoyo, nudo) no termina la pieza."""
        cfg = self.cfg
        iv = np.where(V)[0]
        dm = np.diff(M[iv])
        hueco = float(cfg["hueco_max_tope_mm"])
        salto = float(cfg.get("salto_tope_px", 30) or 0)
        fin = len(iv) - 1
        grandes = np.where(dm > hueco)[0]
        if len(grandes):
            fin = int(grandes[0])
        if salto > 0 and fin > 5:
            Xv = X[iv[:fin + 1]]
            dx = np.abs(np.diff(Xv))
            # candidatos: salto brusco entre filas válidas seguidas o tras un hueco
            cand = np.where((dx > 0.5 * salto) | (dm[:fin] > float(cfg["hueco_min_mm"])))[0]
            for j in cand[:40]:
                arriba = Xv[j + 1:]
                if len(arriba) < 5:
                    break
                # posición de la línea en un tramo largo bajo el salto (un hoyo justo
                # debajo no debe contar como "antes")
                antes = float(np.median(Xv[max(0, j - 120):j + 1]))
                med_a = float(np.median(arriba))
                if abs(med_a - antes) > salto and np.mean(np.abs(arriba - med_a) < 0.5 * salto) >= 0.7:
                    return iv[j]
        return iv[fin]

    def analizar(self, frame):
        cfg, cal = self.cfg, self.cal
        x0, y0, w, h = cal.roi
        roi = frame[y0:y0 + h, x0:x0 + w]
        I, mask, C = mapa_laser(roi, cfg)
        # la línea se busca cerca de donde estaba al calibrar (o de su posición
        # típica en esta imagen): así un canto claro o un reflejo lejos de la línea
        # no se confunde con ella
        guia = cal.x_referencia(np.arange(h, dtype=np.float64) + y0)
        if guia is not None:
            guia = guia - x0
        x_loc, inten, ancho, valida = extraer_linea(I, cfg, C, guia)
        xl = float(np.nanmedian(x_loc)) if np.isfinite(x_loc).any() else None
        # imagen con demasiada luz (cambio de iluminación, exposición automática):
        # la línea no se distingue y cualquier medición sería falsa
        frac_sat = fraccion_saturada(roi, xl)
        saturada = frac_sat > float(cfg.get("fraccion_saturada_max", 0.25))
        # la cámara está ajustando la luz (cambió la iluminación): mientras el brillo
        # del fondo siga cambiando, la línea se ve deformada y no se mide
        brillo = float(np.median(C[::4, ::4]))
        inestable = False
        if len(self.brillos) >= 3:
            inestable = abs(brillo - float(np.median(self.brillos))) > float(cfg.get("cambio_brillo_max", 6))
        self.brillos.append(brillo)
        # filas cruzadas por la línea láser HORIZONTAL: ahí la línea vertical no se
        # puede medir; no cuentan como corte
        ancha = filas_linea_horizontal(roi, C, xl, cfg)
        if ancha.any():
            x_loc = x_loc.copy()
            x_loc[ancha] = np.nan
            valida = valida & ~ancha
        filas = np.arange(h, dtype=np.float64) + y0
        x = x_loc + x0

        # --- anclaje a la línea base (compensa vibración de cámara) ---
        desp_base = 0.0
        fila_base_actual = cal.fila_base
        if cfg.get("auto_anclar_base", True) and not saturada:
            fb = detectar_fila_base(C, xl, cal.fila_base - y0, banda=25)
            if fb is not None:
                fila_base_actual = fb + y0
                desp_base = fila_base_actual - cal.fila_base
                self.ultimo_desplazamiento_base = desp_base
        mm = cal.mapa.mm(filas - desp_base)

        # --- rango de análisis: de altura_min a altura_max (o todo el rectángulo),
        # ordenado de abajo hacia arriba ---
        sel = mm >= cfg["altura_min_mm"]
        if cfg.get("altura_max_mm"):
            sel &= mm <= float(cfg["altura_max_mm"])
        orden = np.argsort(mm[sel])
        idxs = np.where(sel)[0][orden]
        F = filas[idxs]
        M = mm[idxs]
        X = mediana_movil(x[idxs], int(cfg["suavizado_filas"]))
        V = np.isfinite(X)
        IN = inten[idxs]
        AN = ancho[idxs].astype(np.float64)
        IG = ancha[idxs]
        mmpf = cal.mapa.mm_por_fila(F)

        res = {
            "pieza": False, "filas": F, "mm": M, "x": X, "valida": V, "ajuste": None,
            "dev": np.full_like(X, np.nan), "altura_pieza_mm": np.nan, "continuidad": 0.0,
            "curvatura_px": np.nan, "desplazamiento_px": np.nan, "anomalias": [],
            "fila_base": fila_base_actual, "desp_base_px": desp_base,
            "max_dev_px": np.nan, "max_dev_mm": np.nan, "mm_max_dev": np.nan,
            "rango": None, "saturada": saturada, "frac_saturada": frac_sat,
            "inestable": inestable, "brillo": brillo, "camara_movida": self.camara_movida,
        }
        if saturada or inestable or self.camara_movida:
            res["pieza"] = None  # no se sabe: la imagen no sirve
            return res
        if len(F) < 10 or not V.any():
            return res

        # --- tope de la pieza ---
        if cfg.get("altura_pieza_mm"):
            tope_mm = float(cfg["altura_pieza_mm"])
        else:
            # los huecos se miden sin contar las filas de la línea horizontal
            m_sin_ig = np.cumsum(np.where(IG, 0.0, mmpf))
            tope_mm = M[self._tope(V, X, m_sin_ig)]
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
        F, M, X, V, IN, mmpf, IG, AN = F[:n], M[:n], X[:n], V[:n], IN[:n], mmpf[:n], IG[:n], AN[:n]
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
        umbral = float(cfg.get("umbral_ajuste_px", 1.5))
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
        ult_valida = int(np.where(V)[0][-1]) if V.any() else -1
        for a, b in segmentos(~V & ~IG):
            if b >= ult_valida:
                continue  # sin línea encima: es el borde de arriba de la pieza, no un corte
            if b - a + 1 >= min_hueco_filas:
                largo = (b - a + 1) * float(np.median(mmpf))
                nueva("CORTE", a, b, (a + b) // 2, np.nan, 1.0 + largo / cfg["hueco_min_mm"])

        kq = int(cfg.get("filas_quiebre", 5))
        # brillo y ancho típicos de la línea alrededor de cada fila
        kl = int(cfg.get("filas_entorno", 151))
        in_loc = mediana_local(np.where(V, IN, np.nan), kl)
        an_loc = mediana_local(np.where(V, AN, np.nan), kl)
        an_med = float(np.nanmedian(AN[V])) if V.any() else 1.0
        # donde la línea se ve más ancha (destellos) su posición es menos precisa
        f_ancho = np.clip(np.nan_to_num(mediana_local(np.where(V, AN, np.nan), 15, 3), nan=an_med) / max(an_med, 3.0), 1.0, 3.0)

        # QUIEBRE: la línea da un salto lateral brusco en pocos mm (grieta, canto,
        # quiebre milimétrico). Compara la posición justo arriba y justo abajo de
        # cada fila; un cambio suave (pieza inclinada, lente) no cuenta.
        umq = float(cfg.get("quiebre_px", 2.0))
        salto = np.full(n, np.nan)
        completo = np.zeros(n, bool)
        if ajuste is not None and n > 2 * kq + 3 and umq > 0:
            r = X - ajuste
            ok_r = np.isfinite(r)
            if ok_r.sum() > 20:
                sig_r = 1.4826 * float(np.median(np.abs(r[ok_r] - np.median(r[ok_r]))))
                umq = max(umq, 4.0 * sig_r)
            if usa_ref and len(F) > 10:
                # un salto brusco que ya estaba en la pieza de calibración (un canto,
                # una tabla delante de otra) también es un quiebre: aquí la referencia
                # solo corrige su parte suave (lente, inclinación del láser)
                fn = (F - F.mean()) / max(1.0, float(np.ptp(F)))
                forma_suave = np.polyval(np.polyfit(fn, forma, 3), fn)
                r = r + (forma - forma_suave)
            win = np.lib.stride_tricks.sliding_window_view(np.pad(r, kq, constant_values=np.nan), kq)
            abajo = win[:n]            # filas i-kq .. i-1
            arriba_ = win[kq + 1:kq + 1 + n]  # filas i+1 .. i+kq
            completo = np.isfinite(abajo).all(axis=1) & np.isfinite(arriba_).all(axis=1) & V
            salto[completo] = np.median(arriba_[completo], axis=1) - np.median(abajo[completo], axis=1)

        # SOBRESALE / HUNDIMIENTO (o DESVIO) / ESCALON: la línea se desplaza
        zona_desvio = np.zeros(n, bool)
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
                elif not self.signo_conocido:
                    tipo = "DESVIO"
                    # si adentro la línea se corta de lado de golpe, es un quiebre
                    sq = salto[max(0, a - kq):min(n, b + kq + 1)]
                    if np.isfinite(sq).any() and np.nanmax(np.abs(sq)) >= umq * float(np.max(f_ancho[a:b + 1])):
                        tipo = "QUIEBRE"
                else:
                    tipo = "SOBRESALE" if val * self.signo > 0 else "HUNDIMIENTO"
                nueva(tipo, a, b, ip, val, abs(val) / tol, {"direccion": self._direccion(val)})
                zona_desvio[max(0, a - 2 * kq):min(n, b + 2 * kq + 1)] = True

        # QUIEBRE por salto brusco fuera de los desvíos ya informados (sus bordes
        # no se repiten como quiebre)
        if completo.any():
            brusco = completo & ~zona_desvio & (np.abs(np.nan_to_num(salto)) >= umq * f_ancho)
            for a, b in unir_segmentos(segmentos(brusco), kq):
                ip = a + int(np.nanargmax(np.abs(salto[a:b + 1])))
                val = float(salto[ip])
                nueva("QUIEBRE", a, b, ip, val, abs(val) / umq,
                      {"direccion": self._direccion(val), "salto_px": val})

        # QUIEBRE fino por forma de la línea: en pocos mm la línea se debilita o se
        # abre (se ensancha) respecto a la línea de arriba y de abajo
        if V.sum() > 20:
            with np.errstate(invalid="ignore", divide="ignore"):
                rb = IN / in_loc
                ra = AN / np.maximum(an_loc, 3.0)
            caida = float(cfg["caida_intensidad"])
            fa = float(cfg.get("ensanche_max", 2.5))
            alterada = V & ~zona_desvio & ((np.nan_to_num(rb, nan=1.0) < caida) | (np.nan_to_num(ra, nan=1.0) > fa))
            for a, b in unir_segmentos(segmentos(alterada), 2):
                if b - a + 1 >= int(cfg["filas_min_intensidad"]):
                    ip = a + int(np.nanargmin(rb[a:b + 1] / np.maximum(ra[a:b + 1], 1.0)))
                    sev = max((1 - np.nanmin(rb[a:b + 1])) / max(1e-3, 1 - caida),
                              np.nanmax(ra[a:b + 1]) / fa)
                    nueva("QUIEBRE", a, b, ip, np.nan, float(sev),
                          {"brillo_relativo": float(np.nanmin(rb[a:b + 1])),
                           "ensanche": float(np.nanmax(ra[a:b + 1]))})

        # CURVATURA: la línea completa se arquea
        tolc = float(cfg["tolerancia_curvatura_px"])
        if cfg.get("tolerancia_curvatura_mm"):
            tolc = float(cfg["tolerancia_curvatura_mm"]) / esc
        if es_curva and np.isfinite(curv) and abs(curv) > tolc:
            nueva("CURVATURA", 0, n - 1, ipc, curv, abs(curv) / tolc, {"direccion": self._direccion(curv)})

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

LOCALES = {"CORTE", "SOBRESALE", "HUNDIMIENTO", "DESVIO", "ESCALON", "QUIEBRE", "MANCHA"}
# si un mismo evento junta varios tipos, se nombra por el más importante
PRIORIDAD = ["CORTE", "SOBRESALE", "HUNDIMIENTO", "DESVIO", "QUIEBRE", "ESCALON", "CURVATURA", "MANCHA"]


class SeguidorEventos:
    def __init__(self, cfg):
        self.cfg = cfg
        self.abiertos = []
        self.siguiente_id = 1
        self.n = 0  # imágenes procesadas
        self.claves_cerradas = set()
        self.uid = 0  # número único de cada evento abierto

    def _familia(self, tipo):
        return "local" if tipo in LOCALES else tipo

    def actualizar(self, t, res, frame_anotado=None, frame_crudo=None):
        """Devuelve la lista de eventos que se cierran en esta imagen."""
        margen = self.cfg["margen_union_mm"]
        self.n += 1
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
                    "continuidad_min": res["continuidad"], "n0": self.n, "uid": self.uid,
                }
                self.uid += 1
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
        t_cierre = float(self.cfg.get("tiempo_cierre_evento_s", 1.0) or 0)
        for e in self.abiertos:
            if id(e) in usados:
                # un evento se confirma si se vio en varias imágenes y en buena parte
                # del tiempo (un parpadeo de ruido no es un defecto); queda confirmado
                vida = max(1, self.n - e["n0"] + 1)
                if (e["frames"] >= int(self.cfg["frames_min_evento"])
                        and e["frames"] / vida >= float(self.cfg.get("fraccion_min_evento", 0.6))):
                    e["confirmado"] = True
            else:
                e["sin"] += 1
            # se cierra cuando lleva varias imágenes y un tiempo sin verse (así un
            # defecto que parpadea no se parte en muchos eventos)
            if e["sin"] >= self.cfg["frames_cierre_evento"] and t - e["t_fin"] >= t_cierre:
                cerrados.append(e)
            else:
                quedan.append(e)
        self.abiertos = quedan
        return [self._finalizar(e) for e in cerrados if self._confirmado(e)]

    def descartar_abiertos(self):
        """Olvida los eventos en curso (p. ej. si la cámara se movió)."""
        self.abiertos = []

    def foto(self):
        """Copia del estado, para volver atrás si después se sabe que las últimas
        imágenes no servían (la cámara se movió)."""
        return [dict(e, tipos=Counter(e["tipos"])) for e in self.abiertos], self.n

    def volver_a(self, foto):
        abiertos, n = foto
        self.abiertos = [dict(e, tipos=Counter(e["tipos"])) for e in abiertos
                         if self._clave(e) not in self.claves_cerradas]
        self.n = n

    @staticmethod
    def _clave(e):
        return e["uid"]

    def cerrar_hasta(self, t_limite):
        """La cámara se movió en 't_limite': los eventos ya confirmados que empezaron
        antes se cierran ahí (se midieron bien); los demás se olvidan."""
        out = []
        for e in self.abiertos:
            if self._confirmado(e) and e["t_inicio"] < t_limite:
                e["t_fin"] = min(e["t_fin"], t_limite)
                out.append(self._finalizar(e))
        self.abiertos = []
        return out

    def _confirmado(self, e):
        return bool(e.get("confirmado"))

    def en_curso(self):
        """Eventos abiertos que ya se confirmaron (para mostrarlos en pantalla)."""
        return [e for e in self.abiertos if self._confirmado(e)]

    def cerrar_todo(self):
        out = [self._finalizar(e) for e in self.abiertos if self._confirmado(e)]
        self.abiertos = []
        return out

    def _finalizar(self, e):
        self.claves_cerradas.add(self._clave(e))
        presentes = [t for t in PRIORIDAD if e["tipos"].get(t, 0) > 0]
        tipo = presentes[0] if presentes else e["tipos"].most_common(1)[0][0]
        e["tipo"] = tipo
        e["id"] = self.siguiente_id
        self.siguiente_id += 1
        return e


# --------------------------------------------------------------------------
# Dibujo
# --------------------------------------------------------------------------

def _texto(img, txt, org, esc, col, grosor=2):
    cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, esc, (0, 0, 0), grosor + 3, cv2.LINE_AA)
    cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, esc, col, grosor, cv2.LINE_AA)


def _caja(img, x0, y0, x1, y1, alfa=0.55):
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(img.shape[1], x1), min(img.shape[0], y1)
    if x1 > x0 and y1 > y0:
        img[y0:y1, x0:x1] = (img[y0:y1, x0:x1] * (1 - alfa)).astype(np.uint8)


def sin_acentos(txt):
    """Las fuentes de OpenCV no tienen tildes ni eñes."""
    import unicodedata
    return unicodedata.normalize("NFKD", str(txt)).encode("ascii", "ignore").decode("ascii")


def dibujar(frame, res, cal, t, info="", eventos=None, total_eventos=None):
    """Imagen anotada: zona de medición, escala en mm, línea detectada, defectos
    marcados, estado actual (arriba a la izquierda) y lista de los últimos eventos
    (arriba a la derecha)."""
    img = frame.copy()
    H, W = img.shape[:2]
    e = max(0.5, W / 1920.0)  # escala del texto según la resolución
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
        cv2.rectangle(img, (xc - 22, int(r0) - 3), (xc + 22, int(r1) + 3), col, 2)
        txt = f"{a['tipo']} {a['mm_ini']:.1f}-{a['mm_fin']:.1f} mm"
        if np.isfinite(a.get("desvio_px", np.nan)):
            txt += f" {a['desvio_px']:+.1f}px"
        _texto(img, txt, (xc + 28, int(a["fila_pico"]) + 5), 0.55 * e, col, 1)

    # --- estado actual (arriba a la izquierda) ---
    if res.get("camara_movida"):
        estado, col_e = "LA CAMARA SE MOVIO: no se mide. Q y luego RECALIBRAR.bat", (0, 0, 255)
    elif res.get("saturada"):
        estado, col_e = "IMAGEN SATURADA: demasiada luz, no se mide", (0, 200, 255)
    elif res.get("inestable"):
        estado, col_e = "CAMARA AJUSTANDO LA LUZ: espere", (0, 200, 255)
    elif not res["pieza"]:
        estado, col_e = "SIN PIEZA (no se ve la linea en la zona verde)", (200, 200, 200)
    elif res["anomalias"]:
        tipos = sorted({a["tipo"] for a in res["anomalias"]})
        estado, col_e = "DEFECTO: " + ", ".join(tipos), (0, 0, 255)
    else:
        estado, col_e = "OK: linea sin defectos", (0, 220, 0)
    l1 = f"t = {t:.3f} s"
    if res["pieza"]:
        l1 += f"   alto pieza {res['altura_pieza_mm']:.1f} mm   linea continua {100 * res['continuidad']:.0f}%"
    lineas = [(l1, (255, 255, 255)), (estado, col_e)]
    if info:
        lineas.append((sin_acentos(info), (255, 255, 255)))
    paso = int(34 * e)
    _caja(img, 0, 0, int(900 * e), paso * len(lineas) + int(14 * e))
    for i, (txt, col) in enumerate(lineas):
        _texto(img, txt, (int(10 * e), int(30 * e) + paso * i), 0.75 * e, col, 2)

    # --- eventos registrados (arriba a la derecha) ---
    if eventos is not None:
        n_tot = total_eventos if total_eventos is not None else len(eventos)
        filas_txt = [f"EVENTOS REGISTRADOS: {n_tot}"] + [sin_acentos(x) for x in eventos[-10:]]
        ancho_p = int(560 * e)
        px0 = W - ancho_p - int(10 * e)
        _caja(img, px0, 0, W, int(28 * e) * len(filas_txt) + int(16 * e))
        for i, txt in enumerate(filas_txt):
            col = (255, 255, 255) if i == 0 else (120, 200, 255)
            _texto(img, txt, (px0 + int(8 * e), int(28 * e) * (i + 1)), 0.62 * e, col, 2 if i == 0 else 1)

    # --- teclas (abajo) ---
    ayuda = "Q = terminar y abrir el informe PDF + CSV     ESPACIO = foto"
    _caja(img, 0, H - int(42 * e), int(900 * e), H)
    _texto(img, ayuda, (int(10 * e), H - int(14 * e)), 0.7 * e, (255, 255, 255), 2)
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
