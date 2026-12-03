"""
checks/wcag_aaa_uruguay.py
Los 7 criterios AAA exigidos por el Decreto N° 406/022 de Uruguay.
Estos complementan los criterios A y AA verificados por axe-core.

Criterios:
  1.4.6 — Contraste aumentado
  1.4.8 — Presentación visual (con Claude Vision opcional)
  2.2.6 — Límites de tiempo
  2.4.8 — Ubicación
  2.4.10 — Encabezados de sección
  2.5.5 — Tamaño del área de interacción
  3.2.5 — Cambio a petición

IMPORTANTE: son verificaciones estáticas y PARCIALES. Detectan indicios de incumplimiento sobre
el DOM de la página; que no encuentren problemas no equivale a conformidad con el criterio.

Uso:
  - Análisis de un sitio (app): check(page, usar_vision=...)
  - Análisis masivo (a demanda, --aaa): check(page, usar_vision=False, es_portada=<bool>)
"""

import base64
import re


async def check(page, usar_vision: bool = False, *, es_portada: bool | None = None) -> list:
    """
    Ejecuta las 7 verificaciones AAA específicas del Decreto uruguayo.
    Si usar_vision=True, enriquece 1.4.8 con análisis de screenshot via Claude Vision.
    es_portada: True/False si quien llama sabe si la página es la portada del sitio; None = se
    deduce de la ruta de la URL (solo afecta a 2.4.8).
    Retorna lista de findings.
    """
    findings = []

    _U = "https://www.w3.org/WAI/WCAG21/Understanding/"
    findings += await _seguro("WCAG 1.4.6 (AAA-UY)", _U + "contrast-enhanced.html",
                              check_146_contraste_aumentado(page))
    findings += await _seguro("WCAG 1.4.8 (AAA-UY)", _U + "visual-presentation.html",
                              check_148_presentacion_visual(page, usar_vision))
    findings += await _seguro("WCAG 2.2.6 (AAA-UY)", _U + "timeouts.html",
                              check_226_limites_tiempo(page))
    findings += await _seguro("WCAG 2.4.8 (AAA-UY)", _U + "location.html",
                              check_248_ubicacion(page, es_portada))
    findings += await _seguro("WCAG 2.4.10 (AAA-UY)", _U + "section-headings.html",
                              check_2410_encabezados_seccion(page))
    findings += await _seguro("WCAG 2.5.5 (AAA-UY)", _U + "target-size.html",
                              check_255_area_interaccion(page))
    findings += await _seguro("WCAG 3.2.5 (AAA-UY)", _U + "change-on-request.html",
                              check_325_cambio_peticion(page))

    return findings


async def _seguro(code: str, link: str, corrutina) -> list:
    """Ejecuta un criterio; si falla, devuelve una advertencia en lugar de perder los otros seis.
    La advertencia NO es un 'superado': indica que ese criterio no se pudo evaluar en la página."""
    try:
        return await corrutina
    except Exception as e:
        primera = (str(e).strip().splitlines() or [type(e).__name__])[0]
        return [_finding("warning", code, "No se pudo evaluar el criterio — Revisión requerida",
                         f"El chequeo automático falló en esta página ({_txt(primera, 120)}); "
                         "no hay resultado para este criterio y requiere revisión manual.",
                         "moderate", link)]


def _finding(tipo: str, code: str, title: str, desc: str, impact: str, link: str) -> dict:
    return {
        "type": tipo,
        "icon": {"error": "✕", "warning": "⚠", "passed": "✓"}[tipo],
        "code": code,
        "title": title,
        "desc": desc,
        "impact": impact if tipo != "passed" else "",
        "wcag_link": link,
        "module": "aaa-uruguay",
    }


def _txt(s, n: int = 60) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


# ── 1.4.6 Contraste Aumentado ────────────────────────────────────────────────

