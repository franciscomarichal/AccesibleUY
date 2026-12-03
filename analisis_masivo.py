#!/usr/bin/env python3
"""
analisis_masivo.py — AccesibleUY
Análisis desatendido de los 25 organismos estatales uruguayos (Ley 19.924 / Decreto 406/022).

Uso:
    python analisis_masivo.py                          # todos los organismos de la lista (25; los excluidos figuran como "no analizados" con su motivo)
    python analisis_masivo.py --piloto                 # AFE, INISA, ANV
    python analisis_masivo.py --organismos BCU ANEP    # organismos específicos
    python analisis_masivo.py --nivel A                # nivel WCAG (A / AA; por defecto AA)
    python analisis_masivo.py --url https://...        # probar una sola URL
    python analisis_masivo.py --sin-perfiles           # sin checks estáticos de perfiles
    python analisis_masivo.py --aaa                    # además, los 7 criterios AAA del Decreto (a demanda)
    python analisis_masivo.py --max-paginas 10         # prueba acotada: 10 páginas por organismo (salidas con "_prueba")
    python analisis_masivo.py --espera 5               # segundos de espera tras la carga de cada página (por defecto 3)

Alcance (decisiones metodológicas):
    - WCAG A y AA con axe-core. AAA queda FUERA del alcance automático, salvo que se pida --aaa.
    - --aaa (a demanda): corre además los 7 criterios AAA del Decreto 406/022 (checks/wcag_aaa_uruguay.py,
      estáticos y parciales, sin IA). Se informan aparte; NO entran en el puntaje ni en la matriz A/AA.
    - Perfiles de discapacidad: solo checks estáticos del DOM (sin IA, sin costo de API).
    - El agente de navegación con IA NO se usa en el análisis masivo.

Salidas:
    resultados/{SIGLA}.json              — resultados individuales por organismo
    reportes/{SIGLA}_reporte.pdf         — informe PDF individual
    consolidado/matriz.xlsx              — Excel con todos los organismos
    consolidado/reporte_consolidado.pdf  — PDF consolidado
    Con --aaa los nombres llevan "_aaa" ({SIGLA}_aaa.json, {SIGLA}_aaa_reporte.pdf, matriz_aaa.xlsx,
    reporte_consolidado_aaa.pdf) y con --max-paginas llevan "_prueba" (ej. {SIGLA}_aaa_prueba.json);
    en ningún caso se pisan los archivos de la corrida completa.
    analisis_masivo.log                  — log de la ejecución
    Con --revision se analizan solo las URL de la revisión manual (urls_revision de BPS, ANEP, BHU, ASSE y UTE)
    y se guardan en resultados/{SIGLA}_aaa_revision.json (con --aaa) o {SIGLA}_revision.json; no entran en la
    muestra, en la matriz ni en el consolidado.

Cambios del 02/12/2026:
  - urls_revision: las 5 URL de la evaluación manual de BPS, ANEP, BHU, ASSE y UTE (planillas "Evaluacion Manual").
  - --revision: analiza esas URL como lista fija (sin rastrear enlaces; la primera es la portada).
"""

import re
import sys
import json
import asyncio
import argparse
import logging
import traceback
import html as html_lib
from datetime import datetime
from pathlib import Path

# ── Ajuste de path para importar módulos del proyecto ──────────────────────
SCRIPT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(SCRIPT_DIR))

from crawler import analizar_sitio_completo, ESQUEMA as ESQUEMA_CRAWLER, AAA_ID
from agesic_data import obtener_datos_agesic
from report_generator import generar_html_reporte, generar_pdf

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    OPENPYXL_OK = True
except ImportError:
    OPENPYXL_OK = False

# ── Configuración de logging ────────────────────────────────────────────────
LOG_FILE = SCRIPT_DIR / "analisis_masivo.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(str(LOG_FILE), encoding="utf-8"),
    ],
)
log = logging.getLogger("analisis_masivo")

# Versión del esquema de los JSON de resultados. Los JSON de otra versión (o con
# 0 páginas) se descartan al retomar y el organismo se vuelve a analizar.
VERSION_ESQUEMA = 2

MAX_PAGINAS      = 50
MAX_PROFUNDIDAD  = 3
UMBRAL_COBERTURA = 10   # menos páginas que esto = cobertura baja

# ── Lista de organismos ─────────────────────────────────────────────────────
ORGANISMOS = [
    # Entes autónomos (A-Z)
    {"sigla": "AFE",    "nombre": "Administración de Ferrocarriles del Estado",         "url": "https://www.afe.com.uy",           "tipo": "Ente autónomo"},
    {"sigla": "ANCAP",  "nombre": "Administración Nacional de Combustibles, Alcohol y Pórtland", "url": "https://www.ancap.com.uy", "tipo": "Ente autónomo"},
    {"sigla": "ANEP",   "nombre": "Administración Nacional de Educación Pública",        "url": "https://www.anep.edu.uy",          "tipo": "Ente autónomo",
     "urls_revision": [
        "https://www.anep.edu.uy/",
        "https://www.anep.edu.uy/acerca-anep/tabla-de-remuneraciones",
        "https://www.anep.edu.uy/contacto-anep",
        "https://www.anep.edu.uy/llamados",
        "https://www.anep.edu.uy/form/expedientes",
     ]},
    {"sigla": "ANP",    "nombre": "Administración Nacional de Puertos",                  "url": "https://www.anp.com.uy",           "tipo": "Ente autónomo"},
    {"sigla": "BCU",    "nombre": "Banco Central del Uruguay",                           "url": "https://www.bcu.gub.uy",           "tipo": "Ente autónomo"},
    {"sigla": "BHU",    "nombre": "Banco Hipotecario del Uruguay",                       "url": "https://www.bhu.com.uy",           "tipo": "Ente autónomo",
     "urls_revision": [
        "https://www.bhu.com.uy/",
        "https://www.bhu.com.uy/sobre-bhu/remuneraciones",
        "https://www.bhu.com.uy/simulador-prestamos",
        "https://www.bhu.com.uy/preguntas-frecuentes",
        "https://www.bhu.com.uy/sobre-bhu/concursos",
     ]},
    {"sigla": "BROU",   "nombre": "Banco de la República Oriental del Uruguay",          "url": "https://www.brou.com.uy",          "tipo": "Ente autónomo"},
    {"sigla": "BPS",    "nombre": "Banco de Previsión Social",                           "url": "https://www.bps.gub.uy",           "tipo": "Ente autónomo",
     "urls_revision": [
        "https://www.bps.gub.uy",
        "https://www.bps.gub.uy/11275/tramites.html",
        "https://www.bps.gub.uy/9588/preguntas-frecuentes.html",
        "https://www.bps.gub.uy/1366/remuneraciones.html",
        "https://www.bps.gub.uy/11403/solicitud-de-jubilacion.html",
     ]},
    {"sigla": "BSE",    "nombre": "Banco de Seguros del Estado",                         "url": "https://www.bse.com.uy",           "tipo": "Ente autónomo"},
    {"sigla": "UdelaR", "nombre": "Universidad de la República",                         "url": "https://www.udelar.edu.uy",        "tipo": "Ente autónomo"},
    {"sigla": "UTE",    "nombre": "Administración Nacional de Usinas y Trasmisiones Eléctricas", "url": "https://www.ute.com.uy",  "tipo": "Ente autónomo",
     "urls_revision": [
        "https://ute.com.uy",
        "https://ute.com.uy/clientes/tramites-y-servicios/agenda-web-para-oficina-comerciales",
        "https://ute.com.uy/memoria-anual",
        "https://ute.com.uy/clientes/mi-factura/precios-actuales",
        "https://ute.com.uy/clientes/tramites-y-servicios/nuevas-funcionalidades-app-de-ute",
     ]},
    # Servicios descentralizados (A-Z)
    {"sigla": "ANTEL",  "nombre": "Administración Nacional de Telecomunicaciones",       "url": "https://www.antel.com.uy",         "tipo": "Servicio descentralizado"},
    {"sigla": "ANV",    "nombre": "Agencia Nacional de Vivienda",                        "url": "https://www.anv.gub.uy",           "tipo": "Servicio descentralizado"},
    {"sigla": "ASSE",   "nombre": "Administración de los Servicios de Salud del Estado", "url": "https://www.asse.com.uy",          "tipo": "Servicio descentralizado",
     "urls_revision": [
        "https://www.asse.com.uy/home",
        "https://www.asse.com.uy/aningusrreg.aspx?A,0,1",
        "https://www.asse.com.uy/contenido/Contactenos-8060",
        "https://www.asse.com.uy/contenido/Transparencia-8491",
        "https://www.asse.com.uy/contenido/El-Hospital-de-Ojos-supero-el-record-de-cirugias-de-la-ultima-decada-15557",
     ]},
    {"sigla": "CORREO", "nombre": "Correo Uruguayo",                                     "url": "https://www.correo.com.uy",        "tipo": "Servicio descentralizado"},
    # La Fiscalía vive en el dominio compartido gub.uy: se rastrea solo esa sección.
    # Nota: no se pudo verificar qué URL exacta evalúa AGESIC para este organismo.
    {"sigla": "FGN",    "nombre": "Fiscalía General de la Nación",                       "url": "https://www.gub.uy/fiscalia-general-nacion", "tipo": "Servicio descentralizado",
     "prefijo_ruta": "/fiscalia-general-nacion"},
    # INAU: EXCLUIDO de la corrida completa. En las corridas del 29 y 30/10/2026 cargó 2 o 3 páginas y después el sitio
    # dejó de aceptar conexiones (ERR_CONNECTION_TIMED_OUT), también desde Firefox en el mismo equipo. Se interpreta como
    # un bloqueo de conexiones del sitio tras varias consultas (causa exacta no verificada). No se intenta eludirlo.
    # Se puede volver a intentar a mano con: --organismos INAU --forzar
    {"sigla": "INAU",   "nombre": "Instituto del Niño y Adolescente del Uruguay",        "url": "https://www.inau.gub.uy",          "tipo": "Servicio descentralizado",
     "pausa_s": 10,
     "excluido": "El sitio bloquea las conexiones tras pocas consultas (ERR_CONNECTION_TIMED_OUT después de 2-3 páginas, también desde un navegador común en el mismo equipo); no se pudo rastrear."},
    {"sigla": "INC",    "nombre": "Instituto Nacional de Colonización",                  "url": "https://www.colonizacion.com.uy",  "tipo": "Servicio descentralizado"},
    # INISA: EXCLUIDO de la corrida completa por tiempos de respuesta muy malos (timeouts de 30 s y de 60 s en la mayoría
    # de las páginas). Se puede volver a intentar a mano con: --organismos INISA --forzar
    {"sigla": "INISA",  "nombre": "Instituto Nacional de Inclusión Social Adolescente",  "url": "https://www.inisa.gub.uy",         "tipo": "Servicio descentralizado",
     "timeout_ms": 60000, "pausa_s": 2,
     "excluido": "El sitio responde con tiempos muy altos (timeouts de 30 y 60 s en la mayoría de las páginas); no se pudo rastrear de forma confiable."},
    {"sigla": "Inumet", "nombre": "Instituto Uruguayo de Meteorología",                  "url": "https://www.inumet.gub.uy",        "tipo": "Servicio descentralizado"},
    # Jutep, URSEA y URSEC no tienen web propia: son secciones del dominio compartido gub.uy y se rastrea solo esa sección.
    # Las URL fueron confirmadas por el autor; no se pudo verificar qué URL exacta evalúa AGESIC para estos organismos.
    {"sigla": "Jutep",  "nombre": "Junta de Transparencia y Ética Pública",              "url": "https://www.gub.uy/junta-transparencia-etica-publica", "tipo": "Servicio descentralizado",
     "prefijo_ruta": "/junta-transparencia-etica-publica"},
    {"sigla": "OSE",    "nombre": "Obras Sanitarias del Estado",                         "url": "https://www.ose.com.uy",           "tipo": "Servicio descentralizado"},
    {"sigla": "URSEA",  "nombre": "Unidad Reguladora de Servicios de Energía y Agua",    "url": "https://www.gub.uy/unidad-reguladora-servicios-energia-agua", "tipo": "Servicio descentralizado",
     "prefijo_ruta": "/unidad-reguladora-servicios-energia-agua"},
    {"sigla": "URSEC",  "nombre": "Unidad Reguladora de Servicios de Comunicaciones",    "url": "https://www.gub.uy/unidad-reguladora-servicios-comunicaciones", "tipo": "Servicio descentralizado",
     "prefijo_ruta": "/unidad-reguladora-servicios-comunicaciones"},
    {"sigla": "UTEC",   "nombre": "Universidad Tecnológica del Uruguay",                 "url": "https://utec.edu.uy",              "tipo": "Servicio descentralizado"},
]

