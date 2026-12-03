"""
checks/perfil_lector_pantalla.py
Simula la experiencia de una persona ciega usando lector de pantalla (JAWS/NVDA).
Verifica que la página sea completamente navegable y comprensible sin visión.
"""

PERFIL = {
    "id": "lector_pantalla",
    "nombre": "🦯 Lector de pantalla (ceguera)",
    "descripcion": "Simula la navegación con JAWS/NVDA usando solo teclado y audio.",
}


def _hermano(nombre):
    """Importa otro módulo de perfil en el momento de usarlo (evita importaciones circulares)."""
    import importlib
    try:
        return importlib.import_module(f".{nombre}", package=__package__)
    except (ImportError, TypeError):
        return importlib.import_module(f"checks.{nombre}")


# Elementos ocultos (02/12/2026). Las verificaciones de imágenes, campos de formulario, enlaces y encabezados
# excluyen los elementos programáticamente ocultos, con el criterio de las reglas ACT de W3C (que excluyen de su
# aplicabilidad los elementos «programmatically hidden») y de axe-core (excludeHidden): no se muestran
# (display:none en el elemento o en un ancestro, o visibility hidden/collapse) o están dentro de aria-hidden="true".
# Los elementos ocultos solo a la vista (fuera de pantalla, recorte) siguen evaluándose, porque los lectores de
# pantalla los leen. Excepción: un elemento dentro de aria-hidden que puede recibir el foco con Tab se evalúa igual.
# Se evalúa el estado de la página tras la carga: el contenido que solo aparece al interactuar (menús desplegables,
# ventanas modales) no se evalúa, igual que en axe-core. Los demás perfiles reutilizan JS_OCULTO.
JS_OCULTO = """
            const _noRenderizado = (el) => {
                if (typeof el.checkVisibility === 'function')
                    return !el.checkVisibility({ visibilityProperty: true });
                for (let n = el; n && n.nodeType === 1; n = n.parentElement)
                    if (getComputedStyle(n).display === 'none') return true;
                const v = getComputedStyle(el).visibility;
                return v === 'hidden' || v === 'collapse';
            };
            const _oculto = (el) => {
                if (_noRenderizado(el)) return true;
                if (!el.closest('[aria-hidden="true"]')) return false;
                return !(el.tabIndex >= 0 && !el.disabled);
            };
"""


async def check(page) -> dict:
    """
    Ejecuta las verificaciones del perfil lector de pantalla (categoría Visual de W3C).
    Asignación de criterios (30/11/2026): un criterio entra en el perfil si la EN 301 549 (Tabla B.2, «Usage
    without vision») y la Section 508 (mapa WCAG–FPC, «Without Vision») lo incluyen y la verificación concreta
    detecta una barrera para este grupo. Ver Mapeo_Barreras_WCAG_Perfiles.docx, sección 8.
    Incluye los criterios que comparte con otros perfiles: teclado 2.1.1, 2.1.2 y 2.4.3 (con Motriz),
    2.2.1 (Motriz), 3.1.1 (Cognitiva), 3.3.1 (Baja visión y Cognitiva) y 1.4.2 (Auditiva y Cognitiva).
    El foco visible (2.4.7) no se incluye: un indicador visible no es relevante para una persona ciega.
    Encabezados (02/12/2026): la falta de un h1 con texto y los saltos de nivel son error de 1.3.1 / 2.4.6, porque los
    requisitos técnicos del Decreto N.º 406/022 (AGESIC, versiones 2022 y 2026) los incluyen en la prueba de 1.3.1
    («h1 ... h6 correctamente anidados, sin saltearse ni omitir encabezados») y de 2.4.6.
    Retorna { perfil, findings }
    """
    findings = []
    motriz = _hermano("perfil_motriz")

    findings += await check_orden_lectura(page)
    findings += await check_etiquetas(page)
    findings += await check_imagenes_aria(page)
    findings += await check_links_descriptivos(page)
    findings += await check_skip_links(page)
    findings += await check_errores_requeridos(page)                          # 3.3.1
    findings += await motriz.check_sin_limite_tiempo(page)                     # 2.2.1
    findings += await _hermano("perfil_cognitiva").check_lenguaje(page)        # 3.1.1
    findings += await _hermano("perfil_auditiva").check_autoplay_audio(page)   # 1.4.2
    findings += await motriz.check_navegacion_teclado(page)                    # 2.1.1 / 2.4.3
    # La prueba con Tab va al final: mueve el foco y el scroll de la página.
    findings += await motriz.check_trampa_foco(page)

    return {"perfil": PERFIL, "findings": findings}


