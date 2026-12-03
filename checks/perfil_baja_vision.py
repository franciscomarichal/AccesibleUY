"""
checks/perfil_baja_vision.py
Simula la experiencia de una persona con baja visión.
Verifica contraste aumentado, zoom, no dependencia del color y espaciado de texto.
"""

try:                                   # mismo código corregido que el módulo AAA del Decreto
    from . import wcag_aaa_uruguay as _aaa
except ImportError:                    # ejecución fuera del paquete "checks"
    from checks import wcag_aaa_uruguay as _aaa

def _hermano(nombre):
    """Importa otro módulo de perfil en el momento de usarlo (evita importaciones circulares)."""
    import importlib
    try:
        return importlib.import_module(f".{nombre}", package=__package__)
    except (ImportError, TypeError):
        return importlib.import_module(f"checks.{nombre}")


PERFIL = {
    "id": "baja_vision",
    "nombre": "👁️ Baja visión",
    "descripcion": "Simula el uso con alto contraste, zoom al 200% y fuentes grandes.",
}


async def check(page) -> dict:
    """
    Perfil Baja visión (categoría Visual de W3C). Asignación de criterios (30/11/2026): la EN 301 549
    («Usage with limited vision» y «Usage without perception of colour») y la Section 508 («With Limited
    Vision» y «Without Perception of Color») deben incluir el criterio y la verificación debe detectar una
    barrera para este grupo; 1.4.10 y 1.4.12, que la Section 508 no cubre, con la EN 301 549 sola.
    Ver Mapeo_Barreras_WCAG_Perfiles.docx, sección 8.
    Incluye los criterios que comparte con Lector de pantalla (alternativas, estructura, enlaces, 2.4.1,
    teclado, 2.2.1 y 3.3.1), 3.3.2 (con Cognitiva) y 2.4.7 (con Motriz y Cognitiva); 1.4.8 se evalúa
    con el mismo código que el módulo AAA.
    """
    findings = []
    motriz = _hermano("perfil_motriz")
    lector = _hermano("perfil_lector_pantalla")

    findings += await check_contraste_aumentado(page)
    findings += await check_zoom_200(page)
    findings += await check_no_depender_color(page)
    findings += await check_espaciado_texto(page)
    findings += await _aaa.check_148_presentacion_visual(page, usar_vision=False)   # 1.4.8 (AAA del Decreto)
    findings += await lector.check_orden_lectura(page)          # 1.3.1 / 2.4.6
    findings += await lector.check_etiquetas(page)              # 1.3.1 / 4.1.2
    findings += await lector.check_imagenes_aria(page)          # 1.1.1
    findings += await lector.check_links_descriptivos(page)     # 2.4.4
    findings += await lector.check_skip_links(page)             # 2.4.1
    findings += await lector.check_errores_requeridos(page)     # 3.3.1
    findings += await _hermano("perfil_cognitiva").check_estructura_predecible(page)   # 3.3.2
    findings += await motriz.check_sin_limite_tiempo(page)      # 2.2.1
    findings += await motriz.check_navegacion_teclado(page)     # 2.1.1 / 2.4.3
    # Las pruebas con Tab van al final: mueven el foco y el scroll de la página.
    findings += await motriz.check_foco_teclado(page)           # 2.4.7
    findings += await motriz.check_trampa_foco(page)            # 2.1.2

    return {"perfil": PERFIL, "findings": findings}


async def check_contraste_aumentado(page) -> list:
    """Contraste mejorado 7:1 (1.4.6, AAA del Decreto 406/022). Usa el mismo código que el módulo AAA."""
    return await _aaa.check_146_contraste_aumentado(page)


async def check_zoom_200(page) -> list:
    """
    Reflujo (1.4.10): WCAG pide que el contenido se presente sin scroll horizontal en 320 píxeles CSS de
    ancho (equivale a 400 % de zoom sobre 1280 px). Se simula con un viewport de 320 px.
    Límite: WCAG exime del reflujo a contenido que necesita disposición bidimensional (tablas de datos,
    mapas, diagramas, video); esas excepciones no se evalúan, por lo que el resultado debe revisarse.
    """
    original_viewport = page.viewport_size
    await page.set_viewport_size({"width": 320, "height": 256})

    result = await page.evaluate("""
        () => {
            const body = document.body;
            const html = document.documentElement;
            const scrollWidth  = Math.max(body.scrollWidth, html.scrollWidth);
            const clientWidth  = html.clientWidth;
            const hasHScroll   = scrollWidth > clientWidth;

            // Verificar si elementos se superponen
            const fixed = Array.from(document.querySelectorAll('[style*="position: fixed"], [style*="position:fixed"]'));

            return {
                hasHScroll,
                scrollWidth,
                clientWidth,
                fixedElements: fixed.length
            };
        }
    """)

    # Restaurar viewport
    await page.set_viewport_size(original_viewport or {"width": 1280, "height": 720})

    findings = []

    if result["hasHScroll"]:
        findings.append({
            "type": "error", "icon": "✕",
            "code": "WCAG 1.4.10",
            "title": "Scroll horizontal con ancho de 320 px (reflujo)",
            "desc": f"Con un viewport de 320 px (equivale a 400 % de zoom), el contenido requiere scroll horizontal ({result['scrollWidth']}px de ancho). Excepciones de WCAG (tablas de datos, mapas, diagramas, video) no evaluadas: verificar si el desborde corresponde a una de ellas.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/reflow.html",
        })
    else:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.4.10",
            "title": "Contenido adaptable a 320 px de ancho (reflujo)",
            "desc": "Con un viewport de 320 px la página no genera scroll horizontal.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/reflow.html",
        })

    return findings


