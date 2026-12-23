"""Presupuesto compartido de consultas y caché temporal de boletines CAP."""
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
from urllib.error import HTTPError


class Aplazado(Exception):
    """La cola conserva el trabajo hasta la próxima ejecución."""


class ColaSMN:
    ventana = 600
    retencion_fuera_del_indice = 7 * 24 * 3600

    def __init__(self, path, clock, *, limite_ventana=150, limite_ejecucion=300,
                 dormir=None, espera_maxima=660):
        # Con `dormir`, la ejecución espera cupo en la ventana en vez de aplazar.
        # Una emisión del SMN puede superar el presupuesto de una sola ventana.
        self.dormir = dormir
        self.espera_maxima = espera_maxima
        self.path = Path(path)
        self.clock = clock
        self.limite_ventana = limite_ventana
        self.limite_ejecucion = limite_ejecucion
        self.usadas = 0
        if self.path.exists():
            self.estado = json.loads(self.path.read_text(encoding='utf-8'))
        else:
            self.estado = {'consultas': [], 'esperar_hasta': 0, 'xml': {}}
        self.depurar()

    def depurar(self):
        ahora = self.clock().timestamp()
        self.estado['consultas'] = [t for t in self.estado['consultas'] if t > ahora - self.ventana]
        self.estado['xml'] = {url: xml for url, xml in self.estado['xml'].items()
                              if xml.get('visto', xml['momento']) > ahora - self.retencion_fuera_del_indice}

    def marcar_indexados(self, urls):
        ahora = self.clock().timestamp()
        for url in urls & self.estado['xml'].keys():
            self.estado['xml'][url]['visto'] = ahora

    def consultar(self, download, url):
        ahora = self.clock().timestamp()
        self.depurar()
        if ahora < self.estado['esperar_hasta']:
            raise Aplazado('El SMN limitó las consultas. La cola espera el próximo turno habilitado.')
        if (self.usadas < self.limite_ejecucion and self.dormir and
                len(self.estado['consultas']) >= self.limite_ventana):
            espera = min(self.estado['consultas']) + self.ventana - ahora + 1
            if espera <= self.espera_maxima:
                print(f'Cupo agotado: espera de {espera:.0f} s.', flush=True)
                self.espera_maxima -= espera
                self.dormir(espera)
                ahora = self.clock().timestamp()
                self.depurar()
        if (self.usadas >= self.limite_ejecucion or
                len(self.estado['consultas']) >= self.limite_ventana):
            raise Aplazado('Hay XML pendientes en la cola de consultas del SMN.')
        self.estado['consultas'].append(ahora)
        self.usadas += 1
        try:
            return download(url)
        except HTTPError as error:
            if error.code != 429:
                raise
            pausa = error.headers.get('Retry-After', '') if error.headers else ''
            if pausa.isascii() and pausa.isdigit():
                hasta = ahora + int(pausa)
            else:
                try:
                    hasta = parsedate_to_datetime(pausa).timestamp()
                except (TypeError, ValueError, OverflowError):
                    hasta = ahora + self.ventana
            self.estado['esperar_hasta'] = max(ahora + 60, hasta)
            raise Aplazado('El SMN limitó las consultas. La cola espera el próximo turno habilitado.') from error

    def xml_guardado(self, url):
        return self.estado['xml'].get(url)

    def anotar_xml(self, url, refs, filas):
        ahora = self.clock().timestamp()
        self.estado['xml'][url] = {'momento': ahora, 'visto': ahora, 'refs': sorted(refs), 'filas': filas}

    def guardar(self):
        self.depurar()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporal = self.path.with_suffix('.tmp')
        temporal.write_text(json.dumps(self.estado, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
        temporal.replace(self.path)