PILOTO_SIGLAS = ["AFE", "INISA", "ANV"]
# Las URL de urls_revision son las de las planillas "Evaluacion Manual_XXXX.xlsx" (5 por organismo),
# copiadas tal como figuran allí. Se analizan solo con --revision.

# ── Directorios de salida ───────────────────────────────────────────────────
DIR_RESULTADOS  = SCRIPT_DIR / "resultados"
DIR_REPORTES    = SCRIPT_DIR / "reportes"
DIR_CONSOLIDADO = SCRIPT_DIR / "consolidado"

# Con --aaa los archivos de salida llevan "_aaa" en el nombre, para no pisar los del análisis normal.
SUFIJO = ""

for d in (DIR_RESULTADOS, DIR_REPORTES, DIR_CONSOLIDADO):
    d.mkdir(exist_ok=True)


# ═══════════════════════════════════════════════════════════════════════════
# Utilidades de formato
# ═══════════════════════════════════════════════════════════════════════════

def esc(x) -> str:
    return html_lib.escape(str(x if x is not None else ""), quote=True)


def fmt_es(n) -> str:
    """Entero con '.' como separador de miles, como lo presenta AGESIC (1647 -> '1.647')."""
    if n is None or n == "":
        return "N/D"
    try:
        f = float(n)
    except (TypeError, ValueError):
        return str(n)
    if f == int(f):
        return f"{int(f):,}".replace(",", ".")
    return f"{f:.1f}".replace(".", ",")


AGESIC_PAGINAS_MAX = 500


def fmt_dec(v) -> str:
    """Un decimal con coma (12,3). 'N/D' si no hay dato."""
    if not isinstance(v, (int, float)):
        return "N/D"
    return f"{v:.1f}".replace(".", ",")


def por_pagina(total, paginas):
    """Promedio por página de AccesibleUY (exacto) o None."""
    if isinstance(total, (int, float)) and paginas:
        return total / paginas
    return None


def estimado_agesic(total):
    """Total AGESIC / 500: ESTIMACIÓN (AGESIC no publica cuántas páginas analizó) o None."""
    if isinstance(total, (int, float)):
        return total / AGESIC_PAGINAS_MAX
    return None


def analizado(res: dict) -> bool:
    return (res.get("total_paginas") or 0) >= 1


def agesic_de(res: dict) -> dict | None:
    """Datos AGESIC recalculados desde el CSV actual (no se confía en el JSON guardado)."""
    org = res.get("organismo", {})
    return obtener_datos_agesic(org.get("url", res.get("url_raiz", "")))


def estado_de(res: dict) -> str:
    if not analizado(res):
        return "No analizado"
    if res["total_paginas"] < UMBRAL_COBERTURA:
        return f"Cobertura baja ({res['total_paginas']} pág.)"
    return "Analizado"



# ═══════════════════════════════════════════════════════════════════════════
# Textos de reglas axe-core en español (axe devuelve el texto en inglés)
# ═══════════════════════════════════════════════════════════════════════════
# Traducción propia de AccesibleUY de la ayuda corta de cada regla de axe-core 4.x.
# Cubre las 105 reglas de la lista oficial de axe-core 4.13. Si el axe-core instalado es más nuevo y
# trae reglas nuevas, esas se muestran con el texto original en inglés.
AXE_ES = {
    "accesskeys": "Los valores de accesskey deben ser únicos",
    "area-alt": "Los elementos <area> de los mapas de imagen deben tener texto alternativo",
    "aria-allowed-attr": "Los elementos solo deben usar atributos ARIA permitidos",
    "aria-allowed-role": "Los roles ARIA deben ser apropiados para el elemento",
    "aria-braille-equivalent": "aria-braillelabel y aria-brailleroledescription deben tener un equivalente no braille",
    "aria-conditional-attr": "Los atributos ARIA deben usarse como lo describe la especificación del rol del elemento",
    "aria-tab-name": "Las pestañas ARIA deben tener un nombre accesible",
    "aria-text": "role=\"text\" solo debe usarse en elementos sin descendientes enfocables",
    "aria-command-name": "Los comandos ARIA deben tener un nombre accesible",
    "aria-deprecated-role": "No deben usarse roles ARIA obsoletos",
    "aria-dialog-name": "Los diálogos ARIA deben tener un nombre accesible",
    "aria-hidden-body": "aria-hidden=\"true\" no debe estar presente en el <body>",
    "aria-hidden-focus": "Los elementos con aria-hidden no deben contener elementos enfocables",
    "aria-input-field-name": "Los campos de entrada ARIA deben tener un nombre accesible",
    "aria-meter-name": "Los medidores ARIA deben tener un nombre accesible",
    "aria-progressbar-name": "Las barras de progreso ARIA deben tener un nombre accesible",
    "aria-prohibited-attr": "Los elementos no deben usar atributos ARIA prohibidos para su rol",
    "aria-required-attr": "Los elementos deben tener los atributos ARIA requeridos",
    "aria-required-children": "Ciertos roles ARIA deben contener hijos específicos",
    "aria-required-parent": "Ciertos roles ARIA deben estar contenidos en un padre específico",
    "aria-roledescription": "aria-roledescription solo debe usarse en elementos con un rol semántico",
    "aria-roles": "Los roles ARIA usados deben ser valores válidos",
    "aria-toggle-field-name": "Los campos de alternancia ARIA deben tener un nombre accesible",
    "aria-tooltip-name": "Los tooltips ARIA deben tener un nombre accesible",
    "aria-treeitem-name": "Los elementos de árbol ARIA deben tener un nombre accesible",
    "aria-valid-attr-value": "Los atributos ARIA deben tener valores válidos",
    "aria-valid-attr": "Los atributos ARIA deben tener nombres válidos",
    "audio-caption": "Los elementos <audio> deben tener una pista de subtítulos",
    "autocomplete-valid": "El atributo autocomplete debe usarse correctamente",
    "avoid-inline-spacing": "El espaciado de texto definido en estilos en línea con !important debe poder ajustarse",
    "blink": "No deben usarse elementos <blink>",
    "button-name": "Los botones deben tener texto discernible",
    "bypass": "La página debe tener un medio para saltar los bloques repetidos",
    "color-contrast": "Los elementos deben tener suficiente contraste de color",
    "color-contrast-enhanced": "Los elementos deben tener un contraste de color mejorado",
    "css-orientation-lock": "El contenido no debe quedar restringido a una única orientación de pantalla",
    "definition-list": "Los <dl> solo deben contener grupos <dt> y <dd> correctamente ordenados",
    "dlitem": "Los elementos <dt> y <dd> deben estar contenidos en un <dl>",
    "document-title": "Los documentos deben tener un elemento <title> que facilite la navegación",
    "duplicate-id": "El valor de cada atributo id debe ser único",
    "duplicate-id-active": "Los id de los elementos activos y enfocables deben ser únicos",
    "duplicate-id-aria": "Los id usados en ARIA y en etiquetas deben ser únicos",
    "empty-heading": "Los encabezados no deben estar vacíos",
    "empty-table-header": "Los encabezados de tabla deben tener texto visible",
    "focus-order-semantics": "Los elementos del orden de foco deberían tener un rol apropiado",
    "form-field-multiple-labels": "Los campos de formulario no deben tener múltiples etiquetas",
    "frame-focusable-content": "Los marcos con contenido enfocable no deben tener tabindex=-1",
    "frame-tested": "Los marcos deben analizarse con axe-core",
    "frame-title-unique": "Los marcos deben tener un atributo title único",
    "frame-title": "Los marcos deben tener un título accesible",
    "heading-order": "Los niveles de encabezado solo deben aumentar de a uno",
    "hidden-content": "Se debe revisar el contenido oculto",
    "html-has-lang": "El elemento <html> debe tener un atributo lang",
    "html-lang-valid": "El atributo lang del elemento <html> debe tener un valor válido",
    "html-xml-lang-mismatch": "Los elementos HTML con lang y xml:lang deben tener el mismo idioma base",
    "identical-links-same-purpose": "Los enlaces con el mismo nombre accesible deben tener un propósito similar",
    "image-alt": "Las imágenes deben tener texto alternativo",
    "image-redundant-alt": "El texto alternativo de las imágenes no debe repetirse como texto",
    "input-button-name": "Los botones de entrada deben tener texto discernible",
    "input-image-alt": "Los botones de imagen deben tener texto alternativo",
    "label-content-name-mismatch": "Los elementos etiquetados con su contenido visible deben incluir ese texto en su nombre accesible",
    "label-title-only": "Los elementos de formulario deben tener una etiqueta visible",
    "label": "Los elementos de formulario deben tener etiquetas",
    "landmark-banner-is-top-level": "El punto de referencia banner no debe estar dentro de otro punto de referencia",
    "landmark-complementary-is-top-level": "El punto de referencia complementary no debe estar dentro de otro punto de referencia",
    "landmark-contentinfo-is-top-level": "El punto de referencia contentinfo no debe estar dentro de otro punto de referencia",
    "landmark-main-is-top-level": "El punto de referencia main no debe estar dentro de otro punto de referencia",
    "landmark-no-duplicate-banner": "El documento no debe tener más de un punto de referencia banner",
    "landmark-no-duplicate-contentinfo": "El documento no debe tener más de un punto de referencia contentinfo",
    "landmark-no-duplicate-main": "El documento no debe tener más de un punto de referencia main",
    "landmark-one-main": "El documento debe tener un punto de referencia main",
    "landmark-unique": "Los puntos de referencia deben tener un rol o una etiqueta únicos",
    "link-in-text-block": "Los enlaces deben distinguirse del texto que los rodea sin depender del color",
    "link-name": "Los enlaces deben tener texto discernible",
    "list": "Los <ul> y <ol> solo deben contener directamente <li>, <script> o <template>",
    "listitem": "Los <li> deben estar contenidos en un <ul> o un <ol>",
    "marquee": "No deben usarse elementos <marquee> (obsoletos)",
    "meta-refresh": "No debe usarse la actualización retrasada (meta refresh)",
    "meta-refresh-no-exceptions": "No debe usarse la actualización retrasada (meta refresh)",
    "meta-viewport": "No debe deshabilitarse el zoom ni el escalado del texto",
    "meta-viewport-large": "Los usuarios deben poder ampliar y reducir el contenido hasta un 500 %",
    "nested-interactive": "Los controles interactivos no deben estar anidados",
    "no-autoplay-audio": "Los elementos <video> o <audio> no deben reproducirse automáticamente más de 3 segundos sin un control para detenerlos",
    "object-alt": "Los elementos <object> deben tener texto alternativo",
    "p-as-heading": "Los elementos <p> no deben usarse como encabezados mediante estilos",
    "page-has-heading-one": "La página debe contener un encabezado de nivel uno",
    "presentation-role-conflict": "Los elementos con rol presentation o none no deben tener atributos globales ni ser enfocables",
    "region": "Todo el contenido de la página debe estar dentro de puntos de referencia",
    "role-img-alt": "Los elementos con role=\"img\" deben tener texto alternativo",
    "scope-attr-valid": "El atributo scope debe usarse correctamente",
    "scrollable-region-focusable": "Las regiones con desplazamiento deben ser accesibles por teclado",
    "select-name": "Los elementos <select> deben tener una etiqueta",
    "server-side-image-map": "No deben usarse mapas de imagen del lado del servidor",
    "skip-link": "El destino de un enlace de salto debe existir y ser enfocable",
    "summary-name": "Los elementos summary deben tener texto discernible",
    "svg-img-alt": "Los elementos SVG con rol img deben tener texto alternativo",
    "tabindex": "Los elementos no deben tener un tabindex mayor que cero",
    "table-duplicate-name": "El <caption> y el atributo summary no deben tener el mismo texto",
    "table-fake-caption": "Las tablas de datos deben usar <caption> en lugar de celdas para el título",
    "target-size": "Los objetivos táctiles deben tener un tamaño y un espaciado suficientes",
    "td-has-header": "Las celdas de datos de tablas grandes deben tener encabezados",
    "td-headers-attr": "Las celdas con atributo headers solo deben referirse a celdas de la misma tabla",
    "th-has-data-cells": "Los encabezados de tabla deben referirse a celdas de datos",
    "valid-lang": "El atributo lang debe tener un valor válido",
    "video-caption": "Los elementos <video> deben tener subtítulos",
}