async def check_orden_lectura(page) -> list:
    """
    Estructura de encabezados (1.3.1 / 2.4.6). Solo cuentan los encabezados no ocultos y con texto (nombre
    accesible): un h1 vacío o un h1 oculto no identifica el título de la página.
      - sin h1 con texto: error;
      - saltos de nivel entre encabezados consecutivos (p. ej. h2 → h4): error;
      - más de un h1: advertencia (los requisitos de AGESIC no lo excluyen).
    """
    result = await page.evaluate("""
        () => {""" + JS_OCULTO + """
            const nombre = (h) => {
                const t = (h.innerText || '').trim();
                if (t) return t;
                const al = (h.getAttribute('aria-label') || '').trim();
                if (al) return al;
                const lb = (h.getAttribute('aria-labelledby') || '').split(/\\s+/)
                    .map(id => document.getElementById(id)).filter(Boolean)
                    .map(e => (e.textContent || '').trim()).join(' ').trim();
                if (lb) return lb;
                return Array.from(h.querySelectorAll('img[alt]')).map(i => i.alt.trim()).join(' ').trim();
            };
            const visibles = Array.from(document.querySelectorAll('h1,h2,h3,h4,h5,h6')).filter(h => !_oculto(h));
            const headings = visibles.filter(h => nombre(h).length > 0);
            const levels   = headings.map(h => parseInt(h.tagName[1]));
            const texts    = headings.map(h => nombre(h).substring(0, 50));

            // Saltos de nivel entre encabezados consecutivos
            const skips = [];
            for (let i = 1; i < levels.length; i++) {
                if (levels[i] - levels[i-1] > 1) {
                    skips.push({ from: levels[i-1], to: levels[i], text: texts[i] });
                }
            }

            const h1count  = levels.filter(l => l === 1).length;
            const h1vacios = visibles.filter(h => h.tagName === 'H1' && !nombre(h).length).length;
            const ocultos  = document.querySelectorAll('h1,h2,h3,h4,h5,h6').length - visibles.length;

            return { skips, h1count, h1vacios, ocultos, total: headings.length };
        }
    """)

    findings = []
    code = "WCAG 1.3.1 / 2.4.6"
    link131 = "https://www.w3.org/WAI/WCAG21/Understanding/info-and-relationships.html"
    norma = ("Los requisitos técnicos de accesibilidad digital del Decreto N.º 406/022 (AGESIC) indican, para 1.3.1, "
             "encabezados h1 a h6 correctamente anidados, sin saltear ni omitir niveles, y para 2.4.6, un orden "
             "secuencial y jerárquico. WCAG no lo exige expresamente (la técnica G141 es recomendada).")

    if result["h1count"] == 0:
        extra = f" Hay {result['h1vacios']} h1 sin texto, que no identifican el título." if result["h1vacios"] else ""
        findings.append({
            "type": "error", "icon": "✕",
            "code": code,
            "title": "Sin encabezado principal h1",
            "desc": "No se encontró un h1 visible con texto." + extra + " " + norma,
            "wcag_link": link131,
        })
    elif result["h1count"] > 1:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.3.1",
            "title": f"Múltiples h1 detectados ({result['h1count']})",
            "desc": "Hay más de un h1 en la página. El lector de pantalla puede confundir al usuario sobre cuál es el título principal.",
            "wcag_link": link131,
        })

    if result["skips"]:
        s = result["skips"][0]
        mas = f" y {len(result['skips']) - 1} más" if len(result["skips"]) > 1 else ""
        findings.append({
            "type": "error", "icon": "✕",
            "code": code,
            "title": f"Salto de nivel h{s['from']} → h{s['to']}{mas}",
            "desc": f"Se salta un nivel de encabezado. Ejemplo: '{s['text']}'. " + norma,
            "wcag_link": link131,
        })

    if not findings:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": code,
            "title": "Orden de lectura y estructura de encabezados correctos",
            "desc": f"Se encontraron {result['total']} encabezados con texto en orden jerárquico correcto con un único h1.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/headings-and-labels.html",
        })

    return findings


