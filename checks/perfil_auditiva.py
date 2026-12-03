"""
checks/perfil_auditiva.py
Simula la experiencia de una persona con discapacidad auditiva (sordera o hipoacusia).
Verifica subtítulos, transcripciones, alternativas visuales a alertas sonoras
y accesibilidad de contenido multimedia.
"""

PERFIL = {
    "id": "auditiva",
    "nombre": "👂 Discapacidad auditiva",
    "descripcion": "Simula navegación sin audio: verifica subtítulos, transcripciones y alternativas visuales.",
}


async def check(page) -> dict:
    findings = []

    findings += await check_videos_subtitulos(page)
    findings += await check_audio_transcripcion(page)
    findings += await check_alertas_visuales(page)
    findings += await check_autoplay_audio(page)

    return {"perfil": PERFIL, "findings": findings}


async def check_videos_subtitulos(page) -> list:
    """Verifica que los videos tengan subtítulos (track kind='captions' o 'subtitles')."""
    result = await page.evaluate("""
        () => {
            const videos = Array.from(document.querySelectorAll('video'));

            const conSubtitulos = [];
            const sinSubtitulos = [];

            videos.forEach(video => {
                const tracks = Array.from(video.querySelectorAll('track'));
                const hasCaptions = tracks.some(t =>
                    ['captions', 'subtitles'].includes(t.getAttribute('kind')?.toLowerCase())
                );

                // Verificar también aria-label o title del video
                const label = video.getAttribute('aria-label') || video.getAttribute('title') || '';

                if (hasCaptions) {
                    conSubtitulos.push({ label });
                } else {
                    sinSubtitulos.push({
                        label,
                        src: (video.src || video.querySelector('source')?.src || '').split('/').pop().substring(0, 40),
                        tracks: tracks.length
                    });
                }
            });

            // Buscar también iframes de YouTube/Vimeo (videos embebidos)
            const iframes = Array.from(document.querySelectorAll('iframe'));
            const videosEmbebidos = iframes.filter(f => {
                const src = f.src || '';
                return src.includes('youtube') || src.includes('vimeo') || src.includes('youtu.be');
            });

            return {
                total: videos.length,
                conSubtitulos: conSubtitulos.length,
                sinSubtitulos: sinSubtitulos.slice(0, 3),
                embebidos: videosEmbebidos.length
            };
        }
    """)

    findings = []

    if result["sinSubtitulos"] and len(result["sinSubtitulos"]) > 0:
        ejemplo = result["sinSubtitulos"][0]
        label = ejemplo.get("label") or ejemplo.get("src") or "video sin identificar"
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.2.2",
            "title": f"{len(result['sinSubtitulos'])} video(s) sin <track> de subtítulos — Revisión requerida",
            "desc": f"No se detectó <track kind='captions'> en '{label}'. WCAG 1.2.2 aplica solo si el video tiene audio, y acepta subtítulos incrustados en la imagen o provistos por el reproductor; esto no se puede comprobar de forma estática. Verificar manualmente.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/captions-prerecorded.html",
        })

    if result["embebidos"] > 0:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.2.2",
            "title": f"{result['embebidos']} video(s) embebido(s) de plataforma externa",
            "desc": "Se encontraron videos de YouTube o Vimeo. Verificar manualmente que tengan subtítulos activados por defecto o que el usuario pueda activarlos fácilmente.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/captions-prerecorded.html",
        })

    if result["conSubtitulos"] > 0:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.2.2",
            "title": f"{result['conSubtitulos']} video(s) con subtítulos correctamente implementados",
            "desc": "Se encontraron videos con track de subtítulos o captions, permitiendo el acceso al contenido sin audio.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/captions-prerecorded.html",
        })

    if result["total"] == 0 and result["embebidos"] == 0:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.2.2",
            "title": "Sin videos detectados en la página",
            "desc": "No se encontraron elementos <video> ni iframes de plataformas de video.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/captions-prerecorded.html",
        })

    return findings