def ayuda_es(rule_id: str, original: str = "") -> str:
    """Texto de la regla en español; si no está traducida, el original (inglés)."""
    return AXE_ES.get((rule_id or "").lower(), original)


# ═══════════════════════════════════════════════════════════════════════════
# Agregación de hallazgos (por regla, sobre todas las páginas)
# ═══════════════════════════════════════════════════════════════════════════

ORDEN_IMPACTO = {"critical": 0, "serious": 1, "moderate": 2, "minor": 3, "": 4, None: 4}
IMPACTO_ES = {"critical": "Crítico", "serious": "Serio", "moderate": "Moderado", "minor": "Menor"}


def agregar_hallazgos(res: dict) -> list[dict]:
    """
    Agrupa los findings de todas las páginas por (tipo, regla).
    Devuelve [{type, rule_id, code, title, ayuda, ejemplo, impact, nivel, wcag_link,
               ocurrencias, paginas}] — errores primero, por ocurrencias descendente.
    """
    grupos: dict = {}
    for pg in res.get("paginas", []):
        for f in pg.get("findings", []):
            tipo = f.get("type", "warning")
            rid  = f.get("rule_id") or f.get("code", "")
            g = grupos.setdefault((tipo, rid), {
                "type": tipo, "rule_id": rid, "code": f.get("code", rid.upper()),
                "title": f.get("title", ""), "ayuda": ayuda_es(rid, f.get("ayuda", "")),
                "ejemplo": f.get("ejemplo", ""), "impact": f.get("impact", ""),
                "nivel": f.get("nivel"), "wcag_link": f.get("wcag_link", ""),
                "ocurrencias": 0, "paginas": 0,
            })
            g["ocurrencias"] += int(f.get("nodos", 0) or 0)
            g["paginas"]     += 1
            if not g["ejemplo"] and f.get("ejemplo"):
                g["ejemplo"] = f["ejemplo"]
    orden_tipo = {"error": 0, "warning": 1, "passed": 2}
    return sorted(grupos.values(),
                  key=lambda g: (orden_tipo.get(g["type"], 3), -g["ocurrencias"], -g["paginas"], g["rule_id"]))


def hay_aaa(res: dict) -> bool:
    """True si el resultado incluye el módulo AAA del Decreto (corrido con --aaa)."""
    return any(m.get("id") == AAA_ID for m in res.get("perfiles_meta", []))


CRITERIOS_AAA = [
    ("1.4.6", "Contraste (mejorado)"),
    ("1.4.8", "Presentación visual"),
    ("2.2.6", "Tiempos de espera"),
    ("2.4.8", "Ubicación"),
    ("2.4.10", "Encabezados de sección"),
    ("2.5.5", "Tamaño del objetivo"),
    ("3.2.5", "Cambio a petición"),
]


def resumen_aaa(res: dict) -> list[dict]:
    """
    Resumen por criterio de los 7 AAA del Decreto (solo si se corrió con --aaa; si no, lista vacía).
    Por página: 'indicios' si algún hallazgo del criterio es error, 'revisión' si solo hay advertencias,
    'sin indicios' si todos superan. Son indicios parciales (checks estáticos del DOM).
    """
    if not hay_aaa(res):
        return []
    cont = {c: {"eval": 0, "ind": 0, "rev": 0} for c, _ in CRITERIOS_AAA}
    for pg in res.get("paginas", []):
        for pp in pg.get("perfiles", []):
            if pp.get("perfil_id") != AAA_ID:
                continue
            por_crit: dict = {}
            for f in pp.get("findings", []):
                m = re.search(r"WCAG (\d\.\d\.\d+)", f.get("code", ""))
                if m and m.group(1) in cont:
                    por_crit.setdefault(m.group(1), set()).add(f.get("type"))
            for c, tipos in por_crit.items():
                cont[c]["eval"] += 1
                if "error" in tipos:
                    cont[c]["ind"] += 1
                elif "warning" in tipos:
                    cont[c]["rev"] += 1
    return [{"criterio": c, "nombre": n, **cont[c]} for c, n in CRITERIOS_AAA]


def agregar_perfiles(res: dict) -> list[dict]:
    """
    Agrupa los checks estáticos de perfiles. Devuelve
    [{id, nombre, descripcion, paginas_evaluadas, paginas_con_errores, findings:[{type,code,title,desc,wcag_link,paginas}]}]
    """
    meta = {m["id"]: m for m in res.get("perfiles_meta", [])}
    acum: dict = {}
    for pg in res.get("paginas", []):
        for pp in pg.get("perfiles", []):
            pid = pp.get("perfil_id")
            a = acum.setdefault(pid, {"evaluadas": 0, "con_errores": 0, "grupos": {}})
            a["evaluadas"] += 1
            # Los hallazgos AAA de los perfiles se informan pero no cuentan como "página con errores";
            # en el pseudo-perfil del módulo AAA del Decreto (--aaa) sí cuentan, porque todo su contenido es AAA.
            if any(f.get("type") == "error" and (pid == AAA_ID or "AAA" not in f.get("code", ""))
                   for f in pp.get("findings", [])):
                a["con_errores"] += 1
            for f in pp.get("findings", []):
                k = (f.get("type", ""), f.get("code", ""), f.get("title", ""))
                g = a["grupos"].setdefault(k, {
                    "type": k[0], "code": k[1], "title": k[2],
                    "desc": f.get("desc", ""), "wcag_link": f.get("wcag_link", ""), "paginas": 0})
                g["paginas"] += 1
    salida = []
    for pid, a in acum.items():
        m = meta.get(pid, {"nombre": pid, "descripcion": ""})
        orden = {"error": 0, "warning": 1, "passed": 2}
        fs = sorted(a["grupos"].values(), key=lambda g: (orden.get(g["type"], 3), -g["paginas"]))
        salida.append({"id": pid, "nombre": m.get("nombre", pid), "descripcion": m.get("descripcion", ""),
                       "paginas_evaluadas": a["evaluadas"], "paginas_con_errores": a["con_errores"],
                       "findings": fs})
    return salida


def top_hallazgos_aa(res: dict, n: int = 5) -> list[dict]:
    """Principales problemas WCAG A/AA (errores de axe-core) por ocurrencias y páginas afectadas."""
    errs = [g for g in agregar_hallazgos(res) if g["type"] == "error" and g["nivel"] in ("A", "AA")]
    errs.sort(key=lambda g: (-g["ocurrencias"], -g["paginas"]))
    return errs[:n]


# ═══════════════════════════════════════════════════════════════════════════
# Análisis individual
# ═══════════════════════════════════════════════════════════════════════════

def guardar_json(sigla: str, data: dict) -> Path:
    ruta = DIR_RESULTADOS / f"{sigla}{SUFIJO}.json"
    ruta.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info(f"  JSON guardado: {ruta}")
    return ruta


def cargar_json(sigla: str, nivel: str, con_aaa: bool = False) -> dict | None:
    """Carga un resultado previo solo si es del esquema actual, del mismo nivel y con páginas.
    Con --aaa, descarta los resultados que no incluyen el módulo AAA."""
    ruta = DIR_RESULTADOS / f"{sigla}{SUFIJO}.json"
    if not ruta.exists():
        return None
    try:
        data = json.loads(ruta.read_text(encoding="utf-8"))
    except Exception:
        return None
    if data.get("esquema") != VERSION_ESQUEMA or data.get("esquema_batch") != VERSION_ESQUEMA:
        log.info(f"  JSON previo de {sigla} descartado: esquema distinto")
        return None
    if data.get("nivel_analisis") != nivel:
        log.info(f"  JSON previo de {sigla} descartado: nivel distinto")
        return None
    if not analizado(data):
        log.info(f"  JSON previo de {sigla} descartado: 0 páginas analizadas")
        return None
    if con_aaa and not data.get("aaa_ejecutado"):
        log.info(f"  JSON previo de {sigla} descartado: no incluye los criterios AAA (--aaa)")
        return None
    return data


