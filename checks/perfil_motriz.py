"""
checks/perfil_motriz.py
Simula la experiencia de una persona con dificultad motriz fina.
Verifica navegación exclusiva por teclado, áreas de clic grandes y sin trampas de foco.
"""

try:                                   # mismo código corregido que el módulo AAA del Decreto
    from . import wcag_aaa_uruguay as _aaa
except ImportError:                    # ejecución fuera del paquete "checks"
    from checks import wcag_aaa_uruguay as _aaa

MAX_TAB = 30   # tope de pulsaciones de Tab por página (acota el tiempo de análisis)
# Parámetro PROPIO (no viene de WCAG ni de W3C; decisión del autor, 12/10/2026): el foco se considera «no avanza»
# cuando el mismo elemento lo recibe en este número de pulsaciones de Tab seguidas. Debe figurar como
# parámetro propio en la tesis (inventario de umbrales).
TAB_SIN_AVANCE = 4

def _hermano(nombre):
    """Importa otro módulo de perfil en el momento de usarlo (evita importaciones circulares)."""
    import importlib
    try:
        return importlib.import_module(f".{nombre}", package=__package__)
    except (ImportError, TypeError):
        return importlib.import_module(f"checks.{nombre}")


async def compartido(page, nombre, fn):
    """
    Ejecuta fn(page) una sola vez por página cargada y reutiliza el resultado cuando otro perfil comparte
    el chequeo (las pruebas con Tab son lentas y mueven el foco). La clave es el instante de carga de
    la página (performance.timeOrigin), que cambia en cada navegación.
    """
    try:
        origen = await page.evaluate("() => performance.timeOrigin")
        cache = getattr(page, "_aui_cache", None)
        if cache is None or cache.get("_origen") != origen:
            cache = {"_origen": origen}
            page._aui_cache = cache
    except Exception:
        return await fn(page)
    if nombre not in cache:
        cache[nombre] = await fn(page)
    return [dict(f) for f in cache[nombre]]


PERFIL = {
    "id": "motriz",
    "nombre": "🖱️ Dificultad motriz",
    "descripcion": "Simula navegación solo con teclado, sin uso del mouse.",
}


async def check(page) -> dict:
    """
    Perfil Motriz (categoría Physical de W3C). Asignación de criterios (30/11/2026): la EN 301 549 («Usage with
    limited manipulation or strength» y «Usage with limited reach») y la Section 508 («With Limited
    Manipulation», «With Limited Reach and Strength») deben incluir el criterio y la verificación debe
    detectar una barrera para este grupo. Ver Mapeo_Barreras_WCAG_Perfiles.docx, sección 8.
    Se retiraron 1.1.1, 3.3.1 y 3.3.2: ninguna de las dos normas asigna 1.1.1 ni 3.3.1 a este grupo, y la
    Section 508 no le asigna 3.3.2.
    Incluye los criterios que comparte con otros perfiles: 2.4.4, 1.3.1/2.4.6, 1.3.1/4.1.2 y 2.4.1 (Lector de
    pantalla), 2.2.1 y 2.4.7 (Cognitiva, entre otros).
    """
    findings = []
    lector = _hermano("perfil_lector_pantalla")

    findings += await check_navegacion_teclado(page)
    findings += await check_area_interaccion(page)
    findings += await check_sin_limite_tiempo(page)
    findings += await lector.check_skip_links(page)             # 2.4.1
    findings += await lector.check_links_descriptivos(page)     # 2.4.4
    findings += await lector.check_orden_lectura(page)          # 1.3.1 / 2.4.6
    findings += await lector.check_etiquetas(page)              # 1.3.1 / 4.1.2
    # Las pruebas con Tab van al final: mueven el foco y el scroll de la página.
    findings += await check_foco_teclado(page)
    findings += await check_trampa_foco(page)

    return {"perfil": PERFIL, "findings": findings}