async def check_146_contraste_aumentado(page) -> list:
    """
    WCAG 1.4.6 (AAA-UY): Contraste mínimo de 7:1 para texto normal,
    4.5:1 para texto grande (≥18pt o ≥14pt negrita).

    Para cada elemento visible con texto propio se calcula el fondo real: se recorren los
    ancestros componiendo los colores de fondo con transparencia hasta llegar a uno opaco (si no
    hay, se asume blanco). Si en el camino hay una imagen o degradado de fondo, el color de fondo
    no se puede determinar y el elemento se cuenta como "no evaluable" (no como superado).
    Quedan fuera los componentes deshabilitados. Se evalúan hasta 1000 elementos por página.
    """
    result = await page.evaluate(r"""
        () => {
            const MAX = 1000;
            const cv = document.createElement('canvas');
            cv.width = cv.height = 1;
            const ctx = cv.getContext('2d', { willReadFrequently: true });

            function rgba(str) {
                const m = String(str).trim().match(
                    /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:[\s,/]+([\d.]+)(%?))?\s*\)$/);
                if (m) {
                    let a = m[4] === undefined ? 1 : parseFloat(m[4]);
                    if (m[5] === '%') a = a / 100;
                    return [parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]), a];
                }
                // Otros espacios de color (oklch, color(), etc.): conversión vía canvas
                ctx.clearRect(0, 0, 1, 1);
                ctx.fillStyle = '#000000';
                ctx.fillStyle = str;
                ctx.fillRect(0, 0, 1, 1);
                const d = ctx.getImageData(0, 0, 1, 1).data;
                return [d[0], d[1], d[2], d[3] / 255];
            }
            function lum(r, g, b) {
                return [r, g, b].reduce((acc, c, i) => {
                    c /= 255;
                    c = c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
                    return acc + c * [0.2126, 0.7152, 0.0722][i];
                }, 0);
            }
            function ratio(l1, l2) {
                return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
            }
            function over(fg, bg) {
                const a = fg[3];
                return [fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a)];
            }
            // Devuelve [r,g,b] o null si el fondo incluye una imagen/degradado
            function fondoReal(el) {
                const capas = [];
                let node = el;
                while (node && node.nodeType === 1) {
                    const s = getComputedStyle(node);
                    if (s.backgroundImage && s.backgroundImage !== 'none') return null;
                    const c = rgba(s.backgroundColor);
                    if (c[3] > 0) {
                        capas.push(c);
                        if (c[3] >= 1) break;
                    }
                    node = node.parentElement;
                }
                let base = [255, 255, 255];
                for (let i = capas.length - 1; i >= 0; i--) base = over(capas[i], base);
                return base;
            }

            const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'HEAD', 'TITLE', 'META', 'LINK']);
            const issues = [];
            let evaluados = 0, omitidos = 0, fallan = 0, truncado = false;


            const ocultoVisualmente = (el, r, st) => {
                // sr-only / clip / fuera de pantalla: no se ve, no se evalúa (generico)
                if (r.width <= 1 || r.height <= 1) return true;
                if (r.right <= 0 || r.bottom <= 0) return true;
                const c = (st.clip || '').replace(/\s/g, '');
                if (c === 'rect(0px,0px,0px,0px)' || c === 'rect(0,0,0,0)') return true;
                const cp = (st.clipPath || '').replace(/\s/g, '');
                if (cp.startsWith('inset(50%') || cp.startsWith('inset(100%')) return true;
                return false;
            };
            const all = document.body ? document.body.querySelectorAll('*') : [];
            for (const el of all) {
                if (SKIP.has(el.tagName) || el.closest('svg')) continue;
                const tieneTexto = Array.from(el.childNodes).some(
                    n => n.nodeType === 3 && n.textContent.trim().length > 0);
                if (!tieneTexto) continue;
                const s = getComputedStyle(el);
                if (s.display === 'none' || s.visibility === 'hidden') continue;
                const r = el.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) continue;
                if (ocultoVisualmente(el, r, s)) continue;
                if (el.matches(':disabled') || el.closest('[aria-disabled="true"]')) continue;
                if (evaluados + omitidos >= MAX) { truncado = true; break; }

                const bg = fondoReal(el);
                if (bg === null) { omitidos++; continue; }
                const fgc = rgba(s.color);
                const fg = over(fgc, bg);
                const cr = ratio(lum(fg[0], fg[1], fg[2]), lum(bg[0], bg[1], bg[2]));
                const fs = parseFloat(s.fontSize);
                const bold = parseInt(s.fontWeight) >= 700;
                const large = fs >= 24 || (bold && fs >= 18.66);
                const required = large ? 4.5 : 7.0;
                evaluados++;
                if (cr < required) {
                    fallan++;
                    if (issues.length < 5) {
                        issues.push({
                            element: el.tagName,
                            text: el.textContent.trim().substring(0, 60),
                            ratio: Math.round(cr * 100) / 100,
                            required, isLarge: large
                        });
                    }
                }
            }
            return { issues, fallan, evaluados, omitidos, truncado };
        }
    """)

    code = "WCAG 1.4.6 (AAA-UY)"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/contrast-enhanced.html"
    ev, om = result["evaluados"], result["omitidos"]
    nota_om = (f" {om} elemento(s) con imagen o degradado de fondo no se pudieron evaluar."
               if om else "")

    if result["fallan"] > 0:
        first = result["issues"][0]
        desc = (f"Se encontraron {result['fallan']} elemento(s) con contraste insuficiente "
                f"({ev} evaluados). Ejemplo: <{first['element']}> '{_txt(first['text'], 40)}' tiene "
                f"relación {first['ratio']}:1, se requiere {first['required']}:1.{nota_om}")
        return [_finding("error", code, "Contraste Aumentado insuficiente", desc, "serious", link)]
    if ev == 0 and om > 0:
        return [_finding("warning", code, "Contraste Aumentado no evaluable",
                         f"Todos los textos tienen imagen o degradado de fondo ({om} elemento(s)); "
                         "el contraste debe revisarse manualmente.", "moderate", link)]
    if ev == 0:
        return [_finding("passed", code, "Contraste Aumentado correcto",
                         "No se encontraron textos visibles para evaluar.", "", link)]
    return [_finding("passed", code, "Contraste Aumentado correcto",
                     f"Los {ev} elemento(s) de texto evaluados cumplen con el contraste exigido "
                     f"(7:1; 4.5:1 en texto grande).{nota_om}", "", link)]


# ── 1.4.8 Presentación Visual ────────────────────────────────────────────────

