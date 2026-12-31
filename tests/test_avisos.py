from datetime import datetime, timezone
import unittest

from enviar_avisos import avisar

AHORA = datetime(2026, 12, 24, 3, tzinfo=timezone.utc)
ITEM = {'category': 'alerta', 'severity': 'Moderate', 'hail': True, 'event': 'Tormentas',
        'onset': '2026-12-24T03:00:00-03:00', 'expires': '2026-12-24T08:59:59-03:00'}


class AvisosTest(unittest.TestCase):
    def setUp(self):
        self.envios = []

    def enviar(self, contenido, ttl):
        self.envios.append(contenido)

    def test_avisa_una_vez_aunque_se_reemita(self):
        feed = {'stale': False, 'items': [ITEM, {**ITEM, 'onset': '2026-12-24T04:00:00-03:00'}]}
        enviados = avisar(feed, {}, self.enviar, AHORA)
        avisar(feed, enviados, self.enviar, AHORA)
        self.assertEqual(len(self.envios), 1)
        self.assertEqual(self.envios[0]['titulo'], 'Alerta amarilla · posible granizo')

    def test_no_avisa_vencidos_ni_datos_viejos(self):
        avisar({'stale': True, 'items': [ITEM]}, {}, self.enviar, AHORA)
        vencido = {**ITEM, 'expires': '2026-12-23T01:00:00-03:00'}
        avisar({'stale': False, 'items': [vencido]}, {}, self.enviar, AHORA)
        self.assertEqual(self.envios, [])
