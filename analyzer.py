"""
analyzer.py — Motor de análisis de accesibilidad
Orquesta todos los módulos de validación WCAG 2.1 + criterios AAA Uruguay.

Métricas comparables con AGESIC:
  - wcag_a:  errores de nivel A detectados por axe-core (local)
  - wcag_aa: errores de nivel AA detectados por axe-core (local)
  - html:    N/D — limitación metodológica documentada
  - css:     N/D — limitación metodológica documentada
"""

from playwright.async_api import async_playwright
from checks import wcag_aaa_uruguay, html_syntax
from checks import perfil_lector_pantalla, perfil_baja_vision, perfil_motriz, perfil_cognitiva, perfil_auditiva
import json
import subprocess
import os

PERFIL_CHECKS = {
    "lector_pantalla": perfil_lector_pantalla,
    "baja_vision":     perfil_baja_vision,
    "motriz":          perfil_motriz,
    "cognitiva":       perfil_cognitiva,
    "auditiva":        perfil_auditiva,
}


async def run_analysis(
    url: str,
    level: str,
    modules: list,
    selected_profiles: list = None,
    usar_screenshots: bool = False
) -> dict:
    findings        = []
    perfiles        = []
    raw_axe_results = None

    axe_findings, raw_axe_results = run_axe_native(url, level)
    findings.extend(axe_findings)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page    = await browser.new_page()

        try:
            try:
                await page.goto(url, wait_until="networkidle", timeout=45000)
            except Exception:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(3000)
            await simular_interacciones(page)

        except Exception as e:
            await browser.close()
            raise Exception(f"No se pudo cargar la URL: {e}")

        aaa_activo = level == "AAA" and ("Criterios AAA Uruguay" in modules or not modules)
        if aaa_activo:
            aaa_findings = await wcag_aaa_uruguay.check(page, usar_vision=usar_screenshots)
            findings.extend(aaa_findings)

        if "Sintaxis HTML/CSS" in modules or not modules:
            html_content    = await page.content()
            syntax_findings = html_syntax.check(html_content, url)
            findings.extend(syntax_findings)

        if selected_profiles:
            for perfil_id in selected_profiles:
                if perfil_id in PERFIL_CHECKS:
                    resultado = await PERFIL_CHECKS[perfil_id].check(page)
                    perfiles.append(resultado)

        await browser.close()

    # Clasificar findings por nivel
    def es_nivel(f, nivel):
        tags = f.get("tags", [])
        code = f.get("code", "")
        mod  = f.get("module", "")
        is_aa  = any(t in tags for t in ["wcag2aa", "wcag21aa", "wcag22aa"])
        is_aaa = mod in ("aaa-uruguay", "aaa-uruguay-vision") or "AAA-UY" in code
        is_a   = any(t in tags for t in ["wcag2a", "wcag21a"])
        if nivel == "A":
            return not is_aa and not is_aaa
        if nivel == "AA":
            return is_aa
        if nivel == "AAA":
            return is_aaa
        return False

    def stats_nivel(nivel):
        return {
            "superados":    len([f for f in findings if f["type"] == "passed"  and es_nivel(f, nivel)]),
            "errores":      len([f for f in findings if f["type"] == "error"   and es_nivel(f, nivel)]),
            "advertencias": len([f for f in findings if f["type"] == "warning" and es_nivel(f, nivel)]),
        }

    nivel_stats = {
        "wcag_a":  stats_nivel("A"),
        "wcag_aa": stats_nivel("AA"),
        "aaa_uy":  stats_nivel("AAA") if aaa_activo else None,
    }

    errors   = [f for f in findings if f["type"] == "error"]
    warnings = [f for f in findings if f["type"] == "warning"]
    passed   = [f for f in findings if f["type"] == "passed"]

    total_checks = len(errors) + len(warnings) + len(passed)
    passed_count = len(passed)
    score = round((passed_count / total_checks * 100)) if total_checks > 0 else 0

    metricas_agesic = calcular_metricas_agesic(raw_axe_results)

    return {
        "url":             url,
        "score":           score,
        "stats": {
            "errors":   len(errors),
            "warnings": len(warnings),
            "passed":   passed_count,
            "total":    total_checks,
        },
        "nivel_stats":     nivel_stats,
        "findings":        findings,
        "perfiles":        perfiles,
        "metricas_agesic": metricas_agesic,
    }


def calcular_metricas_agesic(raw_axe: dict | None) -> dict:
    wcag_a      = 0
    wcag_aa     = 0
    html_errors = None

    if raw_axe and raw_axe.get("ok") and raw_axe.get("results"):
        violations = raw_axe["results"].get("violations", [])
        for v in violations:
            tags  = v.get("tags", [])
            is_aa = any(t in tags for t in ["wcag2aa", "wcag21aa", "wcag22aa"])
            is_a  = any(t in tags for t in ["wcag2a",  "wcag21a"])
            if is_aa:   wcag_aa += 1
            elif is_a:  wcag_a  += 1

        html_val = raw_axe.get("html_validation")
        if html_val is not None:
            html_errors = html_val.get("errors", 0)

    return {
        "wcag_a":  wcag_a,
        "wcag_aa": wcag_aa,
        "html":    html_errors,
        "css":     None,
    }