async def check_148_presentacion_visual(page, usar_vision: bool = False) -> list:
    """
    WCAG 1.4.8 (AAA-UY): texto no justificado e interlineado ≥1.5 dentro de los párrafos.
    (No se evalúan el ancho de línea ≤80 caracteres, los colores seleccionables ni el
    espaciado entre párrafos.)

    Se evalúan los bloques de texto "hoja" (elementos cuyo contenido son solo elementos en línea)
    con al menos 50 caracteres y de dos o más líneas; los contenedores no se evalúan. Un
    interlineado numérico menor a 1,5 es error; "normal" (valor que depende de la tipografía y no se mide)
    es advertencia.
    Si usar_vision=True, enriquece el análisis con screenshot via Claude Vision.
    """
    result = await page.evaluate(r"""
        () => {
            function lineas(el) {
                const range = document.createRange();
                range.selectNodeContents(el);
                const rects = Array.from(range.getClientRects()).filter(r => r.width > 0 && r.height > 0);
                const tops = [];
                rects.forEach(r => {
                    if (!tops.some(t => Math.abs(t - r.top) < r.height * 0.5)) tops.push(r.top);
                });
                return tops.length;
            }
            const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'SVG']);
            const justificados = [], interlineado = [], normales = [];
            let evaluados = 0, nJust = 0, nLH = 0, nNormal = 0;

            const all = document.body ? document.body.querySelectorAll('*') : [];
            for (const el of all) {
                if (SKIP.has(el.tagName.toUpperCase()) || el.closest('svg')) continue;
                const style = getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden') continue;
                if (style.display.startsWith('inline') && style.display !== 'inline-block') continue;
                const text = el.textContent.replace(/\s+/g, ' ').trim();
                if (text.length < 50) continue;
                // bloque "hoja": todos sus hijos son elementos en línea
                const hoja = Array.from(el.children).every(c => {
                    const cs = getComputedStyle(c);
                    return cs.display.startsWith('inline') || cs.display === 'none' ||
                           cs.position === 'absolute' || cs.position === 'fixed';
                });
                if (!hoja) continue;
                if (lineas(el) < 2) continue;
                evaluados++;

                if (style.textAlign === 'justify') {
                    nJust++;
                    if (justificados.length < 3) justificados.push({ element: el.tagName });
                }
                const fs = parseFloat(style.fontSize);
                if (fs > 0) {
                    let valor = null;
                    if (style.lineHeight === 'normal') {
                        nNormal++;
                        if (normales.length < 3) normales.push({ element: el.tagName });
                    } else {
                        const ratio = parseFloat(style.lineHeight) / fs;
                        if (ratio < 1.495) valor = Math.round(ratio * 100) / 100;
                    }
                    if (valor !== null) {
                        nLH++;
                        if (interlineado.length < 3) interlineado.push({ element: el.tagName, value: valor });
                    }
                }
            }
            return { evaluados, nJust, nLH, nNormal, justificados, interlineado, normales };
        }
    """)

    code = "WCAG 1.4.8 (AAA-UY)"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/visual-presentation.html"
    findings = []

    if result["nJust"] > 0:
        findings.append(_finding(
            "error", code, "Texto justificado detectado",
            f"Se encontraron {result['nJust']} bloque(s) de texto de varias líneas con "
            f"text-align: justify ({result['evaluados']} bloques evaluados). El texto justificado "
            "dificulta la lectura para personas con dislexia.", "moderate", link))

    if result["nLH"] > 0:
        example = result["interlineado"][0]
        findings.append(_finding(
            "error", code, "Interlineado insuficiente",
            f"Se encontraron {result['nLH']} bloque(s) de texto de varias líneas con interlineado "
            f"menor a 1.5 ({result['evaluados']} bloques evaluados). Ejemplo: interlineado de "
            f"{example['value']} en <{example['element']}>. El mínimo requerido es 1.5 veces el tamaño "
            "de la fuente.", "moderate", link))

    if result["nNormal"] > 0:
        findings.append(_finding(
            "warning", code, "Interlineado «normal» — Revisión requerida",
            f"Se encontraron {result['nNormal']} bloque(s) de texto de varias líneas con "
            "line-height: normal, cuyo valor real depende de la tipografía y no se mide. Verificar "
            "manualmente que el interlineado sea de al menos 1.5.", "moderate", link))

    # Enriquecer con Claude Vision si está habilitado
    if usar_vision:
        vision_findings = await analizar_presentacion_visual_con_vision(page)
        findings.extend(vision_findings)

    if not findings:
        if result["evaluados"] == 0:
            desc = "No se encontraron bloques de texto de varias líneas para evaluar."
        else:
            desc = (f"Los {result['evaluados']} bloques de texto de varias líneas evaluados no están "
                    "justificados y tienen interlineado adecuado (no se evalúan el ancho de línea ni "
                    "el espaciado entre párrafos).")
        findings.append(_finding("passed", code, "Presentación Visual correcta", desc, "", link))

    return findings


