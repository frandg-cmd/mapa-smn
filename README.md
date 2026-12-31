# Mapa SMN · Gran Buenos Aires

Mapa para celular con los polígonos de tormenta y avisos a muy corto plazo del SMN que intersectan CABA. Abre con **Solo granizo** seleccionado. Los boletines muestran el nivel, la vigencia en hora argentina, el tiempo restante y el XML oficial. El trazo discontinuo indica una alerta futura. Podés ocultar polígonos y activar notificaciones de Chrome para tus zonas mientras el mapa esté abierto. El mapa no es un radar. [Minimanual de uso](MINIMANUAL.md).

La región sigue la [definición del INDEC](https://biblioteca.indec.gob.ar/bases/minde/63ae2014.pdf#page=10). Usa la cartografía simplificada de [Georef](https://www.argentina.gob.ar/georef/descarga-de-la-base-completa). Los límites y las fuentes se guardan en `site/gba.json`.

La acción **Actualizar mapa SMN** intenta leer el [índice CAP](https://ssl.smn.gob.ar/CAP/AR.php) y el [RSS de avisos](https://ssl.smn.gob.ar/feeds/CAP/avisocortoplazo/rss_acpCAP.xml) cada cinco minutos. GitHub Actions puede demorar o saltear ejecuciones. La cola descarta los avisos que el índice ubica explícitamente fuera de CABA y el conurbano. Si el resumen deja dudas, lee el XML una vez y guarda el resultado, incluso cuando no corresponde a CABA. Mantiene el resultado mientras figure en el índice y durante siete días después de la última aparición. El feed publica las figuras que cruzan CABA.

El presupuesto es de hasta 150 consultas propias en diez minutos. Si una emisión necesita más, la ejecución espera a que se libere cupo y completa la cola. Ante un HTTP 429 la cola se detiene y respeta `Retry-After`, o espera diez minutos si el SMN no lo indica. La última respuesta completa para CABA se conserva cuando quedan consultas pendientes o falla el origen.

El navegador prioriza **Mi ubicación** cada cinco minutos y revisa las otras zonas cada diez minutos. Descarga un catálogo de nombres por turno, sin enviar la ubicación al servidor. Descarga las figuras marcadas en **Ver polígono** y las candidatas a cruzar un contorno vigilado. Estas últimas se usan para detectar alertas y solo se dibujan si se marcan. La cola compartida usa el índice y los XML del SMN para armar el catálogo.

Para publicar, elegí **GitHub Actions** en **Settings → Pages → Source**, creá la variable de repositorio `PUBLICAR_PAGES` con valor `true` y ejecutá el workflow. Si GitHub crea el entorno `github-pages`, habilitá el despliegue desde la rama por defecto. Pages sirve únicamente la carpeta `site/`. El visitante abre el sitio desde el navegador.

Pruebas del lector con Python 3.11+ y sin dependencias externas: `python -m unittest discover -s tests`.

Screenshots: 2026-12-22 · `f44a26a` · [Capturas del mapa publicado](screenshots/).

## Avisos con el mapa cerrado

`site/avisos-cerrado.html` genera un código que se guarda como secreto `AVISOS_PUSH`. Cada ejecución avisa las alertas nuevas de CABA, una vez por nivel y vencimiento. Admite un solo dispositivo. Para probarlo, ejecutar la acción con «Mandar un aviso de prueba».

## Disparador externo

GitHub puede demorar horas las ejecuciones programadas. Para consultar cada 15 minutos, un servicio de cron puede hacer `POST https://api.github.com/repos/frandg-cmd/mapa-smn/actions/workflows/feed.yml/dispatches` con el cuerpo `{"ref":"main"}` y un token limitado a este repositorio con permiso Actions de lectura y escritura.
