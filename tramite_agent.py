"""
tramite_agent.py — Agente de análisis de trámite
Navega el flujo de registro/creación de usuario de un organismo estatal
y evalúa la accesibilidad en cada paso del proceso.
"""

import anthropic
import base64
import asyncio
from playwright.async_api import async_playwright


client = anthropic.Anthropic()

DATOS_FICTICIOS = {
    "nombre":    "Juan",
    "apellido":  "Pérez",
    "email":     "juan.perez.test@example.com",
    "password":  "Test1234!",
    "cedula":    "12345678",
    "telefono":  "099123456",
    "fecha_nac": "01/01/1990",
}


async def analizar_tramite(url: str) -> dict:
    """
    Analiza el flujo de registro/creación de usuario de un sitio.
    Retorna un reporte con pasos, hallazgos y evaluación de accesibilidad.
    """
    pasos = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AccesibleUY/1.0"
        )
        page = await context.new_page()

        try:
            # ── Paso 1: Página principal ──────────────────────────────────────
            await page.goto(url, wait_until="networkidle", timeout=30000)
            await page.wait_for_timeout(2000)

            screenshot = await tomar_screenshot(page)
            html_actual = await page.content()

            analisis_inicio = await analizar_paso_con_claude(
                page=page,
                screenshot=screenshot,
                html=html_actual,
                url_actual=page.url,
                descripcion_paso="Página principal del organismo",
                pregunta="¿Es accesible la página principal? ¿Hay skip links, navegación por teclado, contraste adecuado? ¿Se puede encontrar fácilmente el acceso para registrarse o crear una cuenta?"
            )

            enlace_registro, tipo_acceso = await encontrar_enlace_registro(page)

            pasos.append({
                "numero":     1,
                "titulo":     "Página principal",
                "url":        page.url,
                "screenshot": screenshot,
                "hallazgos":  analisis_inicio["hallazgos"],
                "score":      analisis_inicio["score"],
                "resumen":    analisis_inicio["resumen"],
                "exito":      True,
                "accion":     f"Acceso encontrado ({tipo_acceso}): {enlace_registro}" if enlace_registro else "No se encontró acceso digital en el sitio",
            })

            if not enlace_registro:
                await browser.close()
                return _armar_resultado(url, pasos, "No se encontró flujo de registro ni acceso digital en este sitio.")

            # ── Paso 2: Navegar al acceso/registro ───────────────────────────
            try:
                await page.goto(enlace_registro, wait_until="networkidle", timeout=20000)
            except Exception:
                await page.goto(enlace_registro, wait_until="domcontentloaded", timeout=15000)
            await page.wait_for_timeout(1500)

            # Detectar si el portal es restringido
            restriccion = await _detectar_restriccion(page)
            screenshot  = await tomar_screenshot(page)
            html_actual = await page.content()

            if restriccion or tipo_acceso == "acceso_digital":
                analisis_acceso = await analizar_paso_con_claude(
                    page=page,
                    screenshot=screenshot,
                    html=html_actual,
                    url_actual=page.url,
                    descripcion_paso="Portal de acceso digital",
                    pregunta="¿Es accesible este portal de acceso? Evaluá: el formulario de login, labels, contraste, navegación por teclado, y si hay opción de registro para nuevos usuarios."
                )

                hallazgos_extra = analisis_acceso["hallazgos"]
                resumen_acceso  = analisis_acceso["resumen"]

                if restriccion:
                    hallazgos_extra.insert(0, {
                        "tipo":        "advertencia",
                        "criterio":    "Acceso ciudadano",
                        "descripcion": f"El portal digital está restringido a perfiles específicos. {restriccion} El ciudadano común no puede realizar trámites digitales en este sitio."
                    })
                    resumen_acceso = f"Acceso restringido detectado: {restriccion[:150]}. " + resumen_acceso

                pasos.append({
                    "numero":     2,
                    "titulo":     "Portal de acceso digital",
                    "url":        page.url,
                    "screenshot": screenshot,
                    "hallazgos":  hallazgos_extra,
                    "score":      analisis_acceso["score"],
                    "resumen":    resumen_acceso,
                    "exito":      True,
                    "accion":     "Portal de acceso analizado" + (" — acceso restringido a perfiles institucionales" if restriccion else ""),
                })

                if restriccion:
                    await browser.close()
                    return _armar_resultado(url, pasos, f"El portal digital de este organismo está restringido a perfiles institucionales específicos ({restriccion[:100]}). El ciudadano común no puede crear una cuenta ni realizar trámites digitales.")

            else:
                analisis_registro = await analizar_paso_con_claude(
                    page=page,
                    screenshot=screenshot,
                    html=html_actual,
                    url_actual=page.url,
                    descripcion_paso="Página de registro/creación de cuenta",
                    pregunta="¿Es accesible esta página de registro? Evaluá: labels en los campos, orden de tabulación, campos obligatorios marcados correctamente, mensajes de ayuda, contraste, y si el formulario es navegable con teclado."
                )

                pasos.append({
                    "numero":     2,
                    "titulo":     "Formulario de registro",
                    "url":        page.url,
                    "screenshot": screenshot,
                    "hallazgos":  analisis_registro["hallazgos"],
                    "score":      analisis_registro["score"],
                    "resumen":    analisis_registro["resumen"],
                    "exito":      True,
                    "accion":     "Formulario de registro encontrado y analizado",
                })

            # ── Paso 3: Completar el formulario ───────────────────────────────
            campos_completados = await completar_formulario(page)

            screenshot = await tomar_screenshot(page)
            html_actual = await page.content()

            analisis_completado = await analizar_paso_con_claude(
                page=page,
                screenshot=screenshot,
                html=html_actual,
                url_actual=page.url,
                descripcion_paso="Formulario completado con datos de prueba",
                pregunta="Con el formulario completado, ¿hay indicadores visuales claros de qué campos están llenos? ¿Los mensajes de validación en tiempo real son accesibles? ¿El botón de envío es claramente identificable?"
            )

            pasos.append({
                "numero":     3,
                "titulo":     "Completar formulario",
                "url":        page.url,
                "screenshot": screenshot,
                "hallazgos":  analisis_completado["hallazgos"],
                "score":      analisis_completado["score"],
                "resumen":    analisis_completado["resumen"],
                "exito":      len(campos_completados) > 0,
                "accion":     f"Campos completados: {', '.join(campos_completados)}" if campos_completados else "No se pudieron completar campos",
            })

            # ── Paso 4: Análisis de validaciones ─────────────────────────────
            validaciones = await probar_validaciones(page)

            screenshot = await tomar_screenshot(page)

            analisis_validaciones = await analizar_paso_con_claude(
                page=page,
                screenshot=screenshot,
                html=await page.content(),
                url_actual=page.url,
                descripcion_paso="Prueba de validaciones del formulario",
                pregunta="¿Los mensajes de error son accesibles? ¿Usan aria-describedby o aria-live para anunciar errores a lectores de pantalla? ¿Los campos con error son claramente identificables visualmente?"
            )

            pasos.append({
                "numero":     4,
                "titulo":     "Validaciones del formulario",
                "url":        page.url,
                "screenshot": screenshot,
                "hallazgos":  analisis_validaciones["hallazgos"],
                "score":      analisis_validaciones["score"],
                "resumen":    analisis_validaciones["resumen"],
                "exito":      True,
                "accion":     f"Validaciones probadas: {validaciones}",
            })

        except Exception as e:
            pasos.append({
                "numero":     len(pasos) + 1,
                "titulo":     "Error en el análisis",
                "url":        url,
                "screenshot": None,
                "hallazgos":  [],
                "score":      0,
                "resumen":    f"Error durante el análisis: {str(e)[:200]}",
                "exito":      False,
                "accion":     "El análisis se interrumpió por un error inesperado",
            })
        finally:
            await browser.close()

    return _armar_resultado(url, pasos)