async def analizar_presentacion_visual_con_vision(page) -> list:
    """
    Usa Claude Vision para analizar presentación visual (1.4.8).
    Si no hay créditos disponibles, devuelve un finding de advertencia.
    """
    try:
        import anthropic  # import perezoso: el módulo funciona sin esta librería
    except ImportError:
        return [{
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.4.8 — Análisis visual",
            "title": "Análisis visual no disponible — falta la librería 'anthropic'",
            "desc": "Instalá la librería con 'pip install anthropic' para habilitar el análisis visual. La evaluación estática del criterio 1.4.8 sigue disponible.",
            "impact": "",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/visual-presentation.html",
            "module": "aaa-uruguay-vision",
        }]

    try:
        screenshot_bytes = await page.screenshot(full_page=False, type="png")
        screenshot_b64   = base64.standard_b64encode(screenshot_bytes).decode("utf-8")

        client   = anthropic.Anthropic()
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=500,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/png",
                            "data": screenshot_b64,
                        }
                    },
                    {
                        "type": "text",
                        "text": (
                            "Analizá esta captura de pantalla de un sitio web gubernamental uruguayo "
                            "evaluando el criterio WCAG 1.4.8 (Presentación Visual). "
                            "Verificá: 1) ¿El ancho de los bloques de texto supera 80 caracteres por línea? "
                            "2) ¿Hay texto que parece tener interlineado menor a 1.5? "
                            "3) ¿Hay texto justificado? "
                            "Respondé en español, de forma concisa, indicando problemas encontrados o 'Sin problemas visuales detectados'."
                        )
                    }
                ]
            }]
        )

        vision_text = response.content[0].text.strip()

        if "sin problemas" in vision_text.lower() or "no se detectaron" in vision_text.lower():
            return [{
                "type": "passed", "icon": "✓",
                "code": "WCAG 1.4.8 — Análisis visual",
                "title": "Presentación visual correcta (análisis visual)",
                "desc": vision_text,
                "impact": "",
                "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/visual-presentation.html",
                "module": "aaa-uruguay-vision",
            }]
        else:
            return [{
                "type": "warning", "icon": "⚠",
                "code": "WCAG 1.4.8 — Análisis visual",
                "title": "Posibles problemas de presentación visual detectados",
                "desc": vision_text,
                "impact": "moderate",
                "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/visual-presentation.html",
                "module": "aaa-uruguay-vision",
            }]

    except anthropic.AuthenticationError:
        return [{
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.4.8 — Análisis visual",
            "title": "Análisis visual no disponible — Error de autenticación",
            "desc": "No se pudo conectar con la API de Claude. Verificá que la clave API esté configurada correctamente en el archivo .env.",
            "impact": "",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/visual-presentation.html",
            "module": "aaa-uruguay-vision",
        }]
    except Exception as e:
        msg = str(e).lower()
        if "credit" in msg or "quota" in msg or "billing" in msg or "insufficient" in msg:
            titulo = "Análisis visual no disponible — Sin créditos de API suficientes"
            desc   = "No hay créditos suficientes en la cuenta de Anthropic para ejecutar el análisis visual. Recargá créditos en console.anthropic.com para habilitar esta función."
        else:
            titulo = "Análisis visual no disponible"
            desc   = f"No se pudo completar el análisis visual: {str(e)[:200]}. La evaluación estática del criterio 1.4.8 sigue disponible."

        return [{
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.4.8 — Análisis visual",
            "title": titulo,
            "desc": desc,
            "impact": "",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/visual-presentation.html",
            "module": "aaa-uruguay-vision",
        }]


# ── 2.2.6 Límites de Tiempo ──────────────────────────────────────────────────

async def check_226_limites_tiempo(page) -> list:
    """
    WCAG 2.2.6 (AAA-UY): Detectar mecanismos de advertencia
    antes de que expire una sesión por inactividad.

    Indicios que se buscan: (1) meta refresh con retardo mayor que 0 (un retardo de 0 es una
    redirección inmediata y no se marca); (2) patrones de expiración de sesión o inactividad en el
    código JavaScript EN LÍNEA de la página (no se analizan scripts externos).
    """
    result = await page.evaluate(r"""
        () => {
            const meta = document.querySelector('meta[http-equiv="refresh" i]');
            let retardo = null;
            if (meta) {
                const m = (meta.getAttribute('content') || '').trim().match(/^(\d+(?:\.\d+)?)/);
                retardo = m ? parseFloat(m[1]) : 0;
            }
            const codigo = Array.from(document.querySelectorAll('script:not([src])'))
                .map(s => s.textContent || '').join('\n').toLowerCase();
            const patrones = [
                /session[\s_-]*(time[\s_-]*out|expir)/,
                /idle[\s_-]*time/,
                /inactiv/,
                /sesi[oó]n[\s\S]{0,20}(expir|caduc|vencid)/,
                /auto[\s_-]*logout/,
            ];
            const hallados = patrones.filter(p => p.test(codigo)).length;
            return { retardo, hallados };
        }
    """)

    code = "WCAG 2.2.6 (AAA-UY)"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/timeouts.html"

    if result.get("retardo") is not None and result["retardo"] > 0:
        return [_finding(
            "warning", code, "Meta refresh detectado — Revisión requerida",
            f"Se encontró un meta refresh con retardo de {result['retardo']:g} s que puede redirigir "
            "o recargar la página sin advertencia. W3C asocia ese fallo (F41) a los criterios 2.2.1, "
            "2.2.4 y 3.2.5, no a 2.2.6; el error por 2.2.1 se informa en el perfil Motriz. Aquí se "
            "señala solo para revisar si hay pérdida de datos por inactividad.", "serious", link)]
    if result.get("hallados", 0) > 0:
        return [_finding(
            "warning", code, "Posibles límites de tiempo — Revisión experta requerida",
            "Se detectaron indicadores de expiración de sesión o inactividad en el código de la "
            "página. Verificar manualmente que el usuario sea advertido antes del cierre de sesión.",
            "serious", link)]
    return [_finding(
        "passed", code, "Sin límites de tiempo detectados",
        "No se encontraron indicios de expiración por inactividad en el código en línea de la "
        "página (no se analizan scripts externos).", "", link)]