_JS_FORMULARIOS = """
        () => {""" + JS_OCULTO + """
            // Los botones (submit, button, reset) toman su nombre del atributo value y image de alt:
            // no necesitan <label>. Un campo también puede tener nombre por title (técnica H65).
            const inputs = Array.from(document.querySelectorAll('input, select, textarea'))
                .filter(el => !['hidden', 'submit', 'button', 'reset', 'image'].includes(el.type))
                .filter(el => !_oculto(el));

            const sinLabel = [];
            const sinErrorDesc = [];

            inputs.forEach(input => {
                const id = input.id;
                const hasLabel =
                    (id && document.querySelector(`label[for="${id}"]`)) ||
                    input.getAttribute('aria-label') ||
                    input.getAttribute('aria-labelledby') ||
                    (input.getAttribute('title') || '').trim() ||
                    input.closest('label');

                if (!hasLabel) sinLabel.push(input.type || input.tagName);

                // Verificar campos requeridos con descripción de error
                if (input.required) {
                    const hasDesc = input.getAttribute('aria-describedby') ||
                                    input.getAttribute('aria-errormessage');
                    if (!hasDesc) sinErrorDesc.push(input.type || input.tagName);
                }
            });

            return { total: inputs.length, sinLabel, sinErrorDesc };
        }
"""


async def check_etiquetas(page) -> list:
    """Campos de formulario sin etiqueta ni nombre accesible (1.3.1 / 4.1.2)."""
    result = await page.evaluate(_JS_FORMULARIOS)
    link = "https://www.w3.org/WAI/WCAG21/Understanding/labels-or-instructions.html"

    if result["sinLabel"]:
        return [{
            "type": "error", "icon": "✕",
            "code": "WCAG 1.3.1 / 4.1.2",
            "title": f"{len(result['sinLabel'])} campo(s) de formulario sin etiqueta",
            "desc": "Un lector de pantalla anuncia el tipo de campo pero no su propósito si no tiene <label>, aria-label, aria-labelledby o title. La persona usuaria no puede saber qué debe completar.",
            "wcag_link": link,
        }]
    if result["total"] > 0:
        return [{
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.3.1 / 4.1.2",
            "title": f"Formularios accesibles ({result['total']} campo(s) verificados)",
            "desc": "Todos los campos tienen etiquetas asociadas correctamente.",
            "wcag_link": link,
        }]
    return [{
        "type": "passed", "icon": "✓",
        "code": "WCAG 1.3.1",
        "title": "Sin formularios en la página",
        "desc": "No se encontraron campos de formulario para verificar.",
        "wcag_link": link,
    }]


async def check_errores_requeridos(page) -> list:
    """Campos requeridos sin descripción de error asociada (3.3.1). Advertencia: WCAG no exige aria-describedby."""
    result = await page.evaluate(_JS_FORMULARIOS)
    link = "https://www.w3.org/WAI/WCAG21/Understanding/error-identification.html"

    if result["sinErrorDesc"]:
        return [{
            "type": "warning", "icon": "⚠",
            "code": "WCAG 3.3.1",
            "title": f"{len(result['sinErrorDesc'])} campo(s) requerido(s) sin descripción de error — Revisión requerida",
            "desc": "Los campos obligatorios deberían tener aria-describedby o aria-errormessage apuntando al mensaje de error, para que las tecnologías de apoyo lo anuncien. WCAG 3.3.1 pide identificar el error en texto, no exige este atributo; verificar manualmente.",
            "wcag_link": link,
        }]
    return [{
        "type": "passed", "icon": "✓",
        "code": "WCAG 3.3.1",
        "title": "Campos requeridos con descripción de error o sin campos requeridos",
        "desc": "No se encontraron campos requeridos sin aria-describedby o aria-errormessage.",
        "wcag_link": link,
    }]


