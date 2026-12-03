"""
crawler.py — Analizador de sitio completo
Rastrea hasta max_paginas páginas válidas (50 por defecto, configurable) con profundidad máxima de 3 niveles.

CSS no se valida — ver nota metodológica en analyzer.py.

Novedades de esta versión (esquema de resultados = 2):
  - El dominio se compara ignorando "www." y contra la URL FINAL de la raíz
    (www.udelar.edu.uy -> udelar.edu.uy ya no deja el rastreo en 1 página).
  - Un enlace malformado ya no descarta todos los enlaces de la página.
  - Si la página redirige por JavaScript mientras se leen los enlaces, se espera y se reintenta.
  - Carga con domcontentloaded, timeout de 30 s y 1 reintento (antes: 10 s sin reintento).
  - Las páginas que no cargan, o en las que axe-core falla, se registran en "omitidas"
    y NO se cuentan como páginas analizadas.
  - Se cuentan las OCURRENCIAS (elementos afectados) de WCAG A y AA, que es lo que
    AGESIC llama "cantidad de errores". Los conteos por regla anteriores se mantienen.
  - prefijo_ruta: limita el rastreo a una sección de un dominio compartido
    (p. ej. gub.uy/fiscalia-general-nacion).
  - con_aaa: ejecuta además checks/wcag_aaa_uruguay.py (7 criterios AAA del Decreto; a demanda).
  - con_perfiles: ejecuta por página los checks ESTÁTICOS de checks/perfil_*.py (sin IA).
    Se omite automáticamente cualquier perfil cuyo módulo haga referencia a la API de Anthropic.
  - No se rastrean enlaces a archivos no HTML (PDF, Office, imágenes, etc.).

Cambios del 25/11/2026 (verificación de la página final; el esquema sigue siendo 2, los campos nuevos se agregan):
  - Tras cargar cada página se controla la URL FINAL (redirecciones HTTP y JavaScript) y el código HTTP.
    Se descartan, y se registran en "omitidas" con su motivo, las páginas que:
      * responden con código HTTP 400 o mayor;
      * redirigen fuera del sitio del organismo (mismo criterio de dominio y prefijo_ruta que los enlaces);
      * terminan en una URL final ya analizada (repetidas a las que se llega por otra dirección).
    Las descartadas no cuentan para max_paginas: el rastreo sigue hasta juntar páginas válidas.
  - axe-core analiza la URL final, la misma página que revisaron los perfiles.
  - Cada página guarda "url_final" y "codigo_http".
  - Límite de intentos: max_paginas * 3 (antes * 2), porque ahora se descartan más páginas.
  - Si la PORTADA se descarta por su código HTTP, el rastreo sigue: si redirigió a otra URL, se pide esa
    URL directamente como portada; si no, se leen sus enlaces (caso de un servidor que entrega la portada
    con 404 al redirigir, aunque su contenido sea válido).
  - La salida del sitio se controla antes que el código HTTP, para registrar el motivo principal.

Cambios del 02/12/2026 (el esquema sigue siendo 2, los campos nuevos se agregan):
  - Cada error y advertencia de axe-core guarda "elementos": la lista de TODOS los elementos afectados,
    con su selector (target de axe-core) y su HTML (hasta 200 caracteres). Antes solo se guardaba el
    primer ejemplo y la cantidad. Sirve para comparar corridas elemento por elemento.
  - Cada página guarda "huella": hash SHA-256 (16 primeros caracteres) y cantidad de caracteres del texto
    visible (document.body.innerText) tras la espera de carga. Permite saber si el contenido cambió entre
    corridas aunque los resultados sean iguales (contenido dinámico, como fechas o carruseles, también la cambia).
  - urls_fijas: analiza una lista fija de URL (p. ej. las páginas de la revisión manual) sin rastrear enlaces.
    La primera URL de la lista se trata como portada. Se aplican los mismos controles de código HTTP,
    salida del sitio y repetidas.
"""

from playwright.async_api import async_playwright
from urllib.parse import urljoin, urlparse
import subprocess
import json
import os
import html as html_lib
import inspect
import logging
import asyncio
import hashlib

log = logging.getLogger("crawler")

ESQUEMA = 2

