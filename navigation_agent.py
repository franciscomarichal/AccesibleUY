"""
navigation_agent.py — Agente navegador para perfiles de discapacidad
Usa Claude + Playwright para simular la navegación de personas con discapacidad.

Modos:
  - DOM: navega basándose en el código HTML (lector de pantalla, motriz, cognitiva, auditiva)
  - Screenshot: navega basándose en capturas de pantalla (baja visión)

Tareas que intenta realizar:
  1. Buscar información de contacto
  2. Navegar buscando información general
  3. Intentar iniciar un trámite en línea
  4. Intentar acceder al login (si existe)
"""

import anthropic
import os
import base64
import json
from pathlib import Path
from playwright.async_api import async_playwright
from dotenv import load_dotenv

# Cargar .env desde la misma carpeta que este archivo
load_dotenv(dotenv_path=Path(__file__).parent / ".env")

client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

PERFILES_NAVEGACION = {
    "lector_pantalla": {
        "nombre": "🦯 Lector de pantalla (ceguera total)",
        "modo": "dom",
        "contexto": """Sos una persona ciega que navega exclusivamente con un lector de 
        pantalla (JAWS) y teclado. No podés ver la pantalla. Solo podés interactuar con 
        elementos que tengan texto, etiquetas ARIA, roles semánticos correctos o texto alternativo.
        Navegás presionando Tab entre elementos interactivos y escuchando lo que JAWS anuncia.
        Reportá exactamente qué anunciaría JAWS en cada paso y qué barreras encontrás."""
    },
    "baja_vision": {
        "nombre": "👁️ Baja visión",
        "modo": "screenshot",
        "contexto": """Sos una persona con baja visión que usa el sitio con zoom al 200% 
        y alto contraste. Podés ver parcialmente la pantalla pero necesitás texto grande, 
        buen contraste y que el contenido no se rompa al hacer zoom.
        Analizá la imagen de la pantalla e identificá qué elementos son difíciles de ver, 
        leer o distinguir para alguien con baja visión."""
    },
    "motriz": {
        "nombre": "🖱️ Dificultad motriz",
        "modo": "dom",
        "contexto": """Sos una persona con dificultad motriz fina que navega exclusivamente 
        con teclado, sin mouse. Necesitás que todos los elementos sean alcanzables con Tab,
        que el foco sea visible y que los botones sean grandes.
        Reportá si cada elemento interactivo es alcanzable con teclado y si el orden de 
        tabulación es lógico."""
    },
    "cognitiva": {
        "nombre": "🧠 Discapacidad cognitiva",
        "modo": "dom",
        "contexto": """Sos una persona con dislexia y TDAH que necesita interfaces simples,
        predecibles y sin distracciones. Te cuesta procesar mucho texto junto, instrucciones 
        ambiguas o estructuras de navegación inconsistentes.
        Reportá si la estructura del sitio es clara, predecible y fácil de seguir."""
    },
    "auditiva": {
        "nombre": "👂 Discapacidad auditiva",
        "modo": "dom",
        "contexto": """Sos una persona sorda que no puede acceder a contenido de audio.
        Necesitás subtítulos en videos, transcripciones y que las notificaciones no 
        dependan del sonido.
        Reportá si hay contenido multimedia sin alternativas textuales."""
    }
}

TAREAS = [
    {
        "id": "contacto",
        "nombre": "Buscar información de contacto",
        "descripcion": "Intentá encontrar datos de contacto del organismo (teléfono, email, dirección, formulario de contacto)"
    },
    {
        "id": "informacion",
        "nombre": "Navegar buscando información",
        "descripcion": "Intentá encontrar información general sobre los servicios que ofrece el organismo"
    },
    {
        "id": "tramite",
        "nombre": "Iniciar un trámite en línea",
        "descripcion": "Intentá encontrar e iniciar algún trámite o servicio en línea disponible"
    },
    {
        "id": "login",
        "nombre": "Acceder al área de usuario",
        "descripcion": "Intentá encontrar y acceder a la pantalla de login o área de usuario (sin completar credenciales reales)"
    }
]