async def tomar_screenshot(page) -> str | None:
    """Toma un screenshot y lo retorna en base64."""
    try:
        screenshot_bytes = await page.screenshot(full_page=False, type="png")
        return base64.standard_b64encode(screenshot_bytes).decode("utf-8")
    except Exception:
        return None


async def analizar_paso_con_claude(
    page,
    screenshot: str | None,
    html: str,
    url_actual: str,
    descripcion_paso: str,
    pregunta: str
) -> dict:
    """
    Usa Claude Vision si hay créditos disponibles.
    Si no, hace análisis estático del HTML como fallback.
    """
    try:
        html_resumido = html[:3000] if len(html) > 3000 else html
        content = []

        if screenshot:
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/png",
                    "data": screenshot,
                }
            })

        content.append({
            "type": "text",
            "text": f"""Sos un experto en accesibilidad web evaluando el cumplimiento del Decreto 406/022 de Uruguay (WCAG 2.1).

Estás analizando: {descripcion_paso}
URL actual: {url_actual}

{pregunta}

HTML relevante de la página:
{html_resumido}

Respondé en JSON con esta estructura exacta (sin markdown):
{{
  "score": <número del 0 al 100 indicando nivel de accesibilidad>,
  "resumen": "<resumen en 1-2 oraciones de la accesibilidad de este paso>",
  "hallazgos": [
    {{
      "tipo": "error|advertencia|ok",
      "criterio": "<criterio WCAG>",
      "descripcion": "<descripción del hallazgo>"
    }}
  ]
}}"""
        })

        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1000,
            messages=[{"role": "user", "content": content}]
        )

        import json
        texto = response.content[0].text.strip()
        texto = texto.replace("```json", "").replace("```", "").strip()
        data = json.loads(texto)

        return {
            "score":     data.get("score", 50),
            "resumen":   data.get("resumen", ""),
            "hallazgos": data.get("hallazgos", []),
            "metodo":    "vision",
        }

    except Exception as e:
        msg = str(e).lower()
        sin_creditos = any(x in msg for x in ["credit", "quota", "billing", "insufficient", "400"])

        # Fallback: análisis estático con Playwright
        return await analizar_paso_estatico(page, url_actual, descripcion_paso, sin_creditos)


