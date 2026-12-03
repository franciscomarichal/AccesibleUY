"""
synthetic_person.py — Análisis narrativo por perfil de discapacidad
Usa la API de Claude para generar una interpretación asistida por IA
de la experiencia de navegación desde la perspectiva de cada perfil.

Aclaración metodológica: este módulo no simula usuarios reales con discapacidad.
Genera una interpretación basada en criterios WCAG 2.1 y el documento WAI
"How People with Disabilities Use the Web" (W3C, 2023), informada por los
hallazgos técnicos del análisis automático.
"""

import anthropic
import os
from dotenv import load_dotenv

load_dotenv()

# Inicializar cliente de Anthropic
client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

# Definición de perfiles
PERFILES = {
    "lector_pantalla": {
        "nombre": "🦯 Lector de pantalla (ceguera total)",
        "contexto": """Analizás la experiencia de una persona ciega que navega 
        exclusivamente con un lector de pantalla (JAWS o NVDA) y teclado. 
        Esta persona no puede ver el contenido visual, depende completamente 
        del texto alternativo, los landmarks ARIA, la estructura de encabezados 
        y el orden lógico del DOM para orientarse en la página."""
    },
    "baja_vision": {
        "nombre": "👁️ Baja visión",
        "contexto": """Analizás la experiencia de una persona con baja visión 
        que usa el sitio con zoom al 200%, alto contraste y fuentes grandes. 
        Esta persona puede ver parcialmente pero necesita alto contraste, 
        texto grande y que el contenido no se rompa al hacer zoom."""
    },
    "motriz": {
        "nombre": "🖱️ Dificultad motriz",
        "contexto": """Analizás la experiencia de una persona con dificultad 
        motriz fina que navega exclusivamente con teclado, sin mouse. 
        Esta persona necesita que todos los elementos sean alcanzables con Tab, 
        que el foco sea visible, que los botones sean grandes y que no haya 
        límites de tiempo estrictos."""
    },
    "cognitiva": {
        "nombre": "🧠 Discapacidad cognitiva (dislexia/TDAH)",
        "contexto": """Analizás la experiencia de una persona con dislexia o TDAH 
        que necesita texto claro, sin justificar, con buen interlineado, 
        sin animaciones que distraigan y con una estructura predecible y consistente. 
        Esta persona puede tener dificultades para procesar información compleja 
        o seguir instrucciones ambiguas."""
    },
    "auditiva": {
        "nombre": "👂 Discapacidad auditiva",
        "contexto": """Analizás la experiencia de una persona sorda o con hipoacusia 
        que no puede acceder a contenido de audio sin alternativas textuales. 
        Esta persona necesita subtítulos en videos, transcripciones de audio 
        y que las notificaciones no dependan exclusivamente del sonido."""
    }
}


def generar_narrativa(perfil_id: str, url: str, hallazgos: list) -> str:
    """
    Genera una narrativa de experiencia de usuario para un perfil de discapacidad
    basada en los hallazgos técnicos del análisis WCAG.
    """
    if perfil_id not in PERFILES:
        return "Perfil no reconocido."

    perfil = PERFILES[perfil_id]

    # Filtrar hallazgos relevantes
    errores  = [h for h in hallazgos if h.get("type") == "error"]
    warnings = [h for h in hallazgos if h.get("type") == "warning"]

    # Construir resumen de hallazgos para el prompt
    resumen_hallazgos = ""
    if errores:
        resumen_hallazgos += f"ERRORES DETECTADOS ({len(errores)}):\n"
        for e in errores[:8]:
            resumen_hallazgos += f"- [{e.get('code','')}] {e.get('title','')}: {e.get('desc','')[:150]}\n"

    if warnings:
        resumen_hallazgos += f"\nADVERTENCIAS ({len(warnings)}):\n"
        for w in warnings[:5]:
            resumen_hallazgos += f"- [{w.get('code','')}] {w.get('title','')}\n"

    if not resumen_hallazgos:
        resumen_hallazgos = "No se detectaron errores significativos en el análisis automático."

    # Construir prompt
    prompt = f"""Sos un experto en accesibilidad web con profundo conocimiento de las 
pautas WCAG 2.1 y del documento WAI "How People with Disabilities Use the Web" (W3C, 2023).

{perfil['contexto']}

Se analizó el sitio web: {url}

Los siguientes problemas de accesibilidad fueron detectados automáticamente:

{resumen_hallazgos}

Tu tarea es redactar un párrafo narrativo (máximo 150 palabras) que describa de forma 
concreta y humana qué barreras encontraría esta persona al intentar navegar el sitio. 
Mencioná acciones específicas que no podría realizar o que le resultarían difíciles.
Usá un tono técnico pero comprensible.

Importante: no uses frases genéricas. Basate estrictamente en los hallazgos listados.
Si no hay errores relevantes para este perfil, indicalo brevemente."""

    try:
        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=300,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        return message.content[0].text

    except Exception as e:
        return f"No se pudo generar el análisis narrativo: {str(e)}"


def analizar_todos_los_perfiles(url: str, hallazgos: list) -> list:
    """
    Genera narrativas para los 5 perfiles de discapacidad.
    """
    resultados = []

    for perfil_id, perfil_info in PERFILES.items():
        narrativa = generar_narrativa(perfil_id, url, hallazgos)
        resultados.append({
            "id":        perfil_id,
            "nombre":    perfil_info["nombre"],
            "narrativa": narrativa
        })

    return resultados