async def ejecutar_agente(url: str, perfil_id: str, usar_screenshots: bool = False) -> dict:
    """Ejecuta el agente navegador para un perfil de discapacidad específico."""
    if perfil_id not in PERFILES_NAVEGACION:
        return {"error": "Perfil no reconocido"}

    perfil = PERFILES_NAVEGACION[perfil_id]
    modo   = "screenshot" if (usar_screenshots and perfil["modo"] == "screenshot") else "dom"

    resultados_tareas = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 720})
        page    = await context.new_page()

        try:
            try:
                await page.goto(url, wait_until="networkidle", timeout=30000)
            except Exception:
                await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                await page.wait_for_timeout(2000)

            for tarea in TAREAS:
                resultado = await ejecutar_tarea(page, perfil, tarea, modo, url)
                resultados_tareas.append(resultado)

        except Exception as e:
            resultados_tareas.append({
                "tarea_id":   "error",
                "tarea":      "Error general",
                "completada": False,
                "barreras":   [f"No se pudo cargar el sitio: {str(e)}"],
                "narrativa":  f"El agente no pudo acceder al sitio: {str(e)}"
            })

        await browser.close()

    return {
        "perfil_id": perfil_id,
        "nombre":    perfil["nombre"],
        "modo":      modo,
        "url":       url,
        "tareas":    resultados_tareas
    }


async def ejecutar_tarea(page, perfil: dict, tarea: dict, modo: str, url: str) -> dict:
    """Ejecuta una tarea específica con el agente."""
    if modo == "screenshot":
        contexto_pagina = await obtener_screenshot_base64(page)
        tipo_contenido  = "screenshot"
    else:
        contexto_pagina = await obtener_dom_simplificado(page)
        tipo_contenido  = "dom"

    prompt = construir_prompt(perfil, tarea, contexto_pagina, tipo_contenido, url)

    try:
        if tipo_contenido == "screenshot":
            mensaje = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=500,
                messages=[{
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type":       "base64",
                                "media_type": "image/png",
                                "data":       contexto_pagina
                            }
                        },
                        {"type": "text", "text": prompt}
                    ]
                }]
            )
        else:
            mensaje = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=500,
                messages=[{"role": "user", "content": prompt}]
            )

        return parsear_respuesta(tarea, mensaje.content[0].text)

    except Exception as e:
        return {
            "tarea_id":   tarea["id"],
            "tarea":      tarea["nombre"],
            "completada": False,
            "barreras":   [f"Error al consultar la IA: {str(e)}"],
            "narrativa":  f"No se pudo completar el análisis: {str(e)}"
        }


async def obtener_dom_simplificado(page) -> str:
    """Extrae una versión simplificada del DOM relevante para accesibilidad."""
    dom = await page.evaluate("""
        () => {
            const elements = [];

            document.querySelectorAll('main, nav, header, footer, aside, [role]').forEach(el => {
                elements.push({
                    tipo:  'landmark',
                    tag:   el.tagName,
                    role:  el.getAttribute('role') || el.tagName.toLowerCase(),
                    label: el.getAttribute('aria-label') || ''
                });
            });

            document.querySelectorAll('h1,h2,h3,h4,h5,h6').forEach(el => {
                elements.push({
                    tipo:  'encabezado',
                    nivel: el.tagName,
                    texto: el.textContent.trim().substring(0, 80)
                });
            });

            document.querySelectorAll('a[href]').forEach(el => {
                elements.push({
                    tipo:  'enlace',
                    texto: (el.textContent.trim() || el.getAttribute('aria-label') || 'sin texto').substring(0, 60),
                    href:  el.href.substring(0, 80)
                });
            });

            document.querySelectorAll('button, [role="button"], input[type="submit"]').forEach(el => {
                elements.push({
                    tipo:  'boton',
                    texto: (el.textContent.trim() || el.getAttribute('aria-label') || el.value || 'sin texto').substring(0, 60)
                });
            });

            document.querySelectorAll('input, select, textarea').forEach(el => {
                const id    = el.id;
                const label = id ? document.querySelector('label[for="' + id + '"]') : null;
                elements.push({
                    tipo:      'campo',
                    inputType: el.type || el.tagName.toLowerCase(),
                    label:     (label?.textContent.trim() || el.getAttribute('aria-label') || el.placeholder || 'sin etiqueta').substring(0, 60),
                    required:  el.required
                });
            });

            document.querySelectorAll('img').forEach(el => {
                elements.push({
                    tipo: 'imagen',
                    alt:  el.getAttribute('alt'),
                    src:  el.src.split('/').pop().substring(0, 40)
                });
            });

            return {
                titulo:    document.title,
                lang:      document.documentElement.getAttribute('lang'),
                elementos: elements.slice(0, 80)
            };
        }
    """)
    return json.dumps(dom, ensure_ascii=False, indent=2)


