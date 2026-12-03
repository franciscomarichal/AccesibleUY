# AccesibleUY

Herramienta de verificación automática de accesibilidad web para los sitios de los entes autónomos y servicios descentralizados de Uruguay, en el marco del artículo 88 de la Ley N.º 19.924 y del Decreto N.º 406/022 (WCAG 2.1).

Fue desarrollada como parte de una tesis de maestría de la Facultad de Ciencias Económicas y de Administración (FCEA) de la Universidad de la República.

> La verificación automática detecta solo una parte de las barreras de accesibilidad. No reemplaza la revisión manual ni las pruebas con personas usuarias.

---

## Qué verifica

| Componente | Qué hace | Archivo |
|---|---|---|
| WCAG 2.1 nivel A y AA | Ejecuta axe-core sobre cada página y guarda cada error con todos los elementos afectados (selector y fragmento de HTML). | `axe_runner.js`, `crawler.py` |
| 7 criterios AAA del Decreto N.º 406/022 | 1.4.6 Contraste mejorado · 1.4.8 Presentación visual · 2.2.6 Tiempos de espera · 2.4.8 Ubicación · 2.4.10 Encabezados de sección · 2.5.5 Tamaño del objetivo · 3.2.5 Cambio a petición. Verificaciones estáticas y parciales, sin IA; no entran en el puntaje A/AA. | `checks/wcag_aaa_uruguay.py` |
| Perfiles de discapacidad | Lector de pantalla, baja visión, motriz, cognitiva y auditiva. Verificaciones estáticas sobre la página cargada; los criterios se asignan a cada perfil según la EN 301 549 (Tabla B.2) y la Section 508. | `checks/perfil_*.py` |
| Validación de HTML y CSS | HTML con vnu-jar (validador Nu del W3C) y CSS con stylelint (opcional, ver Instalación). La cantidad de errores de HTML se informa aparte y no entra en el puntaje ni en los criterios WCAG; los de CSS no se registran en los resultados. Se puede omitir con `--sin-html`. | `axe_runner.js` |
| Comparación con AGESIC | Asocia cada organismo con sus datos del Observatorio de Accesibilidad Digital. | `agesic_data.py` |

Criterios comunes a los perfiles:

- Los elementos ocultos (`display:none`, `visibility:hidden` o `aria-hidden="true"` en el elemento o en un ancestro) no se evalúan, siguiendo el criterio de las reglas ACT del W3C y de axe-core. Un elemento con `aria-hidden` que puede recibir el foco sí se evalúa.
- Se evalúa el estado de la página tras la carga; los menús y ventanas que se abren por interacción no se evalúan.
- La jerarquía de encabezados sigue los requisitos técnicos de AGESIC: la falta de un `h1` con texto y los saltos de nivel se registran como errores (WCAG 1.3.1 y 2.4.6).

---

## Requisitos

- **Python 3.10 o superior.** https://www.python.org/downloads/
- **Node.js**, versión LTS. https://nodejs.org/
- **Java**, solo para la validación de HTML con vnu-jar.

---

## Instalación

Desde la carpeta del proyecto:

```
pip install -r requirements.txt
python -m playwright install chromium
npm install
npx playwright install chromium
```

Se instala Chromium dos veces porque el rastreo (Python) y axe-core (Node.js) usan cada uno su propia copia de Playwright.

Opcional: la validación de CSS usa stylelint, que no está incluido en `package.json`. Si no está instalado, `axe_runner.js` informa 0 errores de CSS. Para usarla:

```
npm install stylelint
```