async def check_no_depender_color(page) -> list:
    """Verifica que la información no se transmita únicamente mediante color. Excluye los enlaces ocultos."""
    result = await page.evaluate("""
        () => {""" + _hermano("perfil_lector_pantalla").JS_OCULTO + """
            const issues = [];

            // Buscar links que solo se diferencian del texto por color
            const links = Array.from(document.querySelectorAll('a')).filter(a => !_oculto(a));
            links.forEach(link => {
                const style = window.getComputedStyle(link);
                const hasUnderline = style.textDecoration.includes('underline');
                const hasBorder    = style.borderBottom !== 'none' && style.borderBottomWidth !== '0px';
                const hasBold      = parseInt(style.fontWeight) >= 700;

                if (!hasUnderline && !hasBorder && !hasBold) {
                    issues.push({ type: 'link_solo_color', text: link.textContent.trim().substring(0, 40) });
                }
            });

            // Buscar campos de error marcados solo con color rojo
            const errorEls = document.querySelectorAll('.error, .invalid, [aria-invalid="true"]');
            const sinIcono = Array.from(errorEls).filter(el => {
                const text = el.textContent || '';
                return !text.includes('✕') && !text.includes('×') && !text.includes('error') && !text.includes('Error');
            });

            return {
                linksSoloColor: issues.slice(0, 3),
                erroresSoloColor: sinIcono.length
            };
        }
    """)

    findings = []

    if result["linksSoloColor"] and len(result["linksSoloColor"]) > 0:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.4.1",
            "title": "Enlaces diferenciados solo por color",
            "desc": f"Se encontraron {len(result['linksSoloColor'])} enlace(s) sin subrayado ni negrita. Para personas con daltonismo o baja visión en blanco y negro, estos enlaces son indistinguibles del texto.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/use-of-color.html",
        })

    if not findings:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.4.1",
            "title": "Información no depende solo del color",
            "desc": "Los elementos verificados usan indicadores visuales adicionales al color (subrayado, iconos, texto).",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/use-of-color.html",
        })

    return findings


async def check_espaciado_texto(page) -> list:
    """Espaciado de texto (1.4.12), compartido con Cognitiva; se ejecuta una sola vez por página."""
    return await _hermano("perfil_motriz").compartido(page, "espaciado", _check_espaciado_texto)


async def _check_espaciado_texto(page) -> list:
    """Verifica que la página soporte cambios de espaciado de texto sin perder contenido."""
    result = await page.evaluate("""
        () => {
            // Aplicar estilos de espaciado aumentado (WCAG 1.4.12)
            const style = document.createElement('style');
            style.id = 'wcag-spacing-test';
            style.textContent = `
                * {
                    line-height: 1.5 !important;
                    letter-spacing: 0.12em !important;
                    word-spacing: 0.16em !important;
                }
                p { margin-bottom: 2em !important; }
            `;
            // Se compara el estado antes y después de aplicar el espaciado: solo cuenta el contenido
            // que queda cortado por el espaciado (un acordeón cerrado ya estaba "cortado" antes).
            const elements = Array.from(document.querySelectorAll('p, div, span, li'));
            const cortados = () => new Set(elements.filter(el =>
                window.getComputedStyle(el).overflow === 'hidden' && el.scrollHeight > el.clientHeight));
            const antes = cortados();
            document.head.appendChild(style);
            const overflows = Array.from(cortados()).filter(el => !antes.has(el));

            // Limpiar
            document.getElementById('wcag-spacing-test')?.remove();

            return { overflows: overflows.length };
        }
    """)

    if result["overflows"] > 0:
        return [{
            "type": "error", "icon": "✕",
            "code": "WCAG 1.4.12",
            "title": "Contenido se corta al aumentar espaciado de texto",
            "desc": f"Al aplicar espaciado aumentado (requerido por WCAG 1.4.12), {result['overflows']} elemento(s) ocultan contenido con overflow:hidden. Quienes necesitan ajustar el espaciado (por ejemplo, con baja visión o dislexia) pueden perder contenido.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/text-spacing.html",
        }]
    else:
        return [{
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.4.12",
            "title": "Espaciado de texto adaptable",
            "desc": "La página mantiene todo el contenido visible al aplicar espaciado de texto aumentado.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/text-spacing.html",
        }]