# Espera (ms) tras la carga de cada página y antes de leer los enlaces y correr los perfiles.
# Por defecto 3000 ms (probado con CORREO, AFE y ANV; con 1000 ms algunos sitios, como CORREO, se leían
# a medio armar). Se puede cambiar sin tocar el código con la variable de entorno ACCESIBLEUY_ESPERA_MS
# o con el parámetro espera_ms de analizar_sitio_completo().
ESPERA_POST_CARGA_DEFECTO_MS = 3000
try:
    ESPERA_POST_CARGA_MS = int(os.environ.get("ACCESIBLEUY_ESPERA_MS", str(ESPERA_POST_CARGA_DEFECTO_MS)))
except ValueError:
    ESPERA_POST_CARGA_MS = ESPERA_POST_CARGA_DEFECTO_MS

EXTENSIONES_NO_HTML = (
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".rar", ".7z",
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".mp3", ".mp4", ".avi", ".mov",
    ".csv", ".xml", ".json",
)

PERFILES_IDS = ["lector_pantalla", "baja_vision", "motriz", "cognitiva", "auditiva"]


# ── Utilidades de URL ────────────────────────────────────────────────────────

def host_normalizado(url: str) -> str:
    """Host en minúsculas y sin 'www.'. Devuelve '' si la URL es inválida."""
    try:
        h = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


def mismo_dominio(url_base: str, url_candidata: str, prefijo_ruta: str | None = None) -> bool:
    try:
        hb = host_normalizado(url_base)
        hc = host_normalizado(url_candidata)
        if not hb or hb != hc:
            return False
        if prefijo_ruta:
            pref = "/" + prefijo_ruta.strip("/").lower()
            ruta = urlparse(url_candidata).path.lower().rstrip("/")
            return ruta == pref or ruta.startswith(pref + "/")
        return True
    except Exception:
        return False


def normalizar_url(url: str) -> str:
    parsed      = urlparse(url)
    normalizada = parsed._replace(fragment="").geturl()
    return normalizada.rstrip('/')


def clave_url(url: str) -> tuple:
    """Clave para detectar páginas repetidas (ignora www., esquema, fragmento y '/' final)."""
    p = urlparse(url)
    return (host_normalizado(url), p.path.rstrip('/') or '/', p.query)


def _primera_linea(e: Exception) -> str:
    txt = str(e).strip()
    return txt.splitlines()[0][:160] if txt else type(e).__name__


async def extraer_enlaces(page, url_base: str, prefijo_ruta: str | None = None) -> list:
    """Enlaces internos de la página. url_base es la URL final de la raíz del sitio."""
    hrefs = []
    for _ in range(3):
        try:
            hrefs = await page.evaluate("""
                () => Array.from(document.querySelectorAll('a[href]')).map(a => a.href).filter(h => h)
            """)
            break
        except Exception:
            # Navegación en curso (p. ej. redirección por JavaScript): esperar y reintentar
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=10000)
            except Exception:
                pass
            await page.wait_for_timeout(1000)

    enlaces = {}
    for href in hrefs:
        try:
            if not href.lower().startswith(("http://", "https://")):
                continue
            url_norm = normalizar_url(urljoin(url_base, href))
            ext = os.path.splitext(urlparse(url_norm).path.lower())[1]
            if ext in EXTENSIONES_NO_HTML:
                continue
            if mismo_dominio(url_base, url_norm, prefijo_ruta):
                enlaces[clave_url(url_norm)] = url_norm
        except Exception:
            continue   # un enlace malformado no debe descartar los demás
    return list(enlaces.values())


# ── axe-core ─────────────────────────────────────────────────────────────────

def _ejecutar_axe(url: str, level: str, user_agent: str | None = None, sin_html: bool = False):
    """Devuelve (datos, None) si ok, o (None, motivo) si falla.

    Si se indica user_agent se pasa a axe_runner.js en la variable de entorno ACCESIBLEUY_USER_AGENT
    (axe_runner.js debe leerla para aplicarlo; ver nota en analisis_masivo.py).
    """
    entorno = os.environ.copy()
    if user_agent:
        entorno["ACCESIBLEUY_USER_AGENT"] = user_agent
    # --sin-html: axe_runner.js omite las validaciones de HTML y de CSS (no afecta a axe-core ni a A/AA)
    if sin_html:
        entorno["ACCESIBLEUY_SIN_HTML"] = "1"
    else:
        entorno.pop("ACCESIBLEUY_SIN_HTML", None)
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "axe_runner.js")
    try:
        proc = subprocess.run(
            ["node", script_path, url, level],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            env=entorno
        )
    except subprocess.TimeoutExpired:
        return None, "axe-core superó 90 s"
    except FileNotFoundError:
        return None, "Node.js no encontrado en el PATH"
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"

    if proc.returncode != 0 or not proc.stdout.strip():
        return None, ((proc.stderr or "").strip() or "salida vacía")[:200]
    try:
        data = json.loads(proc.stdout.strip())
    except Exception as e:
        return None, f"JSON inválido: {e}"
    if not data.get("ok"):
        return None, str(data.get("error", "axe_runner devolvió ok=false"))[:200]
    return data, None