El archivo `ObservatorioAccesibilidad.csv` debe quedar en la carpeta del proyecto (ver [Datos del Observatorio de AGESIC](#datos-del-observatorio-de-agesic)).

---

## Uso

### Análisis masivo

Rastrea hasta 50 páginas por organismo (profundidad máxima 3, solo dentro del sitio del organismo) y genera los resultados de todos los organismos de la lista `ORGANISMOS` de `analisis_masivo.py`. No usa IA.

```
python analisis_masivo.py --aaa --forzar --agent "Mozilla/5.0 (compatible; AccesibleUY/1.0; +https://github.com/franciscomarichal/AccesibleUY)"
```

| Opción | Efecto |
|---|---|
| `--aaa` | Ejecuta además los 7 criterios AAA del Decreto. |
| `--organismos SIGLA [SIGLA ...]` | Analiza solo esos organismos (por ejemplo `--organismos BPS UTE`). |
| `--forzar` | Vuelve a analizar aunque ya exista el JSON del organismo. |
| `--agent TEXTO` | Agente de usuario del navegador. Se recomienda uno que identifique la herramienta y una vía de contacto. |
| `--espera SEGUNDOS` | Espera tras la carga de cada página (por defecto 3). |
| `--pausa SEGUNDOS` | Espera entre páginas. |
| `--sin-html` | Omite la validación de HTML y CSS. El JSON queda con `validacion_html: false`. |
| `--sin-perfiles` | No ejecuta las verificaciones de los perfiles de discapacidad. |
| `--nivel A` | Evalúa solo el nivel A (por defecto, A y AA). |
| `--max-paginas N` | Limita el rastreo a N páginas (pruebas). Los archivos llevan `_prueba` en el nombre. |
| `--piloto` | Analiza solo los organismos piloto. |
| `--url URL` | Prueba un solo sitio (sigla `TEST`). Con `--prefijo-ruta RUTA` se limita a una sección. |
| `--revision` | Analiza solo las URL fijas de la revisión manual (`urls_revision`), sin rastrear enlaces. Genera `{SIGLA}_aaa_revision.json`, que no entra en los consolidados. |

Salidas (con `--aaa` los nombres llevan `_aaa`):

```
resultados/{SIGLA}.json               resultados por organismo y por página
reportes/{SIGLA}_reporte.pdf          informe por organismo
consolidado/matriz.xlsx               matriz con todos los organismos
consolidado/reporte_consolidado.pdf   informe consolidado
analisis_masivo.log                   registro de la ejecución
```

Cada página del JSON guarda, entre otros datos, la URL final, el código HTTP, una huella del texto visible (hash SHA-256 y cantidad de caracteres) y, para cada error de axe-core, la lista de elementos afectados. Las páginas descartadas (error HTTP, redirección fuera del sitio o repetidas) quedan en `omitidas`.

### Interfaz web

```
python app.py
```

Abre en http://localhost:8080. Algunos módulos de la interfaz (`navigation_agent.py`, `synthetic_person.py` y `tramite_agent.py`) usan la API de Anthropic y requieren un archivo `.env` en la carpeta del proyecto con la línea:

```
ANTHROPIC_API_KEY=su_clave
```

El archivo `.env` no se publica en el repositorio.

### Herramientas auxiliares

| Comando | Para qué sirve |
|---|---|
| `python -u diagnostico_sitio.py URL [URL ...]` | Diagnostica por qué un sitio se analiza con 0 o pocas páginas. Escribe en consola y en `diagnostico_sitio.txt`. |
| `python verificar_redirecciones.py CARPETA [--espera 3] [--pausa 0.5]` | Vuelve a abrir las páginas de los JSON `*_aaa.json` y registra URL final, código HTTP y salida del sitio. Genera `verificacion_redirecciones.csv` y `verificacion_redirecciones_resumen.txt`. No modifica los JSON. |

---

## Estructura

```
analisis_masivo.py         análisis desatendido de todos los organismos
crawler.py                 rastreo, perfiles, AAA y axe-core por página
axe_runner.js              axe-core, vnu-jar y stylelint (opcional) sobre una URL (Node.js)
agesic_data.py             datos del Observatorio de AGESIC
report_generator.py        informes HTML y PDF
app.py, analyzer.py,
index.html                 interfaz web
navigation_agent.py,
synthetic_person.py,
tramite_agent.py           módulos con IA de la interfaz web
diagnostico_sitio.py,
verificar_redirecciones.py herramientas auxiliares
checks/
  perfil_lector_pantalla.py
  perfil_baja_vision.py
  perfil_motriz.py
  perfil_cognitiva.py
  perfil_auditiva.py
  wcag_aaa_uruguay.py      7 criterios AAA del Decreto
  html_syntax.py
ObservatorioAccesibilidad.csv
requirements.txt, package.json
```

---

## Datos del Observatorio de AGESIC

`ObservatorioAccesibilidad.csv` contiene datos del Observatorio de Accesibilidad Digital de la Agencia de Gobierno Electrónico y Sociedad de la Información y del Conocimiento (AGESIC), período de análisis octubre de 2025, obtenidos de:

https://visualizador-accesibilidad.agesic.gub.uy/web/soluciones-organismo.php

Los datos pertenecen a AGESIC. La licencia MIT de este repositorio cubre el código, no esos datos.

Los resultados de las corridas de la tesis no se publican en este repositorio.

---

## Licencia

El código se distribuye bajo la licencia MIT. Ver [LICENSE](LICENSE).