async def analizar_paso_estatico(page, url_actual: str, descripcion_paso: str, sin_creditos: bool) -> dict:
    """
    Análisis estático de accesibilidad usando page.evaluate() con Playwright.
    Fallback cuando Claude Vision no está disponible.
    """
    try:
        hallazgos = await page.evaluate("""
            () => {
                const h = [];

                // 1. Imágenes sin alt
                const imgs = Array.from(document.querySelectorAll('img'));
                const sinAlt = imgs.filter(i => !i.getAttribute('alt') && i.getAttribute('alt') !== '');
                if (sinAlt.length > 0)
                    h.push({tipo:'error', criterio:'WCAG 1.1.1', descripcion:`${sinAlt.length} imagen(s) sin atributo alt.`});
                else if (imgs.length > 0)
                    h.push({tipo:'ok', criterio:'WCAG 1.1.1', descripcion:'Todas las imágenes tienen atributo alt.'});

                // 2. Inputs sin label
                const inputs = Array.from(document.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset])'));
                const sinLabel = inputs.filter(inp => {
                    const id = inp.getAttribute('id');
                    return !(
                        (id && document.querySelector(`label[for="${id}"]`)) ||
                        inp.getAttribute('aria-label') ||
                        inp.getAttribute('aria-labelledby') ||
                        inp.closest('label')
                    );
                });
                if (sinLabel.length > 0)
                    h.push({tipo:'error', criterio:'WCAG 1.3.1', descripcion:`${sinLabel.length} campo(s) sin label asociado.`});
                else if (inputs.length > 0)
                    h.push({tipo:'ok', criterio:'WCAG 1.3.1', descripcion:'Todos los campos tienen label o aria-label.'});

                // 3. Campos obligatorios
                const required = document.querySelectorAll('[required], [aria-required="true"]');
                if (required.length > 0)
                    h.push({tipo:'ok', criterio:'WCAG 3.3.2', descripcion:`${required.length} campo(s) obligatorio(s) correctamente marcados.`});
                else if (inputs.length > 0)
                    h.push({tipo:'advertencia', criterio:'WCAG 3.3.2', descripcion:'No se detectaron campos marcados como obligatorios. Verificar si corresponde.'});

                // 4. Skip link
                const primerEnlace = document.querySelector('a');
                const tieneSkip = primerEnlace && (
                    (primerEnlace.textContent||'').toLowerCase().includes('saltar') ||
                    (primerEnlace.getAttribute('href')||'').toLowerCase().includes('skip') ||
                    (primerEnlace.getAttribute('href')||'').toLowerCase().includes('main')
                );
                if (tieneSkip)
                    h.push({tipo:'ok', criterio:'WCAG 2.4.1', descripcion:'Skip link detectado al inicio de la página.'});
                else
                    h.push({tipo:'advertencia', criterio:'WCAG 2.4.1', descripcion:'No se detectó skip link al inicio de la página.'});

                // 5. Título de página
                const titulo = document.title;
                if (titulo && titulo.trim())
                    h.push({tipo:'ok', criterio:'WCAG 2.4.2', descripcion:`Página tiene título: '${titulo.trim().substring(0,60)}'`});
                else
                    h.push({tipo:'error', criterio:'WCAG 2.4.2', descripcion:'La página no tiene título definido.'});

                // 6. Idioma declarado
                const lang = document.documentElement.getAttribute('lang');
                if (lang)
                    h.push({tipo:'ok', criterio:'WCAG 3.1.1', descripcion:`Idioma de página declarado: '${lang}'`});
                else
                    h.push({tipo:'error', criterio:'WCAG 3.1.1', descripcion:'No se declaró el idioma de la página (atributo lang en <html>).'});

                return h;
            }
        """)

    except Exception as e:
        hallazgos = [{"tipo": "advertencia", "criterio": "N/A", "descripcion": f"Error en análisis estático: {str(e)[:100]}"}]

    errores = len([h for h in hallazgos if h["tipo"] == "error"])
    oks     = len([h for h in hallazgos if h["tipo"] == "ok"])
    total   = len(hallazgos)
    score   = round((oks / total) * 100) if total > 0 else 0
    nota    = " (análisis visual no disponible — sin créditos de API)" if sin_creditos else " (análisis estático)"

    return {
        "score":     score,
        "resumen":   f"Análisis estático de {descripcion_paso}{nota}. {errores} error(es) detectado(s).",
        "hallazgos": hallazgos,
        "metodo":    "estatico",
    }