async def check_navegacion_teclado(page) -> list:
    """
    Detecta elementos interactivos fuera del orden de tabulación (tabindex negativo) y tabindex positivo.
    Solo se consideran elementos interactivos visibles. No se marcan contenedores no interactivos
    (por ejemplo <main tabindex="-1">, destino habitual de un enlace de salto) ni los elementos de
    widgets con tabindex dinámico (tablist, menu, radiogroup, listbox, toolbar, grid, tree).
    """
    result = await page.evaluate("""
        () => {
            const INTERACTIVO = 'a[href], button, input:not([type="hidden"]), select, textarea, summary, ' +
                '[role="button"], [role="link"], [role="menuitem"], [role="tab"], [role="checkbox"], [role="switch"]';
            const DINAMICO = '[role="tablist"], [role="menu"], [role="menubar"], [role="radiogroup"], [role="listbox"], ' +
                '[role="toolbar"], [role="grid"], [role="treegrid"], [role="tree"]';
            const visible = el => {
                if (typeof el.checkVisibility === 'function') {
                    if (!el.checkVisibility({ checkVisibilityCSS: true })) return false;
                } else {
                    const st = window.getComputedStyle(el);
                    if (st.display === 'none' || st.visibility === 'hidden') return false;
                }
                const r = el.getBoundingClientRect();
                return r.width > 0 || r.height > 0;
            };

            const todos = Array.from(document.querySelectorAll(
                'a[href], button, input, select, textarea, [tabindex], [role="button"], [role="link"], [role="menuitem"]'
            )).filter(el => {
                const style = window.getComputedStyle(el);
                return style.display !== 'none' && style.visibility !== 'hidden';
            });

            const fueraDeTab = Array.from(document.querySelectorAll('[tabindex]')).filter(el => {
                const ti = parseInt(el.getAttribute('tabindex'));
                if (!(ti < 0)) return false;
                if (!el.matches(INTERACTIVO)) return false;
                if (el.disabled || el.closest('[inert], [aria-hidden="true"]')) return false;
                if (el.closest(DINAMICO)) return false;
                return visible(el);
            });

            const tabindexAlto = todos.filter(el => parseInt(el.getAttribute('tabindex') || '0') > 0);

            return {
                total: todos.length,
                inaccesibles: fueraDeTab.length,
                ordenRoto: tabindexAlto.length,
                ejemplos: fueraDeTab.slice(0, 3).map(el => el.tagName + ': ' + (el.textContent || el.getAttribute('aria-label') || '').trim().substring(0, 30))
            };
        }
    """)

    findings = []

    if result["inaccesibles"] > 0:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 2.1.1",
            "title": f"{result['inaccesibles']} elemento(s) interactivo(s) fuera del orden de tabulación (revisión requerida)",
            "desc": f"Elementos interactivos visibles con tabindex='-1' no reciben foco con Tab. Es habitual en carruseles y widgets que se operan con otros controles, por lo que no prueba una barrera: requiere revisión manual para confirmar si existe otra forma de operarlos con el teclado. Ejemplos: {', '.join(result['ejemplos'])}.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/keyboard.html",
        })

    if result["ordenRoto"] > 0:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 2.4.3",
            "title": f"{result['ordenRoto']} elemento(s) con tabindex positivo alteran el orden de foco",
            "desc": "El uso de tabindex > 0 rompe el orden natural de tabulación y puede desorientar a usuarios que navegan con teclado.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/focus-order.html",
        })

    if not findings:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 2.1.1",
            "title": f"Ningún elemento interactivo visible queda fuera del orden de tabulación ({result['total']} revisados)",
            "desc": "No se encontraron enlaces, botones ni campos visibles con tabindex negativo.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/keyboard.html",
        })

    return findings


async def check_orden_foco(page) -> list:
    """
    Solo la parte 2.4.3 (tabindex positivo) de check_navegacion_teclado, para perfiles a los que las normas
    asignan 2.4.3 pero no 2.1.1 (Cognitiva). Usa la misma evaluación; no repite código.
    """
    orden = [f for f in await check_navegacion_teclado(page) if f["code"] == "WCAG 2.4.3"]
    if orden:
        return orden
    return [{
        "type": "passed", "icon": "✓",
        "code": "WCAG 2.4.3",
        "title": "Sin elementos con tabindex positivo",
        "desc": "No se encontraron elementos con tabindex mayor que 0 que alteren el orden natural de foco.",
        "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/focus-order.html",
    }]