# ── 2.4.8 Ubicación ─────────────────────────────────────────────────────────

_RE_PORTADA = re.compile(r"^/?(index\.(html?|php|aspx?|jsp))?$", re.I)


async def check_248_ubicacion(page, es_portada: bool | None = None) -> list:
    """
    WCAG 2.4.8 (AAA-UY): "Information about the user's location within a set of web pages is available."
    Técnicas suficientes según WCAG (Understanding 2.4.8): G65 ruta de navegación (breadcrumb),
    G63 mapa del sitio, G128 indicar la ubicación actual en la barra de navegación, ARIA26
    aria-current, G127 relación de la página con el conjunto. Se detectan:
      - ruta de navegación (G65): por atributos y clases habituales o BreadcrumbList (microdatos / JSON-LD);
      - mapa del sitio (G63): enlace con ese texto o dirección;
      - aria-current en un enlace o elemento de lista (ARIA26);
      - elemento actual marcado en un menú (G128): un elemento de lista de navegación con una clase
        de "actual" (active, current, selected, activo, actual...) o que enlaza a la propia página,
        cuyo enlace se ve distinto (color, grosor, fondo, borde, subrayado) del de sus hermanos.
    No se evalúa G127. En la portada el criterio no se evalúa (no hay jerarquía superior que mostrar):
    se informa como "no aplica" y no como error. es_portada=None se deduce de la ruta de la URL.
    """
    result = await page.evaluate(r"""
        () => {
            const breadcrumbSelectors = [
                '[aria-label*="breadcrumb" i]', '[aria-label*="miga" i]', '[aria-label*="ruta" i]',
                'nav.breadcrumb', '.breadcrumb', '#breadcrumb', '[class*="breadcrumb" i]',
                '[class*="crumb" i]', '[id*="crumb" i]', '[class*="migas" i]',
                '[typeof="BreadcrumbList"]', '[itemtype*="BreadcrumbList"]'
            ];
            let hasBreadcrumb = false;
            for (const sel of breadcrumbSelectors) {
                if (document.querySelector(sel)) { hasBreadcrumb = true; break; }
            }
            if (!hasBreadcrumb) {
                hasBreadcrumb = Array.from(document.querySelectorAll('script[type="application/ld+json"]'))
                    .some(sc => /BreadcrumbList/.test(sc.textContent || ''));
            }

            const reTexto = /\b(mapa\s+(del|de)\s+(sitio|portal)|mapa\s+web|sitemap)\b/i;
            const reHref  = /sitemap|mapa[-_]?(del|de)?[-_]?(sitio|portal)|mapadelsitio/i;
            const links = Array.from(document.querySelectorAll('a'));
            const hasSitemap = links.some(a =>
                reHref.test(a.href || '') || reTexto.test(a.textContent || ''));

            // ARIA26: aria-current en un enlace o elemento de lista
            const hasAriaCurrent = !!document.querySelector(
                'a[aria-current]:not([aria-current="false"]), li[aria-current]:not([aria-current="false"])');

            // G128: elemento actual marcado y visualmente distinto en un menú de navegación
            const reActual = /(^|[\s_-])(active|current|selected|activo|actual|seleccionado|on)([\s_-]|$)/i;
            const firma = a => {
                const s = getComputedStyle(a);
                return [s.color, s.fontWeight, s.backgroundColor, s.borderBottomColor, s.borderBottomWidth,
                        s.borderTopColor, s.borderTopWidth, s.textDecorationLine, s.fontStyle].join('|');
            };
            const aqui = location.pathname.replace(/\/+$/, '') || '/';
            let hasCurrentMark = false;
            const listas = new Set();
            document.querySelectorAll('nav ul, nav ol, [role="navigation"] ul, [role="navigation"] ol, header ul, ul[class*="menu" i], ol[class*="menu" i]')
                .forEach(l => listas.add(l));
            for (const lista of listas) {
                const items = Array.from(lista.children).map(li => ({ li, a: li.querySelector('a[href]') })).filter(x => x.a);
                if (items.length < 2) continue;
                const firmas = items.map(x => firma(x.a));
                items.forEach((x, i) => {
                    if (hasCurrentMark) return;
                    // Un enlace con dirección no interpretable por el navegador no debe abortar el criterio
                    let rutaEnlace = null;
                    try { rutaEnlace = new URL(x.a.href, location.href).pathname.replace(/\/+$/, '') || '/'; }
                    catch (e) { rutaEnlace = null; }
                    const marcado = reActual.test(x.li.className || '') || reActual.test(x.a.className || '') ||
                        (rutaEnlace !== null && rutaEnlace === aqui);
                    if (!marcado) return;
                    const otras = firmas.filter((_, j) => j !== i);
                    if (otras.length && otras.every(f => f !== firmas[i])) hasCurrentMark = true;
                });
                if (hasCurrentMark) break;
            }

            return { hasBreadcrumb, hasSitemap, hasAriaCurrent, hasCurrentMark, pathname: location.pathname };
        }
    """)

    code = "WCAG 2.4.8 (AAA-UY)"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/location.html"

    encontrados = []
    if result.get("hasBreadcrumb"):
        encontrados.append("ruta de navegación")
    if result.get("hasSitemap"):
        encontrados.append("enlace a mapa del sitio")
    if result.get("hasAriaCurrent"):
        encontrados.append("aria-current en la navegación")
    if result.get("hasCurrentMark"):
        encontrados.append("sección actual marcada en el menú")
    if encontrados:
        return [_finding("passed", code, "Mecanismo de ubicación presente",
                         "Se detectó: " + ", ".join(encontrados) + ". Permite al usuario orientarse dentro "
                         "de la estructura del sitio.", "", link)]

    if es_portada is None:
        es_portada = bool(_RE_PORTADA.match(result.get("pathname") or "/"))
    if es_portada:
        return [_finding("passed", code, "Portada: mecanismo de ubicación no requerido",
                         "En la portada no se evalúa este criterio; se verifica en las páginas "
                         "interiores.", "", link)]

    return [_finding("warning", code, "Sin mecanismo de ubicación detectado — Revisión requerida",
                     "No se detectó ruta de navegación, enlace a mapa del sitio, aria-current ni sección "
                     "actual marcada en el menú (técnicas G65, G63, ARIA26 y G128 de WCAG). No se evalúa "
                     "la técnica G127, y W3C no define un fallo por la ausencia de estos mecanismos: que no "
                     "se detecten no prueba que falten. Verificar manualmente que el usuario pueda saber "
                     "dónde se encuentra dentro del sitio (Decreto 406/022).", "moderate", link)]


