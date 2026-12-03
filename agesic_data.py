"""
agesic_data.py — Módulo de comparación con datos del Observatorio AGESIC
Lee el CSV del Observatorio de Accesibilidad Digital y mapea URLs a organismos.

Formato de los valores del CSV: enteros con "." como separador de miles
(ej. "1.647" = mil seiscientos cuarenta y siete). Son cantidades de errores
(totales), no promedios por página.
"""

import csv
from pathlib import Path
from urllib.parse import urlparse

# Ruta al CSV — debe estar en la misma carpeta que los archivos Python
CSV_PATH = Path(__file__).parent / "ObservatorioAccesibilidad.csv"

# Mapeo de dominios (o dominio/ruta) a nombres de organismos en el CSV
URL_TO_ORGANISMO = {
    "ancap.com.uy":          "Administracion Nacional de Combustibles, Alcohol y Portland",
    "correo.com.uy":         "Administracion Nacional de Correos",
    "anep.edu.uy":           "Administracion Nacional de Educacion Publica",
    "anp.com.uy":            "Administracion Nacional de Puertos",
    "antel.com.uy":          "Administracion Nacional de Telecomunicaciones",
    "ute.com.uy":            "Administracion Nacional de Usinas y Transmisiones Electricas",
    "afe.com.uy":            "Administracion de Ferrocarriles del Estado",
    "asse.gub.uy":           "Administracion de Servicios de Salud del Estado",
    "asse.com.uy":           "Administracion de Servicios de Salud del Estado",
    "anv.gub.uy":            "Agencia Nacional de Vivienda",
    "bcu.gub.uy":            "Banco Central del Uruguay",
    "bhv.com.uy":            "Banco Hipotecario del Uruguay",
    "bhu.com.uy":            "Banco Hipotecario del Uruguay",
    "brou.com.uy":           "Banco Republica",
    "bps.gub.uy":            "Banco de Prevision Social",
    "bse.com.uy":            "Banco de Seguros del Estado",
    "colonizacion.com.uy":   "Instituto Nacional de Colonizacion",
    "inisa.gub.uy":          "Instituto Nacional de Inclusion Social Adolescente",
    "inau.gub.uy":           "Instituto del Nino y el Adolescente del Uruguay",
    "ose.com.uy":            "Obras Sanitarias del Estado",
    "utec.edu.uy":           "Universidad Tecnologica",
    "udelar.edu.uy":         "Universidad de la Republica",
    "fiscalia.gub.uy":       "Fiscalia General de la Nacion",
    "gub.uy/fiscalia-general-nacion": "Fiscalia General de la Nacion",
    "jutep.gub.uy":          "Junta de Transparencia y Etica Publica",
    "ursec.gub.uy":          "Ursec",
    "ursea.gub.uy":          "Ursea",
    "inumet.gub.uy":         "Instituto Uruguayo de Meteorologia",
    "gub.uy/junta-transparencia-etica-publica":        "Junta de Transparencia y Etica Publica",
    "gub.uy/unidad-reguladora-servicios-energia-agua": "Unidad Reguladora de Servicios de Energia y Agua",
    "gub.uy/unidad-reguladora-servicios-comunicaciones": "Unidad Reguladora de Servicios de Comunicaciones",
}


def parse_numero_es(val) -> float | None:
    """
    Convierte un valor del CSV de AGESIC a número.
    En ese CSV "." es separador de miles y no hay decimales: "1.647" -> 1647.
    Si apareciera una coma se la trata como decimal ("12,5" -> 12.5).
    """
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    s = s.replace(".", "").replace(",", ".")
    try:
        n = float(s)
    except ValueError:
        return None
    return int(n) if n == int(n) else n


MESES_ES = {"january": "enero", "february": "febrero", "march": "marzo", "april": "abril", "may": "mayo",
            "june": "junio", "july": "julio", "august": "agosto", "september": "septiembre",
            "october": "octubre", "november": "noviembre", "december": "diciembre"}


def fecha_es(txt: str) -> str:
    """'October 2025' -> 'octubre 2025' (solo para mostrar; el orden usa el texto original)."""
    partes = (txt or "").strip().split()
    if partes and partes[0].lower() in MESES_ES:
        partes[0] = MESES_ES[partes[0].lower()]
    return " ".join(partes)


def detectar_organismo(url: str) -> str | None:
    """Detecta el nombre del organismo en el CSV a partir de la URL."""
    u = (url or "").strip().lower()
    if "://" not in u:
        u = "https://" + u
    try:
        p = urlparse(u)
    except ValueError:
        return None
    host = (p.netloc or "").split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    ruta = (p.path or "").rstrip("/")
    completo = host + ruta

    # 1) claves con ruta (más específicas)
    for clave, organismo in URL_TO_ORGANISMO.items():
        if "/" in clave and (completo == clave or completo.startswith(clave + "/")):
            return organismo
    # 2) claves de dominio: host idéntico o subdominio
    for clave, organismo in URL_TO_ORGANISMO.items():
        if "/" not in clave and (host == clave or host.endswith("." + clave)):
            return organismo
    return None


def obtener_datos_agesic(url: str) -> dict | None:
    """
    Busca los datos de AGESIC (fila "Portal institucional", análisis más
    reciente) para el organismo correspondiente a la URL. None si no hay.
    """
    if not CSV_PATH.exists():
        return None

    organismo = detectar_organismo(url)
    if not organismo:
        return None

    try:
        with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, delimiter=";")
            filas_organismo = [
                row for row in reader
                if (row.get("Organismo") or "").strip().lower() == organismo.lower()
            ]

        if not filas_organismo:
            return None

        portal = [f for f in filas_organismo if "portal" in (f.get("Solucion") or "").lower()]
        if not portal:
            portal = filas_organismo

        portal_sorted = sorted(portal, key=lambda x: x.get("Analisis", ""), reverse=True)
        fila = portal_sorted[0]

        return {
            "organismo": (fila.get("Organismo") or "").strip(),
            "fecha":     fecha_es(fila.get("Analisis") or ""),
            "solucion":  (fila.get("Solucion") or "").strip(),
            "wcag_a":    parse_numero_es(fila.get("WCAG A")),
            "wcag_aa":   parse_numero_es(fila.get("WCAG AA")),
            "html":      parse_numero_es(fila.get("HTML")),
            "css":       parse_numero_es(fila.get("CSS")),
            "sintaxis":  parse_numero_es(fila.get("Sintaxis")),
            "enlaces":   parse_numero_es(fila.get("Enlaces")),
        }

    except Exception as e:
        print(f"Error leyendo CSV de AGESIC: {e}")
        return None