async def encontrar_enlace_registro(page) -> tuple[str | None, str]:
    """
    Busca el enlace de registro/creación de cuenta o acceso digital en la página.
    Retorna (url, tipo) donde tipo puede ser: 'registro', 'acceso_restringido', 'no_encontrado'
    """
    try:
        # Términos de registro público
        terminos_registro = [
            "a:has-text('Registrarse')",
            "a:has-text('Registro')",
            "a:has-text('Crear cuenta')",
            "a:has-text('Crear usuario')",
            "a:has-text('Nueva cuenta')",
            "a:has-text('Sign up')",
            "a:has-text('Register')",
            "a:has-text('Nuevo usuario')",
            "a:has-text('Alta de usuario')",
            "button:has-text('Registrarse')",
            "button:has-text('Crear cuenta')",
            "[href*='register']",
            "[href*='registro']",
            "[href*='signup']",
            "[href*='crear-cuenta']",
            "[href*='alta']",
        ]

        # Términos de acceso digital (puede ser restringido)
        terminos_acceso = [
            "a:has-text('Acceso digital')",
            "a:has-text('Acceso Digital')",
            "a:has-text('Portal digital')",
            "a:has-text('Ingresar')",
            "a:has-text('Iniciar sesión')",
            "a:has-text('Login')",
            "a:has-text('Acceder')",
            "a:has-text('Mi portal')",
            "a:has-text('Mi cuenta')",
            "a:has-text('Autogestión')",
            "a:has-text('Área privada')",
            "[href*='login']",
            "[href*='acceso']",
            "[href*='portal']",
            "[href*='autogestion']",
        ]

        # Primero buscar registro público
        for selector in terminos_registro:
            try:
                el = await page.query_selector(selector)
                if el:
                    href = await el.get_attribute("href")
                    if href:
                        from urllib.parse import urljoin
                        return urljoin(page.url, href), "registro"
                    await el.click(timeout=3000)
                    await page.wait_for_timeout(1500)
                    return page.url, "registro"
            except Exception:
                continue

        # Luego buscar acceso digital (puede ser restringido)
        for selector in terminos_acceso:
            try:
                el = await page.query_selector(selector)
                if el:
                    href = await el.get_attribute("href")
                    texto = await el.inner_text()
                    if href:
                        from urllib.parse import urljoin
                        return urljoin(page.url, href), "acceso_digital"
            except Exception:
                continue

        # Si no encontró nada, usar Claude
        html = await page.content()
        url, tipo = await _buscar_enlace_con_claude(html, page.url)
        return url, tipo

    except Exception:
        return None, "no_encontrado"