async def check_imagenes_aria(page) -> list:
    """Textos alternativos e imágenes decorativas (1.1.1). Excluye las imágenes ocultas (ver JS_OCULTO)."""
    result = await page.evaluate("""
        () => {""" + JS_OCULTO + """
            const imgs = Array.from(document.querySelectorAll('img')).filter(i => !_oculto(i));
            const sinAlt       = imgs.filter(i => !i.hasAttribute('alt'));
            const altVacio     = imgs.filter(i => i.getAttribute('alt') === '');
            const conAlt       = imgs.filter(i => i.getAttribute('alt') && i.getAttribute('alt').length > 0);
            const altGenerico  = conAlt.filter(i => ['image', 'imagen', 'foto', 'photo', 'img', 'picture'].includes(i.getAttribute('alt').toLowerCase().trim()));

            return {
                total:       imgs.length,
                sinAlt:      sinAlt.length,
                altVacio:    altVacio.length,
                conAlt:      conAlt.length,
                altGenerico: altGenerico.length,
                ejemplos:    sinAlt.slice(0,3).map(i => i.src.split('/').pop().substring(0,40))
            };
        }
    """)

    findings = []

    if result["sinAlt"] > 0:
        findings.append({
            "type": "error", "icon": "✕",
            "code": "WCAG 1.1.1",
            "title": f"{result['sinAlt']} imagen(es) sin atributo alt",
            "desc": f"Una imagen sin atributo alt no tiene alternativa textual (técnica de falla F65). Ejemplos: {', '.join(result['ejemplos'])}.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/non-text-content.html",
        })

    if result["altGenerico"] > 0:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.1.1",
            "title": f"{result['altGenerico']} imagen(es) con texto alternativo genérico",
            "desc": "Atributos alt como 'imagen', 'foto' o 'photo' no describen el contenido. Las tecnologías de apoyo (lector de pantalla, texto a voz) los anuncian pero no aportan información útil.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/non-text-content.html",
        })

    if result["altVacio"] > 0:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.1.1",
            "title": f"{result['altVacio']} imagen(es) decorativa(s) correctamente marcadas",
            "desc": "Las imágenes con alt='' son ignoradas por las tecnologías de apoyo. Esto es correcto para imágenes puramente decorativas.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/non-text-content.html",
        })

    if result["sinAlt"] == 0 and result["altGenerico"] == 0:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.1.1",
            "title": f"Textos alternativos presentes ({result['total']} imagen(es))",
            "desc": "Todas las imágenes tienen atributo alt con descripción no genérica.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/non-text-content.html",
        })

    return findings


async def check_links_descriptivos(page) -> list:
    """
    Propósito de los enlaces (2.4.4). WCAG permite que el propósito se determine por el texto del enlace
    o por su contexto programático (oración, párrafo, ítem de lista, celda de tabla), por lo que un texto
    como "ver más" dentro de un párrafo, ítem o celda con otro texto NO es un fallo. Se informa como
    ERROR solo el enlace de texto ambiguo aislado (sin aria-label, aria-labelledby, aria-describedby ni
    title y sin texto alrededor); si hay contexto, como advertencia para revisión manual.
    Límite: la lista de textos ambiguos es corta y exacta; no detecta otros textos poco descriptivos.
    """
    result = await page.evaluate("""
        () => {""" + JS_OCULTO + """
            const links = Array.from(document.querySelectorAll('a[href]')).filter(a => !_oculto(a));
            const ambiguos = ['click aquí', 'clic aquí', 'aquí', 'here', 'click here',
                              'ver más', 'leer más', 'más', 'more', 'link', 'enlace'];
            const aislados = [], conContexto = [];
            links.forEach(a => {
                const texto = (a.textContent || '').trim().toLowerCase();
                if (!ambiguos.includes(texto)) return;
                const nombrado = a.getAttribute('aria-label') || a.getAttribute('aria-labelledby') ||
                                 a.getAttribute('aria-describedby') || (a.getAttribute('title') || '').trim();
                if (nombrado) return;           // el nombre accesible ya aporta el propósito
                const quitar = (el) => (el ? (el.textContent || '').replace(a.textContent, '').trim() : '');
                const ctx = a.closest('p, li, td, th, dd, article, [role="article"]');
                const hayContexto = quitar(ctx).length > 0 || quitar(a.parentElement).length > 0;
                (hayContexto ? conContexto : aislados).push(a.textContent.trim());
            });
            return { total: links.length, aislados, conContexto };
        }
    """)

    code = "WCAG 2.4.4"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/link-purpose-in-context.html"
    findings = []
    if result["aislados"]:
        findings.append({
            "type": "error", "icon": "✕", "code": code,
            "title": f"{len(result['aislados'])} enlace(s) con texto no descriptivo y sin contexto",
            "desc": f"Textos como '{result['aislados'][0]}' no indican el destino y el enlace no tiene texto alrededor ni nombre accesible que lo aclare.",
            "wcag_link": link,
        })
    if result["conContexto"]:
        findings.append({
            "type": "warning", "icon": "⚠", "code": code,
            "title": f"{len(result['conContexto'])} enlace(s) con texto genérico — Revisión requerida",
            "desc": f"Textos como '{result['conContexto'][0]}' pueden ser válidos si el contexto (oración, párrafo, ítem o celda) aclara el destino. Verificar manualmente.",
            "wcag_link": link,
        })
    if not findings:
        findings.append({
            "type": "passed", "icon": "✓", "code": code,
            "title": f"Enlaces descriptivos ({result['total']} verificados)",
            "desc": "No se encontraron enlaces con texto ambiguo como 'clic aquí' o 'ver más'.",
            "wcag_link": link,
        })
    return findings


