"""Lee CAP oficial y actualiza el JSON estático. Requiere Python 3.11+."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from unicodedata import normalize, combining
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from cola_smn import Aplazado, ColaSMN

HOST = 'https://ssl.smn.gob.ar'
INDEX = HOST + '/CAP/AR.php'
RSS = HOST + '/feeds/CAP/avisocortoplazo/rss_acpCAP.xml'
CAP_URL = re.compile(
    re.escape(HOST) + r'/feeds/CAP/(?:xml_generados|avisocortoplazo)/[A-Za-z0-9_.-]+\.xml'
)
ART = ZoneInfo('America/Argentina/Buenos_Aires')
GBA = json.loads(Path(__file__).with_name('site').joinpath('gba.json').read_text(encoding='utf-8'))


def normalizar(text):
    return ' '.join(''.join(c for c in normalize('NFD', text.lower()) if not combining(c)).split())


PROVINCIAS_ALEJADAS = set('catamarca|chaco|chubut|cordoba|corrientes|entre rios|formosa|jujuy|'
                        'la pampa|la rioja|mendoza|misiones|neuquen|rio negro|salta|san juan|san luis|'
                        'santa cruz|santa fe|santiago del estero|tierra del fuego|tucuman'.split('|'))
PARTIDOS = {normalizar(nombre) for nombre in GBA['partidos_provincia']}
PARTIDOS_GBA = {normalizar(zona['nombre']) for zona in GBA['zonas']}


def relevancia_del_resumen(texto):
    """False solo si una lista explícita del SMN ubica todos los lugares fuera."""
    texto = normalizar(re.sub(r'<[^>]+>', ' ', unescape(texto)))
    area = re.fullmatch(r'afectando parcialmente los siguientes partidos y departamentos\s*:\s*(.+)', texto)
    if not area:
        return None
    secciones = re.split(r'\.\s*(?=[a-z][a-z ]*\s*:)', area[1].rstrip('. '))
    for seccion in secciones:
        provincia, separador, lista = seccion.partition(':')
        provincia = provincia.strip().removeprefix('provincia de ')
        if not separador or not lista.strip():
            return None
        if provincia in PROVINCIAS_ALEJADAS:
            continue
        if provincia != 'buenos aires':
            return True if provincia in ('caba', 'capital federal', 'ciudad autonoma de buenos aires',
                                          'ciudad de buenos aires') else None
        nombres = {nombre.strip(' .') for nombre in re.split(r'\s+-\s+', lista)}
        if nombres & PARTIDOS_GBA:
            return True
        if not nombres <= PARTIDOS:
            return None
    return False


def request(url):
    req = Request(url, headers={'User-Agent': 'MapaSMN/2.0 (lector CAP)', 'Cache-Control': 'no-cache'})
    with urlopen(req, timeout=12) as response:
        if not response.geturl().startswith(HOST + '/'):
            raise ValueError('Redirección fuera del SMN')
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError('Respuesta demasiado grande')
        return data


def anotar_relevancia(links, url, relevancia):
    anterior = links.get(url)
    if relevancia is True or anterior is None:
        links[url] = relevancia


class CAPIndex(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = {}
        self.in_title = False
        self.title = ''
        self.anchor_count = 0
        self.resumen = []
        self.descripcion = 0
        self.item = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'div':
            clases = attrs.get('class', '').split()
            if 'item' in clases:
                self.resumen = []
                self.descripcion = 0
                self.item = 0
            if self.item or 'item' in clases:
                self.item += 1
            if self.item and (self.descripcion or 'descripcion' in clases):
                self.descripcion += 1
        if tag == 'br' and self.descripcion:
            self.resumen.append(' ')
        if tag == 'title':
            self.in_title = True
        if tag == 'a':
            self.anchor_count += 1
            url = urljoin(INDEX, attrs.get('href') or '')
            if url.startswith('http://ssl.smn.gob.ar/'):
                url = 'https' + url[4:]
            if CAP_URL.fullmatch(url) and url != RSS:
                relevancia = relevancia_del_resumen(''.join(self.resumen)) if self.item else None
                anotar_relevancia(self.links, url, relevancia)

    def handle_endtag(self, tag):
        if tag == 'div' and self.descripcion:
            self.descripcion -= 1
        if tag == 'div' and self.item:
            self.item -= 1
        if tag == 'title':
            self.in_title = False

    def handle_data(self, data):
        if self.descripcion:
            self.resumen.append(data)
        if self.in_title:
            self.title += data


def index_entries(data):
    # Según el cliente, el SMN entrega el índice como HTML o como RSS.
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        root = None
    if root is not None and root.tag.rsplit('}', 1)[-1] == 'rss':
        return channel_entries(root, INDEX, acp_only=False)
    page = CAPIndex()
    page.feed(data.decode('utf-8', errors='replace'))
    if not page.links:
        title = ' '.join(page.title.split())[:100] or 'sin título'
        raise ValueError(
            f'Índice CAP sin enlaces verificables ({len(data)} bytes, '
            f'{page.anchor_count} enlaces HTML, título: {title})'
        )
    return page.links


def index_links(data):
    return set(index_entries(data))


def value(node, tag):
    return (node.findtext('{*}' + tag) or '').strip()


def channel_entries(root, source, *, acp_only):
    channel = root.find('{*}channel')
    if root.tag.rsplit('}', 1)[-1] != 'rss' or channel is None:
        raise ValueError('RSS del SMN irreconocible')
    if not re.search(r'meteorol[oó]gico nacional|RSS CAP SMN', value(channel, 'title'), re.I):
        raise ValueError('Título RSS del SMN irreconocible')
    links = {}
    skipped = 0
    for item in channel.findall('{*}item'):
        # Sin avisos vigentes, el SMN publica un ítem de relleno que apunta a su portada.
        if (acp_only and value(item, 'link') == 'https://www.smn.gob.ar/rss'
                and value(item, 'description').startswith('No se han emitido Avisos')):
            continue
        address = urlsplit(urljoin(source, value(item, 'link')))
        url = HOST + address.path if address.hostname == 'ssl.smn.gob.ar' else ''
        if not CAP_URL.fullmatch(url) or url == RSS or (acp_only and '/avisocortoplazo/' not in url):
            if acp_only:
                raise ValueError('Enlace CAP inválido en el RSS de avisos')
            skipped += 1
            continue
        anotar_relevancia(links, url, relevancia_del_resumen(value(item, 'description')))
    if not acp_only and not links:
        raise ValueError(f'Índice RSS sin enlaces CAP verificables ({skipped} descartados)')
    if skipped:
        print(f'Índice RSS: {skipped} enlaces ajenos al CAP omitidos.', flush=True)
    return links


def rss_links(data):
    return set(rss_entries(data))


def rss_entries(data):
    return channel_entries(ET.fromstring(data), RSS, acp_only=True)


def date(text):
    timestamp = datetime.fromisoformat(text)
    return timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=ART)


def bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def overlap(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def edges(polygon):
    return [(a, b) for a, b in zip(polygon, polygon[1:] + polygon[:1]) if a != b]


def inside(point, segments):
    x, y = point
    result = False
    for (x1, y1), (x2, y2) in segments:
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            result = not result
    return result


def orientation(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_cross(a, b, c, d):
    return (overlap(bounds((a, b)), bounds((c, d))) and
            orientation(a, b, c) * orientation(a, b, d) <= 0 and
            orientation(c, d, a) * orientation(c, d, b) <= 0)


GBA_REGIONS = [(bounds(ring), ring[0], edges(ring)) for ring in GBA['poligonos']]


def intersects_region(extent, origin, segments, region):
    region_bounds, first_point, region_segments = region
    return overlap(extent, region_bounds) and (
        inside(origin, region_segments) or inside(first_point, segments) or
        any(segments_cross(a, b, c, d) for a, b in segments for c, d in region_segments)
    )


def intersects(polygon):
    """Intersección del polígono CAP con al menos un límite de CABA o GBA."""
    if not polygon:
        return False
    extent, origin, segments = bounds(polygon), polygon[0], edges(polygon)
    return any(intersects_region(extent, origin, segments, region) for region in GBA_REGIONS)


def zonas_del_poligono(polygon):
    extent, origin, segments = bounds(polygon), polygon[0], edges(polygon)
    return [zona['nombre'] for zona in GBA['zonas'] if any(
        intersects_region(extent, origin, segments, GBA_REGIONS[region]) for region in zona['poligonos']
    )]


def document(url, data):
    root = ET.fromstring(data)
    if root.tag != '{urn:oasis:names:tc:emergency:cap:1.2}alert':
        raise ValueError('Respuesta distinta de CAP 1.2')
    meta = {key: value(root, key) for key in ('identifier', 'status', 'scope', 'msgType', 'sent', 'references')}
    if not all(meta[key] for key in ('identifier', 'status', 'scope', 'msgType', 'sent')):
        raise ValueError('Faltan campos de identificación CAP')
    if meta['status'].lower() != 'actual' or meta['scope'].lower() != 'public':
        return set(), []
    kind = meta['msgType'].lower()
    refs = {ref.split(',')[1] for ref in meta['references'].split() if ref.count(',') == 2}
    if kind in ('cancel', 'ack', 'error'):
        return refs if kind == 'cancel' else set(), []
    if kind not in ('alert', 'update'):
        raise ValueError('Tipo de boletín CAP desconocido')
    rows = []
    infos = root.findall('{*}info')
    if not infos:
        raise ValueError('Boletín sin datos de alerta')
    for info in infos:
        if value(info, 'language').lower().split('-')[0] not in ('', 'es'):
            continue
        polygons, names, polygon_zones = [], [], []
        for area in info.findall('{*}area'):
            local_polygons = []
            for node in area.findall('{*}polygon'):
                polygon = []
                for point in (node.text or '').split():
                    lat, lon = map(float, point.split(','))
                    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                        raise ValueError('Coordenadas CAP inválidas')
                    polygon.append([lon, lat])
                if len({tuple(point) for point in polygon}) < 3:
                    raise ValueError('Polígono CAP incompleto')
                zones = zonas_del_poligono(polygon)
                if zones:
                    if polygon[0] != polygon[-1]:
                        polygon.append(polygon[0])
                    local_polygons.append(polygon)
                    polygon_zones.append(zones)
            if local_polygons:
                polygons.extend(local_polygons)
                names.append(value(area, 'areaDesc'))
        if not polygons:
            continue
        row = {key: value(info, key) for key in ('event', 'headline', 'description', 'severity')}
        start = date(value(info, 'onset') or value(info, 'effective') or meta['sent'])
        end = date(value(info, 'expires'))
        if end <= start:
            raise ValueError('Vigencia CAP inválida')
        row.update(
            identifier=meta['identifier'], sent=date(meta['sent']).isoformat(),
            onset=start.isoformat(), expires=end.isoformat(),
            url=url, polygons=polygons, zonas_poligonos=polygon_zones, area=', '.join(filter(None, names)),
            category='acp' if '/avisocortoplazo/' in url else 'alerta',
            hail=bool(re.search(r'\bgranizo\b', row['headline'] + ' ' + row['description'], re.I)),
        )
        rows.append(row)
    return refs if kind == 'update' else set(), rows


def collect(download, clock, cola, prioritarios):
    links = set()
    ubicados, descartados = set(), set()
    errors = []
    for source, parse in ((INDEX, index_entries), (RSS, rss_entries)):
        try:
            source_links = parse(cola.consultar(download, source))
            long_alerts = sum('/xml_generados/' in link for link in source_links)
            print(f'{source}: {len(source_links)} referencias CAP ({long_alerts} alertas).', flush=True)
            links.update(source_links)
            ubicados.update(url for url, region in source_links.items() if region is True)
            descartados.update(url for url, region in source_links.items() if region is False)
        except Aplazado as exc:
            return [], errors, clock(), str(exc)
        except (OSError, ValueError, ET.ParseError) as exc:
            errors.append(f'{source}: {exc}')

    if errors:
        return [], errors, clock(), None

    cola.marcar_indexados(links)
    disponibles = {url for url in links if '/avisocortoplazo/' in url or '_Tormenta_' in url}
    fuera = (descartados - ubicados) & disponibles
    selected = sorted(disponibles - fuera, reverse=True)
    selected.sort(key=lambda url: (url not in prioritarios, url not in ubicados, '/avisocortoplazo/' not in url))
    reutilizados = sum(cola.xml_guardado(url) is not None for url in selected)
    print(f'CABA: {len(fuera)} XML descartados por el índice, {reutilizados} reutilizados, '
          f'{len(selected) - reutilizados} por verificar.', flush=True)
    records, replaced = [], set()
    for url in selected:
        try:
            guardado = cola.xml_guardado(url)
            if guardado is None:
                refs, rows = document(url, cola.consultar(download, url))
                cola.anotar_xml(url, refs, rows)
            else:
                refs, rows = guardado['refs'], guardado['filas']
            records.extend(rows)
            replaced.update(refs)
        except Aplazado as exc:
            return [], errors, clock(), str(exc)
        except (OSError, ValueError, ET.ParseError) as exc:
            errors.append(f'{url}: {exc}')
    moment = clock()
    unique = {}
    for row in sorted(records, key=lambda item: (date(item['sent']), item['url'])):
        if row['identifier'] in replaced or date(row['expires']) <= moment:
            continue
        row = solo_caba(row)
        if not row['polygons']:
            continue
        key = (row['category'], row['event'], row['severity'], row['onset'], row['expires'],
               json.dumps(row['polygons']))
        unique[key] = row
    return sorted(unique.values(), key=lambda item: (date(item['onset']), item['url'])), errors, moment, None


def solo_caba(item):
    zonas = item.get('zonas_poligonos')
    if zonas is None:
        zonas = [zonas_del_poligono(p) for p in item['polygons']]
    figuras = [(p, z) for p, z in zip(item['polygons'], zonas) if 'CABA' in z]
    return {**item, 'polygons': [p for p, _ in figuras], 'zonas_poligonos': [z for _, z in figuras]}


def update(path, download=request, clock=lambda: datetime.now(timezone.utc), *, cola=None):
    previous = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
        'fetched_at': None, 'items': [],
    }
    cola = cola if cola is not None else ColaSMN(path.with_name('cola-smn.json'), clock)
    try:
        items, errors, moment, aplazado = collect(download, clock, cola, {a['url'] for a in previous['items']})
    finally:
        cola.guardar()
    if errors or aplazado:
        for error in errors:
            print(error, flush=True)
        if aplazado:
            print(aplazado, flush=True)
        feed = {**previous, 'stale': True, 'error': aplazado or 'Consulta incompleta al SMN'}
    else:
        feed = {'fetched_at': moment.isoformat(),
                'stale': False, 'error': None, 'items': items}
    feed['items'] = [a for a in map(solo_caba, feed['items']) if a['polygons']]
    if feed == previous:
        return feed
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(feed, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    temp.replace(path)
    print(f'{len(feed["items"])} boletines guardados. Desactualizado: {feed["stale"]}.', flush=True)
    return feed


def publicar_catalogo(path, feed):
    """Publica los nombres sin geometrías y deja cada figura en su propio archivo."""
    carpeta = path.parent / 'poligonos'
    carpeta.mkdir(parents=True, exist_ok=True)
    catalogo = []
    for item in feed['items']:
        figuras = []
        for polygon, nombres in zip(item['polygons'], item['zonas_poligonos']):
            forma = json.dumps(polygon, separators=(',', ':'))
            identificador = sha256(forma.encode()).hexdigest()
            archivo = carpeta / f'{identificador}.json'
            if not archivo.exists():
                archivo.write_text(forma + '\n', encoding='utf-8')
            figuras.append({'id': identificador, 'zonas': nombres, 'limites': bounds(polygon)})
        meta = {clave: valor for clave, valor in item.items() if clave not in ('polygons', 'zonas_poligonos')}
        catalogo.append({**meta, 'figuras': figuras})
    destino = path.parent / 'catalogo.json'
    temp = destino.with_suffix('.tmp')
    temp.write_text(json.dumps({**feed, 'items': catalogo}, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    temp.replace(destino)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('site/feed.json'))
    parser.add_argument('--cola', type=Path, default=Path('cola-smn.json'))
    args = parser.parse_args()
    feed = update(args.output, cola=ColaSMN(
        args.cola, lambda: datetime.now(timezone.utc), dormir=time.sleep))
    if args.output.name == 'feed.json':
        publicar_catalogo(args.output, feed)