def analizar_con_axe(url: str, level: str) -> dict | None:
    """Compatibilidad: devuelve solo los datos (o None si falla)."""
    data, _ = _ejecutar_axe(url, level)
    return data


def _nivel_violacion(tags: list) -> str | None:
    if any(t in tags for t in ["wcag2aa", "wcag21aa", "wcag22aa"]):
        return "AA"
    if any(t in tags for t in ["wcag2a", "wcag21a"]):
        return "A"
    return None


def calcular_metricas_pagina(axe_data: dict | None) -> dict:
    vacio = {"wcag_a": 0, "wcag_aa": 0, "ocurrencias_a": 0, "ocurrencias_aa": 0,
             "html": 0, "errores": 0, "advertencias": 0, "superados": 0}
    if not axe_data or not axe_data.get("results"):
        return vacio

    results    = axe_data["results"]
    violations = results.get("violations", [])
    incomplete = results.get("incomplete", [])
    passes     = results.get("passes", [])

    wcag_a  = wcag_aa  = 0      # reglas distintas violadas (criterio anterior)
    oc_a    = oc_aa    = 0      # elementos afectados (ocurrencias)
    for v in violations:
        nivel = _nivel_violacion(v.get("tags", []))
        nodos = len(v.get("nodes", []))
        if nivel == "AA":
            wcag_aa += 1
            oc_aa   += nodos
        elif nivel == "A":
            wcag_a  += 1
            oc_a    += nodos

    html_errors = 0
    html_val    = axe_data.get("html_validation")
    if html_val:
        html_errors = html_val.get("errors", 0)

    return {
        "wcag_a":         wcag_a,
        "wcag_aa":        wcag_aa,
        "ocurrencias_a":  oc_a,
        "ocurrencias_aa": oc_aa,
        "html":           html_errors,
        "errores":        len(violations),
        "advertencias":   len(incomplete),
        "superados":      len(passes),
    }


def mapear_findings(results: dict, max_superados: int | None = 10) -> list:
    """
    Convierte los resultados de axe-core al formato de findings del reporte.
    max_superados limita cuántas reglas superadas se detallan por página (None = todas).
    """
    def ejemplo_de(nodes):
        html_nodo = nodes[0].get("html", "") if nodes and nodes[0].get("html") else ""
        return html_lib.escape(html_nodo[:150], quote=False)

    def elementos_de(nodes):
        """Todos los elementos afectados: selector de axe-core (target) y HTML (hasta 200 caracteres)."""
        lista = []
        for n in nodes:
            target = n.get("target", [])
            # Cada nivel de iframe es una entrada (se une con " >> "); un nivel con shadow DOM es una lista (" >>> ").
            partes = [" >>> ".join(map(str, t)) if isinstance(t, list) else str(t) for t in target]
            lista.append({"selector": " >> ".join(partes), "html": (n.get("html") or "")[:200]})
        return lista

    findings = []
    for v in results.get("violations", []):
        nodes   = v.get('nodes', [])
        nodos   = len(nodes)
        snippet = ejemplo_de(nodes)
        ayuda   = v.get("help", v.get("description", ""))
        desc    = ayuda
        if nodos:
            desc += f" — {nodos} elemento(s) afectado(s)."
        if snippet:
            desc += f" Ejemplo: {snippet}"
        tags = v.get("tags", [])
        findings.append({
            "type":      "error",
            "icon":      "✕",
            "code":      v.get("id", "").upper(),
            "rule_id":   v.get("id", ""),
            "title":     v.get("description", ""),
            "desc":      desc,
            "ayuda":     ayuda,
            "ejemplo":   snippet,
            "impact":    v.get("impact", ""),
            "wcag_link": v.get("helpUrl", ""),
            "tags":      tags,
            "nivel":     _nivel_violacion(tags),
            "nodos":     nodos,
            "elementos": elementos_de(nodes),
        })
    for i in results.get("incomplete", []):
        nodes   = i.get('nodes', [])
        snippet = ejemplo_de(nodes)
        ayuda   = i.get("help", i.get("description", ""))
        desc    = ayuda + " — Requiere revisión experta."
        if snippet:
            desc += f" Ejemplo: {snippet}"
        tags = i.get("tags", [])
        findings.append({
            "type":      "warning",
            "icon":      "⚠",
            "code":      i.get("id", "").upper(),
            "rule_id":   i.get("id", ""),
            "title":     i.get("description", "") + " — Revisión requerida",
            "desc":      desc,
            "ayuda":     ayuda,
            "ejemplo":   snippet,
            "impact":    i.get("impact", ""),
            "wcag_link": i.get("helpUrl", ""),
            "tags":      tags,
            "nivel":     _nivel_violacion(tags),
            "nodos":     len(nodes),
            "elementos": elementos_de(nodes),
        })
    superadas = results.get("passes", [])
    if max_superados is not None:
        superadas = superadas[:max_superados]
    for p in superadas:
        nodes = p.get('nodes', [])
        nodos = len(nodes)
        findings.append({
            "type":      "passed",
            "icon":      "✓",
            "code":      p.get("id", "").upper(),
            "rule_id":   p.get("id", ""),
            "title":     p.get("description", ""),
            "desc":      p.get("help", "") + (f" — Verificado en {nodos} elemento(s)." if nodos else ""),
            "ayuda":     p.get("help", ""),
            "ejemplo":   "",
            "impact":    "",
            "wcag_link": p.get("helpUrl", ""),
            "tags":      p.get("tags", []),
            "nivel":     _nivel_violacion(p.get("tags", [])),
            "nodos":     nodos,
        })
    return findings