_JS_PREPARAR_FOCO = """
    () => {
        const sel = 'a[href], button, input:not([type="hidden"]), select, textarea, summary, [tabindex], [contenteditable=""], [contenteditable="true"]';
        const visible = el => {
            if (typeof el.checkVisibility === 'function') return el.checkVisibility({ checkVisibilityCSS: true });
            const st = window.getComputedStyle(el);
            return st.display !== 'none' && st.visibility !== 'hidden';
        };
        const props = (s) => [s.outlineStyle, s.outlineWidth, s.outlineColor, s.boxShadow,
                    s.borderTopColor, s.borderTopWidth, s.borderTopStyle, s.borderBottomColor, s.borderBottomWidth,
                    s.backgroundColor, s.backgroundImage, s.color, s.textDecorationLine, s.textDecorationColor,
                    s.opacity, s.clip, s.clipPath, s.transform, s.filter].join('|');
        // Aspecto del elemento, de sus pseudoelementos (::before, ::after) y de hasta 8 descendientes.
        const snap = el => {
            const s = window.getComputedStyle(el), r = el.getBoundingClientRect();
            const partes = [props(s), Math.round(r.width), Math.round(r.height)];
            ['::before', '::after'].forEach(pe => {
                const ps = window.getComputedStyle(el, pe);
                partes.push(ps.content === 'none' ? '-' : props(ps) + '|' + ps.content + '|' + ps.width + '|' + ps.height);
            });
            Array.from(el.querySelectorAll('*')).slice(0, 8).forEach(h => partes.push(props(window.getComputedStyle(h))));
            return partes.join('||');
        };
        const antes = new WeakMap();
        Array.from(document.querySelectorAll(sel)).slice(0, 1500).forEach(el => {
            const ti = el.getAttribute('tabindex');
            if (el.disabled || (ti !== null && parseInt(ti) < 0) || el.closest('[inert]')) return;
            antes.set(el, { snap: snap(el), visible: visible(el) });
        });
        const ids = new WeakMap();
        let n = 0;
        window.__fvMedir = () => {
            const a = document.activeElement;
            if (!a || a === document.body || a === document.documentElement) return { id: 0 };
            let id = ids.get(a);
            if (!id) { id = ++n; ids.set(a, id); }
            const previo = antes.get(a);
            try { a.getAnimations().forEach(x => { if (x instanceof CSSTransition) x.finish(); }); } catch (e) {}
            return {
                id, tag: a.tagName, iframe: a.tagName === 'IFRAME',
                multiseg: a.tagName === 'INPUT' && ['date', 'time', 'datetime-local', 'month', 'week'].includes(a.type),
                txt: (a.textContent || a.getAttribute('aria-label') || a.getAttribute('title') || '').trim().substring(0, 30),
                evaluable: !!previo && previo.visible,
                cambio: !!previo && previo.snap !== snap(a)
            };
        };
        if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
        window.scrollTo(0, 0);
        return true;
    }
"""


