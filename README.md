# AccesibleUY — Verificador de Accesibilidad Digital

Herramienta para verificar accesibilidad digital en organismos estatales uruguayos,
bajo el marco de la Ley N° 19.924 y el Decreto N° 406/022 (WCAG 2.1).

---

## 🚀 Cómo instalar y ejecutar

### Paso 1 — Tener Python instalado

Verificá que tenés Python 3.9 o superior:

```bash
python --version
```

Si no lo tenés, descargalo de: https://www.python.org/downloads/

---

### Paso 2 — Abrir una terminal en la carpeta del proyecto

En Windows: clic derecho en la carpeta → "Abrir en Terminal"
En Mac/Linux: `cd ruta/a/accesibilidad_uy`

---

### Paso 3 — Instalar las dependencias

```bash
pip install -r requirements.txt
```

Luego instalar el navegador que usa Playwright (Chromium):

```bash
playwright install chromium
```

---

### Paso 4 — Ejecutar el servidor

```bash
python app.py
```

Vas a ver:
```
==================================================
  AccesibleUY — Backend iniciado
  Abrí: http://localhost:5000
==================================================
```

---

### Paso 5 — Usar la herramienta

Abrí tu navegador en: **http://localhost:5000**

Ingresá una URL (por ejemplo: https://www.gub.uy) y hacé clic en
"Iniciar análisis de accesibilidad".

---

## 📁 Estructura del proyecto

```
accesibilidad_uy/
├── app.py                    ← Servidor Flask (backend)
├── analyzer.py               ← Motor principal de análisis
├── index.html                ← Interfaz web (frontend)
├── requirements.txt          ← Dependencias Python
├── README.md                 ← Este archivo
└── checks/
    ├── __init__.py
    ├── wcag_aaa_uruguay.py   ← 7 criterios AAA del Decreto 406/022
    └── html_syntax.py        ← Validación W3C de sintaxis HTML
```

## 📋 ¿Qué verifica?

- **WCAG 2.1 Nivel A y AA** — mediante axe-core (motor estándar de la industria)
- **7 criterios AAA de Uruguay** (Decreto 406/022):
  - 1.4.6 Contraste Aumentado (7:1)
  - 1.4.8 Presentación Visual
  - 2.2.6 Límites de Tiempo
  - 2.4.8 Ubicación (breadcrumbs)
  - 2.4.10 Encabezados de Sección
  - 2.5.5 Tamaño del Área de Interacción (44×44px)
  - 3.2.5 Cambio a Petición
- **Sintaxis HTML** — mediante el validador oficial del W3C

## Marco Legal

- Ley N° 19.924 — Accesibilidad para personas con discapacidad
- Decreto N° 406/022 — Pautas de accesibilidad para sitios web del Estado
- WCAG 2.1 — Web Content Accessibility Guidelines (W3C)
