from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError

from actualizar_feed import (HOST, INDEX, RSS, document, index_entries, index_links,
                             intersects, publicar_catalogo, relevancia_del_resumen, update,
                             zonas_del_poligono)
from cola_smn import Aplazado, ColaSMN


FIXTURES = Path(__file__).with_name('fixtures')
REMOTE_ACP = HOST + '/feeds/CAP/avisocortoplazo/2026_12_21_2109_cap_es.xml'


def replay(url, xml, failing=()):
    index = f'<title>RSS CAP SMN</title><a href="{url}">Ver XML CAP</a>'
    rss = '<rss><channel><title>Servicio Meteorologico Nacional</title></channel></rss>'

    def download(address):
        if address in failing:
            raise TimeoutError('Fallo simulado')
        return {INDEX: index.encode(), RSS: rss.encode(), url: xml}[address]

    return download


class FeedTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'feed.json'
        candidates = sorted(FIXTURES.glob('CAP_*.xml'))
        self.assertTrue(candidates, 'Falta el boletín real de CABA y alrededores')
        fixture = candidates[0]
        self.url = HOST + '/feeds/CAP/xml_generados/' + fixture.name
        self.xml = fixture.read_bytes()
        _, rows = document(self.url, self.xml)
        self.hail = next(row for row in rows if row['hail'])
        self.start = datetime.fromisoformat(self.hail['onset'])
        self.end = datetime.fromisoformat(self.hail['expires'])

    def test_index_accepts_rss_alert_links(self):
        xml = (f'<rss><channel><title>Servicio Meteorologico Nacional</title>'
               f'<item><title>Tormentas</title><link>{self.url}?format=xml</link></item>'
               '<item><link>https://www.smn.gob.ar/</link></item></channel></rss>')
        self.assertEqual(index_links(xml.encode()), {self.url})

    def test_real_local_bulletin(self):
        feed = update(self.path, replay(self.url, self.xml), lambda: self.start)
        self.assertFalse(feed['stale'])
        self.assertEqual(feed['fetched_at'], self.start.isoformat())
        row = feed['items'][0]
        self.assertEqual(row['url'], self.url)
        self.assertTrue(row['hail'])
        self.assertTrue(row['severity'])
        self.assertTrue(row['polygons'])
        self.assertTrue(all(polygon[0] == polygon[-1] for polygon in row['polygons']))
        self.assertTrue(any(item['onset'] == self.start.isoformat() for item in feed['items']))

    def test_future_and_expiry(self):
        source = replay(self.url, self.xml)
        future = update(self.path, source, lambda: self.start - timedelta(minutes=1))
        self.assertIn(self.hail, future['items'])
        _, rows = document(self.url, self.xml)
        last_expiry = max(datetime.fromisoformat(row['expires']) for row in rows)
        expired = update(self.path, source, lambda: last_expiry)
        self.assertFalse(expired['stale'])
        self.assertEqual(expired['items'], [])

    def test_source_failure_preserves_success(self):
        valid = update(self.path, replay(self.url, self.xml), lambda: self.start)
        for n, failing in enumerate([(RSS,), (INDEX,), (self.url,), (INDEX, RSS)]):
            with self.subTest(failing=failing):
                clock = lambda: self.end
                cola = ColaSMN(self.path.with_name(f'cola-fria-{n}.json'), clock)
                failed = update(self.path, replay(self.url, self.xml, failing), clock, cola=cola)
                self.assertTrue(failed['stale'])
                self.assertEqual(failed['items'], valid['items'])
                self.assertEqual(failed['fetched_at'], valid['fetched_at'])

    def test_first_failure_has_no_success_time(self):
        failed = update(self.path, replay(self.url, self.xml, (INDEX, RSS)), lambda: self.start)
        self.assertTrue(failed['stale'])
        self.assertIsNone(failed['fetched_at'])
        self.assertEqual(failed['items'], [])

    def test_real_acp_outside_area(self):
        acp = (FIXTURES / REMOTE_ACP.rsplit('/', 1)[1]).read_bytes()
        self.assertEqual(document(REMOTE_ACP, acp), (set(), []))

    def test_bounding_box_overlap_is_not_enough(self):
        self.assertFalse(intersects([[-58.13, -34.45], [-58.12, -34.45], [-58.12, -34.44]]))

    def test_region_includes_ezeiza_beyond_the_original_extent(self):
        ezeiza = [[-58.535, -34.856], [-58.530, -34.856], [-58.530, -34.850]]
        self.assertTrue(intersects(ezeiza))
        self.assertIn('Ezeiza', zonas_del_poligono(ezeiza))
        self.assertFalse(intersects([[-58.925, -34.665], [-58.920, -34.665], [-58.920, -34.660]]))

    def test_polygon_catalog_does_not_include_coordinates(self):
        feed = update(self.path, replay(self.url, self.xml), lambda: self.start)
        publicar_catalogo(self.path, feed)
        catalogo = json.loads(self.path.with_name('catalogo.json').read_text(encoding='utf-8'))
        for anterior, item in zip(feed['items'], catalogo['items']):
            self.assertNotIn('polygons', item)
            self.assertEqual(len(anterior['polygons']), len(item['figuras']))
            for figura, geometria in zip(item['figuras'], anterior['polygons']):
                self.assertTrue(figura['zonas'])
                archivo = self.path.parent / 'poligonos' / f"{figura['id']}.json"
                self.assertEqual(json.loads(archivo.read_text(encoding='utf-8')), geometria)

    def test_index_excludes_only_explicit_areas_outside_caba(self):
        prefijo = 'Afectando parcialmente los siguientes Partidos y Departamentos: '
        for fuera in ('CORDOBA: Rio Primero - Rio Seco.', 'BUENOS AIRES: Balcarce - Mar Chiquita.',
                      'SANTA FE: La Capital.CORDOBA: San Justo.'):
            self.assertIs(relevancia_del_resumen(prefijo + fuera), False)
        for cercana in ('CORDOBA: Rio Seco.CABA: Comuna 1.', 'BUENOS AIRES: Avellaneda - Lanús.'):
            self.assertIs(relevancia_del_resumen(prefijo + cercana), True)
        self.assertIsNone(relevancia_del_resumen(prefijo + 'BUENOS AIRES: Área sin identificar.'))
        self.assertIsNone(relevancia_del_resumen('Tormentas con ráfagas y granizo.'))

    def test_html_and_rss_skip_known_outside_and_reuse_unknown_xml(self):
        fuera = HOST + '/feeds/CAP/avisocortoplazo/2026_12_21_2100_cap_es.xml'
        desc = ('Afectando parcialmente los siguientes Partidos y Departamentos: '
                'CORDOBA: Rio Primero - Rio Seco.')
        html = ('<title>RSS CAP SMN</title>'
                f'<div class="item"><div class="descripcion">{desc}</div>'
                f'<div class="link"><a href="{fuera}">Ver XML</a></div></div>'
                f'<div class="item"><a href="{self.url}">Ver XML</a></div>')
        rss = ('<rss><channel><title>Servicio Meteorologico Nacional</title>'
               f'<item><link>{fuera}</link><description><![CDATA[<p>{desc}</p>]]></description></item>'
               f'<item><link>{REMOTE_ACP}</link><description>Tormentas</description></item>'
               '</channel></rss>')
        self.assertEqual(index_entries(html.encode()), {fuera: False, self.url: None})
        previo = {'fetched_at': self.start.isoformat(), 'stale': False,
                  'error': None, 'items': [{**self.hail, 'url': fuera}]}
        self.path.write_text(json.dumps(previo), encoding='utf-8')
        llamadas = []

        def descargar(url):
            llamadas.append(url)
            if url == fuera:
                self.fail('El XML lejano no debía descargarse')
            return {INDEX: html.encode(), RSS: rss.encode(), self.url: self.xml,
                    REMOTE_ACP: (FIXTURES / REMOTE_ACP.rsplit('/', 1)[1]).read_bytes()}[url]

        inicial = update(self.path, descargar, lambda: self.start)
        posterior = update(self.path, descargar, lambda: self.start + timedelta(hours=2))
        self.assertFalse(inicial['stale'])
        self.assertFalse(posterior['stale'])
        self.assertEqual({a['url'] for a in inicial['items']}, {self.url})
        self.assertTrue(all('CABA' in z for a in inicial['items'] for z in a['zonas_poligonos']))
        self.assertEqual(llamadas.count(self.url), 1)
        self.assertEqual(llamadas.count(REMOTE_ACP), 1)

    def test_queue_resumes_without_downloading_the_same_xml(self):
        second = self.url.replace('.xml', '_extra.xml')
        base = replay(self.url, self.xml)
        called = []

        def source(address):
            called.append(address)
            if address == INDEX:
                return base(INDEX) + f'<a href="{second}">Ver XML CAP</a>'.encode()
            if address == second:
                return self.xml
            return base(address)

        path = self.path.with_name('cola-smn.json')
        clock = lambda: self.start
        first = update(self.path, source, clock, cola=ColaSMN(path, clock, limite_ejecucion=3))
        self.assertTrue(first['stale'])
        self.assertEqual(len(called), 3)
        resumed = update(self.path, source, clock, cola=ColaSMN(path, clock, limite_ejecucion=3))
        self.assertFalse(resumed['stale'])
        self.assertTrue(resumed['items'])
        self.assertEqual(called.count(self.url), 1)
        self.assertEqual(called.count(second), 1)

    def test_rate_limit_blocks_additional_calls_across_runs(self):
        path = self.path.with_name('cola-smn.json')
        clock = lambda: self.start
        cola = ColaSMN(path, clock)

        def limite(url):
            raise HTTPError(url, 429, 'Too Many Requests', {'Retry-After': '600'}, None)

        with self.assertRaises(Aplazado):
            cola.consultar(limite, INDEX)
        cola.guardar()
        nueva = ColaSMN(path, clock)
        with self.assertRaises(Aplazado):
            nueva.consultar(lambda _: self.fail('No se respetó Retry-After'), RSS)
        self.assertEqual(nueva.usadas, 0)
        mas_tarde = ColaSMN(path, lambda: self.start + timedelta(minutes=10))
        self.assertEqual(mas_tarde.consultar(lambda _: b'OK', RSS), b'OK')

    def test_waits_for_window_and_never_exceeds_budget(self):
        momento = [self.start]
        esperas = []

        def dormir(segundos):
            esperas.append(segundos)
            momento[0] += timedelta(seconds=segundos)

        cola = ColaSMN(self.path.with_name('cola-smn.json'), lambda: momento[0],
                       limite_ventana=2, dormir=dormir)
        for url in (INDEX, RSS, self.url):
            self.assertEqual(cola.consultar(lambda _: b'OK', url), b'OK')
            self.assertLessEqual(len(cola.estado['consultas']), 2)
        self.assertEqual(esperas, [601])

    def test_rolling_budget_is_shared_across_runs(self):
        path = self.path.with_name('cola-smn.json')
        clock = lambda: self.start
        primera = ColaSMN(path, clock, limite_ventana=2)
        primera.consultar(lambda _: b'OK', INDEX)
        primera.consultar(lambda _: b'OK', RSS)
        primera.guardar()
        segunda = ColaSMN(path, clock, limite_ventana=2)
        with self.assertRaises(Aplazado):
            segunda.consultar(lambda _: self.fail('Se excedió el límite compartido'), self.url)
