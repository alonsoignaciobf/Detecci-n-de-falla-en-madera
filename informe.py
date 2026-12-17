"""
Genera el informe PDF de una sesión a partir de sus archivos (eventos.csv,
serie.csv, resumen.json e imágenes).

Uso independiente (por ejemplo para regenerar un informe):
    python informe.py sesiones/sesion_20261216_160000
"""
import json
import math
import os
import sys

from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from registro import leer_csv

NOMBRES = {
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
COLOR_TIPO = {
    "CORTE": colors.HexColor("#d62728"),
    "QUIEBRE": colors.HexColor("#e377c2"),
    "DESVIO": colors.HexColor("#ff7f0e"),
    "SOBRESALE": colors.HexColor("#ff7f0e"),
    "HUNDIMIENTO": colors.HexColor("#9467bd"),
    "ESCALON": colors.HexColor("#bcbd22"),
    "CURVATURA": colors.HexColor("#1f77b4"),
    "MANCHA": colors.HexColor("#7f7f7f"),
    "ENTRA_PIEZA": colors.HexColor("#2ca02c"),
    "SALE_PIEZA": colors.HexColor("#2ca02c"),
}


def _n(v, dec=1, suf=""):
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "-"
    if isinstance(v, (int, float)):
        return f"{v:.{dec}f}{suf}".replace(".", ",")
    return str(v)


def _grafico(serie, eventos, ancho, alto, clave, titulo, unidad, absoluto=False):
    d = Drawing(ancho, alto)
    m_izq, m_inf, m_sup = 42, 22, 16
    W, H = ancho - m_izq - 8, alto - m_inf - m_sup
    d.add(String(m_izq, alto - 11, titulo, fontSize=9, fontName="Helvetica-Bold"))
    pts = [(r["t_s"], r.get(clave)) for r in serie if r.get("t_s") is not None]
    if not pts:
        d.add(String(m_izq + 10, m_inf + H / 2, "Sin datos", fontSize=9))
        return d
    t0 = min(p[0] for p in pts)
    t1 = max(p[0] for p in pts)
    if t1 <= t0:
        t1 = t0 + 1
    vals = [abs(v) if (absoluto and v is not None) else v for _, v in pts]
    vv = [v for v in vals if v is not None and math.isfinite(v)]
    vmin = 0.0 if absoluto else (min(vv) if vv else 0.0)
    vmax = max(vv) if vv else 1.0
    if clave == "continuidad_pct":
        vmin, vmax = 0.0, 100.0
    if vmax - vmin < 1e-6:
        vmax = vmin + 1.0
    vmax += 0.08 * (vmax - vmin)

    def X(t):
        return m_izq + (t - t0) / (t1 - t0) * W

    def Y(v):
        return m_inf + (v - vmin) / (vmax - vmin) * H

    d.add(Rect(m_izq, m_inf, W, H, fillColor=colors.HexColor("#fafafa"), strokeColor=colors.HexColor("#cccccc"), strokeWidth=0.5))
    for e in eventos:
        if e.get("tipo") in ("ENTRA_PIEZA", "SALE_PIEZA"):
            continue
        xa, xb = X(e["t_inicio_s"]), X(e["t_fin_s"])
        col = COLOR_TIPO.get(e["tipo"], colors.red)
        d.add(Rect(xa, m_inf, max(0.8, xb - xa), H, fillColor=col, fillOpacity=0.18, strokeColor=None))
        d.add(String(xa + 1, m_inf + H - 8, str(e["id"]), fontSize=6, fillColor=col))
    for i in range(5):
        v = vmin + i * (vmax - vmin) / 4
        y = Y(v)
        d.add(Line(m_izq - 3, y, m_izq, y, strokeWidth=0.5))
        d.add(String(m_izq - 5, y - 3, _n(v, 1), fontSize=6, textAnchor="end"))
    for i in range(6):
        t = t0 + i * (t1 - t0) / 5
        x = X(t)
        d.add(Line(x, m_inf - 3, x, m_inf, strokeWidth=0.5))
        d.add(String(x, m_inf - 11, _n(t, 1, " s"), fontSize=6, textAnchor="middle"))
    tramo = []
    for (t, _), v in zip(pts, vals):
        if v is None or not math.isfinite(v):
            if len(tramo) > 1:
                d.add(PolyLine(tramo, strokeColor=colors.HexColor("#1f4e79"), strokeWidth=0.7))
            tramo = []
            continue
        tramo += [X(t), Y(min(v, vmax))]
    if len(tramo) > 3:
        d.add(PolyLine(tramo, strokeColor=colors.HexColor("#1f4e79"), strokeWidth=0.7))
    d.add(String(4, m_inf + H / 2, unidad, fontSize=7))
    return d


def generar_pdf(carpeta, salida=None):
    with open(os.path.join(carpeta, "resumen.json"), "r", encoding="utf-8") as f:
        res = json.load(f)
    eventos = leer_csv(os.path.join(carpeta, "eventos.csv"))
    serie = leer_csv(os.path.join(carpeta, "serie.csv"))
    salida = salida or os.path.join(carpeta, "informe.pdf")

    est = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=est["Title"], fontSize=17, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=est["Heading2"], fontSize=12, spaceBefore=8, spaceAfter=4)
    p = ParagraphStyle("p", parent=est["BodyText"], fontSize=8.5, leading=11)
    peq = ParagraphStyle("peq", parent=p, fontSize=7, leading=9)

    doc = SimpleDocTemplate(salida, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.4 * cm, bottomMargin=1.4 * cm,
                            title="Informe de inspección láser de madera")
    ancho = A4[0] - 3 * cm
    h = []
    h.append(Paragraph("Informe de inspección láser de madera", h1))
    h.append(Paragraph(f"Sesión <b>{os.path.basename(os.path.abspath(carpeta))}</b>", p))
    if res.get("frames_camara_movida"):
        h.append(Paragraph("<font color='#d62728'>La cámara se movió durante la medición: esas imágenes no "
                           "se midieron. Hay que calibrar de nuevo (RECALIBRAR.bat).</font>", p))
    if res.get("terminada") is False:
        h.append(Paragraph("<font color='#d62728'>El programa se cerró sin presionar Q: este informe "
                           "incluye lo medido hasta el último segundo guardado.</font>", p))
    h.append(Spacer(1, 6))

    estilo_tabla = TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#bbbbbb")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ])

    datos = [
        ["Dato", "Valor"],
        ["Inicio (t = 0 s)", res.get("inicio", "-")],
        ["Fin", res.get("fin", "-")],
        ["Duración", _n(res.get("duracion_s"), 3, " s")],
        ["Fuente de imagen", str(res.get("fuente", "-"))],
        ["Imágenes analizadas", str(res.get("frames", "-"))],
        ["Imágenes perdidas (no alcanzó a analizarlas)", str(res.get("frames_perdidos", 0))],
        ["Imágenes no medidas por exceso de luz / cámara ajustando la luz",
         f"{res.get('frames_saturados', 0)} / {res.get('frames_ajustando_luz', 0)}"],
        ["Imágenes no medidas porque la cámara se movió", str(res.get("frames_camara_movida", 0))],
        ["Imágenes por segundo (promedio)", _n(res.get("fps_medio"), 1)],
        ["Resolución de tiempo (período medio entre imágenes)", _n(res.get("periodo_medio_ms"), 1, " ms")],
        ["Período máximo entre imágenes", _n(res.get("periodo_max_ms"), 1, " ms")],
        ["Escala vertical (mm por píxel)", f"{_n(res.get('mm_por_px_min'), 3)} a {_n(res.get('mm_por_px_max'), 3)}"],
        ["Error de calibración de altura (máx. en puntos patrón)", _n(res.get("error_cal_mm"), 2, " mm")],
        ["Profundidad calibrada", "sí (" + _n(res.get("mm_por_px_profundidad"), 3) + " mm/px)" if res.get("mm_por_px_profundidad") else "no (desvíos en mm de imagen)"],
        ["Tolerancia desvío / quiebre / curvatura",
         f"{_n(res.get('tolerancia_desvio_px'), 1)} px / {_n(res.get('quiebre_px'), 1)} px / {_n(res.get('tolerancia_curvatura_px'), 1)} px"],
        ["Corte mínimo registrado", _n(res.get("hueco_min_mm"), 1, " mm")],
    ]
    t = Table(datos, colWidths=[ancho * 0.48, ancho * 0.52])
    t.setStyle(estilo_tabla)
    h.append(t)

    # Resumen por tipo
    h.append(Paragraph("Resumen de eventos", h2))
    defectos = [e for e in eventos if e.get("tipo") not in ("ENTRA_PIEZA", "SALE_PIEZA")]
    piezas = [e for e in eventos if e.get("tipo") in ("ENTRA_PIEZA", "SALE_PIEZA")]
    if defectos:
        filas = [["Tipo", "Cantidad", "Primero (s)", "Último (s)", "Mayor desvío (mm)", "Mayor largo (mm)"]]
        for tipo in NOMBRES:
            ev = [e for e in defectos if e["tipo"] == tipo]
            if not ev:
                continue
            dm = [abs(e["desvio_mm"]) for e in ev if isinstance(e.get("desvio_mm"), (int, float))]
            lm = [e["largo_mm"] for e in ev if isinstance(e.get("largo_mm"), (int, float))]
            filas.append([NOMBRES[tipo], str(len(ev)), _n(min(e["t_inicio_s"] for e in ev), 3),
                          _n(max(e["t_inicio_s"] for e in ev), 3), _n(max(dm), 2) if dm else "-",
                          _n(max(lm), 1) if lm else "-"])
        filas.append(["Total", str(len(defectos)), "", "", "", ""])
        t = Table(filas, colWidths=[ancho * 0.34, ancho * 0.1, ancho * 0.13, ancho * 0.13, ancho * 0.15, ancho * 0.15])
        t.setStyle(estilo_tabla)
        h.append(t)
    else:
        h.append(Paragraph("No se detectaron cortes, sobresalientes ni curvaturas fuera de tolerancia.", p))
    if piezas:
        txt = ", ".join(f"{NOMBRES[e['tipo']].lower()} en t = {_n(e['t_inicio_s'], 3)} s" for e in piezas)
        h.append(Spacer(1, 4))
        h.append(Paragraph("Paso de piezas: " + txt + ".", peq))

    # Gráficos
    h.append(Paragraph("Evolución en el tiempo", h2))
    h.append(_grafico(serie, defectos, ancho, 120, "max_desvio_mm", "Mayor desvío de la línea respecto a la línea sana (valor absoluto)", "mm", absoluto=True))
    h.append(Spacer(1, 4))
    h.append(_grafico(serie, defectos, ancho, 100, "continuidad_pct", "Continuidad de la línea láser sobre la pieza", "%"))
    h.append(Spacer(1, 4))
    h.append(_grafico(serie, defectos, ancho, 100, "altura_pieza_mm", "Altura medida de la pieza sobre la base", "mm"))
    h.append(Paragraph("Las franjas de color marcan cada evento con su número.", peq))

    # Tabla de eventos
    h.append(PageBreak())
    h.append(Paragraph("Registro de eventos", h2))
    if eventos:
        filas = [["#", "Tipo", "Inicio (s)", "Fin (s)", "Dur. (s)", "Hora", "Altura (mm)", "Pico (mm)", "Desvío\n(mm)", "Prof.\n(mm)", "Cont.\n%"]]
        for e in eventos:
            alt = f"{_n(e.get('altura_ini_mm'), 1)} - {_n(e.get('altura_fin_mm'), 1)}" if e.get("altura_ini_mm") is not None else "-"
            filas.append([str(e["id"]), e["tipo"], _n(e["t_inicio_s"], 3), _n(e.get("t_fin_s"), 3),
                          _n(e.get("duracion_s"), 3), str(e.get("hora_inicio") or "-")[-12:], alt,
                          _n(e.get("altura_pico_mm"), 1), _n(e.get("desvio_mm"), 2),
                          _n(e.get("profundidad_mm"), 2), _n(e.get("continuidad_min_pct"), 0)])
        cw = [0.04, 0.14, 0.09, 0.09, 0.08, 0.12, 0.14, 0.08, 0.08, 0.07, 0.07]
        t = Table(filas, colWidths=[ancho * c for c in cw], repeatRows=1)
        st = TableStyle(estilo_tabla.getCommands())
        for i, e in enumerate(eventos, start=1):
            st.add("TEXTCOLOR", (1, i), (1, i), COLOR_TIPO.get(e["tipo"], colors.black))
        t.setStyle(st)
        h.append(t)
    else:
        h.append(Paragraph("Sin eventos.", p))

    # Detalle con imágenes
    con_img = [e for e in defectos if e.get("imagen") and os.path.exists(os.path.join(carpeta, e["imagen"]))]
    if con_img:
        h.append(PageBreak())
        h.append(Paragraph("Detalle de eventos (imagen en el instante de mayor severidad)", h2))
        for e in con_img:
            ruta = os.path.join(carpeta, e["imagen"])
            try:
                from reportlab.lib.utils import ImageReader
                iw, ih = ImageReader(ruta).getSize()
            except Exception:
                continue
            w = ancho * 0.70
            img = Image(ruta, width=w, height=w * ih / iw)
            info = [
                f"<b>Evento {e['id']}: {NOMBRES.get(e['tipo'], e['tipo'])}</b>",
                f"Inicio: <b>{_n(e['t_inicio_s'], 3)} s</b>",
                f"Fin (última imagen con el defecto): {_n(e.get('t_fin_s'), 3)} s",
                f"Duración: {_n(e.get('duracion_s'), 3)} s",
                f"Pico: {_n(e.get('t_pico_s'), 3)} s",
                f"Hora: {e.get('hora_pico') or '-'}",
                f"Altura: <b>{_n(e.get('altura_ini_mm'), 1)} a {_n(e.get('altura_fin_mm'), 1)} mm</b>",
                f"Altura del pico: {_n(e.get('altura_pico_mm'), 1)} mm",
                f"Largo afectado: {_n(e.get('largo_mm'), 1)} mm",
                f"Desvío: {_n(e.get('desvio_px'), 2)} px = {_n(e.get('desvio_mm'), 2)} mm",
                f"Profundidad: {_n(e.get('profundidad_mm'), 2)} mm",
                f"Dirección: {e.get('direccion') or '-'}",
                f"Continuidad mínima: {_n(e.get('continuidad_min_pct'), 0)} %",
                f"Imágenes con el defecto: {e.get('frames', '-')}",
            ]
            if e.get("posicion_cinta_mm") is not None:
                info.append(f"Posición en cinta: {_n(e.get('posicion_cinta_mm'), 0)} mm")
            col = [Paragraph(s, peq) for s in info]
            t = Table([[img, col]], colWidths=[w + 6, ancho - w - 6])
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("BOX", (0, 0), (-1, -1), 0.4, COLOR_TIPO.get(e["tipo"], colors.grey))]))
            h.append(KeepTogether([t, Spacer(1, 8)]))

    h.append(Spacer(1, 10))
    h.append(Paragraph(
        "Notas: los tiempos se miden desde el inicio del programa con el reloj de alta resolución del "
        "computador, en el momento en que llega cada imagen; su resolución es el período entre imágenes "
        "indicado arriba. Las alturas se miden sobre la base (línea láser horizontal = 0 mm) con la "
        "calibración de la sesión. El desvío es el desplazamiento de la línea láser respecto a la línea "
        "sana ajustada en esa misma imagen.", peq))

    def pie(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawRightString(A4[0] - 1.5 * cm, 0.8 * cm, f"Página {doc_.page}")
        canvas.drawString(1.5 * cm, 0.8 * cm, "Inspección láser de madera")
        canvas.restoreState()

    doc.build(h, onFirstPage=pie, onLaterPages=pie)
    return salida


def sesiones_sin_informe(carpeta_sesiones, maximo=5):
    """Sesiones (las más recientes primero) que tienen datos pero no informe.pdf,
    por ejemplo porque se cerró la ventana negra o se apagó el PC sin presionar Q."""
    if not os.path.isdir(carpeta_sesiones):
        return []
    out = []
    for nombre in sorted(os.listdir(carpeta_sesiones), reverse=True):
        c = os.path.join(carpeta_sesiones, nombre)
        if (os.path.isfile(os.path.join(c, "eventos.csv")) and os.path.isfile(os.path.join(c, "resumen.json"))
                and not os.path.isfile(os.path.join(c, "informe.pdf"))):
            out.append(c)
        if len(out) >= maximo:
            break
    return out


if __name__ == "__main__":
    # sin argumentos: informe de la última sesión
    if len(sys.argv) >= 2:
        carpeta = sys.argv[1]
    else:
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sesiones")
        todas = sorted(d for d in os.listdir(base) if d.startswith("sesion_")) if os.path.isdir(base) else []
        if not todas:
            print("No hay sesiones.")
            sys.exit(1)
        carpeta = os.path.join(base, todas[-1])
    ruta = generar_pdf(carpeta)
    print("Informe:", ruta)
    if hasattr(os, "startfile"):
        os.startfile(ruta)