async def _check_foco_teclado(page) -> list:
    """
    Foco visible (2.4.7): prueba real con el teclado. Pulsa Tab hasta MAX_TAB veces y, en cada elemento
    que recibe el foco, compara su aspecto (contorno, sombra, borde, fondo, color, subrayado, tamaño)
    con el que tenía sin foco. Error solo si NINGUNO de los elementos evaluados cambia (sin umbral propio);
    si algunos no cambian, advertencia para revisión manual.
    Compara el elemento enfocado, sus pseudoelementos (::before, ::after) y hasta 8 descendientes.
    Límites: no ve un indicador en un contenedor o en un elemento hermano; cualquier cambio dentro del
    elemento (por ejemplo una animación propia) cuenta como cambio; no mide el contraste del indicador;
    no cubre iframes.
    """
    code = "WCAG 2.4.7"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/focus-visible.html"
    try:
        await page.evaluate(_JS_PREPARAR_FOCO)
        vistos, evaluados, sin = set(), 0, []
        hubo_elemento = False
        for _ in range(MAX_TAB):
            await page.keyboard.press("Tab")
            st = await page.evaluate("() => window.__fvMedir()")
            if st["id"] == 0:
                if hubo_elemento:
                    break            # el foco dio la vuelta: se recorrió toda la página
                continue
            hubo_elemento = True
            if st["id"] in vistos:
                if st.get("iframe") or st.get("multiseg"):
                    continue         # iframe o campo de fecha/hora: Tab recorre su interior; se sigue pulsando
                break
            vistos.add(st["id"])
            if st.get("iframe") or not st.get("evaluable"):
                continue
            evaluados += 1
            if not st["cambio"]:
                sin.append(f"{st['tag']}: '{st['txt']}'")
    except Exception as e:
        return [{
            "type": "warning", "icon": "⚠", "code": code,
            "title": "No se pudo ejecutar la prueba de foco visible",
            "desc": f"La prueba con teclado falló: {str(e)[:150]}.",
            "wcag_link": link,
        }]
    finally:
        try:
            await page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); window.scrollTo(0, 0); }")
        except Exception:
            pass

    if evaluados == 0:
        return [{
            "type": "passed", "icon": "✓", "code": code,
            "title": "Sin elementos enfocables para evaluar el indicador de foco",
            "desc": "No se encontraron elementos visibles que reciban el foco con Tab.",
            "wcag_link": link,
        }]

    if len(sin) == evaluados:
        return [{
            "type": "error", "icon": "✕", "code": code,
            "title": "Indicador de foco ausente o suprimido",
            "desc": f"Al recorrer la página con Tab, ninguno de los {evaluados} elemento(s) evaluados cambia de aspecto al recibir el foco. Ejemplos: {'; '.join(sin[:3])}. El usuario que navega con teclado no puede ver dónde está el foco.",
            "wcag_link": link,
        }]
    if sin:
        return [{
            "type": "warning", "icon": "⚠", "code": code,
            "title": f"{len(sin)} elemento(s) sin indicador de foco visible — Revisión requerida",
            "desc": f"Al recorrer la página con Tab, {len(sin)} de {evaluados} elemento(s) evaluados no cambian de aspecto al recibir el foco. Ejemplos: {'; '.join(sin[:3])}. Puede haber un indicador en un elemento contenedor que este chequeo no mide.",
            "wcag_link": link,
        }]
    return [{
        "type": "passed", "icon": "✓", "code": code,
        "title": f"Indicador de foco visible ({evaluados} elementos evaluados con Tab)",
        "desc": "Los elementos evaluados cambian de aspecto al recibir el foco. No se mide el contraste del indicador ni se cubren los iframes.",
        "wcag_link": link,
    }]


async def check_foco_teclado(page) -> list:
    """
    Foco visible (2.4.7), compartido por los perfiles Motriz, Baja visión y Cognitiva (el texto de W3C
    «How People with Disabilities Use the Web» lo menciona en las tres categorías). La prueba con Tab
    se ejecuta una sola vez por página y su resultado se reutiliza en los otros perfiles.
    """
    return await compartido(page, "foco_visible", _check_foco_teclado)


