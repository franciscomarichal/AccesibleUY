"""
AccesibleUY - Backend Flask
Motor de análisis de accesibilidad WCAG 2.1 para organismos estatales uruguayos.
Ley N° 19.924 / Decreto N° 406/022
"""

from flask import Flask, request, jsonify, send_from_directory, send_file, Response
from flask_cors import CORS
import asyncio
import os
import tempfile
from analyzer import run_analysis
from crawler import analizar_sitio_completo
from navigation_agent import analizar_todos_los_perfiles_navegacion
from report_generator import generar_html_reporte, generar_pdf
from tramite_agent import analizar_tramite
from agesic_data import obtener_datos_agesic

app = Flask(__name__, static_folder=".")
CORS(app)

ultimo_resultado         = {}
ultimo_resultado_crawler = {}


@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.route("/analyze", methods=["POST"])
def analyze():
    """Análisis de URL única."""
    global ultimo_resultado

    data = request.get_json()
    if not data or "url" not in data:
        return jsonify({"error": "Se requiere una URL"}), 400

    url               = data.get("url", "").strip()
    level             = data.get("level", "AAA")
    synthetic         = data.get("synthetic", False)
    selected_profiles = data.get("selected_profiles", [])
    usar_screenshots  = data.get("visual_screenshots", False)

    if not url.startswith("http"):
        url = "https://" + url

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        perfiles_para_analyzer = selected_profiles if synthetic and selected_profiles else None

        result = loop.run_until_complete(
            run_analysis(
                url, level,
                modules=[],
                selected_profiles=perfiles_para_analyzer,
                usar_screenshots=usar_screenshots
            )
        )

        if synthetic and selected_profiles:
            result["navigation_profiles"] = loop.run_until_complete(
                analizar_todos_los_perfiles_navegacion(url, usar_screenshots, selected_profiles)
            )

        loop.close()

        agesic = obtener_datos_agesic(url)
        if agesic:
            result["agesic"] = agesic

        ultimo_resultado = result
        return jsonify(result)

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": f"Error al analizar la URL: {str(e)}"}), 500


@app.route("/analyze/site", methods=["POST"])
def analyze_site():
    """Análisis de sitio completo — hasta 50 páginas, profundidad 3."""
    global ultimo_resultado_crawler

    data = request.get_json()
    if not data or "url" not in data:
        return jsonify({"error": "Se requiere una URL"}), 400

    url   = data.get("url", "").strip()
    level = data.get("level", "AAA")

    if not url.startswith("http"):
        url = "https://" + url

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        result = loop.run_until_complete(
            analizar_sitio_completo(url, level, max_paginas=50, max_profundidad=3)
        )

        loop.close()

        agesic = obtener_datos_agesic(url)
        if agesic:
            result["agesic"] = agesic

        ultimo_resultado_crawler = result
        return jsonify(result)

    except Exception as e:
        return jsonify({"error": f"Error al analizar el sitio: {str(e)}"}), 500


@app.route("/analyze/matriz/site", methods=["POST"])
def analyze_matriz_site():
    """Análisis de sitio completo para un organismo en la matriz."""
    data = request.get_json()
    if not data or "url" not in data:
        return jsonify({"error": "Se requiere una URL"}), 400

    url   = data.get("url", "").strip()
    level = data.get("level", "AAA")

    if not url.startswith("http"):
        url = "https://" + url

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(
            analizar_sitio_completo(url, level, max_paginas=50, max_profundidad=3)
        )
        loop.close()

        agesic = obtener_datos_agesic(url)
        if agesic:
            result["agesic"] = agesic

        return jsonify(result)
    except Exception as e:
        return jsonify({"error": f"Error al analizar el sitio: {str(e)}"}), 500