# ── 2.4.10 Encabezados de Sección ───────────────────────────────────────────

async def check_2410_encabezados_seccion(page) -> list:
    """
    WCAG 2.4.10 (AAA-UY): "Section headings are used to organize the content."
    El criterio NO exige un h1, una jerarquía ni una cantidad de texto por sección. La guía de WCAG
    (Understanding 2.4.10) indica que la presentación visual no basta para identificar secciones:
    los encabezados deben ser reconocibles como tales (G141, H69).
    Indicio estático (sin umbrales numéricos): busca bloques de texto que SE VEN como título pero NO
    son encabezados (ni h1-h6 ni role="heading"). Un bloque se considera "con aspecto de título" si:
      - todo su texto está en negrita (font-weight >= 700, la definición CSS de "bold") o con
        tamaño de fuente mayor que el del texto predominante del contenido;
      - ocupa una sola línea;
      - está seguido de otro bloque con texto (introduce contenido);
      - no es un control ni una etiqueta (a, button, label, legend, summary, th, caption, etc.)
        ni está en nav, header, footer, aside u oculto.
    Solo informa advertencia (revisión requerida): no prueba incumplimiento. No detecta secciones
    sin ningún indicio visual de título, ni juzga si un encabezado describe bien su sección.
    """
    result = await page.evaluate(r"""
        () => {
            const EXCL = 'nav, header, footer, aside, script, style, noscript, template, [hidden], ' +
                         '[aria-hidden="true"], a, button, label, legend, summary, th, caption, figcaption, ' +
                         'option, select, textarea, input, [role="button"], [role="tab"], [role="menuitem"], ' +
                         '[role="link"], [role="heading"], h1, h2, h3, h4, h5, h6';
            const raiz = document.querySelector('main, [role="main"]') || document.body;
            if (!raiz) return { total: 0, ejemplos: [], encabezados: 0 };
            const encabezados = raiz.querySelectorAll('h1,h2,h3,h4,h5,h6,[role="heading"]').length;

            // tamaño de fuente predominante (ponderado por cantidad de texto)
            const pesos = {};
            const w = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT);
            let n;
            while ((n = w.nextNode())) {
                const el = n.parentElement;
                if (!el || el.closest(EXCL)) continue;
                const t = n.textContent.trim();
                if (!t) continue;
                const fs = parseFloat(getComputedStyle(el).fontSize);
                pesos[fs] = (pesos[fs] || 0) + t.length;
            }
            let base = 0, mejor = -1;
            for (const k in pesos) if (pesos[k] > mejor) { mejor = pesos[k]; base = parseFloat(k); }

            const visible = el => {
                const st = getComputedStyle(el);
                if (st.display === 'none' || st.visibility === 'hidden') return false;
                const r = el.getBoundingClientRect();
                return r.width > 1 && r.height > 1;
            };
            const hayContenidoDespues = el => {
                let x = el;
                while (x && x !== raiz && !x.nextElementSibling) x = x.parentElement;
                if (!x || x === raiz) return false;
                const sib = x.nextElementSibling;
                return !!sib && !sib.matches(EXCL) && sib.textContent.trim().length > 0 && visible(sib);
            };

            const candidatos = [];
            raiz.querySelectorAll('p, div, span, strong, b, em, li, dt, td').forEach(el => {
                if (el.closest(EXCL)) return;
                const st = getComputedStyle(el);
                if (st.display.startsWith('inline')) return;           // el contenedor de bloque
                const texto = el.textContent.trim();
                if (!texto) return;
                if (el.querySelector('p, div, ul, ol, table, li, form, ' + EXCL)) return; // bloque simple
                if (!visible(el)) return;
                // todo el texto en negrita o mayor que el texto base
                const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
                let ok = true, nt = 0, m;
                while ((m = tw.nextNode())) {
                    if (!m.textContent.trim()) continue;
                    nt++;
                    const cs = getComputedStyle(m.parentElement);
                    const bold = parseInt(cs.fontWeight) >= 700;
                    const mayor = base > 0 && parseFloat(cs.fontSize) > base;
                    if (!bold && !mayor) { ok = false; break; }
                }
                if (!ok || nt === 0) return;
                // una sola línea
                const rg = document.createRange();
                rg.selectNodeContents(el);
                const tops = new Set(Array.from(rg.getClientRects()).map(r => Math.round(r.top)));
                if (tops.size !== 1) return;
                if (!hayContenidoDespues(el)) return;
                candidatos.push(texto.substring(0, 40));
            });
            return { total: candidatos.length, ejemplos: candidatos.slice(0, 3), encabezados };
        }
    """)

    code = "WCAG 2.4.10 (AAA-UY)"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/section-headings.html"
    if result.get("total", 0) > 0:
        ej = "; ".join(f"'{t}'" for t in result["ejemplos"])
        return [_finding("warning", code, "Textos con aspecto de título que no son encabezados — Revisión requerida",
                         f"Se encontraron {result['total']} bloque(s) de una sola línea, en negrita o de mayor tamaño que el "
                         f"texto base, seguidos de contenido y que no son encabezados (h1-h6 o role=\"heading\"). "
                         f"Ejemplos: {ej}. WCAG indica que la presentación visual no basta para identificar secciones; "
                         "requiere revisión manual (puede tratarse de etiquetas o énfasis y no de títulos de sección).",
                         "moderate", link)]
    return [_finding("passed", code, "Sin textos con aspecto de título que no sean encabezados",
                     f"No se encontraron bloques que parezcan títulos de sección sin serlo ({result.get('encabezados', 0)} "
                     "encabezado(s) en el contenido). Indicio parcial: no detecta secciones sin ningún indicio visual de título.",
                     "", link)]


