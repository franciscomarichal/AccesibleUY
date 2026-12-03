"""
diagnostico_sitio.py — AccesibleUY
Diagnostica por qué un sitio se analiza con 0 o pocas páginas.

Uso:
    python -u diagnostico_sitio.py https://www.asse.gub.uy https://www.fiscalia.gub.uy

Para cada URL prueba la carga de la raíz de dos maneras:
  A) igual que el crawler (domcontentloaded, 10 s, User-Agent por defecto de Playwright)
  B) User-Agent de Chrome normal y 30 s
y cuenta los enlaces que el crawler consideraría "del mismo dominio" con la regla actual
(host idéntico) y con una regla alternativa (ignorando "www."). Además mide la carga de
hasta 3 enlaces internos con el mismo timeout de 10 s del crawler.
Escribe el resultado en consola y en diagnostico_sitio.txt.
"""

import asyncio
import sys
import time
from pathlib import Path
from urllib.parse import urlparse, urljoin

from playwright.async_api import async_playwright

UA_CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
SALIDA = Path(__file__).parent / "diagnostico_sitio.txt"


def host(u: str) -> str:
    return urlparse(u).netloc.lower()


def sin_www(h: str) -> str:
    return h[4:] if h.startswith("www.") else h


def out(linea: str = ""):
    print(linea, flush=True)
    with open(SALIDA, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


async def cargar(browser, url: str, timeout_ms: int, ua: str | None):
    """Devuelve (ok, segundos, estado/error, url_final, hrefs, page, ctx)."""
    kwargs = {"viewport": {"width": 1280, "height": 720}}
    if ua:
        kwargs["user_agent"] = ua
    ctx = await browser.new_context(**kwargs)
    page = await ctx.new_page()
    t0 = time.time()
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        await page.wait_for_timeout(500)
        estado = resp.status if resp else "sin respuesta"
        hrefs = await page.evaluate(
            "() => Array.from(document.querySelectorAll('a[href]')).map(a => a.href)"
        )
        return True, time.time() - t0, estado, page.url, hrefs, page, ctx
    except Exception as e:
        msg = str(e).strip().splitlines()[0][:160] if str(e).strip() else type(e).__name__
        return False, time.time() - t0, f"{type(e).__name__}: {msg}", "", [], page, ctx


async def diagnosticar(browser, url: str):
    out("=" * 70)
    out(f"URL: {url}")

    resultados = {}
    for etiqueta, timeout_ms, ua in (("A (como el crawler: 10 s, UA por defecto)", 10000, None),
                                     ("B (UA Chrome normal, 30 s)", 30000, UA_CHROME)):
        ok, seg, estado, final, hrefs, page, ctx = await cargar(browser, url, timeout_ms, ua)
        if ok:
            out(f"  {etiqueta}: OK en {seg:.1f}s · HTTP {estado} · URL final: {final}")
            h_orig = host(url)
            h_final = host(final)
            absolutos = [urljoin(final, h) for h in hrefs if h and not h.startswith(("mailto:", "tel:", "javascript:"))]
            estricto = {h for h in absolutos if host(h) == h_orig}
            sinw_orig = {h for h in absolutos if sin_www(host(h)) == sin_www(h_orig)}
            sinw_final = {h for h in absolutos if sin_www(host(h)) == sin_www(h_final)}
            out(f"     enlaces totales: {len(absolutos)} · mismo host (regla actual): {len(estricto)} · "
                f"sin 'www.' vs host pedido: {len(sinw_orig)} · sin 'www.' vs host final: {len(sinw_final)}")
            if h_final != h_orig:
                out(f"     OJO: el host cambió de {h_orig} a {h_final} (redirección)")
            resultados[etiqueta] = (ok, sinw_final or sinw_orig)
        else:
            out(f"  {etiqueta}: FALLÓ a los {seg:.1f}s · {estado}")
            resultados[etiqueta] = (ok, set())
        await page.close()
        await ctx.close()

    # Probar hasta 3 enlaces internos con el timeout del crawler
    candidatos = []
    for (ok, enlaces) in resultados.values():
        if ok and enlaces:
            candidatos = sorted(enlaces)
            break
    candidatos = [c for c in candidatos if c.rstrip("/") != url.rstrip("/")][:3]
    for c in candidatos:
        ok, seg, estado, final, _, page, ctx = await cargar(browser, c, 10000, None)
        out(f"  enlace interno {c[:90]}: {'OK' if ok else 'FALLÓ'} en {seg:.1f}s · {estado}")
        await page.close()
        await ctx.close()


async def main(urls):
    SALIDA.write_text("", encoding="utf-8")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        for u in urls:
            if not u.startswith("http"):
                u = "https://" + u
            try:
                await diagnosticar(browser, u)
            except Exception as e:
                out(f"  Error inesperado diagnosticando {u}: {e}")
        await browser.close()
    out("=" * 70)
    out(f"Resultado guardado en {SALIDA}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    asyncio.run(main(sys.argv[1:]))
