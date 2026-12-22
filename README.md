# Mapa SMN · CABA y alrededores

Mapa para celular con los polígonos de tormenta y avisos a muy corto plazo del SMN que intersectan el recorte del mapa original. Abre con **Solo granizo** seleccionado. Los boletines muestran el nivel, la vigencia en hora argentina y su XML oficial. El trazo discontinuo indica una alerta futura. El mapa no es un radar. La búsqueda de localidades usa Georef. El navegador pide ubicación al elegir **Mi ubicación** y solo se guarda como preferencia local si se habilita la alerta. [Minimanual de uso](MINIMANUAL.md).

La acción **Actualizar mapa SMN** consulta el [índice CAP](https://ssl.smn.gob.ar/CAP/AR.php) y el [RSS de avisos](https://ssl.smn.gob.ar/feeds/CAP/avisocortoplazo/rss_acpCAP.xml) en los minutos 07, 22, 37 y 52. También se puede ejecutar desde **Actions → Actualizar mapa SMN → Run workflow**. GitHub Actions puede demorarse. El navegador vuelve a leer el JSON del sitio cada 45 segundos y retira los avisos al vencer. Ante una consulta incompleta se conserva la última respuesta exitosa. El mapa señala datos desactualizados cuando falla una consulta o pasan 30 minutos desde la última consulta exitosa.

Para publicar, elegí **GitHub Actions** en **Settings → Pages → Source**, creá la variable de repositorio `PUBLICAR_PAGES` con valor `true` y ejecutá el workflow. Si GitHub crea el entorno `github-pages`, habilitá el despliegue desde la rama por defecto. Pages sirve únicamente la carpeta `site/`. El visitante abre el sitio desde el navegador.

Pruebas del lector con Python 3.11+ y sin dependencias externas: `python -m unittest discover -s tests`.

Screenshots: 2026-12-21 · `e611b6e` · [Capturas del mapa publicado](screenshots/).