_JS_PREPARAR_TAB = """
    () => {
        const sel = 'a[href], area[href], button, input:not([type="hidden"]), select, textarea, summary, iframe, ' +
                    '[tabindex], [contenteditable=""], [contenteditable="true"]';
        const visible = el => {
            if (typeof el.checkVisibility === 'function') return el.checkVisibility({ checkVisibilityCSS: true });
            const st = window.getComputedStyle(el);
            return st.display !== 'none' && st.visibility !== 'hidden';
        };
        const vistosRadio = new Set();
        const enOrden = Array.from(document.querySelectorAll(sel)).filter(el => {
            if (el.disabled || el.closest('[inert]')) return false;
            const ti = el.getAttribute('tabindex');
            if (ti !== null && parseInt(ti) < 0) return false;
            if (!visible(el)) return false;
            if (el.tagName === 'INPUT' && el.type === 'radio' && el.name) {
                const k = (el.form ? 'f' : 'd') + '|' + el.name;
                if (vistosRadio.has(k)) return false;
                vistosRadio.add(k);
            }
            return true;
        });
        const ids = new WeakMap();
        let n = 0;
        window.__fxEstado = () => {
            const a = document.activeElement;
            if (!a || a === document.body || a === document.documentElement) return { id: 0, body: true };
            let id = ids.get(a);
            if (!id) { id = ++n; ids.set(a, id); }
            return {
                id,
                iframe: a.tagName === 'IFRAME',
                // fecha/hora: Tab recorre los segmentos internos (día, mes, año...) sin cambiar de elemento
                multiseg: a.tagName === 'INPUT' && ['date', 'time', 'datetime-local', 'month', 'week'].includes(a.type),
                modal: !!a.closest('[role="dialog"], [role="alertdialog"], dialog[open], [aria-modal="true"]'),
                tag: a.tagName,
                txt: (a.textContent || a.getAttribute('aria-label') || '').trim().substring(0, 30)
            };
        };
        if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
        window.scrollTo(0, 0);
        return { enOrden: enOrden.length, hayIframe: !!document.querySelector('iframe, frame') };
    }
"""


async def check_trampa_foco(page) -> list:
    """Trampas de foco (2.1.2), compartido con Lector de pantalla y Baja visión; se ejecuta una sola vez por página."""
    return await compartido(page, "trampa_foco", _check_trampa_foco)


