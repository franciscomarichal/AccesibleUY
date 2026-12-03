"""
checks/html_syntax.py
Validación de sintaxis HTML usando la API del validador W3C.
"""

import requests


def check(html: str, url: str) -> list:
    """
    Envía el HTML al validador W3C y retorna los hallazgos.
    """
    try:
        response = requests.post(
            "https://validator.w3.org/nu/?out=json",
            headers={
                "Content-Type": "text/html; charset=utf-8",
                "User-Agent": "AccesibleUY/1.0 (verificador-accesibilidad-uruguay)"
            },
            data=html.encode("utf-8"),
            timeout=15
        )
        data = response.json()
        messages = data.get("messages", [])

    except Exception as e:
        return [{
            "type": "warning",
            "icon": "⚠",
            "code": "W3C Syntax",
            "title": "No se pudo conectar al validador W3C",
            "desc": f"El servicio de validación W3C no estuvo disponible: {str(e)}. Verificar manualmente en https://validator.w3.org",
            "impact": "",
            "wcag_link": "https://validator.w3.org",
            "module": "html-syntax",
        }]

    findings = []
    errors   = [m for m in messages if m.get("type") == "error"]
    warnings = [m for m in messages if m.get("type") in ("info", "warning")]

    # Reportar hasta 5 errores de sintaxis
    for err in errors[:5]:
        findings.append({
            "type": "error",
            "icon": "✕",
            "code": "W3C HTML Syntax",
            "title": f"Error de sintaxis HTML (línea {err.get('lastLine', '?')})",
            "desc": err.get("message", "Error desconocido"),
            "impact": "serious",
            "wcag_link": "https://www.w3.org/TR/WCAG21/#parsing",
            "module": "html-syntax",
        })

    # Reportar hasta 3 advertencias
    for warn in warnings[:3]:
        findings.append({
            "type": "warning",
            "icon": "⚠",
            "code": "W3C HTML Warning",
            "title": f"Advertencia de sintaxis (línea {warn.get('lastLine', '?')})",
            "desc": warn.get("message", "Advertencia desconocida"),
            "impact": "minor",
            "wcag_link": "https://www.w3.org/TR/WCAG21/#parsing",
            "module": "html-syntax",
        })

    if not errors and not warnings:
        findings.append({
            "type": "passed",
            "icon": "✓",
            "code": "W3C HTML Syntax",
            "title": "Sintaxis HTML válida",
            "desc": "El validador W3C no encontró errores de sintaxis HTML. El código es interoperable con tecnologías asistivas.",
            "impact": "",
            "wcag_link": "https://validator.w3.org",
            "module": "html-syntax",
        })
    elif not errors and warnings:
        findings.append({
            "type": "passed",
            "icon": "✓",
            "code": "W3C HTML Syntax",
            "title": "Sin errores críticos de sintaxis",
            "desc": f"No se encontraron errores. Se detectaron {len(warnings)} advertencia(s) menores.",
            "impact": "",
            "wcag_link": "https://validator.w3.org",
            "module": "html-syntax",
        })

    return findings