# ── 2.5.5 Tamaño del Área de Interacción ────────────────────────────────────

async def check_255_area_interaccion(page) -> list:
    """
    WCAG 2.5.5 (AAA-UY): Elementos interactivos de al menos 44×44px CSS.

    Se aplica la excepción "en línea" del criterio: los enlaces en línea (display: inline) que
    están dentro de una frase, es decir, en un bloque que además tiene texto que no es enlace ni
    botón, no se evalúan. No se evalúan las demás excepciones (equivalente, control del navegador,
    esencial).
    """
    result = await page.evaluate(r"""
        () => {
            const issues = [];
            let total = 0;
            const cacheTexto = new Map();

            function textoFueraDeObjetivos(contenedor) {
                if (cacheTexto.has(contenedor)) return cacheTexto.get(contenedor);
                const clon = contenedor.cloneNode(true);
                clon.querySelectorAll('a, button, [role="link"], [role="button"], script, style')
                    .forEach(n => n.remove());
                const t = (clon.textContent || '').trim();
                cacheTexto.set(contenedor, t);
                return t;
            }
            function enFrase(el) {
                const esEnlace = el.tagName === 'A' || el.getAttribute('role') === 'link';
                if (!esEnlace) return false;
                if (getComputedStyle(el).display !== 'inline') return false;
                let cont = el.parentElement;
                while (cont && getComputedStyle(cont).display.startsWith('inline')) cont = cont.parentElement;
                if (!cont) return false;
                return textoFueraDeObjetivos(cont).length > 0;
            }


            const ocultoVisualmente = (el, r, st) => {
                // sr-only / clip / fuera de pantalla: no se ve, no se evalúa (generico)
                if (r.width <= 1 || r.height <= 1) return true;
                if (r.right <= 0 || r.bottom <= 0) return true;
                const c = (st.clip || '').replace(/\s/g, '');
                if (c === 'rect(0px,0px,0px,0px)' || c === 'rect(0,0,0,0)') return true;
                const cp = (st.clipPath || '').replace(/\s/g, '');
                if (cp.startsWith('inset(50%') || cp.startsWith('inset(100%')) return true;
                return false;
            };
            const elements = document.querySelectorAll('a, button, input, select, textarea, [role="button"], [role="link"]');
            elements.forEach(el => {
                if (el.tagName === 'INPUT' && el.type === 'hidden') return;
                if (getComputedStyle(el).visibility === 'hidden') return;
                const rect0 = el.getBoundingClientRect();
                if (rect0.width === 0 && rect0.height === 0) return;
                if (ocultoVisualmente(el, rect0, getComputedStyle(el))) return;
                // Área real de interacción: el elemento junto con sus descendientes visibles que
                // reciben el clic (un enlace en línea mide una línea de texto aunque contenga una
                // imagen más alta que sobresale de su caja).
                let izq = rect0.left, der = rect0.right, arr = rect0.top, aba = rect0.bottom;
                el.querySelectorAll('*').forEach(h => {
                    const hs = getComputedStyle(h);
                    if (hs.display === 'none' || hs.visibility === 'hidden' || hs.pointerEvents === 'none') return;
                    const hr = h.getBoundingClientRect();
                    if (hr.width <= 1 || hr.height <= 1) return;
                    izq = Math.min(izq, hr.left); der = Math.max(der, hr.right);
                    arr = Math.min(arr, hr.top);  aba = Math.max(aba, hr.bottom);
                });
                const rect = { width: der - izq, height: aba - arr };

                if (rect.width < 44 || rect.height < 44) {
                    if (enFrase(el)) return;
                    total++;
                    if (issues.length < 5) {
                        issues.push({
                            tag:    el.tagName,
                            // nombre para el ejemplo: texto, alt de imagen interna, aria-label, title
                            text:   ((el.textContent || '').trim()
                                     || (el.querySelector('img[alt]:not([alt=""])') || {getAttribute: () => ''}).getAttribute('alt')
                                     || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim().substring(0, 40),
                            width:  Math.round(rect.width),
                            height: Math.round(rect.height)
                        });
                    }
                }
            });

            return { total, issues };
        }
    """)

    code = "WCAG 2.5.5 (AAA-UY)"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/target-size.html"

    if result["total"] > 0:
        first = result["issues"][0]
        label = first.get("text") or first.get("tag")
        return [_finding("error", code, "Área de interacción menor a 44×44px",
                         f"Se encontraron {result['total']} elemento(s) interactivos con tamaño "
                         f"insuficiente. Ejemplo: '{label}' mide {first['width']}×{first['height']}px "
                         "(mínimo requerido: 44×44px).", "serious", link)]
    return [_finding("passed", code, "Tamaño de áreas de interacción correcto",
                     "Todos los elementos interactivos verificados (salvo enlaces dentro de una "
                     "frase) tienen al menos 44×44 píxeles CSS.", "", link)]