async def check_audio_transcripcion(page) -> list:
    """Verifica que el contenido de audio tenga transcripción textual."""
    result = await page.evaluate("""
        () => {
            const audios = Array.from(document.querySelectorAll('audio'));

            const conTranscripcion = [];
            const sinTranscripcion = [];

            audios.forEach(audio => {
                // Buscar un elemento de transcripción cerca del audio
                const parent  = audio.parentElement;
                const siblings = parent ? Array.from(parent.children) : [];
                const hasTranscript = siblings.some(el =>
                    el !== audio && (
                        el.textContent.length > 50 ||
                        el.querySelector('p, div, span')
                    )
                );

                // Verificar aria-describedby apuntando a transcripción
                const ariaDesc = audio.getAttribute('aria-describedby');
                const hasAriaTranscript = ariaDesc && document.getElementById(ariaDesc);

                if (hasTranscript || hasAriaTranscript) {
                    conTranscripcion.push({});
                } else {
                    const src = (audio.src || audio.querySelector('source')?.src || '').split('/').pop().substring(0, 40);
                    sinTranscripcion.push({ src });
                }
            });

            // Buscar podcasts o reproductores de audio embebidos
            const iframesAudio = Array.from(document.querySelectorAll('iframe')).filter(f => {
                const src = f.src || '';
                return src.includes('spotify') || src.includes('soundcloud') || src.includes('anchor');
            });

            return {
                total: audios.length,
                conTranscripcion: conTranscripcion.length,
                sinTranscripcion: sinTranscripcion.slice(0, 3),
                iframesAudio: iframesAudio.length
            };
        }
    """)

    findings = []

    if result["sinTranscripcion"] and len(result["sinTranscripcion"]) > 0:
        ejemplo = result["sinTranscripcion"][0]
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.2.1",
            "title": f"{len(result['sinTranscripcion'])} audio(s) sin transcripción identificada — Revisión requerida",
            "desc": f"No se identificó una transcripción junto a '{ejemplo.get('src', 'sin identificar')}'. WCAG 1.2.1 admite la alternativa en cualquier ubicación de la página y exime al audio que es alternativa de un texto; la detección estática es aproximada. Verificar manualmente.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/audio-only-and-video-only-prerecorded.html",
        })

    if result["iframesAudio"] > 0:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.2.1",
            "title": f"{result['iframesAudio']} reproductor(es) de audio embebido(s)",
            "desc": "Se detectaron reproductores de Spotify, SoundCloud u otras plataformas. Verificar manualmente que exista una transcripción accesible del contenido.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/audio-only-and-video-only-prerecorded.html",
        })

    if result["conTranscripcion"] > 0:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.2.1",
            "title": f"{result['conTranscripcion']} audio(s) con transcripción disponible",
            "desc": "Se encontraron elementos de audio con transcripción textual identificada.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/audio-only-and-video-only-prerecorded.html",
        })

    if result["total"] == 0 and result["iframesAudio"] == 0:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.2.1",
            "title": "Sin elementos de audio detectados",
            "desc": "No se encontraron elementos <audio> ni reproductores embebidos en la página.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/audio-only-and-video-only-prerecorded.html",
        })

    return findings