@app.route("/export/matriz/pdf", methods=["POST"])
def export_matriz_pdf():
    """Exporta la matriz de conformidad como PDF usando Playwright."""
    data       = request.get_json()
    organismos = data.get("organismos", [])
    modo       = data.get("modo", "URL única")

    if not organismos:
        return jsonify({"error": "No hay datos para exportar"}), 400

    try:
        import datetime

        def fmt(v):
            if v is None: return "—"
            if isinstance(v, float): return str(round(v, 1))
            return str(v)

        filas_html = ""
        for i, org in enumerate(organismos):
            bg = "#ffffff" if i % 2 == 0 else "#f7fafc"
            filas_html += f"""<tr style="background:{bg}">
                <td>{org.get('nombre','')}</td>
                <td style="text-align:center">{org.get('sigla','')}</td>
                <td>{org.get('tipo','')}</td>
                <td style="text-align:center">{fmt(org.get('score'))}{"%" if org.get('score') is not None else ""}</td>
                <td style="text-align:center">{fmt(org.get('errores'))}</td>
                <td style="text-align:center">{fmt(org.get('wcag_a'))}</td>
                <td style="text-align:center">{fmt(org.get('wcag_aa'))}</td>
                <td style="text-align:center">{fmt(org.get('agesic_a'))}</td>
                <td style="text-align:center">{fmt(org.get('agesic_aa'))}</td>
                <td style="text-align:center">{fmt(org.get('paginas'))}</td>
            </tr>"""

        html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
  body {{ font-family: Arial, sans-serif; font-size: 11px; margin: 20px; color: #2d3748; }}
  h1 {{ font-size: 18px; color: #0e1117; margin-bottom: 4px; }}
  .sub {{ font-size: 10px; color: #718096; margin-bottom: 16px; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th {{ background: #1e2535; color: white; padding: 7px 8px; text-align: left; font-size: 10px; }}
  th.center {{ text-align: center; }}
  td {{ padding: 6px 8px; border-bottom: 1px solid #e2e8f0; font-size: 10px; }}
  .nota {{ font-size: 9px; color: #718096; margin-top: 16px; line-height: 1.5; }}
</style>
</head>
<body>
  <h1>AccesibleUY — Matriz de conformidad</h1>
  <div class="sub">Modo: {modo} · Generado: {datetime.date.today().strftime('%d/%m/%Y')}</div>
  <table>
    <thead>
      <tr>
        <th>Organismo</th>
        <th class="center">Sigla</th>
        <th>Tipo</th>
        <th class="center">Score</th>
        <th class="center">Errores</th>
        <th class="center">WCAG A (AccesibleUY)</th>
        <th class="center">WCAG AA (AccesibleUY)</th>
        <th class="center">WCAG A (AGESIC)</th>
        <th class="center">WCAG AA (AGESIC)</th>
        <th class="center">Páginas</th>
      </tr>
    </thead>
    <tbody>{filas_html}</tbody>
  </table>
  <div class="nota">
    Nota: WCAG A y WCAG AA expresan errores detectados. Para modo URL única, son valores de la página principal.
    Para modo Sitio completo, son promedios por página sobre hasta 50 páginas analizadas.
    Los valores de AGESIC corresponden al Observatorio de Accesibilidad (octubre 2025).
  </div>
</body>
</html>"""

        import tempfile, asyncio
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp_path = tmp.name

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        ok = loop.run_until_complete(generar_pdf(html, tmp_path))
        loop.close()

        if not ok:
            return jsonify({"error": "Error al generar el PDF con Playwright"}), 500

        return send_file(tmp_path, mimetype="application/pdf", as_attachment=True,
                         download_name="AccesibleUY_Matriz.pdf")

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": f"Error al generar PDF: {str(e)}"}), 500


@app.route("/export/matriz/csv", methods=["POST"])
def export_matriz_csv():
    """Exporta la matriz de conformidad como CSV."""
    data       = request.get_json()
    organismos = data.get("organismos", [])

    if not organismos:
        return jsonify({"error": "No hay datos para exportar"}), 400

    def fmt(v):
        if v is None: return ""
        if isinstance(v, float): return str(round(v, 1))
        return str(v)

    def esc(v):
        return '"' + str(v).replace('"', '""') + '"'

    headers = ["Organismo", "Sigla", "Tipo", "Score (%)", "Errores totales",
               "WCAG A (AccesibleUY)", "WCAG AA (AccesibleUY)",
               "WCAG A (AGESIC)", "WCAG AA (AGESIC)", "Páginas analizadas"]

    rows = [",".join(esc(h) for h in headers)]
    for org in organismos:
        row = [
            org.get("nombre", ""),
            org.get("sigla", ""),
            org.get("tipo", ""),
            fmt(org.get("score")),
            fmt(org.get("errores")),
            fmt(org.get("wcag_a")),
            fmt(org.get("wcag_aa")),
            fmt(org.get("agesic_a")),
            fmt(org.get("agesic_aa")),
            fmt(org.get("paginas")),
        ]
        rows.append(",".join(esc(v) for v in row))

    csv_content = "\ufeff" + "\n".join(rows)  # BOM para Excel

    return Response(
        csv_content,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=AccesibleUY_Matriz.csv"}
    )


@app.route("/analyze/tramite", methods=["POST"])
def analyze_tramite():
    """Análisis de flujo de trámite — registro/creación de usuario."""
    data = request.get_json()
    if not data or "url" not in data:
        return jsonify({"error": "Se requiere una URL"}), 400

    url = data.get("url", "").strip()
    if not url.startswith("http"):
        url = "https://" + url

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(analizar_tramite(url))
        loop.close()
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": f"Error al analizar el trámite: {str(e)}"}), 500


@app.route("/report/html", methods=["GET"])
def export_html():
    if not ultimo_resultado:
        return jsonify({"error": "No hay resultados. Realizá un análisis primero."}), 400
    agesic = ultimo_resultado.get("agesic")
    html   = generar_html_reporte(ultimo_resultado, agesic)
    return Response(html, mimetype="text/html",
                    headers={"Content-Disposition": "attachment; filename=reporte_accesibilidad.html"})


@app.route("/report/pdf", methods=["GET"])
def export_pdf():
    if not ultimo_resultado:
        return jsonify({"error": "No hay resultados. Realizá un análisis primero."}), 400
    agesic = ultimo_resultado.get("agesic")
    html   = generar_html_reporte(ultimo_resultado, agesic)
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp_path = tmp.name
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    ok = loop.run_until_complete(generar_pdf(html, tmp_path))
    loop.close()
    if not ok:
        return jsonify({"error": "Error al generar el PDF"}), 500
    return send_file(tmp_path, mimetype="application/pdf", as_attachment=True,
                     download_name="reporte_accesibilidad.pdf")


if __name__ == "__main__":
    print("=" * 50)
    print("  AccesibleUY — Backend iniciado")
    print("  Abrí: http://127.0.0.1:8080")
    print("=" * 50)
    app.run(debug=False, host="0.0.0.0", port=8080)