async def _check_trampa_foco(page) -> list:
    """
    Prueba real con el teclado: pulsa Tab hasta MAX_TAB veces y observa el foco.
      - Error si el foco no avanza (el mismo elemento recibe el foco en TAB_SIN_AVANCE = 4 pulsaciones seguidas;
        no se consideran los campos de fecha/hora, cuyos segmentos internos consumen varios Tab).
      - Advertencia (revisión manual) si el foco cicla entre unos pocos elementos sin llegar al resto de la
        página: puede ser un menú o componente legítimo. Se exceptúan los diálogos modales, que atrapan el foco
        a propósito.
    No cubre contenido dentro de iframes ni componentes que aparecen tras una acción del usuario.
    """
    code = "WCAG 2.1.2"
    link = "https://www.w3.org/WAI/WCAG21/Understanding/no-keyboard-trap.html"
    try:
        info = await page.evaluate(_JS_PREPARAR_TAB)
        pasos = []
        for _ in range(MAX_TAB):
            await page.keyboard.press("Tab")
            pasos.append(await page.evaluate("() => window.__fxEstado()"))
    except Exception as e:
        return [{
            "type": "warning", "icon": "⚠", "code": code,
            "title": "No se pudo ejecutar la prueba de trampas de foco",
            "desc": f"La prueba con teclado falló: {str(e)[:150]}.",
            "wcag_link": link,
        }]
    finally:
        try:
            await page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); window.scrollTo(0, 0); }")
        except Exception:
            pass

    ids = [p["id"] for p in pasos]

    # (a) foco que no avanza
    corrida = 1
    for i in range(1, len(pasos)):
        if ids[i] != 0 and ids[i] == ids[i - 1] and not pasos[i].get("iframe") and not pasos[i].get("multiseg"):
            corrida += 1
            if corrida >= TAB_SIN_AVANCE:
                p = pasos[i]
                return [{
                    "type": "error", "icon": "✕", "code": code,
                    "title": "El foco del teclado no avanza con Tab",
                    "desc": f"Tras pulsar Tab varias veces seguidas, el foco permanece en el mismo elemento ({p['tag']}: '{p['txt']}'). Una persona que navega solo con teclado puede quedar atrapada.",
                    "wcag_link": link,
                }]
        else:
            corrida = 1

    # (b) foco que cicla entre pocos elementos (solo sin iframes: su contenido no es observable)
    if not info.get("hayIframe"):
        n = len(ids)
        for L in range(2, MAX_TAB // 2 + 1):
            if n < 2 * L or 0 in ids[n - 2 * L:]:
                continue
            ventana = ids[n - 2 * L:]
            if all(ventana[i] == ventana[i - L] for i in range(L, 2 * L)) and len(set(ventana)) == L:
                if L < info["enOrden"] - 2 and not all(p.get("modal") for p in pasos[n - L:]):
                    return [{
                        "type": "warning", "icon": "⚠", "code": code,
                        "title": f"El foco del teclado cicla entre {L} elementos — Revisión requerida",
                        "desc": f"Al pulsar Tab, el foco recorre siempre los mismos {L} elementos sin llegar al resto de la página (hay {info['enOrden']} elementos en el orden de tabulación). Puede ser una trampa de foco o un componente legítimo (menú, carrusel); verificar manualmente que se pueda salir con el teclado.",
                        "wcag_link": link,
                    }]
                break

    return [{
        "type": "passed", "icon": "✓", "code": code,
        "title": f"Sin trampas de foco detectadas (prueba con hasta {MAX_TAB} pulsaciones de Tab)",
        "desc": "El foco avanzó con Tab sin quedar atrapado. La prueba no cubre el contenido dentro de iframes ni los componentes que aparecen tras una acción del usuario.",
        "wcag_link": link,
    }]


async def check_area_interaccion(page) -> list:
    """Área de interacción mínima de 44×44 px (2.5.5, AAA del Decreto 406/022). Usa el mismo código que el módulo AAA."""
    return await _aaa.check_255_area_interaccion(page)


async def check_sin_limite_tiempo(page) -> list:
    """Límites de tiempo (2.2.1): meta refresh con retardo e indicios de temporizadores en el código."""
    result = await page.evaluate("""
        () => {
            const html = document.documentElement.innerHTML.toLowerCase();
            const metaEl = document.querySelector('meta[http-equiv="refresh"]');
            // Retardo en segundos: la redirección inmediata (0 s) no limita el tiempo del usuario (F41).
            const mm = metaEl ? (metaEl.getAttribute('content') || '').trim().match(/^(\\d+(?:\\.\\d+)?)/) : null;
            const metaRefresh = !!metaEl && (!mm || parseFloat(mm[1]) > 0);
            const tieneTimeout = ['settimeout', 'setinterval', 'countdown', 'timer', 'expire']
                .filter(k => html.includes(k)).length > 1;

            return {
                metaRefresh: !!metaRefresh,
                tieneTimeout
            };
        }
    """)

    if result["metaRefresh"]:
        return [{
            "type": "error", "icon": "✕",
            "code": "WCAG 2.2.1",
            "title": "Redirección automática detectada (meta refresh)",
            "desc": "La página se recarga o redirige sola tras un tiempo fijo, sin que la persona pueda ampliarlo ni desactivarlo. Quien necesita más tiempo para leer o completar una tarea puede perder lo que estaba haciendo.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/timing-adjustable.html",
        }]
    elif result["tieneTimeout"]:
        return [{
            "type": "warning", "icon": "⚠",
            "code": "WCAG 2.2.1",
            "title": "Posibles límites de tiempo detectados — Revisión requerida",
            "desc": "Se detectaron indicadores de timeouts o contadores. Verificar que el usuario pueda extender o desactivar el límite de tiempo.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/timing-adjustable.html",
        }]
    else:
        return [{
            "type": "passed", "icon": "✓",
            "code": "WCAG 2.2.1",
            "title": "Sin límites de tiempo detectados",
            "desc": "No se encontraron mecanismos de timeout que puedan perjudicar a usuarios que necesitan más tiempo.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/timing-adjustable.html",
        }]
