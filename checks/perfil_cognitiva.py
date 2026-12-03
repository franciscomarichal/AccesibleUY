"""
checks/perfil_cognitiva.py
Simula la experiencia de una persona con discapacidad cognitiva (dislexia, TDAH).
Verifica legibilidad, ausencia de distracciones, lenguaje claro y estructura predecible.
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
    "id": "cognitiva",
    "nombre": "🧠 Cognitiva (dislexia/TDAH)",
    "descripcion": "Simula dificultades de lectura, concentración y procesamiento de información.",
}


async def check(page) -> dict:
    """
    Perfil Cognitiva (categoría Cognitive y learning de W3C). Asignación de criterios (30/11/2026): la EN 301 549
    («Usage with limited cognition, language or learning») y la Section 508 («With Limited Language, Cognitive,
    and Learning Abilities») deben incluir el criterio y la verificación debe detectar una barrera para este
    grupo; 1.4.12, que la Section 508 no cubre, con la EN 301 549 sola. Excepción: 2.3.1 se mantiene porque
    W3C («How People with Disabilities Use the Web») lo nombra en el texto de discapacidad cognitiva.
    Ver Mapeo_Barreras_WCAG_Perfiles.docx, sección 8.
    Se agregaron 1.1.1, 2.4.1, 2.4.4, 2.4.3 (solo tabindex positivo; 2.1.1 no, porque la EN 301 549 no lo
    asigna a este grupo), 1.2.1 y 1.2.2.
    Incluye los criterios que comparte con otros perfiles: 2.4.7 y 2.2.1 (Motriz), 1.4.2, 1.2.1 y 1.2.2
    (Auditiva), 1.4.12 (Baja visión), 1.1.1, 2.4.1, 2.4.4, 2.4.3, 1.3.1/2.4.6, 1.3.1/4.1.2, 3.1.1 y 3.3.1
    (Lector de pantalla) y 3.3.2 (Baja visión).
    """
    findings = []
    motriz = _hermano("perfil_motriz")
    lector = _hermano("perfil_lector_pantalla")
    auditiva = _hermano("perfil_auditiva")

    findings += await motriz.check_sin_limite_tiempo(page)      # 2.2.1
    findings += await check_texto_justificado(page)
    findings += await check_animaciones(page)
    findings += await check_estructura_predecible(page)         # 3.3.2
    findings += await check_lenguaje(page)
    findings += await check_parpadeo(page)
    findings += await auditiva.check_autoplay_audio(page)       # 1.4.2
    findings += await auditiva.check_videos_subtitulos(page)    # 1.2.2
    findings += await auditiva.check_audio_transcripcion(page)  # 1.2.1
    findings += await lector.check_orden_lectura(page)          # 1.3.1 / 2.4.6
    findings += await lector.check_etiquetas(page)              # 1.3.1 / 4.1.2
    findings += await lector.check_errores_requeridos(page)     # 3.3.1
    findings += await lector.check_imagenes_aria(page)          # 1.1.1
    findings += await lector.check_skip_links(page)             # 2.4.1
    findings += await lector.check_links_descriptivos(page)     # 2.4.4
    findings += await motriz.check_orden_foco(page)             # 2.4.3 (solo tabindex positivo)
    # Las pruebas que mueven el foco o el viewport van al final.
    findings += await _hermano("perfil_baja_vision").check_espaciado_texto(page)   # 1.4.12
    findings += await motriz.check_foco_teclado(page)           # 2.4.7

    return {"perfil": PERFIL, "findings": findings}


async def check_texto_justificado(page) -> list:
    """Presentación visual (1.4.8, AAA del Decreto 406/022): texto justificado e interlineado menor a 1,5.
    Usa el mismo código que el módulo AAA."""
    return await _aaa.check_148_presentacion_visual(page, usar_vision=False)


async def check_animaciones(page) -> list:
    """Las animaciones y movimientos pueden ser muy distractores para personas con TDAH."""
    result = await page.evaluate("""
        () => {
            // Buscar animaciones CSS activas
            const animados = Array.from(document.querySelectorAll('*')).filter(el => {
                const s = window.getComputedStyle(el);
                return (
                    (s.animationName && s.animationName !== 'none' && s.animationDuration !== '0s') ||
                    (s.transition && s.transition !== 'all 0s ease 0s' && s.transitionDuration !== '0s')
                );
            });

            // Buscar GIFs animados
            const gifs = Array.from(document.querySelectorAll('img')).filter(img =>
                img.src.toLowerCase().includes('.gif')
            );

            // Buscar videos en autoplay
            const videosAutoplay = Array.from(document.querySelectorAll('video[autoplay]'));

            return {
                animados: animados.length,
                gifs: gifs.length,
                videosAutoplay: videosAutoplay.length,
                videosSinControles: videosAutoplay.filter(v => !v.controls).length
            };
        }
    """)

    findings = []

    if result["videosSinControles"] > 0:
        findings.append({
            "type": "error", "icon": "✕",
            "code": "WCAG 2.2.2",
            "title": f"{result['videosSinControles']} video(s) en reproducción automática y sin controles",
            "desc": "El video se inicia solo y no tiene controles para pausarlo. WCAG 2.2.2 exige un mecanismo de pausa cuando el contenido se mueve más de 5 segundos y se presenta junto a otro contenido; la duración no se mide.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/pause-stop-hide.html",
        })
    if result["videosAutoplay"] > result["videosSinControles"]:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 2.2.2",
            "title": f"{result['videosAutoplay'] - result['videosSinControles']} video(s) en reproducción automática con controles — Revisión requerida",
            "desc": "El video se inicia solo pero tiene controles. Cumple 2.2.2 si la persona puede pausarlo; verificar manualmente que los controles estén disponibles desde el inicio.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/pause-stop-hide.html",
        })

    if result["gifs"] > 0:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 2.2.2",
            "title": f"{result['gifs']} imagen(es) GIF animada(s)",
            "desc": "Los GIFs animados en bucle son muy distractores para personas con TDAH y pueden provocar convulsiones en personas con epilepsia fotosensible. Verificar si son necesarios.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/pause-stop-hide.html",
        })

    if not findings:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 2.2.2",
            "title": "Sin animaciones disruptivas detectadas",
            "desc": "No se encontraron videos en autoplay ni GIFs animados que puedan distraer a usuarios con TDAH.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/pause-stop-hide.html",
        })

    return findings


async def check_estructura_predecible(page) -> list:
    """Campos obligatorios sin instrucciones asociadas por aria-describedby (3.3.2). Compartido con Baja visión."""
    result = await page.evaluate("""
        () => {""" + _hermano("perfil_lector_pantalla").JS_OCULTO + """
            // Verificar que los elementos de formulario tengan instrucciones claras (se excluyen los ocultos)
            const inputs = Array.from(document.querySelectorAll('input[required], select[required]')).filter(el => !_oculto(el));
            const sinInstruccion = Array.from(inputs).filter(input => {
                const id = input.id;
                const label = id ? document.querySelector(`label[for="${id}"]`) : null;
                const ariaDesc = input.getAttribute('aria-describedby');
                const desc = ariaDesc ? document.getElementById(ariaDesc) : null;
                return !desc;
            });

            // Verificar que los errores sean descriptivos
            const errores = document.querySelectorAll('[role="alert"], .error-message, .alert');
            const erroresVacios = Array.from(errores).filter(e => e.textContent.trim().length < 5);

            return {
                inputsSinInstruccion: sinInstruccion.length,
                erroresVacios: erroresVacios.length
            };
        }
    """)

    findings = []

    if result["inputsSinInstruccion"] > 0:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 3.3.2",
            "title": f"{result['inputsSinInstruccion']} campo(s) obligatorio(s) sin instrucciones de formato",
            "desc": "Los campos requeridos deben indicar claramente qué formato se espera (ej: 'Fecha: DD/MM/AAAA').",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/labels-or-instructions.html",
        })

    if not findings:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 3.3.2",
            "title": "Campos obligatorios con instrucciones",
            "desc": "No se encontraron campos obligatorios sin instrucciones (aria-describedby).",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/labels-or-instructions.html",
        })

    return findings


async def check_lenguaje(page) -> list:
    """Verifica que el idioma de la página esté declarado (3.1.1). Compartido con Lector de pantalla."""
    result = await page.evaluate("""
        () => {
            const lang = document.documentElement.getAttribute('lang');
            return { lang };
        }
    """)

    findings = []

    if not result["lang"]:
        findings.append({
            "type": "error", "icon": "✕",
            "code": "WCAG 3.1.1",
            "title": "Idioma de la página no declarado",
            "desc": "Sin el atributo lang en <html>, los lectores de pantalla y los programas de texto a voz pueden aplicar reglas de pronunciación incorrectas, lo que dificulta comprender el contenido.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/language-of-page.html",
        })
    elif result["lang"] and not result["lang"].startswith("es"):
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 3.1.1",
            "title": f"Idioma declarado como '{result['lang']}' — verificar si es correcto",
            "desc": "Para sitios uruguayos se espera lang='es' o lang='es-UY'. Un idioma incorrecto afecta la pronunciación del lector de pantalla.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/language-of-page.html",
        })
    else:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 3.1.1",
            "title": f"Idioma correctamente declarado (lang='{result['lang']}')",
            "desc": "El idioma de la página está declarado correctamente, permitiendo la pronunciación correcta por lectores de pantalla.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/language-of-page.html",
        })

    return findings


async def check_parpadeo(page) -> list:
    """
    Aviso (revisión manual) sobre animaciones CSS infinitas de ciclo menor a 333 ms.
    No mide destellos reales (2.3.1 trata de más de 3 destellos por segundo en un área grande):
    solo indica dónde conviene mirar. Las animaciones que se ejecutan una vez no se marcan.
    """
    result = await page.evaluate("""
        () => {
            const lista = v => (v || '').split(',').map(x => x.trim());
            const aSeg = t => t.endsWith('ms') ? parseFloat(t) / 1000 : parseFloat(t);
            const peligrosos = Array.from(document.querySelectorAll('*')).filter(el => {
                const s = window.getComputedStyle(el);
                if (s.animationName === 'none') return false;
                const durs = lista(s.animationDuration), iters = lista(s.animationIterationCount);
                return lista(s.animationName).some((n, i) => {
                    if (n === 'none') return false;
                    const dur = aSeg(durs[i % durs.length]);
                    const it = iters[i % iters.length];
                    return it === 'infinite' && dur > 0 && dur < 0.333;
                });
            });
            return { peligrosos: peligrosos.length };
        }
    """)

    if result["peligrosos"] > 0:
        return [{
            "type": "warning", "icon": "⚠",
            "code": "WCAG 2.3.1",
            "title": f"{result['peligrosos']} elemento(s) con animación infinita de ciclo menor a 333 ms — Revisión requerida",
            "desc": "Se detectaron animaciones CSS que se repiten sin fin con ciclos menores a 333 ms (más de 3 por segundo). Es un indicio, no una confirmación: el criterio 2.3.1 trata de destellos de gran área, que este chequeo no mide. Revisar manualmente si hay parpadeo.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/three-flashes-or-below-threshold.html",
        }]
    else:
        return [{
            "type": "passed", "icon": "✓",
            "code": "WCAG 2.3.1",
            "title": "Sin animaciones infinitas de ciclo menor a 333 ms",
            "desc": "No se detectaron animaciones CSS repetidas sin fin con frecuencia mayor a 3 por segundo. No se miden destellos reales ni contenido que parpadea por otros medios (video, GIF, JavaScript).",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/three-flashes-or-below-threshold.html",
        }]