def conservar_resultado_previo(sigla: str, nuevo: dict) -> tuple[dict, bool]:
    """
    Si el análisis nuevo falló (0 páginas) pero ya hay un JSON previo con páginas analizadas,
    NO se pisa el bueno: el fallido se guarda aparte ({SIGLA}_fallido.json) y se devuelve el previo.
    Devuelve (resultado_a_usar, se_conservo_el_previo).
    """
    if analizado(nuevo):
        return nuevo, False
    ruta = DIR_RESULTADOS / f"{sigla}{SUFIJO}.json"
    if ruta.exists():
        try:
            previo = json.loads(ruta.read_text(encoding="utf-8"))
        except Exception:
            previo = None
        if previo and analizado(previo):
            (DIR_RESULTADOS / f"{sigla}{SUFIJO}_fallido.json").write_text(
                json.dumps(nuevo, ensure_ascii=False, indent=2), encoding="utf-8")
            log.warning(f"  {sigla}: el análisis nuevo falló ({nuevo.get('error')}); se CONSERVA el resultado previo "
                        f"({previo['total_paginas']} páginas, {previo.get('fecha_analisis', '')[:10]}). "
                        f"El intento fallido quedó en {sigla}{SUFIJO}_fallido.json")
            return previo, True
    return nuevo, False


def adaptar_para_reporte(res: dict) -> dict:
    """Adapta el resultado del crawler a la estructura que espera generar_html_reporte()."""
    cons = res.get("consolidado", {})
    org  = res.get("organismo", {})
    nivel = res.get("nivel_analisis", "AA")
    n_pag = res.get("total_paginas", 0)
    grupos = agregar_hallazgos(res)

    findings = []
    for g in grupos:
        if g["type"] == "error":
            desc = (f"{esc(g['ayuda'])} — {fmt_es(g['ocurrencias'])} elemento(s) afectado(s) en "
                    f"{g['paginas']} de {n_pag} página(s)")
            if g["nivel"]:
                desc += f" · Nivel WCAG {g['nivel']}"
            if g["impact"]:
                desc += f" · Impacto: {IMPACTO_ES.get(g['impact'], esc(g['impact']))}"
            desc += "."
            if g["ejemplo"]:
                desc += f" Ejemplo: {g['ejemplo']}"      # ya viene escapado
        elif g["type"] == "warning":
            desc = (f"{esc(g['ayuda'])} — Requiere revisión experta · {g['paginas']} de {n_pag} página(s).")
            if g["ejemplo"]:
                desc += f" Ejemplo: {g['ejemplo']}"
        else:
            desc = f"{esc(g['ayuda'])} — Superada en {g['paginas']} de {n_pag} página(s)."
        titulo = g["ayuda"] if g["rule_id"].lower() in AXE_ES else g["title"]
        findings.append({"type": g["type"], "code": esc(g["code"]), "title": esc(titulo),
                         "desc": desc, "wcag_link": g["wcag_link"]})

    # Tarjetas = las cifras que producen el score (reglas evaluadas, sumadas página por página)
    n_err  = cons.get("errores", 0)
    n_warn = cons.get("advertencias", 0)
    n_ok   = cons.get("superados", 0)

    perfiles = []
    for p in agregar_perfiles(res):
        fs = []
        for f in p["findings"]:
            fs.append({"type": f["type"], "code": esc(f["code"]), "title": esc(f["title"]),
                       "desc": f"{esc(f['desc'])} — Detectado en {f['paginas']} de {p['paginas_evaluadas']} página(s).",
                       "wcag_link": f["wcag_link"],
                       # hallazgo AAA dentro de un perfil: se muestra aparte, no suma a "err."/"adv."
                       "aaa": p["id"] != AAA_ID and "AAA" in f["code"]})
        perfiles.append({"perfil": {"nombre": f"{p['nombre']} — {p['paginas_con_errores']} de "
                                              f"{p['paginas_evaluadas']} páginas con errores"},
                         "findings": fs})

    return {
        "url":   org.get("url", res.get("url_raiz", "")),
        "score": cons.get("score", 0),
        "stats": {"errors": n_err, "warnings": n_warn, "passed": n_ok, "total": n_err + n_warn + n_ok},
        "stats_por_pagina": True,
        "findings": findings,
        "perfiles": perfiles,
        "aaa_resumen": resumen_aaa(res),
        "modo": "sitio_completo",
        "paginas_analizadas": n_pag,
        "metricas_agesic": {
            "wcag_a":  cons.get("ocurrencias_a", 0),
            "wcag_aa": cons.get("ocurrencias_aa", 0) if nivel != "A" else None,
        },
    }


async def guardar_pdf_individual(sigla: str, resultado: dict) -> bool:
    ruta = DIR_REPORTES / f"{sigla}{SUFIJO}_reporte.pdf"
    try:
        adapted = adaptar_para_reporte(resultado)
        html = generar_html_reporte(adapted, agesic_de(resultado))
        ok   = await generar_pdf(html, str(ruta))
        if ok:
            log.info(f"  PDF individual guardado: {ruta}")
        else:
            log.warning(f"  No se pudo generar el PDF individual para {sigla}")
        return ok
    except Exception as e:
        log.error(f"  Error generando PDF para {sigla}: {e}")
        log.debug(traceback.format_exc())
        return False


def _vacio(url: str, error: str) -> dict:
    return {
        "esquema": VERSION_ESQUEMA, "url_raiz": url, "total_paginas": 0, "error": error,
        "omitidas": [], "perfiles_meta": [], "paginas": [],
        "consolidado": {"wcag_a": 0, "wcag_aa": 0, "ocurrencias_a": 0, "ocurrencias_aa": 0, "html": 0,
                        "errores": 0, "advertencias": 0, "superados": 0, "score": 0},
    }


async def analizar_organismo(organismo: dict, nivel: str, con_perfiles: bool = True, con_aaa: bool = False) -> dict:
    """Siempre devuelve un dict (con total_paginas = 0 y 'error' si no se pudo analizar)."""
    sigla = organismo["sigla"]
    url   = organismo["url"]

    log.info(f"▶ Iniciando análisis: {sigla} — {url}")

    async def una_vez():
        return await analizar_sitio_completo(
            url, nivel,
            max_paginas=MAX_PAGINAS,
            max_profundidad=MAX_PROFUNDIDAD,
            prefijo_ruta=organismo.get("prefijo_ruta"),
            con_perfiles=con_perfiles,
            con_aaa=con_aaa,
            max_superados_por_pagina=None,
            timeout_ms=organismo.get("timeout_ms", 30000),
            pausa_s=organismo.get("pausa_s", 0.0),
            user_agent=organismo.get("user_agent"),
            sin_html=organismo.get("sin_html", False),
            espera_ms=organismo.get("espera_ms"),   # None = valor por defecto del crawler (3 s)
            urls_fijas=organismo.get("urls_fijas"),  # solo con --revision
        )

    resultado = None
    for intento in (1, 2):
        try:
            resultado = await una_vez()
        except Exception as e:
            log.error(f"  ERROR analizando {sigla} (intento {intento}): {e}")
            log.debug(traceback.format_exc())
            resultado = _vacio(url, f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}")
        if analizado(resultado):
            break
        if intento == 1:
            log.warning(f"  {sigla}: 0 páginas analizadas ({resultado.get('error', '')}). Reintento en 30 s…")
            await asyncio.sleep(30)

    resultado["esquema_batch"]  = VERSION_ESQUEMA
    resultado["organismo"]      = {"sigla": sigla, "nombre": organismo["nombre"],
                                   "tipo": organismo["tipo"], "url": url}
    resultado["nivel_analisis"] = nivel
    resultado["fecha_analisis"] = datetime.now().isoformat()
    resultado["agesic"]         = obtener_datos_agesic(url)
    return resultado


# ═══════════════════════════════════════════════════════════════════════════
# Excel consolidado
# ═══════════════════════════════════════════════════════════════════════════

def _color_score(score: float) -> str:
    if score >= 80:
        return "C6EFCE"
    elif score >= 60:
        return "FFEB9C"
    return "FFC7CE"


def _valores_wcag(res: dict, nivel: str):
    """(AccesibleUY A, AccesibleUY AA) como enteros, o None si no se analizó / no aplica."""
    if not analizado(res):
        return None, None
    c = res.get("consolidado", {})
    return c.get("ocurrencias_a"), (c.get("ocurrencias_aa") if nivel != "A" else None)