# ── Perfiles de discapacidad (solo checks estáticos) ─────────────────────────

def _cargar_perfiles() -> dict:
    """
    Carga checks/perfil_*.py. Descarta cualquier perfil cuyo código haga referencia a la API
    de Anthropic: en el análisis masivo solo se admiten checks estáticos (sin IA, sin costo).
    """
    import importlib
    modulos = {}
    for pid in PERFILES_IDS:
        try:
            modulos[pid] = importlib.import_module(f"checks.perfil_{pid}")
        except Exception as e:
            log.warning(f"Perfil '{pid}' no disponible ({type(e).__name__}: {_primera_linea(e)})")
    habilitados = {}
    for pid, mod in modulos.items():
        try:
            fuente = inspect.getsource(mod).lower()
        except Exception:
            fuente = ""
        if "anthropic" in fuente:
            log.warning(f"Perfil '{pid}' omitido: su módulo usa la API de Anthropic "
                        f"(en el análisis masivo solo se admiten checks estáticos)")
            continue
        habilitados[pid] = mod
    return habilitados


# ── Módulo AAA del Decreto 406/022 (a demanda) ───────────────────────────────

AAA_ID = "aaa_decreto"
AAA_NOMBRE = "AAA Decreto 406/022 (indicios parciales)"
AAA_DESCRIPCION = ("Los 7 criterios AAA que exige el Decreto 406/022 (1.4.6, 1.4.8, 2.2.6, 2.4.8, 2.4.10, "
                   "2.5.5, 3.2.5), verificados con chequeos estáticos del DOM. Son indicios parciales: "
                   "no encontrar problemas no equivale a cumplir el criterio. No entran en el puntaje "
                   "ni en la matriz A/AA.")


def _cargar_aaa():
    """Carga checks/wcag_aaa_uruguay.py (solo se usa su parte estática; sin IA)."""
    import importlib
    try:
        return importlib.import_module("checks.wcag_aaa_uruguay")
    except Exception as e:
        log.warning(f"Módulo AAA no disponible ({type(e).__name__}: {_primera_linea(e)})")
        return None


# ── Rastreo ──────────────────────────────────────────────────────────────────

