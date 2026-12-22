# Mapa SMN · Gran Buenos Aires

Mapa para celular con los polígonos de tormenta y avisos a muy corto plazo del SMN que intersectan CABA y los 24 partidos del Gran Buenos Aires. Abre con **Solo granizo** seleccionado. Los boletines muestran el nivel, la vigencia en hora argentina, el tiempo restante y el XML oficial. El trazo discontinuo indica una alerta futura. Podés ocultar polígonos y activar notificaciones de Chrome para tus zonas mientras el mapa esté abierto. El mapa no es un radar. [Minimanual de uso](MINIMANUAL.md).

La región sigue la [definición del INDEC](https://biblioteca.indec.gob.ar/bases/minde/63ae2014.pdf#page=10). Usa la cartografía simplificada de [Georef](https://www.argentina.gob.ar/georef/descarga-de-la-base-completa). Los límites y las fuentes se guardan en `site/gba.json`.

La acción **Actualizar mapa SMN** intenta leer el [índice CAP](https://ssl.smn.gob.ar/CAP/AR.php) y el [RSS de avisos](https://ssl.smn.gob.ar/feeds/CAP/avisocortoplazo/rss_acpCAP.xml) cada cinco minutos. GitHub Actions puede demorar o saltear ejecuciones. La cola compartida prioriza XML locales ya identificados y avisos a corto plazo, reutiliza los XML recientes y admite hasta 150 consultas propias en diez minutos. Ante un HTTP 429 se detiene y respeta `Retry-After`, o espera diez minutos si el SMN no lo indica. La última respuesta completa se conserva cuando quedan consultas pendientes o falla el origen.

El navegador prioriza **Mi ubicación** cada cinco minutos y revisa las otras zonas cada diez minutos. Descarga un catálogo de nombres por turno, sin enviar la ubicación al servidor. Descarga las figuras marcadas en **Ver polígono** y las candidatas a cruzar un contorno vigilado. Estas últimas se usan para detectar alertas y solo se dibujan si se marcan. La cola compartida usa el índice y los XML del SMN para armar el catálogo.

Para publicar, elegí **GitHub Actions** en **Settings → Pages → Source**, creá la variable de repositorio `PUBLICAR_PAGES` con valor `true` y ejecutá el workflow. Si GitHub crea el entorno `github-pages`, habilitá el despliegue desde la rama por defecto. Pages sirve únicamente la carpeta `site/`. El visitante abre el sitio desde el navegador.

Pruebas del lector con Python 3.11+ y sin dependencias externas: `python -m unittest discover -s tests`.

Screenshots: 2026-12-22 · `129723e` · [Capturas del mapa publicado](screenshots/).
