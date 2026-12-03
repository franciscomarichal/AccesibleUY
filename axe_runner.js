/**
 * axe_runner.js — Motor nativo axe-core + vnu-jar (HTML) + stylelint (CSS)
 * Recibe URL y level por argumentos.
 *
 * Uso: node axe_runner.js <url> <level>
 *
 * Cambios del 02/12/2026 (la ejecución de axe-core no cambia):
 *   - ACCESIBLEUY_USER_AGENT: si crawler.py la define (opción --agent), el navegador de este script usa
 *     ese agente de usuario. Sin la variable, se comporta como antes (agente predeterminado de Chromium).
 *   - ACCESIBLEUY_SIN_HTML=1: si crawler.py la define (opción --sin-html), se omiten las validaciones de
 *     HTML (vnu-jar) y de CSS (stylelint). Sin la variable, se validan como antes.
 */

const { chromium }  = require('playwright');
const { source }    = require('axe-core');
const vnu           = require('vnu-jar');
const { execFile }  = require('child_process');
const { promisify } = require('util');
const path          = require('path');
const execFileAsync = promisify(execFile);

const url   = process.argv[2];
const level = process.argv[3] || 'AA';
const userAgent = (process.env.ACCESIBLEUY_USER_AGENT || '').trim() || null;
const sinHtml   = process.env.ACCESIBLEUY_SIN_HTML === '1';

if (!url) {
  console.error(JSON.stringify({ error: 'Se requiere una URL como argumento' }));
  process.exit(1);
}

const tags = ['wcag2a', 'wcag21a'];
if (level === 'AA' || level === 'AAA') {
  tags.push('wcag2aa', 'wcag21aa');
}

/**
 * Valida HTML crudo con vnu-jar.
 */
async function validarHTML(htmlContent) {
  try {
    const result = await execFileAsync(
      'java',
      ['-jar', vnu.toString(), '--format', 'json', '--stdout', '-'],
      { input: htmlContent, maxBuffer: 20 * 1024 * 1024, timeout: 30000, encoding: 'utf8' }
    ).catch(err => ({ stdout: err.stdout || '', stderr: err.stderr || '' }));

    const output = result.stdout || result.stderr || '';
    if (!output.trim()) return { errors: 0, warnings: 0 };

    const data     = JSON.parse(output);
    const messages = data.messages || [];
    return {
      errors:   messages.filter(m => m.type === 'error').length,
      warnings: messages.filter(m => m.type === 'info' || m.subType === 'warning').length,
    };
  } catch {
    return null;
  }
}

/**
 * Valida CSS con stylelint localmente.
 * Extrae CSS de <style> tags y atributos style de la página.
 */
async function validarCSS(page) {
  try {
    // Extraer todo el CSS inline de la página
    const cssContent = await page.evaluate(() => {
      const estilos = [];

      // CSS de etiquetas <style>
      document.querySelectorAll('style').forEach(el => {
        if (el.textContent.trim()) {
          estilos.push(el.textContent);
        }
      });

      // CSS de atributos style (convertidos a bloque)
      const inlineStyles = [];
      document.querySelectorAll('[style]').forEach(el => {
        const style = el.getAttribute('style');
        if (style && style.trim()) {
          inlineStyles.push(`* { ${style} }`);
        }
      });

      if (inlineStyles.length > 0) {
        estilos.push(inlineStyles.join('\n'));
      }

      return estilos.join('\n\n');
    });

    if (!cssContent.trim()) return { errors: 0, warnings: 0 };

    // Configuración mínima de stylelint
    const stylelintConfig = JSON.stringify({
      rules: {
        'color-no-invalid-hex':            true,
        'font-family-no-duplicate-names':  true,
        'function-calc-no-unspaced-operator': true,
        'unit-no-unknown':                 true,
        'property-no-unknown':             true,
        'declaration-block-no-duplicate-properties': true,
        'selector-pseudo-class-no-unknown': true,
        'selector-pseudo-element-no-unknown': true,
        'no-invalid-double-slash-comments': true,
      }
    });

    // Escribir config temporal y correr stylelint
    const tmpCss    = path.join(__dirname, '_tmp_stylelint.css');
    const tmpConfig = path.join(__dirname, '_tmp_stylelint_config.json');

    const fs = require('fs');
    fs.writeFileSync(tmpCss,    cssContent, 'utf8');
    fs.writeFileSync(tmpConfig, stylelintConfig, 'utf8');

    const result = await execFileAsync(
      'node',
      [
        path.join(__dirname, 'node_modules', '.bin', 'stylelint'),
        tmpCss,
        '--config', tmpConfig,
        '--formatter', 'json',
      ],
      { maxBuffer: 5 * 1024 * 1024, timeout: 15000, encoding: 'utf8' }
    ).catch(err => ({ stdout: err.stdout || '', stderr: '' }));

    // Limpiar archivos temporales
    try { fs.unlinkSync(tmpCss); fs.unlinkSync(tmpConfig); } catch {}

    const output = result.stdout || '';
    if (!output.trim()) return { errors: 0, warnings: 0 };

    const data     = JSON.parse(output);
    let errors     = 0;
    let warnings   = 0;

    if (Array.isArray(data)) {
      data.forEach(file => {
        (file.warnings || []).forEach(w => {
          if (w.severity === 'error')   errors++;
          if (w.severity === 'warning') warnings++;
        });
      });
    }

    return { errors, warnings };

  } catch {
    return null;
  }
}

(async () => {
  let browser;
  try {
    browser = await chromium.launch({ headless: true });
    const context = await browser.newContext(userAgent ? { userAgent } : {});
    const page    = await context.newPage();

    // Interceptar HTML crudo del servidor
    let htmlCrudo = null;
    page.on('response', async (response) => {
      if (response.url() === url || response.url() === url + '/') {
        try {
          const contentType = response.headers()['content-type'] || '';
          if (contentType.includes('text/html')) {
            htmlCrudo = await response.text();
          }
        } catch {}
      }
    });

    try {
      await page.goto(url, { waitUntil: 'networkidle', timeout: 30000 });
    } catch {
      await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 20000 });
      await page.waitForTimeout(2000);
    }

    // Inyectar y ejecutar axe-core
    await page.evaluate(source);

    const results = await page.evaluate(async (tags) => {
      const res = await axe.run(document, {
        runOnly: { type: 'tag', values: tags }
      });
      return {
        violations: res.violations,
        incomplete:  res.incomplete,
        passes:      res.passes,
        url:         res.url,
        timestamp:   res.timestamp,
      };
    }, tags);

    // Validar HTML crudo con vnu-jar
    let htmlValidation = null;
    if (htmlCrudo && !sinHtml) {
      htmlValidation = await validarHTML(htmlCrudo);
    }

    // Validar CSS con stylelint
    const cssValidation = sinHtml ? null : await validarCSS(page);

    console.log(JSON.stringify({
      ok: true,
      results,
      html_validation: htmlValidation,
      css_validation:  cssValidation,
    }));

  } catch (err) {
    console.log(JSON.stringify({ ok: false, error: err.message }));
  } finally {
    if (browser) await browser.close();
  }
})();