async def analizar_sitio_completo(
    url_raiz: str,
    level: str = "AAA",
    max_paginas: int = 50,
    max_profundidad: int = 3,
    prefijo_ruta: str | None = None,
    con_perfiles: bool = False,
    con_aaa: bool = False,
    max_superados_por_pagina: int | None = 10,
    timeout_ms: int = 30000,
    pausa_s: float = 0.0,
    max_fallos_seguidos: int | None = 10,
    user_agent: str | None = None,
    sin_html: bool = False,
    espera_ms: int | None = None,
    urls_fijas: list | None = None,
) -> dict:
    espera_ms          = ESPERA_POST_CARGA_MS if espera_ms is None else espera_ms
    url_raiz_norm      = normalizar_url(url_raiz)
    visitadas          = set()
    finales_analizadas = {}             # clave de URL final -> URL con la que se analizó
    en_cola            = {clave_url(url_raiz_norm)}
    cola               = [(url_raiz_norm, 0)]
    rastrear_enlaces   = not urls_fijas
    if urls_fijas:
        # Lista fija (revisión manual): la primera URL es la portada; las demás no se rastrean.
        fijas       = [normalizar_url(u) for u in urls_fijas]
        cola        = [(u, 0 if i == 0 else 1) for i, u in enumerate(fijas)]
        en_cola     = {clave_url(u) for u in fijas}
        max_paginas = len(fijas)
    resultados_paginas = []
    omitidas           = []
    url_dominio        = fijas[0] if urls_fijas else url_raiz_norm   # se reemplaza por la URL final de la raíz
    error_raiz         = None
    intentos           = 0
    fallos_seguidos    = 0
    cortado            = False
    perfiles_mods      = _cargar_perfiles() if con_perfiles else {}
    perfiles_meta      = {}
    aaa_mod            = _cargar_aaa() if con_aaa else None
    ua_efectivo        = None       # user agent que el navegador del rastreo envió realmente

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            opciones_ctx = {"viewport": {"width": 1280, "height": 720}}
            if user_agent:
                opciones_ctx["user_agent"] = user_agent
            context = await browser.new_context(**opciones_ctx)

            while cola and len(resultados_paginas) < max_paginas and intentos < max_paginas * 3:
                url_actual, profundidad = cola.pop(0)
                clave = clave_url(url_actual)
                if clave in visitadas:
                    continue
                visitadas.add(clave)
                intentos += 1
                if pausa_s and intentos > 1:
                    await asyncio.sleep(pausa_s)

                page = await context.new_page()

                # ── Carga (30 s, 1 reintento) ────────────────────────────────
                cargada, error_carga, respuesta = False, "", None
                for intento in (1, 2):
                    try:
                        respuesta = await page.goto(url_actual, wait_until="domcontentloaded", timeout=timeout_ms)
                        cargada = True
                        break
                    except Exception as e:
                        error_carga = f"{type(e).__name__}: {_primera_linea(e)}"
                        if intento == 1:
                            await page.wait_for_timeout(2000)
                if not cargada:
                    omitidas.append({"url": url_actual, "motivo": f"carga: {error_carga}"})
                    log.warning(f"  Omitida (no cargó): {url_actual} — {error_carga}")
                    if profundidad == 0:
                        error_raiz = error_carga
                    await page.close()
                    fallos_seguidos += 1
                    if max_fallos_seguidos and fallos_seguidos >= max_fallos_seguidos:
                        log.warning(f"  Rastreo cortado: {fallos_seguidos} páginas seguidas sin cargar "
                                    f"(el sitio no responde); se conservan las {len(resultados_paginas)} ya analizadas")
                        cortado = True
                        break
                    continue
                fallos_seguidos = 0

                try:
                    await page.wait_for_load_state("load", timeout=5000)
                except Exception:
                    pass
                await page.wait_for_timeout(espera_ms)

                if profundidad == 0:
                    url_dominio = page.url          # URL final tras redirecciones

                # ── Página final: código HTTP, dominio y repetidas ───────────
                url_final   = normalizar_url(page.url)
                codigo_http = respuesta.status if respuesta is not None else None
                motivo_descarte = None
                if profundidad > 0 and not mismo_dominio(url_dominio, url_final, prefijo_ruta):
                    motivo_descarte = f"redirige fuera del sitio: {url_final}"
                elif codigo_http is not None and codigo_http >= 400:
                    motivo_descarte = f"HTTP {codigo_http}"
                elif clave_url(url_final) in finales_analizadas:
                    motivo_descarte = f"repetida de {finales_analizadas[clave_url(url_final)]}"
                if motivo_descarte:
                    omitidas.append({"url": url_actual, "url_final": url_final,
                                     "codigo_http": codigo_http, "motivo": motivo_descarte})
                    log.info(f"  Descartada ({motivo_descarte}): {url_actual}")
                    if profundidad == 0:
                        error_raiz = motivo_descarte
                        # La portada es el único punto de partida: si se descarta por el código HTTP
                        # (p. ej. un servidor que entrega la portada con 404 al redirigir), el rastreo sigue:
                        #   - si redirigió a otra URL, se pide esa URL directamente como portada;
                        #   - si no, se leen sus enlaces del mismo sitio (la portada no se analiza).
                        if not rastrear_enlaces:
                            pass   # lista fija: no se reemplaza ni se rastrea la portada
                        elif motivo_descarte.startswith("HTTP") and clave_url(url_final) != clave and \
                                clave_url(url_final) not in visitadas:
                            cola.insert(0, (url_final, 0))
                            en_cola.add(clave_url(url_final))
                        elif motivo_descarte.startswith("HTTP") and max_profundidad > 0:
                            for enlace in await extraer_enlaces(page, url_dominio, prefijo_ruta):
                                k = clave_url(enlace)
                                if k not in visitadas and k not in en_cola:
                                    en_cola.add(k)
                                    cola.append((enlace, 1))
                    await page.close()
                    continue
                finales_analizadas[clave_url(url_final)] = url_actual

                if ua_efectivo is None:
                    try:
                        ua_efectivo = await page.evaluate("navigator.userAgent")
                    except Exception:
                        pass

                # ── Huella del contenido visible ─────────────────────────────
                huella = None
                try:
                    texto = await page.evaluate("() => document.body ? document.body.innerText : ''")
                    huella = {"sha256": hashlib.sha256((texto or "").encode("utf-8")).hexdigest()[:16],
                              "caracteres": len(texto or "")}
                except Exception:
                    pass

                # ── Enlaces ──────────────────────────────────────────────────
                if rastrear_enlaces and profundidad < max_profundidad:
                    for enlace in await extraer_enlaces(page, url_dominio, prefijo_ruta):
                        k = clave_url(enlace)
                        if k not in visitadas and k not in en_cola:
                            en_cola.add(k)
                            cola.append((enlace, profundidad + 1))

                # ── Perfiles (checks estáticos sobre la página ya cargada) ───
                perfiles_pagina = []
                for pid, mod in perfiles_mods.items():
                    try:
                        res  = await mod.check(page)
                        meta = res.get("perfil", {}) or {}
                        perfiles_meta.setdefault(pid, {
                            "id":          pid,
                            "nombre":      meta.get("nombre", pid),
                            "descripcion": meta.get("descripcion", ""),
                        })
                        perfiles_pagina.append({
                            "perfil_id": pid,
                            "findings": [
                                {k2: f.get(k2, "") for k2 in ("type", "code", "title", "desc", "wcag_link")}
                                for f in res.get("findings", [])
                            ],
                        })
                    except Exception as e:
                        log.warning(f"  Perfil '{pid}' falló en {url_actual}: {_primera_linea(e)}")

                # ── AAA del Decreto 406/022 (a demanda, --aaa; sin IA) ───────
                if aaa_mod is not None:
                    try:
                        res_aaa = await aaa_mod.check(page, usar_vision=False,
                                                      es_portada=(profundidad == 0))
                        perfiles_meta.setdefault(AAA_ID, {
                            "id":          AAA_ID,
                            "nombre":      AAA_NOMBRE,
                            "descripcion": AAA_DESCRIPCION,
                        })
                        perfiles_pagina.append({
                            "perfil_id": AAA_ID,
                            "findings": [
                                {k2: f.get(k2, "") for k2 in ("type", "code", "title", "desc", "wcag_link")}
                                for f in res_aaa
                            ],
                        })
                    except Exception as e:
                        log.warning(f"  Módulo AAA falló en {url_actual}: {_primera_linea(e)}")

                await page.close()

                # ── axe-core (1 reintento) ───────────────────────────────────
                axe_data, error_axe = _ejecutar_axe(url_final, level, user_agent, sin_html)
                if axe_data is None:
                    axe_data, error_axe = _ejecutar_axe(url_final, level, user_agent, sin_html)
                if axe_data is None:
                    del finales_analizadas[clave_url(url_final)]
                    omitidas.append({"url": url_actual, "url_final": url_final,
                                     "codigo_http": codigo_http, "motivo": f"axe-core: {error_axe}"})
                    log.warning(f"  Omitida (axe-core falló): {url_actual} — {error_axe}")
                    continue

                metricas = calcular_metricas_pagina(axe_data)
                findings = mapear_findings(axe_data["results"], max_superados_por_pagina) \
                    if axe_data.get("results") else []

                resultados_paginas.append({
                    "url":         url_actual,
                    "url_final":   url_final,
                    "codigo_http": codigo_http,
                    "profundidad": profundidad,
                    "huella":      huella,
                    "metricas":    metricas,
                    "findings":    findings,
                    "perfiles":    perfiles_pagina,
                })
                log.info(f"  [{len(resultados_paginas)}/{max_paginas}] prof {profundidad} · "
                         f"A={metricas['ocurrencias_a']} AA={metricas['ocurrencias_aa']} · {url_actual}")
        finally:
            await browser.close()

    total_paginas = len(resultados_paginas)

    if total_paginas == 0:
        return {
            "esquema":         ESQUEMA,
            "url_raiz":        url_raiz,
            "url_dominio":     url_dominio,
            "prefijo_ruta":    prefijo_ruta,
            "total_paginas":   0,
            "max_profundidad": max_profundidad,
            "error":           error_raiz or "No se pudo analizar ninguna página",
            "omitidas":        omitidas,
            "rastreo_cortado": cortado,
            "user_agent":      user_agent,
            "user_agent_efectivo": ua_efectivo,
            "pausa_s":         pausa_s,
            "validacion_html": not sin_html,   # False = corrida con --sin-html (el 0 de HTML significa "no se validó")
            "consolidado":     {"wcag_a": 0, "wcag_aa": 0, "ocurrencias_a": 0, "ocurrencias_aa": 0,
                                "html": 0, "errores": 0, "advertencias": 0, "superados": 0, "score": 0},
            "promedios":       {"wcag_a": 0, "wcag_aa": 0, "ocurrencias_a": 0, "ocurrencias_aa": 0,
                                "html": 0, "errores": 0},
            "perfiles_meta":   list(perfiles_meta.values()),
            "aaa_ejecutado":   aaa_mod is not None,
            "paginas":         [],
        }

    def suma(clave):
        return sum(pg["metricas"][clave] for pg in resultados_paginas)

    total_wcag_a       = suma("wcag_a")
    total_wcag_aa      = suma("wcag_aa")
    total_oc_a         = suma("ocurrencias_a")
    total_oc_aa        = suma("ocurrencias_aa")
    total_html         = suma("html")
    total_errores      = suma("errores")
    total_advertencias = suma("advertencias")
    total_superados    = suma("superados")
    total_checks       = total_errores + total_advertencias + total_superados
    score              = round((total_superados / total_checks * 100)) if total_checks > 0 else 0

    return {
        "esquema":         ESQUEMA,
        "url_raiz":        url_raiz,
        "url_dominio":     url_dominio,
        "prefijo_ruta":    prefijo_ruta,
        "total_paginas":   total_paginas,
        "max_profundidad": max_profundidad,
        "urls_fijas":      urls_fijas,
        "omitidas":        omitidas,
        "rastreo_cortado": cortado,
        "user_agent":      user_agent,
        "user_agent_efectivo": ua_efectivo,
        "pausa_s":         pausa_s,
        "validacion_html": not sin_html,   # False = corrida con --sin-html (el 0 de HTML significa "no se validó")
        "consolidado": {
            "wcag_a":         total_wcag_a,
            "wcag_aa":        total_wcag_aa,
            "ocurrencias_a":  total_oc_a,
            "ocurrencias_aa": total_oc_aa,
            "html":           total_html,
            "errores":        total_errores,
            "advertencias":   total_advertencias,
            "superados":      total_superados,
            "score":          score,
        },
        "promedios": {
            "wcag_a":         round(total_wcag_a  / total_paginas, 1),
            "wcag_aa":        round(total_wcag_aa / total_paginas, 1),
            "ocurrencias_a":  round(total_oc_a    / total_paginas, 1),
            "ocurrencias_aa": round(total_oc_aa   / total_paginas, 1),
            "html":           round(total_html    / total_paginas, 1),
            "errores":        round(total_errores / total_paginas, 1),
        },
        "perfiles_meta": list(perfiles_meta.values()),
        "aaa_ejecutado": aaa_mod is not None,
        "paginas":       resultados_paginas,
    }
