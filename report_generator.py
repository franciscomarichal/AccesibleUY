"""
report_generator.py — Generador de reportes HTML y PDF
Genera un reporte standalone con resumen ejecutivo, comparación AGESIC,
hallazgos técnicos y resultados del agente navegador.
"""

import asyncio
from datetime import datetime
from playwright.async_api import async_playwright


def generar_html_reporte(data: dict, agesic: dict | None = None) -> str:
    url          = data.get("url", "")
    score        = data.get("score", 0)
    stats        = data.get("stats", {})
    findings     = data.get("findings", [])
    perfiles     = data.get("perfiles", [])
    nav_profiles = data.get("navigation_profiles", [])
    metricas     = data.get("metricas_agesic", {})
    fecha        = datetime.now().strftime("%d/%m/%Y %H:%M")

    score_nota = ""
    if data.get("modo") == "sitio_completo":
        _t = stats.get("total", 0)
        score_nota = (f'<p style="font-size:11px;color:#64748b;margin-top:10px;">Puntuación = superados ÷ (errores + advertencias + superados) = '
                      f'{stats.get("passed", 0)} ÷ {_t}. Cada cifra cuenta una regla en una página, sumada sobre las '
                      f'{data.get("paginas_analizadas", "N")} páginas analizadas (no son elementos afectados; esos se comparan con AGESIC más abajo).</p>')

    errores  = stats.get("errors", 0)
    warnings = stats.get("warnings", 0)
    passed   = stats.get("passed", 0)
    total    = stats.get("total", 0)

    if score >= 75:
        score_color  = "#22c55e"
        cumplimiento = "El sitio presenta un nivel de cumplimiento aceptable respecto a los requisitos de la Ley N° 19.924 y el Decreto N° 406/022."
    elif score >= 50:
        score_color  = "#f59e0b"
        cumplimiento = "El sitio presenta un nivel de cumplimiento parcial. Se requieren mejoras para cumplir con los requisitos de la Ley N° 19.924 y el Decreto N° 406/022."
    else:
        score_color  = "#ef4444"
        cumplimiento = "El sitio no cumple con los requisitos mínimos de accesibilidad digital establecidos por la Ley N° 19.924 y el Decreto N° 406/022."

    # Tabla comparación AGESIC
    # Los valores de AGESIC son enteros (cantidad de errores) y se muestran con
    # "." como separador de miles, igual que en el CSV del Observatorio.
    def fmt(val):
        if val is None:
            return "—"
        try:
            f = float(val)
        except (TypeError, ValueError):
            return str(val)
        if f == int(f):
            return f"{int(f):,}".replace(",", ".")
        return f"{f:.1f}".replace(".", ",")

    modo_sitio = data.get("modo") == "sitio_completo"
    paginas_n  = data.get("paginas_analizadas")

    agesic_html = ""
    if metricas:
        our_a  = metricas.get("wcag_a")
        our_aa = metricas.get("wcag_aa")
        our_h  = metricas.get("html")
        our_c  = metricas.get("css")

        their_a  = fmt(agesic.get("wcag_a"))  if agesic else "N/D"
        their_aa = fmt(agesic.get("wcag_aa")) if agesic else "N/D"
        their_h  = fmt(agesic.get("html"))    if agesic else "N/D"
        their_c  = fmt(agesic.get("css"))     if agesic else "N/D"
        their_fecha = agesic.get("fecha", "—") if agesic else "—"
        their_org   = agesic.get("organismo", "Organismo no identificado") if agesic else "Organismo no identificado"

        if modo_sitio:
            def prom(v, n):
                return f"{v / n:.1f}".replace(".", ",") if isinstance(v, (int, float)) and n else "—"
            def est(v):
                return ("≈ " + f"{v / 500:.1f}".replace(".", ",")) if isinstance(v, (int, float)) else "N/D"
            n = paginas_n or 0
            ag_a_v  = agesic.get("wcag_a")  if agesic else None
            ag_aa_v = agesic.get("wcag_aa") if agesic else None
            filas = f"<tr><td>Errores WCAG A (total)</td><td>{fmt(our_a)}</td><td>{their_a}</td></tr>"
            filas += f"<tr><td>Errores WCAG A por página</td><td>{prom(our_a, n)}</td><td>{est(ag_a_v)} (*)</td></tr>"
            if our_aa is not None:
                filas += f"<tr><td>Errores WCAG AA (total)</td><td>{fmt(our_aa)}</td><td>{their_aa}</td></tr>"
                filas += f"<tr><td>Errores WCAG AA por página</td><td>{prom(our_aa, n)}</td><td>{est(ag_aa_v)} (*)</td></tr>"
            filas += f"<tr><td>Páginas analizadas</td><td>{fmt(paginas_n) if paginas_n is not None else 'N/D'}</td><td>hasta 500</td></tr>"
            nota = (
                f"AccesibleUY: cantidad total de errores (elementos afectados) detectados con axe-core sobre "
                f"{fmt(paginas_n) if paginas_n is not None else 'N'} páginas del sitio (hasta 50, profundidad 3). "
                f"AGESIC: cantidad de errores sobre hasta 500 páginas ({their_fecha}). "
                f"(*) AGESIC no publica cuántas páginas analizó en cada sitio: el valor por página es el total dividido 500 "
                f"y es una ESTIMACIÓN que supone 500 páginas (si analizó menos, el promedio real es mayor). "
                f"Los totales no son equivalentes por la diferencia de muestra y de herramienta; sirven como referencia de contexto. "
                f"No se comparan HTML ni CSS."
            )
        else:
            filas = (
                f"<tr><td>Errores WCAG A</td><td>{fmt(our_a) if our_a is not None else '—'}</td><td>{their_a}</td></tr>"
                f"<tr><td>Errores WCAG AA</td><td>{fmt(our_aa) if our_aa is not None else '—'}</td><td>{their_aa}</td></tr>"
                f"<tr><td>Errores HTML</td><td>{fmt(our_h) if our_h is not None else 'No medido'}</td><td>{their_h}</td></tr>"
                f"<tr><td>Errores CSS</td><td>{fmt(our_c) if our_c is not None else 'No medido'}</td><td>{their_c}</td></tr>"
            )
            nota = (
                "AccesibleUY analiza la página indicada. AGESIC informa la cantidad total de errores sobre hasta "
                "500 páginas del sitio. Los valores no son directamente comparables pero sirven como referencia de contexto."
            )

        agesic_html = f"""
        <div class="section">
          <div class="section-title">Comparación con Observatorio AGESIC</div>
          <p style="font-size:12px;color:#64748b;margin-bottom:14px;">{their_org} · Datos AGESIC: {their_fecha}</p>
          <table class="comparison-table">
            <thead>
              <tr>
                <th>Dimensión</th>
                <th style="color:#16a34a;">AccesibleUY</th>
                <th style="color:#2563eb;">AGESIC</th>
              </tr>
            </thead>
            <tbody>
              {filas}
            </tbody>
          </table>
          <p style="font-size:11px;color:#94a3b8;font-style:italic;margin-top:10px;">
            {nota}
          </p>
        </div>"""

    # Hallazgos
    def render_findings(items, tipo):
        if not items: return ""
        iconos = {"error": "✕", "warning": "⚠", "passed": "✓"}
        html   = ""
        for f in items:
            link = f.get("wcag_link") or f.get("link") or ""
            link_html = f'<a href="{link}" class="finding-link">Ver WCAG →</a>' if link else ""
            html += f"""
            <div class="finding finding-{tipo}">
              <div class="finding-icon finding-icon-{tipo}">{iconos[tipo]}</div>
              <div class="finding-content">
                <div class="finding-code">{f.get('code','')}</div>
                <div class="finding-title">{f.get('title','')}</div>
                <div class="finding-desc">{f.get('desc','')}</div>
              </div>
              <div>{link_html}</div>
            </div>"""
        return html

    err_f  = [f for f in findings if f.get("type") == "error"]
    warn_f = [f for f in findings if f.get("type") == "warning"]
    pass_f = [f for f in findings if f.get("type") == "passed"]

    findings_html = ""
    if err_f:  findings_html += f'<div class="group-title">Errores ({len(err_f)})</div>'  + render_findings(err_f,  "error")
    if warn_f: findings_html += f'<div class="group-title">Advertencias ({len(warn_f)})</div>' + render_findings(warn_f, "warning")
    if pass_f: findings_html += f'<div class="group-title">Superados ({len(pass_f)})</div>'    + render_findings(pass_f, "passed")

    # Perfiles WCAG
    perfiles_html = ""
    for perfil in perfiles:
        pf = perfil.get("findings", [])
        pe = [f for f in pf if f.get("type") == "error"]
        pw = [f for f in pf if f.get("type") == "warning"]
        pp = [f for f in pf if f.get("type") == "passed"]
        perfiles_html += f"""
        <div class="accordion">
          <div class="accordion-header" onclick="toggleAcc(this)">
            <span>{perfil['perfil']['nombre']}</span>
            <span class="acc-stats">
              <span class="badge badge-e">{len(pe)} err.</span>
              <span class="badge badge-w">{len(pw)} adv.</span>
              <span class="badge badge-p">{len(pp)} ok</span>
            </span>
            <span class="acc-arrow">▾</span>
          </div>
          <div class="accordion-body">
            {render_findings(pe,'error')}{render_findings(pw,'warning')}{render_findings(pp,'passed')}
          </div>
        </div>"""

    # Agente navegador
    nav_html = ""
    for np in nav_profiles:
        tareas      = np.get("tareas", [])
        completadas = sum(1 for t in tareas if t.get("completada"))
        tareas_html = ""
        for tarea in tareas:
            barr = "".join(f'<div class="barrera">→ {b}</div>' for b in tarea.get("barreras", []))
            tareas_html += f"""
            <div class="tarea">
              <div class="tarea-hdr">
                <span class="tarea-st {'t-ok' if tarea.get('completada') else 't-fail'}">{'✓' if tarea.get('completada') else '✕'}</span>
                <span class="tarea-nm">{tarea.get('tarea','')}</span>
              </div>
              {f'<div class="tarea-narr">{tarea["narrativa"]}</div>' if tarea.get("narrativa") else ""}
              {barr}
            </div>"""

        nav_html += f"""
        <div class="accordion">
          <div class="accordion-header" onclick="toggleAcc(this)">
            <span>{np['nombre']}</span>
            <span class="acc-stats">
              <span class="badge badge-p">{completadas}/{len(tareas)} tareas</span>
              <span class="badge" style="background:#dbeafe;color:#1d4ed8;">{np.get('modo','dom').upper()}</span>
            </span>
            <span class="acc-arrow">▾</span>
          </div>
          <div class="accordion-body">{tareas_html}</div>
        </div>"""

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Reporte AccesibleUY — {url}</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0;}}
  body{{font-family:'Segoe UI',Arial,sans-serif;background:#f8fafc;color:#1e293b;font-size:14px;line-height:1.6;}}
  .header{{background:#0e1117;color:white;padding:28px 40px;}}
  .header-top{{display:flex;justify-content:space-between;align-items:flex-start;}}
  .logo{{font-size:26px;font-weight:700;color:#4ade9a;}}
  .logo span{{color:white;}}
  .meta{{text-align:right;font-size:12px;color:#7c8ba1;}}
  .header-url{{margin-top:10px;font-size:12px;color:#94a3b8;font-family:monospace;}}
  .header-tags{{display:flex;gap:6px;margin-top:10px;flex-wrap:wrap;}}
  .header-tag{{background:#1e2535;border:1px solid #2a3247;color:#7c8ba1;font-size:10px;padding:2px 8px;border-radius:100px;}}
  .container{{max-width:900px;margin:0 auto;padding:28px 20px;}}
  .section{{background:white;border:1px solid #e2e8f0;border-radius:10px;padding:24px;margin-bottom:18px;}}
  .section-title{{font-size:15px;font-weight:700;color:#0f172a;margin-bottom:18px;padding-bottom:10px;border-bottom:2px solid #f1f5f9;}}
  .score-row{{display:flex;align-items:center;gap:28px;flex-wrap:wrap;}}
  .score-num{{font-size:60px;font-weight:800;color:{score_color};line-height:1;}}
  .score-lbl{{font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.1em;margin-top:3px;}}
  .stats{{display:flex;gap:16px;flex:1;flex-wrap:wrap;}}
  .stat{{flex:1;min-width:90px;text-align:center;padding:14px;background:#f8fafc;border-radius:8px;border:1px solid #e2e8f0;}}
  .stat-n{{font-size:32px;font-weight:700;line-height:1;margin-bottom:3px;}}
  .stat-n.e{{color:#ef4444;}}.stat-n.w{{color:#f59e0b;}}.stat-n.p{{color:#22c55e;}}.stat-n.t{{color:#64748b;}}
  .stat-l{{font-size:10px;color:#94a3b8;text-transform:uppercase;letter-spacing:.08em;}}
  .cumpl{{margin-top:16px;padding:12px 16px;background:#f8fafc;border-radius:8px;border-left:4px solid {score_color};font-size:13px;color:#475569;}}
  .comparison-table{{width:100%;border-collapse:collapse;font-size:13px;}}
  .comparison-table th{{background:#f1f5f9;padding:10px 14px;text-align:left;font-weight:600;color:#475569;border-bottom:2px solid #e2e8f0;}}
  .comparison-table td{{padding:10px 14px;border-bottom:1px solid #f1f5f9;}}
  .comparison-table tr:last-child td{{border-bottom:none;}}
  .comparison-table tr:hover td{{background:#f8fafc;}}
  .accordion{{border:1px solid #e2e8f0;border-radius:8px;margin-bottom:8px;overflow:hidden;}}
  .accordion-header{{display:flex;align-items:center;justify-content:space-between;padding:13px 16px;cursor:pointer;background:#f8fafc;user-select:none;gap:10px;}}
  .accordion-header:hover{{background:#f1f5f9;}}
  .accordion-header>span:first-child{{font-weight:600;font-size:13px;flex:1;}}
  .acc-stats{{display:flex;gap:5px;align-items:center;flex-shrink:0;}}
  .acc-arrow{{color:#94a3b8;font-size:11px;flex-shrink:0;transition:transform .2s;}}
  .accordion.open .acc-arrow{{transform:rotate(180deg);}}
  .accordion-body{{display:none;padding:14px;border-top:1px solid #e2e8f0;}}
  .accordion.open .accordion-body{{display:block;}}
  .badge{{font-size:10px;padding:2px 7px;border-radius:4px;font-weight:500;}}
  .badge-e{{background:#fee2e2;color:#dc2626;}}.badge-w{{background:#fef3c7;color:#d97706;}}.badge-p{{background:#dcfce7;color:#16a34a;}}
  .group-title{{font-size:11px;text-transform:uppercase;letter-spacing:.1em;color:#94a3b8;margin:14px 0 6px;font-weight:600;}}
  .finding{{display:grid;grid-template-columns:auto 1fr auto;gap:10px;padding:11px 13px;border-radius:6px;border:1px solid #e2e8f0;margin-bottom:5px;align-items:start;}}
  .finding-error{{border-left:3px solid #ef4444;}}.finding-warning{{border-left:3px solid #f59e0b;}}.finding-passed{{border-left:3px solid #22c55e;}}
  .finding-icon{{width:22px;height:22px;border-radius:5px;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;flex-shrink:0;margin-top:2px;}}
  .finding-icon-error{{background:#fee2e2;color:#dc2626;}}.finding-icon-warning{{background:#fef3c7;color:#d97706;}}.finding-icon-passed{{background:#dcfce7;color:#16a34a;}}
  .finding-code{{font-size:10px;color:#94a3b8;margin-bottom:2px;font-family:monospace;}}
  .finding-title{{font-size:12px;font-weight:500;color:#0f172a;margin-bottom:2px;}}
  .finding-desc{{font-size:11px;color:#64748b;}}
  .finding-link{{font-size:10px;color:#3b82f6;text-decoration:none;padding:2px 6px;border:1px solid #bfdbfe;border-radius:3px;white-space:nowrap;}}
  .tarea{{background:#f8fafc;border-radius:6px;padding:11px 13px;margin-bottom:8px;border:1px solid #e2e8f0;}}
  .tarea-hdr{{display:flex;align-items:center;gap:8px;margin-bottom:6px;}}
  .tarea-st{{width:18px;height:18px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;flex-shrink:0;}}
  .t-ok{{background:#dcfce7;color:#16a34a;}}.t-fail{{background:#fee2e2;color:#dc2626;}}
  .tarea-nm{{font-size:12px;font-weight:600;}}
  .tarea-narr{{font-size:11px;color:#64748b;padding:7px 10px;background:white;border-radius:4px;border-left:3px solid #e2e8f0;margin-bottom:6px;}}
  .barrera{{font-size:11px;color:#64748b;padding:2px 0 2px 12px;position:relative;}}
  .barrera::before{{content:'→';position:absolute;left:0;color:#ef4444;font-size:10px;}}
  .footer{{text-align:center;padding:20px;color:#94a3b8;font-size:11px;border-top:1px solid #e2e8f0;margin-top:6px;}}
  @media print{{body{{background:white;}}.accordion-body{{display:block!important;}}.acc-arrow{{display:none;}}.section{{break-inside:avoid;}}}}
</style>
</head>
<body>
<div class="header">
  <div class="header-top">
    <div>
      <div class="logo"><span>Accesible</span>UY</div>
      <div class="header-url">🔗 {url}</div>
      <div class="header-tags">
        <span class="header-tag">WCAG 2.1</span>
        <span class="header-tag">Ley N° 19.924</span>
        <span class="header-tag">Decreto N° 406/022</span>
      </div>
    </div>
    <div class="meta">
      <div>Fecha del análisis</div>
      <div style="color:white;font-size:14px;margin-top:3px;">{fecha}</div>
    </div>
  </div>
</div>

<div class="container">

  <div class="section">
    <div class="section-title">Resumen ejecutivo</div>
    <div class="score-row">
      <div>
        <div class="score-num">{score}%</div>
        <div class="score-lbl">Puntuación</div>
      </div>
      <div class="stats">
        <div class="stat"><div class="stat-n e">{errores}</div><div class="stat-l">Errores</div></div>
        <div class="stat"><div class="stat-n w">{warnings}</div><div class="stat-l">Advertencias</div></div>
        <div class="stat"><div class="stat-n p">{passed}</div><div class="stat-l">Superados</div></div>
        <div class="stat"><div class="stat-n t">{total}</div><div class="stat-l">Total</div></div>
      </div>
    </div>
    <div class="cumpl">{cumplimiento}</div>
    {score_nota}
  </div>

  {agesic_html}

  <div class="section">
    <div class="section-title">Hallazgos técnicos WCAG 2.1</div>
    <div class="accordion open">
      <div class="accordion-header" onclick="toggleAcc(this)">
        <span>Ver detalle completo</span>
        <span class="acc-stats">
          <span class="badge badge-e">{len(err_f)} err.</span>
          <span class="badge badge-w">{len(warn_f)} adv.</span>
          <span class="badge badge-p">{len(pass_f)} ok</span>
        </span>
        <span class="acc-arrow">▾</span>
      </div>
      <div class="accordion-body" style="display:block;">{findings_html}</div>
    </div>
  </div>

  {'<div class="section"><div class="section-title">Análisis por perfil de discapacidad (WCAG)</div>' + perfiles_html + '</div>' if perfiles else ''}

  {'<div class="section"><div class="section-title">Resultados del agente navegador</div><p style="font-size:12px;color:#94a3b8;margin-bottom:14px;">Interpretación asistida por IA basada en el análisis del DOM y capturas de pantalla según el perfil.</p>' + nav_html + '</div>' if nav_profiles else ''}

  <div class="footer">
    <p>AccesibleUY — Verificador de accesibilidad digital · Generado el {fecha}</p>
    <p style="margin-top:3px;">Ley N° 19.924 · Decreto N° 406/022 · WCAG 2.1 (W3C) · <a href="https://www.w3.org/WAI/WCAG21/Understanding/" style="color:#3b82f6;">Documentación WCAG</a></p>
  </div>

</div>
<script>
  function toggleAcc(header) {{
    const acc  = header.parentElement;
    const body = acc.querySelector('.accordion-body');
    acc.classList.toggle('open');
    body.style.display = acc.classList.contains('open') ? 'block' : 'none';
  }}
</script>
</body>
</html>"""


async def generar_pdf(html_content: str, output_path: str) -> bool:
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page    = await browser.new_page()
            await page.set_content(html_content, wait_until="networkidle")
            await page.pdf(
                path=output_path,
                format="A4",
                margin={"top": "20mm", "right": "15mm", "bottom": "20mm", "left": "15mm"},
                print_background=True
            )
            await browser.close()
        return True
    except Exception as e:
        print(f"Error generando PDF: {e}")
        return False