async def _detectar_restriccion(page) -> str | None:
    """
    Detecta si el portal de acceso es restringido a perfiles específicos.
    Retorna el texto de restricción o None.
    """
    try:
        html = await page.content()
        terminos_restriccion = [
            "exclusivo para", "exclusivo a", "solo para",
            "únicamente para", "perfiles habilitados",
            "escribanos", "inversores", "proveedores",
            "acceso restringido", "usuarios habilitados"
        ]
        html_lower = html.lower()
        for termino in terminos_restriccion:
            if termino in html_lower:
                # Extraer contexto
                idx = html_lower.find(termino)
                contexto = html[max(0, idx-50):idx+200]
                # Limpiar HTML tags
                import re
                contexto_limpio = re.sub(r'<[^>]+>', ' ', contexto).strip()
                contexto_limpio = ' '.join(contexto_limpio.split())
                return contexto_limpio[:300]
        return None
    except Exception:
        return None


async def _buscar_enlace_con_claude(html: str, url_base: str) -> tuple[str | None, str]:
    """Usa Claude para encontrar el enlace de registro o acceso en el HTML."""
    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=300,
            messages=[{
                "role": "user",
                "content": f"""En este HTML de un sitio gubernamental uruguayo, encontrá el enlace para registrarse, crear cuenta, o acceder digitalmente.
Respondé en este formato exacto:
URL: <url completa o "none">
TIPO: <"registro" si es registro público, "acceso_digital" si es login/acceso, "no_encontrado" si no hay nada>

URL base: {url_base}
HTML (primeros 5000 chars): {html[:5000]}"""
            }]
        )
        texto = response.content[0].text.strip()
        url_line  = next((l for l in texto.split('\n') if l.startswith('URL:')), 'URL: none')
        tipo_line = next((l for l in texto.split('\n') if l.startswith('TIPO:')), 'TIPO: no_encontrado')
        url  = url_line.replace('URL:', '').strip()
        tipo = tipo_line.replace('TIPO:', '').strip()
        if url.lower() == 'none' or not url.startswith('http'):
            url = None
        return url, tipo
    except Exception:
        return None, "no_encontrado"


async def completar_formulario(page) -> list:
    """
    Intenta completar los campos del formulario con datos ficticios.
    Retorna lista de campos completados.
    """
    campos_completados = []

    mapeo_campos = [
        (["nombre", "name", "first_name", "firstname", "primer_nombre"], DATOS_FICTICIOS["nombre"]),
        (["apellido", "lastname", "last_name", "surname", "primer_apellido"], DATOS_FICTICIOS["apellido"]),
        (["email", "correo", "mail", "e-mail"], DATOS_FICTICIOS["email"]),
        (["password", "contraseña", "clave", "pass"], DATOS_FICTICIOS["password"]),
        (["confirm_password", "confirmar", "repeat_password", "password2"], DATOS_FICTICIOS["password"]),
        (["cedula", "ci", "documento", "dni", "rut"], DATOS_FICTICIOS["cedula"]),
        (["telefono", "phone", "tel", "celular", "movil"], DATOS_FICTICIOS["telefono"]),
    ]

    for keywords, valor in mapeo_campos:
        for keyword in keywords:
            try:
                # Buscar por name, id o placeholder
                selectores = [
                    f"input[name*='{keyword}' i]",
                    f"input[id*='{keyword}' i]",
                    f"input[placeholder*='{keyword}' i]",
                ]
                for sel in selectores:
                    el = await page.query_selector(sel)
                    if el:
                        visible = await el.is_visible()
                        if visible:
                            await el.fill(valor, timeout=2000)
                            campos_completados.append(keyword)
                            break
            except Exception:
                continue

    return campos_completados