def generar_excel(resultados: list[dict], nivel: str) -> Path:
    if not OPENPYXL_OK:
        log.error("openpyxl no disponible — no se puede generar Excel")
        raise ImportError("openpyxl no instalado")

    ruta = DIR_CONSOLIDADO / f"matriz{SUFIJO}.xlsx"
    wb   = openpyxl.Workbook()

    ws = wb.active
    ws.title = "Matriz de Conformidad"

    hdr_font  = Font(bold=True, color="FFFFFF", size=11)
    hdr_fill  = PatternFill("solid", fgColor="1F497D")
    center_al = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left_al   = Alignment(horizontal="left",   vertical="center", wrap_text=True)
    thin      = Side(style="thin", color="CCCCCC")
    border    = Border(left=thin, right=thin, top=thin, bottom=thin)

    HEADERS = [
        "Sigla", "Nombre", "Tipo", "URL", "Estado",
        "Score\nGlobal", "Páginas\nanalizadas", "Páginas\nomitidas",
        "WCAG A\nAccesibleUY\n(total)", "WCAG A\nAccesibleUY\n(por página)",
        "WCAG A\nAGESIC\n(total)", "WCAG A\nAGESIC\n(≈ por pág.*)",
        "WCAG AA\nAccesibleUY\n(total)", "WCAG AA\nAccesibleUY\n(por página)",
        "WCAG AA\nAGESIC\n(total)", "WCAG AA\nAGESIC\n(≈ por pág.*)",
        "Sin errores\nA", "Sin errores\nAA", "Nivel\nanálisis",
    ]
    ultima = get_column_letter(len(HEADERS))

    ws.merge_cells(f"A1:{ultima}1")
    t = ws["A1"]
    t.value = f"Matriz de Conformidad WCAG 2.1 — Organismos Estatales Uruguayos (Niveles A y AA)" if nivel != "A" \
        else "Matriz de Conformidad WCAG 2.1 — Organismos Estatales Uruguayos (Nivel A)"
    t.font = Font(bold=True, size=13, color="FFFFFF")
    t.fill = PatternFill("solid", fgColor="1F497D")
    t.alignment = center_al
    ws.row_dimensions[1].height = 30

    ws.merge_cells(f"A2:{ultima}2")
    sub = ws["A2"]
    sub.value = (f"Generado por AccesibleUY · Ley N° 19.924 / Decreto N° 406/022 · {datetime.now().strftime('%d/%m/%Y')} · "
                 f"Errores = elementos afectados (totales), igual que AGESIC · (*) estimación = total AGESIC / 500 · Ver hoja 'Notas Metodológicas'")
    sub.font = Font(italic=True, size=9, color="595959")
    sub.alignment = center_al
    ws.row_dimensions[2].height = 18

    for col, header in enumerate(HEADERS, start=1):
        c = ws.cell(row=3, column=col, value=header)
        c.font, c.fill, c.alignment, c.border = hdr_font, hdr_fill, center_al, border
    ws.row_dimensions[3].height = 40

    for i, w in enumerate([8, 38, 22, 40, 22, 9, 10, 10, 13, 13, 13, 13, 13, 13, 13, 13, 11, 11, 9], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    for fila_idx, res in enumerate(resultados, start=4):
        org = res.get("organismo", {})
        ok  = analizado(res)
        cons = res.get("consolidado", {})
        a_uy, aa_uy = _valores_wcag(res, nivel)
        ag = agesic_de(res) or {}

        def num(v):
            return v if isinstance(v, (int, float)) else "N/D"

        n_pag = res.get("total_paginas", 0)
        fila = [
            org.get("sigla", "?"), org.get("nombre", "?"), org.get("tipo", "?"), org.get("url", "?"),
            estado_de(res),
            cons.get("score") if ok else "N/D",
            n_pag,
            len(res.get("omitidas", [])),
            num(a_uy), num(por_pagina(a_uy, n_pag)),
            num(ag.get("wcag_a")), num(estimado_agesic(ag.get("wcag_a"))),
            num(aa_uy) if nivel != "A" else "N/D", num(por_pagina(aa_uy, n_pag)) if nivel != "A" else "N/D",
            num(ag.get("wcag_aa")), num(estimado_agesic(ag.get("wcag_aa"))),
            ("✓" if a_uy == 0 else "✗") if a_uy is not None else "N/D",
            ("✓" if aa_uy == 0 else "✗") if aa_uy is not None else "N/D",
            nivel,
        ]
        for col_idx, valor in enumerate(fila, start=1):
            c = ws.cell(row=fila_idx, column=col_idx, value=valor)
            c.border = border
            c.alignment = left_al if col_idx in (2, 3, 4, 5) else center_al
            if col_idx in (9, 11, 13, 15) and isinstance(valor, (int, float)):
                c.number_format = "#,##0"
            if col_idx in (10, 12, 14, 16) and isinstance(valor, (int, float)):
                c.number_format = "#,##0.0"

        sc = ws.cell(row=fila_idx, column=6)
        if ok:
            sc.fill = PatternFill("solid", fgColor=_color_score(cons.get("score", 0)))
            sc.font = Font(bold=True)
        else:
            sc.fill = PatternFill("solid", fgColor="D9D9D9")
            ws.cell(row=fila_idx, column=5).fill = PatternFill("solid", fgColor="FFC7CE")

    ws.freeze_panes = "A4"

    ws2 = wb.create_sheet("Notas Metodológicas")
    ws2["A1"] = "Notas Metodológicas"
    ws2["A1"].font = Font(bold=True, size=14)

    notas = [
        ("Herramienta", "AccesibleUY — axe-core (reglas etiquetadas wcag2a, wcag21a, wcag2aa, wcag21aa) con Playwright."),
        ("Marco normativo", "Ley N° 19.924 y Decreto N° 406/022 — Uruguay."),
        ("Niveles analizados", ("WCAG 2.1 A y AA con axe-core. " + (
            "Además se corrieron (--aaa) los 7 criterios AAA del Decreto con chequeos estáticos del DOM, que son indicios parciales: se informan aparte y no entran en el puntaje ni en la matriz A/AA."
            if any(hay_aaa(r) for r in resultados) else
            "El nivel AAA (incluidos los 7 criterios AAA del Decreto) queda fuera del alcance automático."))),
        ("Páginas por organismo", f"Hasta {MAX_PAGINAS} páginas HTML del mismo dominio (se ignora 'www.'), profundidad máxima {MAX_PROFUNDIDAD}. No se rastrean PDF ni otros archivos."),
        ("Qué se cuenta", "Errores = elementos afectados por reglas violadas de nivel A o AA, sumados sobre las páginas analizadas (equivalente a la 'cantidad de errores' de AGESIC). "
                          "Una página con 40 imágenes sin texto alternativo suma 40."),
        ("Datos AGESIC", "Observatorio de Accesibilidad (octubre 2025), fila 'Portal institucional'. Cantidad de errores sobre hasta 500 páginas con Total Validator. "
                         "Se muestran como los publica AGESIC (enteros). Solo se comparan WCAG A y WCAG AA; HTML, CSS, Sintaxis y Enlaces no se comparan."),
        ("Comparabilidad", "Ambas cifras son totales, pero difieren la herramienta y la cantidad de páginas (hasta 50 vs hasta 500). Son una referencia de contexto, no una equivalencia exacta."),
        ("Promedio por página", "AccesibleUY: total de errores / páginas analizadas (exacto). AGESIC (*): total publicado / 500. Es una ESTIMACIÓN: AGESIC no publica cuántas páginas analizó en cada sitio; "
                                "si analizó menos de 500, su promedio real es mayor que el estimado."),
        ("Score", "0-100: reglas superadas / (errores + advertencias + superadas), sumadas sobre las páginas analizadas. Verde ≥ 80 · Amarillo 60-79 · Rojo < 60. "
                  "'N/D' = el organismo no pudo analizarse (no es 0 %)."),
        ("Sin errores A / AA", "✓ = 0 errores automáticos detectados en las páginas analizadas · ✗ = 1 o más. ✓ no equivale a conformidad: el análisis automático no cubre todos los criterios."),
        ("Perfiles", "Checks estáticos del DOM por perfil (sin IA). Los hallazgos de criterios AAA dentro de los perfiles se informan pero no cuentan como páginas con errores. El agente de navegación con IA no se usa en el análisis masivo."),
        ("Limitaciones", "Análisis automatizado: no reemplaza la evaluación manual ni pruebas con lectores de pantalla y usuarios reales. Los sitios inaccesibles al momento "
                         "del análisis y las páginas omitidas (no cargaron o axe-core falló) no se cuentan. No se evalúa contenido que requiera sesión."),
        ("Fecha de generación", datetime.now().strftime("%d/%m/%Y %H:%M")),
    ]
    for i, (k, v) in enumerate(notas, start=3):
        ws2.cell(row=i, column=1, value=k).font = Font(bold=True)
        c = ws2.cell(row=i, column=2, value=v)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws2.cell(row=i, column=1).alignment = Alignment(vertical="top")
        ws2.row_dimensions[i].height = 48
    ws2.column_dimensions["A"].width = 24
    ws2.column_dimensions["B"].width = 110

    wb.save(str(ruta))
    log.info(f"Excel consolidado guardado: {ruta}")
    return ruta


# ═══════════════════════════════════════════════════════════════════════════
# PDF consolidado
# ═══════════════════════════════════════════════════════════════════════════

def _bloque_metodologia(nivel: str, perfiles_ok: list[str], perfiles_no: list[str], aaa_siglas: list[str] | None = None, total_ok: int = 0) -> str:
    niveles = "A y AA" if nivel != "A" else "A"
    if perfiles_ok:
        perf = "Se ejecutaron checks estáticos del DOM para los perfiles: " + esc(", ".join(perfiles_ok)) + "."
    else:
        perf = "No se ejecutaron checks de perfiles en esta corrida."
    if perfiles_no:
        perf += " No se ejecutaron: " + esc(", ".join(perfiles_no)) + " (módulo no disponible o no estático)."
    if aaa_siglas:
        donde = "todos los organismos analizados" if len(aaa_siglas) == total_ok else \
            f"{len(aaa_siglas)} de {total_ok} organismos analizados ({esc(', '.join(aaa_siglas))})"
        aaa_li = (f"<li><strong>Criterios AAA del Decreto N° 406/022 (a demanda):</strong> se ejecutaron en {donde} los 7 criterios AAA que "
                  f"menciona el Decreto (1.4.6, 1.4.8, 2.2.6, 2.4.8, 2.4.10, 2.5.5 y 3.2.5) con chequeos estáticos del DOM, sin IA. "
                  f"Son <strong>indicios parciales</strong>: que no se detecten problemas no equivale a cumplir el criterio. Se informan aparte, "
                  f"como un perfil más, y <strong>no entran</strong> en el puntaje ni en la matriz A/AA. El resto del nivel AAA no se evalúa.</li>")
    else:
        aaa_li = ("<li><strong>Nivel AAA fuera del alcance:</strong> el nivel AAA, incluidos los 7 criterios AAA que menciona el Decreto N° 406/022, "
                  "<strong>no se evalúa</strong> en este análisis automático.</li>")
    return f"""
  <h1>Metodología y limitaciones</h1>
  <p>Leer esta sección antes de interpretar los números.</p>
  <ul>
    <li><strong>Herramienta y alcance normativo:</strong> axe-core (reglas etiquetadas <code>wcag2a</code>, <code>wcag21a</code>,
    <code>wcag2aa</code>, <code>wcag21aa</code>) ejecutado con Playwright. Se evalúa WCAG 2.1 nivel {niveles}.</li>
    {aaa_li}
    <li><strong>Rastreo:</strong> hasta {MAX_PAGINAS} páginas HTML por organismo, profundidad máxima {MAX_PROFUNDIDAD}, del mismo dominio
    (se ignora "www."). No se rastrean PDF, documentos de Office ni imágenes. Las páginas que no cargan o en las que axe-core falla
    se registran como omitidas y no se cuentan.</li>
    <li><strong>Qué es un "error":</strong> un elemento afectado por una regla violada de nivel A o AA, sumado sobre todas las páginas
    analizadas. Una página con 40 imágenes sin texto alternativo suma 40 errores. Es la misma unidad que usa AGESIC ("cantidad de errores").</li>
    <li><strong>Datos AGESIC:</strong> Observatorio de Accesibilidad, octubre 2025, fila "Portal institucional". Cantidad de errores sobre
    hasta 500 páginas por sitio, medidos con Total Validator. Se muestran tal como los publica AGESIC (enteros; el punto separa los miles:
    1.647 = mil seiscientos cuarenta y siete).</li>
    <li><strong>Comparabilidad:</strong> ambas cifras son totales, pero cambian la herramienta y la cantidad de páginas (hasta {MAX_PAGINAS}
    frente a hasta 500). Los valores sirven como referencia de contexto, no como equivalencia exacta. Un organismo con pocas páginas
    analizadas tendrá menos errores totales por cobertura, no necesariamente por mejor accesibilidad.</li>
    <li><strong>Promedio por página:</strong> para reducir ese sesgo se muestra el promedio de errores por página. En AccesibleUY es
    exacto (total de errores / páginas analizadas). En AGESIC es una <strong>estimación</strong> (total publicado / 500), porque AGESIC no
    publica cuántas páginas analizó en cada sitio; si analizó menos de 500, su promedio real es mayor que el estimado. Los valores estimados
    van marcados con "≈" y "(*)".</li>
    <li><strong>Qué no se compara:</strong> HTML, CSS, Sintaxis y Enlaces de AGESIC quedan fuera por diferencias de herramienta
    (AccesibleUY no valida CSS).</li>
    <li><strong>Perfiles de discapacidad:</strong> {perf} Son verificaciones automáticas del DOM, sin inteligencia artificial. Los hallazgos de criterios AAA dentro de los perfiles se informan pero no cuentan como "páginas con errores". Los perfiles
    <strong>no sustituyen</strong> pruebas reales con lectores de pantalla ni con personas usuarias.</li>
    <li><strong>Puntuación (score):</strong> reglas superadas / (errores + advertencias + reglas superadas), sumadas sobre las páginas
    analizadas. Un organismo no analizado figura como "No analizado", no como 0 %.</li>
    <li><strong>Limitaciones generales:</strong> el análisis automático no detecta todos los problemas de accesibilidad y no reemplaza
    la evaluación manual. No se evalúa contenido que requiera iniciar sesión. Los resultados corresponden al momento del análisis.
    La Fiscalía General de la Nación se analiza dentro de gub.uy/fiscalia-general-nacion; no se pudo verificar qué URL evaluó AGESIC para ese organismo.</li>
  </ul>"""


def _clase_score(score) -> str:
    if not isinstance(score, (int, float)):
        return "#D9D9D9"
    return _color_score(score)


async def generar_pdf_consolidado(resultados: list[dict], nivel: str) -> Path:
    ruta  = DIR_CONSOLIDADO / f"reporte_consolidado{SUFIJO}.pdf"
    fecha = datetime.now().strftime("%d/%m/%Y %H:%M")

    ok_res  = [r for r in resultados if analizado(r)]
    no_res  = [r for r in resultados if not analizado(r)]
    bajos   = [r for r in ok_res if r["total_paginas"] < UMBRAL_COBERTURA]
    scores  = [r["consolidado"]["score"] for r in ok_res]
    avg     = round(sum(scores) / len(scores), 1) if scores else None
    total_pag = sum(r["total_paginas"] for r in ok_res)

    meta_ids = {}
    for r in ok_res:
        for m in r.get("perfiles_meta", []):
            if m["id"] != AAA_ID:
                meta_ids[m["id"]] = m.get("nombre", m["id"])
    perfiles_ok = list(meta_ids.values())
    aaa_siglas = [r.get("organismo", {}).get("sigla", "?") for r in ok_res if hay_aaa(r)]
    todos = {"lector_pantalla": "Lector de pantalla", "baja_vision": "Baja visión", "motriz": "Motriz",
             "cognitiva": "Cognitiva", "auditiva": "Auditiva"}
    perfiles_no = [n for pid, n in todos.items() if pid not in meta_ids] if perfiles_ok else []

    mostrar_aa = nivel != "A"

    # ── Matriz comparativa ────────────────────────────────────────────────
    filas = ""
    for r in resultados:
        org = r.get("organismo", {})
        ok  = analizado(r)
        a_uy, aa_uy = _valores_wcag(r, nivel)
        ag = agesic_de(r) or {}
        score = r["consolidado"]["score"] if ok else None
        n_pag = r.get("total_paginas", 0)
        def celdas(uy, ag_v):
            return (f'<td style="text-align:right">{fmt_es(uy)}</td>'
                    f'<td style="text-align:right">{fmt_dec(por_pagina(uy, n_pag))}</td>'
                    f'<td style="text-align:right">{fmt_es(ag_v)}</td>'
                    f'<td style="text-align:right">{("≈ " + fmt_dec(estimado_agesic(ag_v))) if ag_v is not None else "N/D"}</td>')
        filas += f"""
        <tr>
          <td><strong>{esc(org.get('sigla'))}</strong></td>
          <td style="text-align:center; background:{_clase_score(score)}; font-weight:bold">{score if ok else 'N/D'}</td>
          <td style="text-align:center">{n_pag}</td>
          {celdas(a_uy, ag.get('wcag_a'))}
          {celdas(aa_uy, ag.get('wcag_aa')) if mostrar_aa else ''}
          <td style="font-size:7pt">{esc(estado_de(r))}</td>
        </tr>"""

    cab_aa = ('<th>AA UY<br>total</th><th>AA UY<br>por pág.</th><th>AA AGESIC<br>total</th><th>AA AGESIC<br>≈ por pág.*</th>'
              if mostrar_aa else '')

    # ── Resumen ejecutivo ─────────────────────────────────────────────────
    lista_bajos = ""
    if bajos:
        lista_bajos = ("<p><strong>Cobertura baja (menos de %d páginas analizadas):</strong> " % UMBRAL_COBERTURA
                       + esc(", ".join(f"{r['organismo']['sigla']} ({r['total_paginas']})" for r in bajos))
                       + ". Sus totales de errores no son comparables con los de sitios mejor cubiertos.</p>")
    lista_no = ""
    if no_res:
        lista_no = ("<p><strong>No analizados:</strong> "
                    + esc(", ".join(r["organismo"]["sigla"] for r in no_res))
                    + ". Ver anexo con el motivo.</p>")

    resumen = f"""
  <h1>Resumen ejecutivo</h1>
  <table>
    <tr><th style="text-align:left">Indicador</th><th>Valor</th></tr>
    <tr><td>Organismos en la lista</td><td style="text-align:center"><strong>{len(resultados)}</strong></td></tr>
    <tr><td>Organismos analizados</td><td style="text-align:center"><strong>{len(ok_res)}</strong></td></tr>
    <tr><td>Organismos no analizados</td><td style="text-align:center"><strong>{len(no_res)}</strong></td></tr>
    <tr><td>Páginas analizadas (total)</td><td style="text-align:center">{fmt_es(total_pag)}</td></tr>
    <tr><td>Score promedio (solo organismos analizados)</td><td style="text-align:center"><strong>{avg if avg is not None else 'N/D'} / 100</strong></td></tr>
    <tr><td>Nivel evaluado</td><td style="text-align:center">WCAG 2.1 {'A y AA' if mostrar_aa else 'A'} {'+ AAA del Decreto (indicios parciales, aparte)' if aaa_siglas else '(AAA fuera de alcance)'}</td></tr>
    <tr><td>Fecha de análisis</td><td style="text-align:center">{fecha}</td></tr>
  </table>
  {lista_bajos}{lista_no}"""

    # ── Secciones por organismo ───────────────────────────────────────────
    secciones = ""
    for r in ok_res:
        org  = r["organismo"]
        cons = r["consolidado"]
        ag   = agesic_de(r) or {}
        a_uy, aa_uy = _valores_wcag(r, nivel)
        n_pag = r["total_paginas"]

        def est_txt(v):
            return ("≈ " + fmt_dec(estimado_agesic(v)) + " (*)") if v is not None else "N/D"
        filas_cmp = f"""
            <tr><td>Errores WCAG A (total)</td><td style="text-align:right">{fmt_es(a_uy)}</td><td style="text-align:right">{fmt_es(ag.get('wcag_a'))}</td></tr>
            <tr><td>Errores WCAG A por página</td><td style="text-align:right">{fmt_dec(por_pagina(a_uy, n_pag))}</td><td style="text-align:right">{est_txt(ag.get('wcag_a'))}</td></tr>"""
        if mostrar_aa:
            filas_cmp += f"""
            <tr><td>Errores WCAG AA (total)</td><td style="text-align:right">{fmt_es(aa_uy)}</td><td style="text-align:right">{fmt_es(ag.get('wcag_aa'))}</td></tr>
            <tr><td>Errores WCAG AA por página</td><td style="text-align:right">{fmt_dec(por_pagina(aa_uy, n_pag))}</td><td style="text-align:right">{est_txt(ag.get('wcag_aa'))}</td></tr>"""
        filas_cmp += f"""
            <tr><td>Páginas analizadas</td><td style="text-align:right">{fmt_es(n_pag)}</td><td style="text-align:right">hasta 500</td></tr>"""

        top = top_hallazgos_aa(r, 5)
        if top:
            filas_top = "".join(
                f"<tr><td><code>{esc(g['code'])}</code></td><td style='text-align:center'>{esc(g['nivel'])}</td>"
                f"<td>{esc(IMPACTO_ES.get(g['impact'], g['impact']))}</td>"
                f"<td style='text-align:right'>{fmt_es(g['ocurrencias'])}</td>"
                f"<td style='text-align:right'>{g['paginas']} de {n_pag}</td>"
                f"<td>{esc(g['ayuda'])}</td></tr>"
                for g in top)
            tabla_top = f"""<table>
              <tr><th>Regla</th><th>Nivel</th><th>Impacto</th><th>Errores</th><th>Páginas afectadas</th><th>Descripción</th></tr>
              {filas_top}</table>"""
        else:
            tabla_top = "<p>No se detectaron errores automáticos de nivel A ni AA en las páginas analizadas.</p>"

        perf = agregar_perfiles(r)
        if perf:
            filas_perf = ""
            for p in perf:
                # Los errores de criterios AAA (rotulados "AAA") no cuentan como error del perfil: van en su propia
                # columna. En el pseudo-perfil del módulo AAA (--aaa) todo es AAA y sí se cuenta.
                todos_err = [f for f in p["findings"] if f["type"] == "error"]
                es_aaa = lambda f: p["id"] != AAA_ID and "AAA" in f["code"]
                errs = [f for f in todos_err if not es_aaa(f)]
                aaa_err = [f for f in todos_err if es_aaa(f)]
                top3 = ", ".join(f"{f['code']} ({f['paginas']})" for f in errs[:3]) or "—"
                aaa_txt = ", ".join(f"{f['code']} ({f['paginas']})" for f in aaa_err) or "—"
                filas_perf += (f"<tr><td>{esc(p['nombre'])}</td>"
                               f"<td style='text-align:right'>{p['paginas_con_errores']} de {p['paginas_evaluadas']}</td>"
                               f"<td style='text-align:right'>{len(errs)}</td><td>{esc(top3)}</td>"
                               f"<td>{esc(aaa_txt)}</td></tr>")
            tabla_perf = f"""<table>
              <tr><th>Perfil (checks estáticos)</th><th>Páginas con errores</th><th>Tipos de error</th><th>Más frecuentes (páginas)</th><th>AAA del Decreto: indicios (páginas)</th></tr>
              {filas_perf}</table>"""
        else:
            tabla_perf = "<p>No se ejecutaron checks de perfiles para este organismo.</p>"

        omit = r.get("omitidas", [])
        nota_omit = f"<p class='note'>{len(omit)} página(s) omitida(s) (no cargaron o axe-core falló); no se cuentan.</p>" if omit else ""
        if r.get("rastreo_cortado"):
            nota_omit += ("<p class='note'>El rastreo se cortó porque el sitio dejó de responder (varias páginas seguidas sin cargar). "
                          "El análisis cubre solo las páginas indicadas y no representa todo el sitio.</p>")
        nota_pref = (f"<p class='note'>Rastreo limitado a la sección <code>{esc(org.get('url'))}</code>.</p>"
                     if r.get("prefijo_ruta") else "")

        secciones += f"""
        <div class="org-section" style="page-break-before: always">
          <h2>{esc(org['sigla'])} — {esc(org['nombre'])}</h2>
          <p><strong>URL:</strong> {esc(org['url'])} &nbsp;|&nbsp; <strong>Tipo:</strong> {esc(org['tipo'])}
             &nbsp;|&nbsp; <strong>Fecha:</strong> {esc(r.get('fecha_analisis', '')[:10])}
            </p>
          {nota_pref}{nota_omit}
          <table style="text-align:center">
            <tr>
              <td style="background:{_clase_score(cons.get('score', 0))}"><div style="font-size:20pt;font-weight:bold">{cons.get('score', 0)}%</div><div style="font-size:8pt">PUNTUACIÓN</div></td>
              <td style="background:#fee2e2;color:#b91c1c"><div style="font-size:16pt;font-weight:bold">{fmt_es(cons.get('errores', 0))}</div><div style="font-size:8pt">ERRORES</div></td>
              <td style="background:#fef3c7;color:#b45309"><div style="font-size:16pt;font-weight:bold">{fmt_es(cons.get('advertencias', 0))}</div><div style="font-size:8pt">ADVERTENCIAS</div></td>
              <td style="background:#dcfce7;color:#15803d"><div style="font-size:16pt;font-weight:bold">{fmt_es(cons.get('superados', 0))}</div><div style="font-size:8pt">SUPERADOS</div></td>
              <td style="background:#f1f5f9;color:#475569"><div style="font-size:16pt;font-weight:bold">{fmt_es(cons.get('errores', 0) + cons.get('advertencias', 0) + cons.get('superados', 0))}</div><div style="font-size:8pt">TOTAL</div></td>
            </tr>
          </table>
          <p style="font-size:8pt;color:#475569">Puntuación = superados ÷ (errores + advertencias + superados) = {fmt_es(cons.get('superados', 0))} ÷ {fmt_es(cons.get('errores', 0) + cons.get('advertencias', 0) + cons.get('superados', 0))}.
          Cada cifra cuenta una regla en una página, sumada sobre las {fmt_es(n_pag)} páginas analizadas; no son elementos afectados (esos son los "errores" de la tabla contra AGESIC).</p>
          <h3>AccesibleUY frente a AGESIC</h3>
          <table><tr><th style="text-align:left">Dimensión</th><th>AccesibleUY</th><th>AGESIC ({esc(ag.get('fecha', 's/d'))})</th></tr>{filas_cmp}</table>
          <p style="font-size:8pt">(*) Estimación: total AGESIC / 500. AGESIC no publica cuántas páginas analizó en este sitio.</p>
          <h3>Principales hallazgos (WCAG A y AA)</h3>
          {tabla_top}
          <h3>Perfiles de discapacidad (checks estáticos)</h3>
          {tabla_perf}
        </div>"""

    # ── Anexo: no analizados ──────────────────────────────────────────────
    anexo = ""
    if no_res:
        filas_no = "".join(
            f"<tr><td><strong>{esc(r['organismo']['sigla'])}</strong></td><td>{esc(r['organismo']['nombre'])}</td>"
            f"<td>{esc(r['organismo']['url'])}</td><td>{esc(r.get('error', 'Sin detalle'))}</td></tr>"
            for r in no_res)
        anexo = f"""
        <div style="page-break-before: always">
          <h1>Anexo: organismos no analizados</h1>
          <p>De estos organismos no hay medición (motivo en la última columna). No significa 0 % de accesibilidad: significa que no se pudo medir.</p>
          <table><tr><th>Sigla</th><th>Nombre</th><th>URL</th><th>Motivo</th></tr>{filas_no}</table>
        </div>"""

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
  @page {{ margin: 2cm 2cm; }}
  body {{ font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 10.5pt; color: #222; line-height: 1.45; }}
  h1   {{ font-size: 1.5em; color: #1F497D; margin-bottom: .3em; }}
  h2   {{ font-size: 1.2em; color: #1F497D; border-bottom: 2px solid #1F497D; padding-bottom: .2em; }}
  h3   {{ font-size: 1.0em; color: #333; margin-bottom: .2em; }}
  table {{ border-collapse: collapse; width: 100%; margin: .6em 0; }}
  th, td {{ border: 1px solid #ccc; padding: 4px 6px; font-size: 9pt; vertical-align: middle; }}
  th   {{ background: #1F497D; color: white; text-align: center; }}
  code {{ font-size: 8.5pt; }}
  .cover {{ text-align: center; padding: 4cm 0 2cm; }}
  .cover h1 {{ font-size: 2em; }}
  .cover p  {{ font-size: 1em; color: #555; }}
  .note    {{ background: #FFF8E1; border-left: 4px solid #FFC107; padding: .5em 1em; margin: .6em 0; font-size: 9pt; }}
</style>
</head>
<body>

<div class="cover">
  <h1>Informe de Accesibilidad Web</h1>
  <h2 style="border:none; margin-top:.3em">Organismos Estatales Uruguayos</h2>
  <p>Ley N° 19.924 / Decreto N° 406/022 — WCAG 2.1 {'niveles A y AA' if mostrar_aa else 'nivel A'}</p>
  <p style="margin-top:2em; color:#777">{fecha}</p>
  <p style="color:#777">Generado por AccesibleUY</p>
</div>

<div style="page-break-before: always">{_bloque_metodologia(nivel, perfiles_ok, perfiles_no, aaa_siglas, len(ok_res))}</div>

<div style="page-break-before: always">{resumen}</div>

<div style="page-break-before: always">
  <h1>Matriz comparativa</h1>
  <p style="font-size:9pt">Errores = elementos afectados (totales), como los presenta AGESIC. AccesibleUY: hasta {MAX_PAGINAS} páginas por sitio;
  AGESIC: hasta 500 (octubre 2025). N/D = sin dato.<br>
  (*) AGESIC no publica cuántas páginas analizó en cada sitio: el valor "por página" de AGESIC es su total dividido 500, una
  <strong>estimación</strong> que supone 500 páginas (si analizó menos, el promedio real es mayor). El promedio por página de AccesibleUY es exacto.
  Para comparar, mirar primero los promedios por página.</p>
  <table>
    <tr><th>Sigla</th><th>Score</th><th>Pág.</th><th>A UY<br>total</th><th>A UY<br>por pág.</th><th>A AGESIC<br>total</th><th>A AGESIC<br>≈ por pág.*</th>{cab_aa}<th>Estado</th></tr>
    {filas}
  </table>
</div>

{secciones}
{anexo}

</body>
</html>"""

    ok = await generar_pdf(html, str(ruta))
    if ok:
        log.info(f"PDF consolidado guardado: {ruta}")
    else:
        log.error("No se pudo generar el PDF consolidado")
    return ruta


# ═══════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════

def aplicar_opciones(org: dict, args) -> dict:
    """Copia del organismo con --agent / --pausa / --espera / --sin-html aplicados (solo a esta corrida; no modifica ORGANISMOS)."""
    org = dict(org)
    if args.agent:
        org["user_agent"] = args.agent
    if args.pausa is not None:
        org["pausa_s"] = args.pausa
    if args.sin_html:
        org["sin_html"] = True
    if args.espera is not None:
        org["espera_ms"] = int(round(args.espera * 1000))
    return org


def seleccionar_organismos(args) -> list[dict]:
    if args.piloto:
        return [o for o in ORGANISMOS if o["sigla"] in PILOTO_SIGLAS]
    if args.organismos:
        siglas = [s.upper() for s in args.organismos]
        seleccionados = [o for o in ORGANISMOS if o["sigla"].upper() in siglas]
        no_encontrados = set(siglas) - {o["sigla"].upper() for o in seleccionados}
        if no_encontrados:
            log.warning(f"Siglas no reconocidas: {', '.join(no_encontrados)}")
        return seleccionados
    return ORGANISMOS


async def main_async(args):
    nivel = args.nivel.upper()
    con_perfiles = not args.sin_perfiles
    con_aaa = args.aaa
    global SUFIJO
    global MAX_PAGINAS
    if args.max_paginas:
        MAX_PAGINAS = args.max_paginas
    # Las salidas de una corrida con --aaa o con --max-paginas llevan sufijo, para no pisar los resultados completos.
    SUFIJO = ("_aaa" if con_aaa else "") + ("_prueba" if args.max_paginas else "")

    # ── Modo revisión: URL fijas de la evaluación manual ──────────────────
    if args.revision:
        SUFIJO = ("_aaa" if con_aaa else "") + "_revision"
        organismos = [aplicar_opciones(o, args) for o in seleccionar_organismos(args) if o.get("urls_revision")]
        sin_urls = [o["sigla"] for o in seleccionar_organismos(args) if not o.get("urls_revision")]
        if args.organismos and sin_urls:
            log.warning(f"Sin URL de revisión manual (se omiten): {', '.join(sin_urls)}")
        log.info("=" * 60)
        log.info("  AccesibleUY — URL de la revisión manual (--revision)")
        log.info(f"  Organismos: {', '.join(o['sigla'] for o in organismos)}   Nivel: WCAG {nivel}   "
                 f"AAA Decreto (--aaa): {'sí' if con_aaa else 'no'}")
        if args.agent:
            log.info(f"  User agent (--agent): {args.agent}")
        log.info(f"  Inicio: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
        log.info("=" * 60)
        for idx, org in enumerate(organismos, start=1):
            sigla = org["sigla"]
            org["urls_fijas"] = org["urls_revision"]
            log.info(f"\n[{idx}/{len(organismos)}] {sigla} — {len(org['urls_fijas'])} URL de la revisión manual")
            resultado = await analizar_organismo(org, nivel, con_perfiles, con_aaa)
            resultado, conservado = conservar_resultado_previo(sigla, resultado)
            if not conservado:
                ruta = guardar_json(sigla, resultado)
                log.info(f"  JSON → {ruta}")
            if analizado(resultado):
                await guardar_pdf_individual(sigla, resultado)
                log.info(f"  ✓ {sigla}: {resultado['total_paginas']} de {len(org['urls_fijas'])} URL analizadas")
            else:
                log.error(f"  ✗ {sigla} NO analizado: {resultado.get('error')}")
            for o in resultado.get("omitidas", []):
                log.warning(f"    Omitida: {o.get('url')} — {o.get('motivo')}")
            if idx < len(organismos):
                await asyncio.sleep(10)
        log.info(f"\n  Revisión terminada — {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
        return

    # ── Modo prueba: una sola URL ──────────────────────────────────────────
    if args.url:
        url   = args.url.rstrip("/")
        sigla = "TEST"
        log.info("=" * 60)
        log.info("  AccesibleUY — Prueba de URL única")
        log.info(f"  URL:   {url}")
        log.info(f"  Nivel: WCAG {nivel}")
        log.info("=" * 60)

        org = {"sigla": sigla, "nombre": url, "tipo": "Prueba", "url": url}
        if args.prefijo_ruta:
            org["prefijo_ruta"] = args.prefijo_ruta
        org = aplicar_opciones(org, args)
        resultado = await analizar_organismo(org, nivel, con_perfiles, con_aaa)
        guardar_json(sigla, resultado)
        if analizado(resultado):
            ok = await guardar_pdf_individual(sigla, resultado)
            c = resultado["consolidado"]
            log.info(f"\n  Score: {c.get('score')}")
            log.info(f"  Páginas: {resultado['total_paginas']} (omitidas: {len(resultado.get('omitidas', []))})")
            log.info(f"  Errores WCAG A:  {fmt_es(c.get('ocurrencias_a'))}")
            log.info(f"  Errores WCAG AA: {fmt_es(c.get('ocurrencias_aa'))}")
            log.info(f"  PDF: {'OK' if ok else 'ERROR'}")
            log.info(f"\n  JSON → resultados/TEST{SUFIJO}.json")
            log.info(f"  PDF  → reportes/TEST{SUFIJO}_reporte.pdf")
        else:
            log.error(f"  No se pudo analizar: {resultado.get('error')}")
        return

    # ── Modo normal: lista de organismos ──────────────────────────────────
    organismos = [aplicar_opciones(o, args) for o in seleccionar_organismos(args)]
    n = len(organismos)

    log.info("=" * 60)
    log.info("  AccesibleUY — Análisis masivo desatendido")
    log.info(f"  Organismos: {n}   Nivel: WCAG {nivel}   Perfiles estáticos: {'sí' if con_perfiles else 'no'}   AAA Decreto (--aaa): {'sí' if con_aaa else 'no'}")
    if args.agent:
        log.info(f"  User agent (--agent): {args.agent}")
    if args.pausa is not None:
        log.info(f"  Pausa entre páginas (--pausa): {args.pausa} s (sustituye la de cada organismo)")
    if args.espera is not None:
        log.info(f"  Espera tras la carga de cada página (--espera): {args.espera} s (por defecto 3 s)")
    if args.sin_html:
        log.info("  Validaciones de HTML y CSS omitidas (--sin-html): la columna HTML del JSON queda en 0 y no significa 'sin errores'")
    log.info(f"  Inicio: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    log.info("=" * 60)

    resultados = []

    # Los organismos con "excluido" no se analizan en la corrida completa; figuran como "no analizados" con su motivo.
    # Si se piden por sigla (--organismos), se intentan igual.
    aplicar_exclusion = not args.organismos and not args.piloto

    for idx, org in enumerate(organismos, start=1):
        sigla = org["sigla"]
        log.info(f"\n[{idx}/{n}] {sigla} — {org['url']}")

        if aplicar_exclusion and org.get("excluido"):
            log.warning(f"  ⊘ {sigla} excluido de la corrida completa: {org['excluido']}")
            excl = _vacio(org["url"], org["excluido"])
            excl["organismo"] = {"sigla": sigla, "nombre": org["nombre"], "tipo": org["tipo"], "url": org["url"]}
            excl["nivel_analisis"] = nivel
            excl["agesic"] = obtener_datos_agesic(org["url"])
            resultados.append(excl)
            continue

        cached = None if args.forzar else cargar_json(sigla, nivel, con_aaa)
        if cached:
            log.info("  ✓ JSON existente (esquema actual) cargado — omitiendo análisis")
            resultados.append(cached)
            if not (DIR_REPORTES / f"{sigla}{SUFIJO}_reporte.pdf").exists():
                await guardar_pdf_individual(sigla, cached)
            continue

        resultado = await analizar_organismo(org, nivel, con_perfiles, con_aaa)
        resultado, conservado = conservar_resultado_previo(sigla, resultado)
        if not conservado:
            guardar_json(sigla, resultado)
        resultados.append(resultado)

        if analizado(resultado):
            await guardar_pdf_individual(sigla, resultado)
            log.info(f"  ✓ Completado — score: {resultado['consolidado']['score']} · "
                     f"{resultado['total_paginas']} páginas · omitidas: {len(resultado.get('omitidas', []))}")
        else:
            log.error(f"  ✗ {sigla} NO analizado: {resultado.get('error')}")

        if idx < n:
            log.info("  ⏱ Pausa 10 s antes del siguiente organismo…")
            await asyncio.sleep(10)

    log.info("\n" + "=" * 60)
    log.info("  Generando consolidados…")
    log.info("=" * 60)
    try:
        generar_excel(resultados, nivel)
    except Exception as e:
        log.error(f"Error generando Excel: {e}")
    try:
        await generar_pdf_consolidado(resultados, nivel)
    except Exception as e:
        log.error(f"Error generando PDF consolidado: {e}")
        log.debug(traceback.format_exc())

    ok_n = sum(1 for r in resultados if analizado(r))
    log.info("\n" + "=" * 60)
    log.info(f"  ANÁLISIS COMPLETADO — {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    log.info(f"  Organismos analizados: {ok_n} / {n}")
    for r in resultados:
        if not analizado(r):
            log.info(f"    NO analizado: {r['organismo']['sigla']} — {r.get('error')}")
        elif r["total_paginas"] < UMBRAL_COBERTURA:
            log.info(f"    Cobertura baja: {r['organismo']['sigla']} — {r['total_paginas']} páginas")
    log.info(f"  Resultados JSON:  {DIR_RESULTADOS}")
    log.info(f"  Reportes PDF:     {DIR_REPORTES}")
    log.info(f"  Consolidados:     {DIR_CONSOLIDADO}")
    log.info("=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description="AccesibleUY — Análisis masivo desatendido de organismos estatales uruguayos",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python analisis_masivo.py --url https://www.afe.com.uy   # Probar una sola URL
  python analisis_masivo.py --piloto                        # Prueba con AFE, INISA, ANV
  python analisis_masivo.py --organismos BCU ANEP           # Solo BCU y ANEP
  python analisis_masivo.py --aaa                           # Incluye los 7 AAA del Decreto (a demanda)
  python analisis_masivo.py --forzar                        # Re-analiza aunque ya existan JSONs
  python analisis_masivo.py --organismos INISA --forzar --pausa 5 --agent "Mozilla/5.0 (...) AccesibleUY/1.0 (...)"
  python analisis_masivo.py --organismos CORREO --forzar --espera 5   # Espera de 5 s tras cargar cada página
  python analisis_masivo.py --forzar --sin-html             # Omite la validación de HTML y CSS (más rápido)
  python analisis_masivo.py --aaa --revision                # Solo las 25 URL de la revisión manual (BPS, ANEP, BHU, ASSE, UTE)
        """
    )
    parser.add_argument("--piloto",     action="store_true",
                        help="Analizar solo los 3 organismos piloto (AFE, INISA, ANV)")
    parser.add_argument("--organismos", nargs="+", metavar="SIGLA",
                        help="Siglas de organismos específicos a analizar")
    parser.add_argument("--nivel",      default="AA", choices=["A", "AA"],
                        help="Nivel WCAG a evaluar (por defecto: AA, que incluye A). AAA queda fuera del alcance automático.")
    parser.add_argument("--forzar",     action="store_true",
                        help="Re-analizar aunque ya exista un JSON guardado")
    parser.add_argument("--sin-perfiles", action="store_true",
                        help="No ejecutar los checks estáticos de perfiles")
    parser.add_argument("--aaa", action="store_true",
                        help="Además, ejecutar los 7 criterios AAA del Decreto 406/022 (checks estáticos y parciales, sin IA; "
                             "no entran en el puntaje ni en la matriz A/AA)")
    parser.add_argument("--max-paginas", type=int, metavar="N",
                        help="Limitar el rastreo a N páginas por organismo (para pruebas). Las salidas llevan \"_prueba\" "
                             "en el nombre y no pisan los resultados completos.")
    parser.add_argument("--agent", metavar="TEXTO",
                        help="User agent a usar en esta corrida (sustituye el de Playwright por defecto). Se guarda en el JSON.")
    parser.add_argument("--sin-html", action="store_true",
                        help="Omitir las validaciones de HTML y de CSS en esta corrida (no afecta a axe-core ni a A/AA). "
                             "El JSON guarda validacion_html=false: el 0 en HTML significa 'no se validó'.")
    parser.add_argument("--pausa", type=float, metavar="SEGUNDOS",
                        help="Segundos de espera entre páginas en esta corrida (sustituye la pausa configurada por organismo). Se guarda en el JSON.")
    parser.add_argument("--espera", type=float, metavar="SEGUNDOS",
                        help="Segundos de espera tras la carga de cada página, antes de leer enlaces y analizar (por defecto 3). "
                             "Subirlo si un sitio arma su contenido con JavaScript tarde.")
    parser.add_argument("--url",        metavar="URL",
                        help="Probar una sola URL (genera JSON y PDF en resultados/ y reportes/)")
    parser.add_argument("--revision", action="store_true",
                        help="Analizar solo las URL de la revisión manual (urls_revision de BPS, ANEP, BHU, ASSE y UTE), "
                             "sin rastrear enlaces. Salida: resultados/{SIGLA}_aaa_revision.json (con --aaa). "
                             "Siempre vuelve a analizar. Se puede limitar con --organismos.")
    parser.add_argument("--prefijo-ruta", metavar="RUTA",
                        help="Con --url: limitar el rastreo a una sección (ej. /fiscalia-general-nacion)")

    args = parser.parse_args()
    if args.pausa is not None and args.pausa < 0:
        parser.error("--pausa no puede ser negativa")
    if args.espera is not None and args.espera < 0:
        parser.error("--espera no puede ser negativa")
    if args.agent is not None and not args.agent.strip():
        parser.error("--agent no puede estar vacío")
    if args.revision and (args.url or args.max_paginas or args.piloto):
        parser.error("--revision no se combina con --url, --max-paginas ni --piloto")

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(main_async(args))
    finally:
        loop.close()


if __name__ == "__main__":
    main()