# ── 3.2.5 Cambio a Petición ──────────────────────────────────────────────────

def _js_oculto() -> str:
    """Criterio de elementos ocultos compartido con los perfiles (ver JS_OCULTO en perfil_lector_pantalla.py)."""
    try:
        from .perfil_lector_pantalla import JS_OCULTO
    except ImportError:
        from checks.perfil_lector_pantalla import JS_OCULTO
    return JS_OCULTO


async def check_325_cambio_peticion(page) -> list:
    """
    WCAG 3.2.5 (AAA-UY): Los cambios de contexto se activan solo
    por acción explícita del usuario, no automáticamente.
    """
    result = await page.evaluate(r"""
        () => {""" + _js_oculto() + r"""
            const reAviso = /nueva\s+(ventana|pesta[ñn]a)|new\s+(window|tab)|se\s+abre\s+en|opens?\s+in\b/i;
            let total = 0;
            const ejemplos = [];

            document.querySelectorAll('a[target]').forEach(link => {
                if ((link.getAttribute('target') || '').toLowerCase() !== '_blank') return;
                if (_oculto(link)) return;   // enlaces ocultos: no se evalúan (02/12/2026)
                const partes = [
                    link.getAttribute('aria-label'), link.getAttribute('title'), link.textContent
                ];
                link.querySelectorAll('[aria-label], [title], img[alt]').forEach(n => {
                    partes.push(n.getAttribute('aria-label'), n.getAttribute('title'), n.getAttribute('alt'));
                });
                const hasWarning = reAviso.test(partes.filter(Boolean).join(' '));
                if (!hasWarning) {
                    total++;
                    if (ejemplos.length < 3) {
                        ejemplos.push({
                            text: link.textContent.trim().substring(0, 50),
                            href: link.href.substring(0, 80)
                        });
                    }
                }
            });

            const selectsWithOnchange = document.querySelectorAll('select[onchange*="submit"], select[onchange*="location"]');

            return {
                newWindowTotal:    total,
                newWindowIssues:   ejemplos,
                autoSubmitSelects: selectsWithOnchange.length
            };
        }
    """)

    code = "WCAG 3.2.5 (AAA-UY)"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/change-on-request.html"
    findings = []

    if result.get("newWindowTotal", 0) > 0:
        first = result["newWindowIssues"][0]
        findings.append(_finding(
            "warning", code, "Apertura de ventana nueva sin aviso en el enlace — Revisión requerida",
            f"Se encontraron {result['newWindowTotal']} enlace(s) con target='_blank' cuyo texto, aria-label, "
            f"title o alt no informan que se abrirá una ventana o pestaña nueva. Ejemplo: "
            f"'{first.get('text') or 'enlace'}'. WCAG lista esa indicación como técnica suficiente (H83) y "
            "el aviso previo como técnica de consejo (G201); no nombra este caso como fallo del criterio, "
            "por lo que requiere revisión manual.",
            "moderate", link))

    if result.get("autoSubmitSelects", 0) > 0:
        findings.append(_finding(
            "error", code, "Cambio de contexto automático en select",
            "Se detectaron elementos <select> que envían el formulario o redirigen automáticamente "
            "al cambiar la selección, sin acción explícita del usuario.", "serious", link))

    if not findings:
        findings.append(_finding("passed", code, "Cambios de contexto correctos",
                                 "No se detectaron cambios de contexto automáticos no solicitados "
                                 "por el usuario.", "", link))

    return findings