async def probar_validaciones(page) -> str:
    """
    Prueba las validaciones haciendo submit sin datos o con datos inválidos.
    Retorna descripción de lo que se probó.
    """
    try:
        # Buscar y hacer click en submit sin completar para ver mensajes de error
        submit = await page.query_selector("button[type='submit'], input[type='submit'], button:has-text('Enviar'), button:has-text('Registrar'), button:has-text('Crear')")
        if submit:
            # Limpiar un campo para forzar error de validación
            primer_input = await page.query_selector("input[required], input[type='email']")
            if primer_input:
                await primer_input.fill("", timeout=2000)
            await submit.click(timeout=3000)
            await page.wait_for_timeout(1500)
            return "Submit probado — mensajes de error evaluados"
        return "No se encontró botón de submit"
    except Exception:
        return "No se pudieron probar las validaciones"


def _armar_resultado(url: str, pasos: list, mensaje_error: str = None) -> dict:
    """Arma el resultado final del análisis de trámite."""
    scores = [p["score"] for p in pasos if p.get("score") is not None]
    score_promedio = round(sum(scores) / len(scores)) if scores else 0

    total_hallazgos = []
    for p in pasos:
        total_hallazgos.extend(p.get("hallazgos", []))

    errores      = len([h for h in total_hallazgos if h.get("tipo") == "error"])
    advertencias = len([h for h in total_hallazgos if h.get("tipo") == "advertencia"])
    oks          = len([h for h in total_hallazgos if h.get("tipo") == "ok"])

    # Determinar estado del flujo
    titulos = [p.get("titulo","").lower() for p in pasos]
    acciones = [p.get("accion","").lower() for p in pasos]

    es_acceso_digital = any("acceso_digital" in a for a in acciones)
    tiene_registro    = any("formulario de registro" in t or "registro" in t for t in titulos)
    tiene_validaciones= any("validacion" in t for t in titulos)

    if mensaje_error:
        if "restringido" in mensaje_error.lower():
            estado_flujo = "restringido"
            resumen_ejecutivo = f"⚠ Acceso restringido — El portal digital de este organismo no permite el registro de ciudadanos comunes. {mensaje_error}"
        else:
            estado_flujo = "no_encontrado"
            resumen_ejecutivo = f"✕ Trámite no disponible — {mensaje_error}"
    elif es_acceso_digital and not tiene_registro:
        # Encontró portal de login pero no de registro
        estado_flujo = "restringido"
        resumen_ejecutivo = "⚠ Portal de acceso sin registro público — El agente encontró un portal de acceso digital pero no detectó opción para crear una cuenta nueva. El ciudadano necesita credenciales previas para acceder."
    elif tiene_registro and tiene_validaciones:
        estado_flujo = "completado"
        resumen_ejecutivo = "✓ Flujo analizado completamente — El agente encontró el formulario de registro, completó los campos con datos de prueba y evaluó las validaciones. No se realizó el envío final del formulario."
    elif tiene_registro:
        estado_flujo = "parcial"
        resumen_ejecutivo = "⚠ Flujo parcialmente analizado — El agente encontró el formulario de registro pero no pudo completar todos los pasos del análisis."
    else:
        estado_flujo = "no_encontrado"
        resumen_ejecutivo = "✕ No se encontró flujo de registro público en este sitio."

    return {
        "url":              url,
        "score":            score_promedio,
        "total_pasos":      len(pasos),
        "pasos":            pasos,
        "estado_flujo":     estado_flujo,
        "resumen_ejecutivo": resumen_ejecutivo,
        "resumen_stats": {
            "errores":      errores,
            "advertencias": advertencias,
            "ok":           oks,
        },
        "mensaje_error": mensaje_error,
    }