async def obtener_screenshot_base64(page) -> str:
    """Toma un screenshot y lo devuelve en base64."""
    screenshot_bytes = await page.screenshot(full_page=False)
    return base64.b64encode(screenshot_bytes).decode('utf-8')


def construir_prompt(perfil: dict, tarea: dict, contexto: str, tipo: str, url: str) -> str:
    """Construye el prompt para Claude según el perfil y la tarea."""
    if tipo == "screenshot":
        contexto_desc = "La imagen adjunta muestra cómo se ve el sitio web actualmente."
    else:
        contexto_desc = f"El siguiente es el contenido accesible de la página (estructura DOM simplificada):\n\n{contexto}"

    return f"""Sos un experto en accesibilidad web que simula la experiencia de navegación del siguiente perfil:

PERFIL: {perfil['nombre']}
{perfil['contexto']}

SITIO ANALIZADO: {url}

{contexto_desc}

TAREA A REALIZAR: {tarea['nombre']}
Descripción: {tarea['descripcion']}

Tu análisis debe responder en este formato exacto:

COMPLETADA: [SI/NO]
BARRERAS:
- [barrera concreta y específica]
- [barrera concreta y específica]
NARRATIVA: [Párrafo de máximo 100 palabras describiendo la experiencia real de este usuario. Sé específico con los elementos encontrados.]

Importante: basate SOLO en lo que realmente existe en el contenido de la página."""


def parsear_respuesta(tarea: dict, respuesta: str) -> dict:
    """Parsea la respuesta estructurada de Claude."""
    try:
        completada    = False
        barreras      = []
        narrativa     = ""
        modo_barreras = False

        for linea in respuesta.split('\n'):
            linea = linea.strip()
            if linea.startswith('COMPLETADA:'):
                completada = 'SI' in linea.upper()
            elif linea.startswith('BARRERAS:'):
                modo_barreras = True
            elif linea.startswith('NARRATIVA:'):
                modo_barreras = False
                narrativa = linea.replace('NARRATIVA:', '').strip()
            elif modo_barreras and linea.startswith('-'):
                barreras.append(linea[1:].strip())
            elif narrativa and not linea.startswith(('COMPLETADA', 'BARRERAS', 'NARRATIVA')) and not modo_barreras:
                narrativa += ' ' + linea

        return {
            "tarea_id":   tarea["id"],
            "tarea":      tarea["nombre"],
            "completada": completada,
            "barreras":   barreras,
            "narrativa":  narrativa.strip()
        }
    except Exception:
        return {
            "tarea_id":   tarea["id"],
            "tarea":      tarea["nombre"],
            "completada": False,
            "barreras":   ["No se pudo parsear la respuesta"],
            "narrativa":  respuesta[:300]
        }


async def analizar_todos_los_perfiles_navegacion(
    url: str,
    usar_screenshots: bool = False,
    selected_profiles: list = None
) -> list:
    """
    Ejecuta el agente navegador para los perfiles seleccionados.
    Si selected_profiles es None o vacío, corre todos.
    """
    perfiles_a_correr = selected_profiles if selected_profiles else list(PERFILES_NAVEGACION.keys())
    resultados = []

    for perfil_id in perfiles_a_correr:
        if perfil_id in PERFILES_NAVEGACION:
            resultado = await ejecutar_agente(url, perfil_id, usar_screenshots)
            resultados.append(resultado)

    return resultados