async def check_alertas_visuales(page) -> list:
    """
    Avisos sonoros sin equivalente visual (1.3.3). W3C (página Auditory) pide alertas visuales además
    del audio. Indicio estático: la página usa audio por script (AudioContext, new Audio(, playSound,
    .play()) y no tiene alertas ARIA visibles. Solo advertencia: no se puede comprobar de forma estática
    que cada aviso sonoro tenga su equivalente visual. Límite: busca esas palabras en el HTML en línea.
    """
    result = await page.evaluate("""
        () => {
            const html = document.documentElement.innerHTML;
            const usaAudio = html.includes('AudioContext') ||
                             html.includes('new Audio(') ||
                             html.includes('playSound') ||
                             html.includes('.play()');

            const alertas = document.querySelectorAll('[role="alert"], [role="status"], [aria-live]');
            const alertasVisibles = Array.from(alertas).filter(el => {
                const s = window.getComputedStyle(el);
                return s.display !== 'none' && s.visibility !== 'hidden';
            });

            return { usaAudio, alertasARIA: alertasVisibles.length };
        }
    """)

    link = "https://www.w3.org/WAI/WCAG21/Understanding/sensory-characteristics.html"

    if result["usaAudio"] and result["alertasARIA"] == 0:
        return [{
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.1.1 / 1.3.3",
            "title": "Posibles avisos sonoros sin equivalente visual — Revisión requerida",
            "desc": "Se detectó uso de audio en la página pero no se encontraron alertas ARIA visibles. Verificar manualmente que todo aviso sonoro tenga un equivalente visual (texto, icono o color con texto).",
            "wcag_link": link,
        }]
    if result["alertasARIA"] > 0:
        return [{
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.3.3",
            "title": f"Alertas ARIA visibles detectadas ({result['alertasARIA']})",
            "desc": "Se encontraron elementos con role='alert', role='status' o aria-live visibles. No se verifica que cada aviso sonoro tenga su equivalente visual.",
            "wcag_link": link,
        }]
    return [{
        "type": "passed", "icon": "✓",
        "code": "WCAG 1.3.3",
        "title": "Sin avisos exclusivamente sonoros detectados",
        "desc": "No se detectó uso de audio por script sin alertas visibles. La detección es aproximada (busca palabras en el HTML en línea).",
        "wcag_link": link,
    }]


async def check_autoplay_audio(page) -> list:
    """Verifica que no haya audio que se reproduzca automáticamente sin control del usuario."""
    result = await page.evaluate("""
        () => {
            // Audio en autoplay sin control de mute
            const audiosAutoplay = Array.from(document.querySelectorAll('audio[autoplay]'));
            const videosConAudio = Array.from(document.querySelectorAll('video[autoplay]')).filter(v => !v.muted);

            const sinControles = [...audiosAutoplay, ...videosConAudio].filter(el => !el.controls);

            return {
                audiosAutoplay: audiosAutoplay.length,
                videosConAudioAutoplay: videosConAudio.length,
                sinControles: sinControles.length
            };
        }
    """)

    findings = []

    total = result["audiosAutoplay"] + result["videosConAudioAutoplay"]
    if result["sinControles"] > 0:
        findings.append({
            "type": "error", "icon": "✕",
            "code": "WCAG 1.4.2",
            "title": f"{result['sinControles']} elemento(s) con audio automático y sin controles",
            "desc": "Hay audio o video con sonido que se reproduce solo y no tiene controles para pausarlo, detenerlo o ajustar el volumen (técnica de falla F93). WCAG 1.4.2 lo exige si el audio dura más de 3 segundos; la duración no se mide.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/audio-control.html",
        })
    if total > result["sinControles"]:
        findings.append({
            "type": "warning", "icon": "⚠",
            "code": "WCAG 1.4.2",
            "title": f"{total - result['sinControles']} elemento(s) con audio automático y con controles — Revisión requerida",
            "desc": "El audio se reproduce solo pero tiene controles. Cumple 1.4.2 si la persona puede pausarlo o bajar el volumen desde el inicio de la página; verificar manualmente.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/audio-control.html",
        })
    if total == 0:
        findings.append({
            "type": "passed", "icon": "✓",
            "code": "WCAG 1.4.2",
            "title": "Sin audio en reproducción automática",
            "desc": "No se encontraron elementos de audio o video que se reproduzcan automáticamente con sonido.",
            "wcag_link": "https://www.w3.org/WAI/WCAG21/Understanding/audio-control.html",
        })

    return findings