def run_axe_native(url: str, level: str) -> tuple[list, dict | None]:
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "axe_runner.js")

    try:
        proc = subprocess.run(
            ["node", script_path, url, level],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=90
        )

        if proc.returncode != 0 or not proc.stdout.strip():
            return ([{
                "type": "warning", "icon": "⚠", "code": "axe-core",
                "title": "Motor axe-core no disponible — análisis parcial",
                "desc": f"No se pudo ejecutar axe_runner.js. Error: {proc.stderr[:200]}",
                "impact": "", "wcag_link": "https://www.deque.com/axe/", "module": "axe-core",
            }], None)

        data = json.loads(proc.stdout.strip())

        if not data.get("ok"):
            return ([{
                "type": "warning", "icon": "⚠", "code": "axe-core",
                "title": "Error en motor axe-core",
                "desc": data.get("error", "Error desconocido en axe_runner.js"),
                "impact": "", "wcag_link": "https://www.deque.com/axe/", "module": "axe-core",
            }], None)

        return (_map_axe_results(data["results"]), data)

    except subprocess.TimeoutExpired:
        return ([{
            "type": "warning", "icon": "⚠", "code": "axe-core",
            "title": "Timeout en motor axe-core",
            "desc": "El análisis con axe-core superó el tiempo límite.",
            "impact": "", "wcag_link": "https://www.deque.com/axe/", "module": "axe-core",
        }], None)
    except FileNotFoundError:
        return ([{
            "type": "warning", "icon": "⚠", "code": "axe-core",
            "title": "Node.js no encontrado",
            "desc": "Node.js no está instalado o no está en el PATH.",
            "impact": "", "wcag_link": "https://nodejs.org", "module": "axe-core",
        }], None)
    except Exception as e:
        return ([{
            "type": "warning", "icon": "⚠", "code": "axe-core",
            "title": "Error inesperado en axe-core",
            "desc": str(e),
            "impact": "", "wcag_link": "https://www.deque.com/axe/", "module": "axe-core",
        }], None)


def _map_axe_results(results: dict) -> list:
    findings = []

    for v in results.get("violations", []):
        wcag_code = _extract_wcag_code(v.get("tags", []))
        findings.append({
            "type": "error", "icon": "✕",
            "code": wcag_code or v["id"].upper(),
            "title": v["description"],
            "desc": _format_nodes(v.get("nodes", [])),
            "impact": v.get("impact", ""),
            "wcag_link": v.get("helpUrl", ""),
            "module": "axe-core",
            "tags": v.get("tags", []),
        })

    for i in results.get("incomplete", []):
        wcag_code = _extract_wcag_code(i.get("tags", []))
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": wcag_code or i["id"].upper(),
            "title": i["description"] + " — Revisión experta requerida",
            "desc": "Esta verificación no puede determinarse automáticamente. Requiere revisión humana.",
            "impact": i.get("impact", ""),
            "wcag_link": i.get("helpUrl", ""),
            "module": "axe-core",
            "tags": i.get("tags", []),
        })

    for p in results.get("passes", [])[:15]:
        wcag_code = _extract_wcag_code(p.get("tags", []))
        findings.append({
            "type": "passed", "icon": "✓",
            "code": wcag_code or p["id"].upper(),
            "title": p["description"],
            "desc": f"Verificado correctamente en {len(p.get('nodes', []))} elemento(s).",
            "impact": "",
            "wcag_link": p.get("helpUrl", ""),
            "module": "axe-core",
            "tags": p.get("tags", []),
        })

    return findings


async def simular_interacciones(page) -> None:
    try:
        await page.evaluate("""
            async () => {
                await new Promise(resolve => {
                    let total = 0;
                    const dist = 300;
                    const timer = setInterval(() => {
                        window.scrollBy(0, dist);
                        total += dist;
                        if (total >= document.body.scrollHeight) {
                            clearInterval(timer);
                            window.scrollTo(0, 0);
                            resolve();
                        }
                    }, 100);
                });
            }
        """)
        await page.wait_for_timeout(800)

        nav_items = await page.query_selector_all("nav a, nav button, header a, header button")
        for item in nav_items[:5]:
            try:
                await item.hover(timeout=1000)
                await page.wait_for_timeout(300)
            except Exception:
                pass

        expandibles = await page.query_selector_all(
            '[aria-expanded="false"], details summary, .accordion-header, .tab, [role="tab"]'
        )
        for el in expandibles[:3]:
            try:
                await el.click(timeout=1000)
                await page.wait_for_timeout(400)
            except Exception:
                pass

        await page.wait_for_timeout(1000)
    except Exception:
        pass


def _extract_wcag_code(tags: list) -> str:
    for tag in tags:
        if tag.startswith("wcag") and len(tag) > 6:
            nums = tag.replace("wcag", "").replace("a", "").replace("aa", "")
            if nums.isdigit() and len(nums) >= 3:
                return f"WCAG {'.'.join(list(nums[:3]))}"
    return ""


def _format_nodes(nodes: list) -> str:
    if not nodes:
        return "No se encontraron elementos afectados."
    count   = len(nodes)
    first   = nodes[0]
    snippet = first.get("html", "")[:120] if first.get("html") else ""
    msg = f"Se encontraron {count} elemento(s) con este problema."
    if snippet:
        msg += f" Ejemplo: {snippet}"
    return msg
