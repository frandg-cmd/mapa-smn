import unittest

from actualizar_feed import rss_links

RSS = ('<rss version="2.0"><channel><title>Servicio Meteorologico Nacional</title><item>'
       '<link>https://www.smn.gob.ar/rss</link><description>{}</description></item></channel></rss>')


class RSSSinAvisosTest(unittest.TestCase):
    def test_item_de_relleno_significa_cero_avisos(self):
        data = RSS.format('No se han emitido Avisos Meteorologicos a corto plazo en la REPUBLICA ARGENTINA')
        self.assertEqual(rss_links(data.encode()), set())

    def test_otro_enlace_ajeno_sigue_siendo_error(self):
        with self.assertRaises(ValueError):
            rss_links(RSS.format('Otra cosa').encode())