async def check_skip_links(page) -> list:
    """
    Evitar bloques (2.4.1). W3C acepta como técnicas suficientes un enlace de salto (G1/G123/G124),
    los landmarks ARIA (ARIA11) y los encabezados (H69). Resultado:
      - enlace de salto: superado;
      - sin enlace pero con <main>/role=main: superado (landmarks, ARIA11);
      - sin enlace ni main pero con encabezados: advertencia (revisión manual);
      - sin ninguno: error.
    """
    result = await page.evaluate("""
        () => {""" + JS_OCULTO + """
            const links = Array.from(document.querySelectorAll('a')).filter(a => !_oculto(a));
            const skipTexts = ['saltar al contenido', 'ir al contenido', 'skip to content',
                               'saltar navegación', 'skip navigation', 'ir al main'];
            const skipLink = links.find(a =>
                skipTexts.some(t => a.textContent.trim().toLowerCase().includes(t)) ||
                (a.href && a.href.includes('#main')) ||
                (a.href && a.href.includes('#contenido'))
            );
            return {
                hasSkipLink: !!skipLink, text: skipLink?.textContent.trim(),
                hasMain: !!document.querySelector('main, [role="main"]'),
                hasHeadings: !!document.querySelector('h1, h2, h3, h4, h5, h6, [role="heading"]'),
            };
        }
    """)
    code = "WCAG 2.4.1"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/bypass-blocks.html"

    if result["hasSkipLink"]:
        return [{
            "type": "passed", "icon": "✓", "code": code,
            "title": "Enlace 'Saltar al contenido' presente",
            "desc": f"Se encontró el enlace: '{result['text']}'. Permite omitir la navegación repetitiva a quienes usan lector de pantalla o solo teclado o pulsadores.",
            "wcag_link": link,
        }]
    if result["hasMain"]:
        return [{
            "type": "passed", "icon": "✓", "code": code,
            "title": "Bloques evitables mediante landmark <main>",
            "desc": "No hay enlace de salto, pero la página define la región principal (<main> o role='main'), técnica suficiente ARIA11 de W3C. No se verifica que el uso de landmarks sea completo.",
            "wcag_link": link,
        }]
    if result["hasHeadings"]:
        return [{
            "type": "warning", "icon": "⚠", "code": code,
            "title": "Sin enlace de salto ni <main> — Revisión requerida",
            "desc": "La página tiene encabezados, que W3C admite como técnica suficiente (H69) si estructuran bien las secciones; verificar manualmente que permitan evitar los bloques repetidos.",
            "wcag_link": link,
        }]
    return [{
        "type": "error", "icon": "✕", "code": code,
        "title": "Sin mecanismo para evitar bloques repetidos",
        "desc": "No se encontró enlace de salto, región <main> ni encabezados. Quien usa lector de pantalla o navega solo con teclado o pulsadores debe recorrer toda la navegación en cada página para llegar al contenido principal.",
        "wcag_link": link,
    }]
