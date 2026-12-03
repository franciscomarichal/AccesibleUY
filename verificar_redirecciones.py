"""
verificar_redirecciones.py — Verificación de las páginas analizadas en la corrida masiva.

Para cada página registrada en los JSON de resultados (*_aaa.json), vuelve a abrir la URL
con Playwright y registra:
  - la URL final después de redirecciones HTTP y de JavaScript,
  - el código HTTP de la respuesta principal,
  - si la URL final queda fuera del sitio del organismo (mismo criterio que crawler.py:
    host sin "www." igual al de la URL final de la raíz y, si corresponde, dentro de prefijo_ruta),
  - el título de la página.

No modifica los JSON. Genera:
  - verificacion_redirecciones.csv  (una fila por página)
  - verificacion_redirecciones_resumen.txt  (totales por organismo)

Uso (desde la carpeta del proyecto):
    python verificar_redirecciones.py <carpeta_con_los_json> [--espera 3] [--pausa 0.5]

Toma los archivos *_aaa.json de la carpeta (ignora los que contienen "prueba"). Si hay más de
un archivo por organismo, usa el de fecha_analisis más reciente e informa cuál usó.

Limitación: la verificación se hace hoy, no el 30/10/2026; un sitio puede haber cambiado sus
redirecciones desde entonces.
"""

import asyncio
import csv
import glob
import json
import os
import sys
from urllib.parse import urlparse

from playwright.async_api import async_playwright


def host_normalizado(url: str) -> str:
    try:
        h = (urlparse(url).hostname or "").lower()
    except Exception:
        return ""
    return h[4:] if h.startswith("www.") else h


def dentro_del_sitio(url_dominio: str, url: str, prefijo_ruta: str | None) -> bool:
    hb, hc = host_normalizado(url_dominio), host_normalizado(url)
    if not hb or hb != hc:
        return False
    if prefijo_ruta:
        pref = "/" + prefijo_ruta.strip("/").lower()
        ruta = urlparse(url).path.lower().rstrip("/")
        return ruta == pref or ruta.startswith(pref + "/")
    return True


def leer_argumentos():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    carpeta = sys.argv[1]
    espera, pausa = 3.0, 0.5
    args = sys.argv[2:]
    for i, a in enumerate(args):
        if a == "--espera":
            espera = float(args[i + 1])
        if a == "--pausa":
            pausa = float(args[i + 1])
    return carpeta, espera, pausa


def elegir_archivos(carpeta: str) -> dict:
    elegidos = {}
    for ruta in glob.glob(os.path.join(carpeta, "*_aaa.json")):
        if "prueba" in os.path.basename(ruta).lower():
            continue
        try:
            with open(ruta, encoding="utf-8") as f:
                d = json.load(f)
            sigla = d["organismo"]["sigla"]
            fecha = d.get("fecha_analisis") or ""
        except Exception as e:
            print(f"  [omitido] {ruta}: {e}")
            continue
        if sigla not in elegidos or fecha > elegidos[sigla][1]:
            elegidos[sigla] = (ruta, fecha, d)
    return elegidos


async def verificar_pagina(context, url: str, espera: float):
    page = await context.new_page()
    estado, url_final, titulo, cadena, error = "", "", "", "", ""
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        try:
            await page.wait_for_load_state("load", timeout=5000)
        except Exception:
            pass
        await page.wait_for_timeout(int(espera * 1000))
        url_final = page.url
        if resp is not None:
            estado = resp.status
            saltos, req = [], resp.request.redirected_from
            while req is not None:
                saltos.append(req.url)
                req = req.redirected_from
            cadena = " <- ".join(saltos)
        try:
            titulo = (await page.title()).strip()[:150]
        except Exception:
            pass
    except Exception as e:
        txt = str(e).strip()
        error = txt.splitlines()[0][:160] if txt else type(e).__name__
    finally:
        await page.close()
    return estado, url_final, titulo, cadena, error


async def main():
    carpeta, espera, pausa = leer_argumentos()
    archivos = elegir_archivos(carpeta)
    if not archivos:
        print("No se encontraron archivos *_aaa.json en", carpeta)
        return
    print(f"Organismos: {len(archivos)}")
    for s, (ruta, fecha, _) in sorted(archivos.items()):
        print(f"  {s:8} {fecha[:19]}  {os.path.basename(ruta)}")

    filas, resumen = [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        for sigla, (ruta, fecha, d) in sorted(archivos.items()):
            url_dominio = d.get("url_dominio") or d.get("url_raiz")
            prefijo = d.get("prefijo_ruta")
            ua = d.get("user_agent")  # mismo user agent que la corrida, si se definió uno
            context = await browser.new_context(**({"user_agent": ua} if ua else {}))
            fuera = errores_http = sin_carga = 0
            paginas = d.get("paginas", [])
            print(f"\n{sigla}: {len(paginas)} páginas")
            for n, pag in enumerate(paginas, 1):
                url = pag["url"]
                estado, url_final, titulo, cadena, error = await verificar_pagina(context, url, espera)
                es_fuera = bool(url_final) and not dentro_del_sitio(url_dominio, url_final, prefijo)
                es_error_http = isinstance(estado, int) and estado >= 400
                fuera += es_fuera
                errores_http += es_error_http
                sin_carga += bool(error)
                marca = "FUERA" if es_fuera else ("HTTP " + str(estado) if es_error_http else ("NO CARGA" if error else "ok"))
                print(f"  {n:2}/{len(paginas)} {marca:9} {url[:90]}")
                filas.append({
                    "organismo": sigla, "n_pagina": n, "profundidad": pag.get("profundidad"),
                    "url_analizada": url, "url_final": url_final, "codigo_http": estado,
                    "fuera_del_sitio": "SI" if es_fuera else "NO",
                    "error_http": "SI" if es_error_http else "NO",
                    "titulo": titulo, "redirecciones_http": cadena, "error_carga": error,
                    "errores_A_pagina": pag.get("metricas", {}).get("wcag_a"),
                    "errores_AA_pagina": pag.get("metricas", {}).get("wcag_aa"),
                })
                if pausa:
                    await asyncio.sleep(pausa)
            await context.close()
            resumen.append((sigla, len(paginas), fuera, errores_http, sin_carga))
        await browser.close()

    with open("verificacion_redirecciones.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(filas)

    lineas = ["Organismo;Paginas;Fuera del sitio;Error HTTP (>=400);No cargan hoy"]
    lineas += [f"{s};{n};{a};{b};{c}" for s, n, a, b, c in resumen]
    tot = [sum(r[i] for r in resumen) for i in range(1, 5)]
    lineas.append(f"TOTAL;{tot[0]};{tot[1]};{tot[2]};{tot[3]}")
    with open("verificacion_redirecciones_resumen.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    print("\n" + "\n".join(lineas))
    print("\nGenerados: verificacion_redirecciones.csv y verificacion_redirecciones_resumen.txt")


if __name__ == "__main__":
    asyncio.run(main())
